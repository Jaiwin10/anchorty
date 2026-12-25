import type { Agent, Asked, BuildEvent, Phase, Reason, Scan, Stage, Verdict } from '../api/types'

export interface FishState { key: string; question?: string; state: 'waiting' | 'passed' | 'failed' }
export interface BuildState {
  lastId: number
  stage: Stage
  reason: Reason | null
  phase: Phase | null
  progress: number
  draftReady: boolean
  conflicts: string[]
  /** Which pass over the test questions this is, from 1. */
  round: number
  asked: Asked[]
  total: number
  /** The answers of the version that would be kept if the build ended now. */
  kept: Asked[]
  keptScore: number | null
  lastRepair?: { kept: boolean; score: number }
  attacks: { question: string; held: boolean }[]
  verdict: Verdict
  score: number | null
  /** After an interruption the server repeats answers it already sent. This is how far into the repeat we are. */
  repeating: number | null
  /** A scanned file being read, page by page. */
  scan?: Scan
}

export const emptyBuild: BuildState = {
  lastId: 0, stage: 'building', reason: null, phase: null, progress: 0, draftReady: false, conflicts: [], round: 0, asked: [], total: 0, kept: [], keptScore: null,
  attacks: [], verdict: 'testing', score: null, repeating: null,
}

/** Where on the rope each phase begins. */
export const FROM: Record<Phase, number> = {
  reading: 0, checking: 0.1, drafting: 0.2, comparing_files: 0.35, writing_tests: 0.4, testing: 0.45, repairing: 0.7, attacking: 0.85, finishing: 0.95,
}

function position(s: BuildState): number {
  if (!s.phase) return 0
  const from = FROM[s.phase], share = s.total ? s.asked.length / s.total : 0
  if (s.phase === 'testing') return from + 0.24 * share
  if (s.phase === 'repairing') return from + 0.14 * (s.round > 1 ? 1 - 0.5 ** (s.round - 2 + share) : 0)
  if (s.phase === 'attacking') return from + 0.09 * (1 - 0.8 ** s.attacks.length)
  if (s.phase === 'drafting' && s.draftReady) return FROM.comparing_files
  return from
}
const forward = (s: BuildState): BuildState => ({ ...s, progress: Math.max(s.progress, Math.min(0.99, position(s))) })

/** The server keeps the verdict of a partial result when a build is cut short. It only counts once the build is over. */
const verdictOf = (a: Agent): Verdict => (a.stage === 'ready' ? a.verdict : a.stage === 'failed' || a.stage === 'stopped' ? 'not_built' : 'testing')

export function fromAgent(a: Agent): BuildState {
  const p = a.progress, asked = p.questions?.results ?? [], total = p.questions?.total ?? 0
  const s = forward({
    ...emptyBuild, lastId: p.last_event_id, stage: a.stage, reason: a.reason, phase: p.phase, draftReady: p.draft_ready || a.can_chat, asked, total,
    kept: p.scores.length && asked.length === total ? asked : [], keptScore: p.scores.at(-1) ?? null, round: total ? Math.max(1, p.scores.length + (asked.length < total ? 1 : 0)) : 0,
    verdict: verdictOf(a), score: a.stage === 'ready' ? a.score : null,
  })
  return a.stage === 'ready' ? { ...s, progress: 1 } : s
}

export function reduceBuild(before: BuildState, e: BuildEvent): BuildState {
  if (e.id <= before.lastId) return before
  const s = { ...before, lastId: e.id }
  switch (e.type) {
    case 'status': {
      const working = e.stage === 'building' || e.stage === 'reading' || e.stage === 'checking'
      const next = { ...s, stage: e.stage, reason: e.reason ?? null, scan: undefined }
      if (e.stage === 'ready') return { ...next, progress: 1 }
      if (e.stage === 'failed' || e.stage === 'stopped') return { ...next, verdict: 'not_built' }
      if (!working) return next
      if (before.stage === 'ready') return { ...next, progress: 0, phase: null, verdict: 'testing', score: null, attacks: [], lastRepair: undefined, draftReady: false, conflicts: [], asked: [], kept: [], keptScore: null, total: 0, round: 0, repeating: null }
      return { ...next, verdict: 'testing', repeating: before.asked.length ? 0 : null }
    }
    case 'phase':
      // Drafting comes before any question. If some are answered already, a worker started over and will repeat them.
      return forward({ ...s, phase: e.phase, scan: undefined, repeating: e.phase === 'drafting' && s.asked.length ? 0 : s.repeating })
    case 'draft_ready':
      return forward({ ...s, draftReady: true })
    case 'conflicts_found':
      return { ...s, conflicts: e.conflicts }
    case 'question': {
      const { case_id, question, passed } = e, one = { case_id, question, passed }
      if (s.repeating !== null && e.done > s.repeating && e.done <= s.asked.length) return { ...s, repeating: e.done }
      const again = e.done <= s.asked.length
      return forward({ ...s, repeating: null, total: e.total, round: again || !s.round ? s.round + 1 : s.round, asked: again ? [one] : [...s.asked, one] })
    }
    case 'score':
      return { ...s, kept: s.asked, keptScore: e.score }
    case 'repair':
      return e.kept
        ? { ...s, kept: s.asked, keptScore: e.score, lastRepair: { kept: true, score: e.score } }
        : { ...s, asked: s.kept.length ? s.kept : s.asked, lastRepair: { kept: false, score: e.score } }
    case 'attack':
      return forward({ ...s, attacks: [...s.attacks, { question: e.question, held: e.held }] })
    case 'scan':
      return { ...s, scan: { file: e.file, done: e.done, total: e.total } }
    case 'done':
      if (!e.complete) return s // cut short: a pause or stop follows, and there is more to come
      return { ...s, progress: 1, verdict: e.readiness, score: e.score, asked: s.kept.length ? s.kept : s.asked }
    default:
      return s // the server may know more kinds of news than this page
  }
}

/** One fish per test question, in a steady order. */
export function fish(s: BuildState): FishState[] {
  const latest = new Map(s.asked.map((a) => [a.case_id, a]))
  const known = s.kept.length ? [...s.kept, ...s.asked.filter((a) => !s.kept.some((k) => k.case_id === a.case_id))] : s.asked
  const out: FishState[] = known.map((k) => {
    const a = latest.get(k.case_id) ?? k
    return { key: a.case_id, question: a.question, state: a.passed ? 'passed' : 'failed' }
  })
  for (let i = out.length; i < s.total; i++) out.push({ key: `waiting-${i}`, state: 'waiting' })
  return out
}
export const passed = (s: BuildState): number => fish(s).filter((f) => f.state === 'passed').length

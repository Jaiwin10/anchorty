import { beforeAll, expect, test } from 'vitest'
import type { Agent, BuildEvent } from '../api/types'
import hr from '../api/demo/hr.json'
import { captionFor } from './captions'
import { emptyBuild, fish, fromAgent, passed, reduceBuild, type BuildState } from './buildState'

type Draft = BuildEvent extends infer E ? (E extends BuildEvent ? Omit<E, 'id'> : never) : never
let id = 0
const play = (s: BuildState, ...events: Draft[]) => events.reduce((state, e) => reduceBuild(state, { ...e, id: ++id } as BuildEvent), s)
const round = (n: number): Draft[] => hr.rounds[n]!.asked.map((a, i, all) => ({ type: 'question', done: i + 1, total: all.length, ...a }))
const building: Draft = { type: 'status', stage: 'building' }
const phase = (p: 'drafting' | 'testing' | 'repairing' | 'attacking' | 'finishing'): Draft => ({ type: 'phase', phase: p })
const first: Draft[] = [building, phase('drafting'), { type: 'draft_ready' }, phase('testing'), ...round(0), { type: 'score', score: 0.8, pass_rate: 0.75 }, phase('repairing')]
beforeAll(() => { id = 0 })

test('the recorded HR build ends with 19 of 24', () => {
  const s = play(emptyBuild, ...first, ...round(1), { type: 'repair', score: 0.825, previous_score: 0.8, kept: true },
    ...round(2), { type: 'repair', score: 0.76, previous_score: 0.825, kept: false }, { type: 'done', score: 0.825, readiness: 'not_ready', complete: true })
  expect([passed(s), fish(s).length]).toEqual([19, 24])
  expect(s).toMatchObject({ verdict: 'not_ready', score: 0.825, progress: 1, lastRepair: { kept: false } })
})

test('a thrown-away repair puts the earlier answers back', () => {
  const before = play(emptyBuild, ...first)
  const during = play(before, ...round(2))
  const after = play(during, { type: 'repair', score: 0.7, previous_score: 0.8, kept: false })
  expect(fish(after)).toEqual(fish(before))
})

test('while a repair is being tested, questions not asked again yet keep their last answer', () => {
  const before = play(emptyBuild, ...first)
  const s = play(before, ...round(1).slice(0, 3))
  expect(fish(s)).toHaveLength(24)
  expect(fish(s).some((f) => f.state === 'waiting')).toBe(false)
  expect(s.round).toBe(before.round + 1)
})

test('there is one fish per question whatever the number, waiting until asked', () => {
  const ask = (n: number, total: number): Draft => ({ type: 'question', done: n, total, case_id: `q${n}`, question: `Q${n}`, passed: n % 2 === 0 })
  const s = play(emptyBuild, building, ask(1, 80), ask(2, 80))
  expect(fish(s)).toHaveLength(80)
  expect(fish(s).map((f) => f.state).slice(0, 4)).toEqual(['failed', 'passed', 'waiting', 'waiting'])
  expect(passed(s)).toBe(1)
})

test('an event seen before changes nothing at all', () => {
  const s = play(emptyBuild, ...first)
  expect(reduceBuild(s, { id: s.lastId, ...round(0)[0]! } as BuildEvent)).toBe(s)
  expect(reduceBuild(s, { id: s.lastId - 3, type: 'draft_ready' })).toBe(s)
})

test('answers repeated after an interruption are not counted twice', () => {
  const asked = play(emptyBuild, building, phase('testing'), ...round(0).slice(0, 13))
  const paused = play(asked, { type: 'status', stage: 'paused', reason: { code: 'allowance_used_up' } })
  expect(paused.progress).toBe(asked.progress)
  expect(fish(paused)).toEqual(fish(asked))
  let s = play(paused, building, phase('testing'))
  for (const e of round(0).slice(0, 13)) {
    s = play(s, e)
    expect(passed(s)).toBe(passed(asked))
  }
  s = play(s, ...round(0).slice(13))
  expect([passed(s), fish(s).length]).toEqual([18, 24])
  s = play(s, { type: 'score', score: 0.8, pass_rate: 0.75 }, ...round(1), { type: 'repair', score: 0.825, previous_score: 0.8, kept: true })
  expect(passed(s)).toBe(19)
})

test('progress never goes back and is only complete when done', () => {
  let s = emptyBuild, last = 0
  const all: Draft[] = [...first, ...round(1), { type: 'repair', score: 0.825, previous_score: 0.8, kept: true }, phase('attacking'), { type: 'attack', kind: 'gap', question: 'x', held: false }, phase('finishing'), phase('testing')]
  for (const e of all) {
    s = play(s, e)
    expect(s.progress).toBeGreaterThanOrEqual(last)
    expect(s.progress).toBeLessThan(1)
    last = s.progress
  }
  expect(play(s, { type: 'done', score: 1, readiness: 'ready', complete: true }).progress).toBe(1)
})

test('continuing an agent that was finished starts its progress again', () => {
  const done = play(emptyBuild, ...first, { type: 'done', score: 0.8, readiness: 'not_ready', complete: true }, { type: 'status', stage: 'ready' })
  const again = play(done, building, phase('testing'))
  expect(again.progress).toBeLessThan(0.7)
  expect(again.verdict).toBe('testing')
})

const agent = (progress: Partial<Agent['progress']>, more: Partial<Agent> = {}): Agent => ({
  id: 'a', name: 'HR', brief: 'b', stage: 'building', reason: null, verdict: 'testing', score: null, version: null, provider: 'groq', pays: 'own', unattended: false, can_chat: true, waiting_behind: null,
  progress: { phase: 'testing', draft_ready: true, questions: null, scores: [], last_event_id: 40, ...progress }, ...more,
})

test('opening halfway through shows the true position at once', () => {
  const results = hr.rounds[0]!.asked.slice(0, 11)
  const s = fromAgent(agent({ questions: { done: 11, total: 24, results } }))
  expect(fish(s).filter((f) => f.state !== 'waiting')).toHaveLength(11)
  expect(s.lastId).toBe(40)
  expect(s.progress).toBeGreaterThan(0.45)
  expect(play({ ...s }, ...[]).draftReady).toBe(true)
})

test('opening a finished agent is complete', () => {
  expect(fromAgent(agent({ phase: 'finishing' }, { stage: 'ready', verdict: 'ready', score: 0.97 }))).toMatchObject({ progress: 1, verdict: 'ready', score: 0.97 })
})

test('a partial result, cut short by a pause, is not the end', () => {
  const cut = play(emptyBuild, ...first, { type: 'done', score: 0.8, readiness: 'ready_with_caveats', complete: false }, { type: 'status', stage: 'paused', reason: { code: 'allowance_used_up' } })
  expect(cut.progress).toBeLessThan(0.86)
  expect(cut.verdict).toBe('testing')
  const later = play(cut, building, phase('repairing'))
  expect(later.progress).toBeLessThan(1)
})

test.each(['paused', 'building', 'stopped', 'failed'] as const)('opening a build that is %s ignores the verdict of an earlier partial result', (stage) => {
  const s = fromAgent(agent({ phase: 'repairing', scores: [0.8] }, { stage, verdict: 'ready_with_caveats', score: 0.8 }))
  expect(s.progress).toBeLessThan(1)
  expect(['testing', 'not_built']).toContain(s.verdict)
  expect(s.score).toBeNull()
})

test('answers repeated after the worker restarted, with no word about it, are not counted down', () => {
  const asked = play(emptyBuild, building, phase('drafting'), phase('testing'), ...round(0).slice(0, 13))
  let s = play(asked, phase('drafting'), phase('testing'))
  for (const e of round(0).slice(0, 13)) {
    s = play(s, e)
    expect(passed(s)).toBe(passed(asked))
  }
})

test('retesting a finished agent starts with its questions unasked', () => {
  const done = play(emptyBuild, ...first, { type: 'done', score: 0.8, readiness: 'not_ready', complete: true }, { type: 'status', stage: 'ready' })
  const again = play(done, building, ...round(0).map((e) => ({ ...e, passed: false }) as Draft))
  expect(passed(again)).toBe(0)
})

test('a retest of a finished agent starts from nothing', () => {
  const done = play(emptyBuild, ...first, { type: 'conflicts_found', conflicts: ['a'] }, { type: 'done', score: 0.8, readiness: 'ready', complete: true }, { type: 'status', stage: 'ready' })
  const again = play(done, building, phase('drafting'))
  expect(again).toMatchObject({ draftReady: false, conflicts: [], asked: [], phase: 'drafting' })
  expect(again.progress).toBeCloseTo(0.2)
})

test('kinds of events it doesn’t know change nothing', () => {
  const s = play(emptyBuild, ...first)
  const after = reduceBuild(s, { id: s.lastId + 1, type: 'something_new', value: 1 } as never)
  expect(after).toEqual({ ...s, lastId: s.lastId + 1 })
})

test('pages being read from scans are counted, until something else happens', () => {
  const s = play(emptyBuild, { type: 'status', stage: 'reading' }, { type: 'phase', phase: 'reading' }, { type: 'scan', file: 'a.pdf', done: 2, total: 5 })
  expect(s.scan).toEqual({ file: 'a.pdf', done: 2, total: 5 })
  expect(captionFor(s)).toEqual({ title: 'Reading scanned pages', body: 'Page 2 of 5, now a.pdf. Scans take longer than text.' })
  expect(play(s, phase('drafting')).scan).toBeUndefined()
})

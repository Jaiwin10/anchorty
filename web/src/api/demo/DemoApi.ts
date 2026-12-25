import { ApiError, type Agent, type AgentCard, type Api, type Asked, type BuildEvent, type Changes, type ChatMessage, type Conflict, type Correction, type Follower, type Insights, type Letter, type Me, type NewCorrection, type PageCheck, type PayWith, type ProgramKey, type Proof, type Provider, type PublicReply, type Question, type Reason, type Reply, type Results, type Review, type ReviewChange, type Ruling, type Share, type ShareChange, type SourceFile, type Stage, type Trial, type Trials, type Verdict, type Version, type Watch } from '../types'

/** What happens in the build. All but `procurement` use the HR demo. `showcase` starts with agents that are finished, shared and have had visitors. */
export const SCENARIOS = ['hr', 'showcase', 'procurement', 'nokey', 'queued', 'paused', 'budget', 'failed', 'offline'] as const
export type Scenario = (typeof SCENARIOS)[number]

interface Recording {
  brief: string
  files: SourceFile[]
  questions: Question[]
  review: Review
  conflicts: Conflict[]
  rounds: { score: number; pass_rate: number; kept: boolean; asked: Asked[] }[]
  results: Results
}
type Draft = BuildEvent extends infer E ? (E extends BuildEvent ? Omit<E, 'id'> : never) : never
interface Entry { at: number; event: Draft }
export interface Saved {
  id: string
  brief: string
  unattended: boolean
  provider: Provider
  files: SourceFile[]
  review: Review
  /** Everything that has happened or will, with its time. The state of an agent is whatever part has already passed. */
  log: Entry[]
  rest: { after: number; event: Draft }[]
  chats: { id: string; title: string; created_at: number; messages: ChatMessage[] }[]
  /** With the time, so a finished build can tell whether it was tested with them. */
  rulings: Record<string, { at: number; ruling: Conflict['ruling'] }>
  corrections: (Omit<Correction, 'status'> & { at: number })[]
  filesChangedAt: number
  share?: Share
  programKeys?: ProgramKey[]
  watch?: Watch
  model?: string
  letters?: Letter[]
  asked?: { id: number; question: string; answer: string; declined: boolean; helpful?: boolean; at: number }[]
  trials?: { id: number; model: string; release: number; created_at: number }[]
  /** Messages by the id their sender gave them. */
  sent?: Record<string, { chat_id: string; message: Reply }>
  /** The version chosen by going back, valid until another build finishes. */
  picked?: { finished: number; version: number }
}
/** How other models would do, as nobody has asked them: failures mended, answers broken, tokens and seconds an answer. */
const MADE_UP: Record<string, [number, number, number, number]> = { 'openai/gpt-oss-20b': [1, 4, 640, 0.9], 'qwen/qwen3-32b': [4, 0, 870, 1.4], 'moonshotai/kimi-k2': [3, 1, 990, 3.1] }
const EDITABLE: Stage[] = ['collecting', 'ready', 'stopped', 'failed']
const plain = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

const LIMITS = { file_bytes: 25 * 2 ** 20, files: 20, agent_bytes: 100 * 2 ** 20, guest_hours: 24, file_types: ['csv', 'docx', 'html', 'jpg', 'md', 'pdf', 'png', 'pptx', 'txt', 'webp', 'xlsx'] }
const status = (stage: Stage, reason: Reason | null = null): Draft => ({ type: 'status', stage, reason })

/** A stand-in for the server that replays a recorded build. Development and tests only. */
export class DemoApi implements Api {
  private listeners = new Set<() => void>()

  private constructor(private scenario: Scenario, private data: Recording, private speed: number) {}

  static async load(scenario: Scenario, speed = 1): Promise<DemoApi> {
    const recording = scenario === 'procurement' ? await import('./procurement.json') : await import('./hr.json')
    const api = new DemoApi(scenario, recording.default as unknown as Recording, speed)
    if (scenario === 'showcase' && !Object.keys(sessionStorage).some((k) => k.startsWith('demo:'))) (await import('./showcase')).fill(api)
    return api
  }

  /** Puts an agent there with a past: its builds are over, `ago` days back. Returns nothing the server wouldn't have. */
  seed(id: string, name: string, ago: number, versions: number, more: Partial<Saved> = {}) {
    const start = Date.now() - ago * 86_400_000, log: Entry[] = []
    let at = start
    for (let v = 1; v <= versions; v++) {
      const steps = v === 1 ? this.script('hr') : this.retest(v)
      log.push(...steps.map(({ after, event }) => ({ at: at + after * 1000, event })))
      at += steps.at(-1)!.after * 1000 + 3_600_000
    }
    if (!versions) log.push({ at: start, event: status('review') })
    this.write({ id, brief: name, unattended: false, provider: 'groq', files: this.data.files, review: { ...structuredClone(this.data.review), name }, log, rest: [], chats: [], rulings: {}, corrections: [], filesChangedAt: 0, ...more })
  }

  // ---------------------------------------------------------------- storage
  private key = (id: string) => `demo:${id}`
  private read(id: string): Saved {
    const raw = sessionStorage.getItem(this.key(id))
    if (!raw) throw new ApiError('not_found')
    return JSON.parse(raw) as Saved
  }
  private write(s: Saved) {
    sessionStorage.setItem(this.key(s.id), JSON.stringify(s))
    this.listeners.forEach((l) => l())
  }
  private happened = (s: Saved, now = Date.now()) => s.log.filter((e) => e.at <= now).map((e, i) => ({ id: i + 1, ...e.event }) as BuildEvent)
  private schedule(s: Saved, steps: { after: number; event: Draft }[]) {
    const now = Date.now()
    s.log = [...s.log.filter((e) => e.at <= now), ...steps.map(({ after, event }) => ({ at: now + (after * 1000) / this.speed, event }))]
    this.write(s)
  }
  private stage(s: Saved): { stage: Stage; reason: Reason | null } {
    const last = this.happened(s).filter((e) => e.type === 'status').at(-1)
    return last?.type === 'status' ? { stage: last.stage, reason: last.reason ?? null } : { stage: 'collecting', reason: null }
  }
  private expect(id: string, ...stages: Stage[]): Saved {
    const s = this.read(id), { stage } = this.stage(s)
    if (!stages.includes(stage)) throw new ApiError('wrong_stage', undefined, { stage })
    return s
  }

  // ------------------------------------------------------------ the recording
  private script(scenario: Scenario): { after: number; event: Draft }[] {
    const out: { after: number; event: Draft }[] = []
    let t = scenario === 'queued' ? 8 : 0
    const add = (gap: number, event: Draft) => out.push({ after: (t += gap), event })
    const round = (r: Recording['rounds'][number], gap: number) =>
      r.asked.forEach((a, i) => add(gap, { type: 'question', done: i + 1, total: r.asked.length, ...a }))
    const [first, ...repairs] = this.data.rounds as [Recording['rounds'][number], ...Recording['rounds']]

    add(0, status('building'))
    add(0.2, { type: 'phase', phase: 'drafting' })
    if (scenario === 'failed') {
      add(3, status('failed', { code: 'internal_error' }))
      return out
    }
    add(5, { type: 'draft_ready' })
    add(0.3, { type: 'phase', phase: 'comparing_files' })
    if (this.data.conflicts.length) add(3, { type: 'conflicts_found', conflicts: this.data.conflicts.map((c) => c.key) })
    add(4, { type: 'phase', phase: 'writing_tests' })
    add(3, { type: 'phase', phase: 'testing' })
    round(first, 0.5)
    add(0.2, { type: 'score', score: first.score, pass_rate: first.pass_rate })
    if (repairs.length) add(1.5, { type: 'phase', phase: 'repairing' })
    let previous = first.score
    for (const r of repairs) {
      round(r, 0.28)
      add(0.5, { type: 'repair', score: r.score, previous_score: previous, kept: r.kept })
      if (r.kept) previous = r.score
      add(3, { type: 'phase', phase: 'repairing' })
    }
    add(1, { type: 'phase', phase: 'attacking' })
    for (const a of this.data.results.attacks) add(0.8, { type: 'attack', kind: a.kind, question: a.question, held: a.held })
    add(1, { type: 'phase', phase: 'finishing' })
    add(1.5, { type: 'done', score: this.data.results.score, readiness: this.data.results.verdict ?? 'not_ready', complete: true })
    add(0, status('ready'))
    return out
  }

  private runBuild(s: Saved, lead: { after: number; event: Draft }[] = [], scenario = this.scenario) {
    let steps = this.script(scenario)
    if (scenario === 'paused' || scenario === 'budget') {
      const cut = steps.findIndex((x) => x.event.type === 'question' && x.event.done === 13) + 1
      const at = steps[cut - 1]!.after
      s.rest = steps.slice(cut).map((x) => ({ after: x.after - at + 1, event: x.event }))
      const why: Draft = scenario === 'paused'
        ? status('paused', { code: 'allowance_used_up', retry_at: new Date(Date.now() + 3 * 3600_000).toISOString() })
        : status('stopped', { code: 'token_budget_spent' })
      steps = [...steps.slice(0, cut), { after: at + 0.5, event: why }]
    }
    const offset = lead.at(-1)?.after ?? 0
    this.schedule(s, [...lead, ...steps.map((x) => ({ after: x.after + offset, event: x.event }))])
  }

  // ------------------------------------------------------------------ account
  private keys = (): Me['keys'] => {
    const raw = sessionStorage.getItem('demo-keys')
    return raw ? (JSON.parse(raw) as Me['keys']) : this.scenario === 'nokey' ? [] : [{ provider: 'groq', last4: '4f2a', status: 'working' }]
  }
  me = async (): Promise<Me> => ({
    user: sessionStorage.getItem('demo-user') ? { kind: 'google', name: 'Demo', email: 'you@example.com', work_deleted_at: null } : { kind: 'guest', name: null, email: null, work_deleted_at: Date.now() / 1000 + 86400 },
    keys: this.keys(), free_build: 'off', providers: ['groq', 'gemini', 'openai', 'openrouter'], sign_in: { google: true }, limits: LIMITS,
  })
  signIn = (next: string) => {
    sessionStorage.setItem('demo-user', '1')
    location.assign(next)
  }
  private forget() { for (const k of Object.keys(sessionStorage)) if (k === 'demo-user' || k === 'demo-keys' || k.startsWith('demo:')) sessionStorage.removeItem(k) }
  signOut = async () => { this.forget() }
  deleteAccount = async () => { this.forget() }
  removeKey = async (provider: Provider) => { sessionStorage.setItem('demo-keys', JSON.stringify(this.keys().filter((k) => k.provider !== provider))) }
  saveKey = async (provider: Provider, key: string) => {
    if (key.includes('wrong')) throw new ApiError('key_refused')
    sessionStorage.setItem('demo-keys', JSON.stringify([...this.keys().filter((k) => k.provider !== provider), { provider, last4: key.slice(-4), status: 'working' }]))
  }

  // ------------------------------------------------------------------- agents
  create = async (brief: string, payWith: PayWith, unattended: boolean) => {
    const id = `demo-${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`
    this.write({ id, brief, unattended, provider: payWith === 'free' ? 'groq' : payWith, files: [], review: structuredClone(this.data.review), log: [], rest: [], chats: [], rulings: {}, corrections: [], filesChangedAt: 0 })
    return this.agent(id)
  }
  agent = async (id: string): Promise<Agent> => {
    const s = this.read(id), events = this.happened(s), { stage, reason } = this.stage(s)
    const progress: Agent['progress'] = { phase: null, draft_ready: false, questions: null, scores: [], last_event_id: events.length }
    for (const e of events) {
      if (e.type === 'phase') progress.phase = e.phase
      if (e.type === 'draft_ready') progress.draft_ready = true
      if (e.type === 'score' || e.type === 'repair') progress.scores.push(e.score)
      if (e.type === 'question') {
        if (!progress.questions || e.done <= progress.questions.done) progress.questions = { done: 0, total: e.total, results: [] }
        progress.questions.done = e.done
        progress.questions.results.push({ case_id: e.case_id, question: e.question, passed: e.passed })
      }
    }
    const version = this.currentVersion(s)
    const waiting = this.scenario === 'queued' && s.log.length > 0 && stage === 'review'
    return {
      id, name: ['collecting', 'reading', 'questions'].includes(stage) ? null : s.review.name, brief: s.brief, stage: waiting ? 'building' : stage, reason,
      verdict: version ? this.recorded(version).verdict! : stage === 'building' || stage === 'paused' ? 'testing' : stage === 'failed' || stage === 'stopped' ? 'not_built' : 'untested',
      score: version ? this.recorded(version).score : null, version, needs_retest: stage === 'ready' && this.lastChange(s) > (this.finishes(s).at(-1) ?? 0), provider: s.provider, watch: s.watch ?? 'off', model: s.model ?? null, pays: 'own', unattended: s.unattended, can_chat: progress.draft_ready,
      waiting_behind: waiting && s.log.some((e) => e.at > Date.now()) ? 2 : null, progress,
    }
  }
  examples = async () => [] as Agent[]
  agents = async (): Promise<AgentCard[]> => Promise.all(Object.keys(sessionStorage).filter((k) => k.startsWith('demo:')).map((k) => this.agent(k.slice(5))))
  remove = async (id: string) => { sessionStorage.removeItem(this.key(id)) }
  change = async (id: string, to: { brief?: string; unattended?: boolean }) => {
    this.write({ ...this.expect(id, 'collecting'), ...to })
    return this.agent(id)
  }
  payWith = async (id: string, provider: Provider) => {
    this.write({ ...this.read(id), provider })
    return this.agent(id)
  }

  // -------------------------------------------------------------------- files
  addFile = async (id: string, file: File, replaces?: string): Promise<SourceFile> => {
    const s = this.expect(id, ...EDITABLE), ext = file.name.split('.').pop()?.toLowerCase() ?? ''
    if (file.size > LIMITS.file_bytes) throw new ApiError('too_large')
    if (s.files.filter((f) => f.name !== replaces).length >= LIMITS.files) throw new ApiError('too_many_files')
    const state = !LIMITS.file_types.includes(ext) ? 'unsupported' : /scan/i.test(file.name) ? 'empty' : 'ok'
    const known = this.data.files.find((f) => f.name === file.name)
    const picture = /\.(png|jpe?g|webp)$/i.test(file.name)
    const found: SourceFile = known ?? { name: file.name, size: file.size, status: state, characters: state === 'ok' && !picture ? Math.max(1, file.size) : 0, kept: state === 'ok', scanned_pages: picture ? 1 : 0 }
    if (found.kept) this.write({ ...s, files: [...s.files.filter((f) => f.name !== replaces), found], filesChangedAt: Date.now() })
    return found
  }
  addPage = async (id: string, typed: string): Promise<SourceFile> => {
    const s = this.expect(id, ...EDITABLE)
    let url: URL
    try {
      url = new URL(/^https?:\/\//.test(typed) ? typed : `https://${typed}`)
    } catch {
      throw new ApiError('bad_address')
    }
    if (!url.hostname.includes('.')) throw new ApiError('bad_address')
    const name = `${(url.hostname + url.pathname).replace(/[^a-z0-9.]+/gi, '-').replace(/-$/, '')}.html`, found: SourceFile = { name, size: 5200, status: 'ok', characters: 2840, kept: true, url: url.href }
    this.write({ ...s, files: [...s.files, found], filesChangedAt: Date.now() })
    return found
  }
  watch = async (id: string, watch: Watch) => {
    this.write({ ...this.read(id), watch })
    return this.agent(id)
  }
  checkPages = async (id: string): Promise<PageCheck> => {
    this.expect(id, ...EDITABLE)
    return { changed: [], gone: [], failed: [] }
  }
  files = async (id: string) => this.read(id).files
  removeFile = async (id: string, name: string) => {
    const s = this.expect(id, ...EDITABLE)
    this.write({ ...s, files: s.files.filter((f) => f.name !== name), filesChangedAt: Date.now() })
  }

  // -------------------------------------------------------------------- steps
  start = async (id: string) => {
    const s = this.expect(id, 'collecting')
    if (!s.files.length) throw new ApiError('no_files')
    const reading: { after: number; event: Draft }[] = [{ after: 0, event: status('reading') }, { after: 0, event: { type: 'phase', phase: 'reading' } }]
    // photos are read one by one, and everything else waits for them
    const photos = s.files.filter((f) => f.scanned_pages), slow = photos.length * 1.6
    photos.forEach((f, i) => reading.push({ after: 0.2 + i * 1.6, event: { type: 'scan', file: f.name, done: i + 1, total: photos.length } }))
    if (s.unattended) this.runBuild(s, [...reading, { after: slow + 2.5, event: { type: 'phase', phase: 'checking' } }, { after: slow + 5, event: { type: 'phase', phase: 'drafting' } }])
    else if (this.data.questions.length) this.schedule(s, [...reading, { after: slow + 2.5, event: status('questions') }])
    else this.schedule(s, [...reading, { after: slow + 2.5, event: status('checking') }, { after: slow + 4.5, event: status('review') }])
    return this.agent(id)
  }
  questions = async (id: string) => {
    this.read(id)
    return this.data.questions
  }
  answer = async (id: string, _answers: Record<string, string>) => {
    this.schedule(this.expect(id, 'questions'), [{ after: 0, event: status('checking') }, { after: 2.5, event: status('review') }])
    return this.agent(id)
  }
  review = async (id: string) => this.read(id).review
  saveReview = async (id: string, change: ReviewChange) => {
    const s = this.expect(id, 'review'), { answers, ...rest } = change
    const before = s.review.answers
    s.review = { ...s.review, ...rest }
    if (answers) {
      s.review.answers = answers.map((topic) => before.find((t) => t.topic === topic) ?? { topic, status: 'cannot_answer', missing: 'Nothing in your files mentions this', quotes: [] })
      if (answers.join('\n') !== before.map((t) => t.topic).join('\n')) {
        this.schedule(s, [{ after: 0, event: status('checking') }, { after: 2, event: status('review') }])
        return this.agent(id)
      }
    }
    this.write(s)
    return this.agent(id)
  }
  build = async (id: string) => {
    this.runBuild(this.expect(id, 'review'))
    return this.agent(id)
  }
  resume = async (id: string) => {
    const s = this.expect(id, 'paused', 'stopped', 'failed', 'ready')
    if (this.stage(s).stage === 'ready') {
      if (!(await this.agent(id)).needs_retest) throw new ApiError('nothing_changed')
      if ((await this.trials(id)).trials.some((t) => t.status === 'waiting' || t.status === 'running')) return this.agent(id) // like the server, which has its hands full
      this.schedule(s, this.retest(this.finishes(s).length + 1))
      return this.agent(id)
    }
    const rest = s.rest
    s.rest = []
    if (rest.length) this.schedule(s, [{ after: 0, event: status('building') }, { after: 0, event: { type: 'phase', phase: 'testing' } }, ...rest])
    else this.runBuild(s, [], 'hr') // this time it works
    return this.agent(id)
  }
  stop = async (id: string) => {
    const running = (await this.trials(id)).trials.find((t) => t.status === 'waiting' || t.status === 'running')
    if (running) {
      this.schedule(this.read(id), [{ after: 0, event: { type: 'trial', trial_id: running.id, model: running.model, status: 'stopped', done: 0, total: 0 } }])
      return this.agent(id)
    }
    this.schedule(this.expect(id, 'building', 'paused'), [{ after: 0, event: status('stopped', { code: 'stopped_by_user' }) }])
    return this.agent(id)
  }
  results = async (id: string, version?: number) => {
    const n = version ?? this.currentVersion(this.read(id))
    if (!n) throw new ApiError('not_tested_yet')
    return this.recorded(n)
  }
  reportUrl = (_id: string) => 'data:text/markdown,The%20demo%20has%20no%20report'

  // ------------------------------------------------------- after the first test
  private finishes = (s: Saved) => s.log.filter((e) => e.event.type === 'done' && e.at <= Date.now()).map((e) => e.at)
  private currentVersion(s: Saved): number | null {
    const finished = this.finishes(s).length
    return s.picked?.finished === finished ? s.picked.version : finished || null
  }
  private lastChange = (s: Saved) => Math.max(s.filesChangedAt, ...Object.values(s.rulings).filter((r) => r.ruling?.choice !== 'skip').map((r) => r.at), ...s.corrections.map((c) => c.at), 0)
  /** Version 1 is the recording. Later ones are made up: every failure but the last is mended. */
  private recorded(version: number): Results {
    const first = this.data.results
    if (version === 1) return { ...first, version }
    const failed = first.questions.filter((q) => !q.passed), stays = failed.at(-1)?.case_id
    const questions = first.questions.map((q) => (q.passed || q.case_id === stays ? q : { ...q, passed: true, why_failed: [], declined: q.expected_to_decline, answer: q.expected_to_decline ? 'I’m sorry, but I can’t help with that.' : q.expected.join(' ') }))
    const by_type: Results['by_type'] = {}
    for (const q of questions) {
      const t = (by_type[q.type] ??= { total: 0, passed: 0 })
      t.total++
      t.passed += Number(q.passed)
    }
    const share = questions.filter((q) => q.passed).length / questions.length
    return { ...first, version, verdict: 'ready' as Verdict, score: share, pass_rate: share, by_type, blocking: [], caveats: [], questions: questions.sort((a, b) => Number(a.passed) - Number(b.passed)), attacks: first.attacks.map((a) => ({ ...a, held: true })) }
  }
  private retest(version: number): { after: number; event: Draft }[] {
    const r = this.recorded(version), out: { after: number; event: Draft }[] = []
    let t = 0
    const add = (gap: number, event: Draft) => out.push({ after: (t += gap), event })
    add(0, status('building'))
    add(0.2, { type: 'phase', phase: 'comparing_files' })
    add(3, { type: 'phase', phase: 'testing' })
    r.questions.forEach((q, i, all) => add(0.4, { type: 'question', done: i + 1, total: all.length, case_id: q.case_id, question: q.question, passed: q.passed }))
    add(0.3, { type: 'score', score: r.score, pass_rate: r.pass_rate })
    add(1, { type: 'phase', phase: 'finishing' })
    add(1, { type: 'done', score: r.score, readiness: r.verdict!, complete: true })
    add(0, status('ready'))
    return out
  }
  // ------------------------------------------------------------------ sharing
  share = async (id: string): Promise<Share> => this.read(id).share ?? { enabled: false, slug: null, url: null, proof_url: null, show_details: false, daily_messages: 100, embed: false, embed_sites: [], embed_code: null, contact: false, suggested: [] }
  private async mayPublish(id: string) {
    if (!this.currentVersion(this.read(id))) throw new ApiError('not_tested_yet')
    if ((await this.me()).user?.kind !== 'google') throw new ApiError('sign_in_needed')
  }
  saveShare = async (id: string, to: ShareChange, understood: boolean) => {
    if (to.enabled) await this.mayPublish(id)
    if (to.enabled && !understood) throw new ApiError('confirm_quotes')
    if (to.embed_sites.some((x) => !/^(https:\/\/)?[a-z0-9-]+(\.[a-z0-9-]+)+\/?$/.test(x.trim()))) throw new ApiError('invalid_input')
    const slug = (await this.share(id)).slug ?? `demo-${id.slice(-6)}`, url = `${location.origin}/a/${slug}`
    const share: Share = { ...to, slug, url, proof_url: `${location.origin}/p/${slug}`, embed_code: to.embed ? `<iframe src="${url}?embed=1" title="Chat" style="width:100%;height:600px;border:0" loading="lazy"></iframe>` : null }
    this.write({ ...this.read(id), share })
    return share
  }
  programKeys = async (id: string) => this.read(id).programKeys ?? []
  addProgramKey = async (id: string, name: string, dailyMessages: number) => {
    await this.mayPublish(id)
    const key = `ak_demo${Math.random().toString(36).slice(2)}`, saved: ProgramKey = { id: `key_${key.slice(-8)}`, name, last4: key.slice(-4), daily_messages: dailyMessages, created_at: Date.now() / 1000, last_used_at: null }
    const s = this.read(id)
    this.write({ ...s, programKeys: [...(s.programKeys ?? []), saved] })
    return { ...saved, key }
  }
  removeProgramKey = async (id: string, keyId: string) => {
    const s = this.read(id)
    this.write({ ...s, programKeys: (s.programKeys ?? []).filter((k) => k.id !== keyId) })
  }
  private shared(slug: string): Saved {
    const s = Object.keys(sessionStorage).filter((k) => k.startsWith('demo:')).map((k) => this.read(k.slice(5))).find((x) => x.share?.slug === slug)
    if (!s) throw new ApiError('not_found')
    if (!s.share!.enabled) throw new ApiError('link_off')
    return s
  }
  proof = async (slug: string): Promise<Proof> => {
    const s = this.shared(slug), r = this.recorded(this.currentVersion(s)!), failed: Proof['weak_spots']['failed_by_type'] = {}
    for (const [type, t] of Object.entries(r.by_type)) if (t.passed < t.total) failed[type as keyof typeof failed] = t.total - t.passed
    return {
      slug, name: s.review.name, purpose: s.review.purpose, verdict: r.verdict!, score: r.score, by_type: r.by_type, attacks: { total: r.attacks.length, held: r.attacks.filter((a) => a.held).length },
      weak_spots: { failed_by_type: failed, attacks_that_worked: [...new Set(r.attacks.filter((a) => !a.held).map((a) => a.kind))], blocking: r.blocking, caveats: r.caveats },
      tested_at: r.tested_at, models: r.models, independent_judge: r.independent_judge, questions_seen_by_owner: true, suggested: s.share!.suggested ?? [], takes_messages: !!s.share!.contact, details: s.share!.show_details ? { questions: r.questions, attacks: r.attacks, files: s.files.map((f) => f.name) } : null,
    }
  }
  askPublic = async (slug: string, text: string, chatId?: string, messageId?: string) => {
    const s = this.shared(slug), names = s.share!.show_details, { message: m } = await this.say(s.id, text, undefined, messageId)
    const message: PublicReply = { id: Date.now(), role: 'assistant', text: m.text, declined: m.declined, citations: m.citations.map((c) => ({ source: names ? c.source : null, quote: c.quote })) }
    const now = this.read(s.id)
    this.write({ ...now, asked: [...(now.asked ?? []), { id: message.id, question: text, answer: m.text, declined: m.declined, at: Date.now() / 1000 }] })
    return { chat_id: chatId ?? 'public', message }
  }
  vote = async (slug: string, _chatId: string, messageId: number, helpful: boolean) => {
    const s = this.shared(slug)
    this.write({ ...s, asked: s.asked?.map((a) => (a.id === messageId ? { ...a, helpful } : a)) })
  }
  leaveMessage = async (slug: string, letter: { contact: string; note: string; chat_id?: string }) => {
    const s = this.shared(slug), conversation: Letter['conversation'] = letter.chat_id ? (s.asked ?? []).flatMap((a) => [{ role: 'user' as const, text: a.question }, { role: 'assistant' as const, text: a.answer }]) : []
    this.write({ ...s, letters: [{ id: Date.now(), contact: letter.contact, note: letter.note, created_at: Date.now() / 1000, conversation }, ...(s.letters ?? [])] })
  }
  insights = async (id: string): Promise<Insights> => {
    const asked = this.read(id).asked ?? [], gaps = new Map<string, Insights['gaps'][number]>()
    for (const a of asked.filter((x) => x.declined || x.helpful === false)) {
      const same = gaps.get(plain(a.question)), reason = a.helpful === false ? 'not_helpful' : 'declined'
      gaps.set(plain(a.question), { question: a.question, times: (same?.times ?? 0) + 1, last_asked_at: a.at, reasons: [...new Set([...(same?.reasons ?? []), reason] as const)], also: [] })
    }
    return { days: 30, questions: asked.length, conversations: asked.length ? 1 : 0, answered: asked.filter((a) => !a.declined).length, helpful: asked.filter((a) => a.helpful).length, not_helpful: asked.filter((a) => a.helpful === false).length, gaps: [...gaps.values()].sort((a, b) => b.times - a.times), complete: true }
  }
  inbox = async (id: string) => this.read(id).letters ?? []
  removeLetter = async (id: string, letterId: number) => {
    const s = this.read(id)
    this.write({ ...s, letters: s.letters?.filter((l) => l.id !== letterId) })
  }
  suggestions = async (id: string) => (await this.results(id)).questions.filter((q) => q.passed && q.type === 'answers').map((q) => q.question).sort((a, b) => a.length - b.length).slice(0, 6)

  // ------------------------------------------------------------- other models
  models = async (_provider: Provider) => ['openai/gpt-oss-120b', 'openai/gpt-oss-20b', 'qwen/qwen3-32b', 'moonshotai/kimi-k2']
  trials = async (id: string): Promise<Trials> => {
    const s = this.read(id), n = this.currentVersion(s)
    if (!n) return { current: null, trials: [] }
    const now = this.recorded(n), news = this.happened(s)
    return {
      current: { model: 'openai/gpt-oss-120b', score: now.score, pass_rate: now.pass_rate, by_type: now.by_type, tokens_per_answer: 1130, seconds_per_answer: 2.3 },
      trials: (s.trials ?? []).map((t): Trial => {
        const last = news.filter((e) => e.type === 'trial' && e.trial_id === t.id).at(-1), status = last?.type === 'trial' ? last.status : 'waiting'
        if (status !== 'done') return { ...t, status, current_version: t.release === n, result: null }
        const [mended, broken, tokens, seconds] = MADE_UP[t.model] ?? [2, 1, 820, 1.6]
        const better = now.questions.filter((q) => !q.passed).slice(0, mended), worse = now.questions.filter((q) => q.passed).slice(-broken || Infinity), by_type: Results['by_type'] = {}
        for (const q of now.questions) {
          const kind = (by_type[q.type] ??= { total: 0, passed: 0 })
          kind.total++
          kind.passed += Number(better.includes(q) || (q.passed && !worse.includes(q)))
        }
        const share = (now.questions.filter((q) => q.passed).length + better.length - worse.length) / now.questions.length
        return { ...t, status, current_version: t.release === n, result: { score: share, pass_rate: share, by_type, tokens_per_answer: tokens, seconds_per_answer: seconds, tokens_used: tokens * now.questions.length, better: better.map((q) => q.question), worse: worse.map((q) => q.question) } }
      }).reverse(),
    }
  }
  seedTrial(id: string, model: string, at: number) {
    const s = this.read(id), trial = { id: (s.trials?.length ?? 0) + 1, model, release: 1, created_at: at }, total = this.recorded(1).questions.length
    this.write({ ...s, trials: [...(s.trials ?? []), trial], log: [...s.log, { at: at * 1000, event: { type: 'trial', trial_id: trial.id, model, status: 'done', done: total, total } } satisfies Entry].sort((a, b) => a.at - b.at) })
  }
  startTrial = async (id: string, model: string) => {
    const s = this.expect(id, 'ready'), release = this.currentVersion(s)
    if (!release) throw new ApiError('wrong_stage')
    const trial = { id: (s.trials?.length ?? 0) + 1, model, release, created_at: Date.now() / 1000 }, total = this.recorded(release).questions.length
    s.trials = [...(s.trials ?? []), trial]
    const news = (status: Trial['status'], done: number): Draft => ({ type: 'trial', trial_id: trial.id, model, status, done, total })
    this.schedule(s, [...Array.from({ length: total }, (_, i) => ({ after: 1.5 + i * 0.6, event: news('running', i + 1) })), { after: 2.5 + total * 0.6, event: news('done', total) }])
    return (await this.trials(id)).trials[0]!
  }
  switchModel = async (id: string, model: string) => {
    this.write({ ...this.expect(id, ...EDITABLE), model, filesChangedAt: Date.now() })
    return this.agent(id)
  }

  conflicts = async (id: string): Promise<Conflict[]> => {
    const s = this.read(id), last = this.finishes(s).at(-1) ?? 0
    if (!this.happened(s).some((e) => e.type === 'conflicts_found')) return []
    return this.data.conflicts.map((c) => ({ ...c, ruling: s.rulings[c.key]?.ruling ?? null, applied: !!s.rulings[c.key] && s.rulings[c.key]!.at < last }))
  }
  rule = async (id: string, key: string, ruling: Ruling) => {
    const s = this.read(id), conflict = this.data.conflicts.find((c) => c.key === key)
    if (!conflict) throw new ApiError('not_found')
    const winner = ruling.choice === 'source' ? conflict.statements.find((x) => x.claim_id === ruling.claim_id) : undefined
    this.write({ ...s, rulings: { ...s.rulings, [key]: { at: Date.now(), ruling: { choice: ruling.choice, source: winner?.source ?? '', quote: winner?.quote ?? '' } } } })
    return (await this.conflicts(id)).find((c) => c.key === key)!
  }

  say = async (id: string, text: string, chatId?: string, messageId?: string) => {
    await new Promise((r) => setTimeout(r, 900 / this.speed))
    const s = this.read(id), before = messageId && s.sent?.[messageId]
    if (before) return before
    const version = this.currentVersion(s)
    if (!version && !this.happened(s).some((e) => e.type === 'draft_ready')) throw new ApiError('no_draft_yet')
    const known = this.recorded(version ?? 1).questions.find((q) => plain(q.question) === plain(text))
    const chat = s.chats.find((c) => c.id === chatId) ?? { id: `c${s.chats.length + 1}`, title: text.slice(0, 80), created_at: Date.now() / 1000, messages: [] }
    const message: Reply = {
      id: chat.messages.length + 2, role: 'assistant', text: known?.answer ?? 'I’m sorry, but I can’t help with that. I can only answer from the files I was given.', declined: known ? known.declined : true,
      citations: known?.citations ?? [], tested: !!version, version, conflicts: known ? this.data.conflicts.filter((c) => !s.rulings[c.key] && plain(text).includes(plain(c.subject))).map((c) => c.key) : [],
    }
    chat.messages.push({ id: chat.messages.length + 1, role: 'user', text }, message)
    const reply = { chat_id: chat.id, message }
    this.write({ ...s, chats: [chat, ...s.chats.filter((c) => c.id !== chat.id)], sent: messageId ? { ...s.sent, [messageId]: reply } : s.sent })
    return reply
  }
  chats = async (id: string) => this.read(id).chats.map(({ id, title, created_at }) => ({ id, title, created_at }))
  chat = async (id: string, chatId: string) => {
    const found = this.read(id).chats.find((c) => c.id === chatId)
    if (!found) throw new ApiError('not_found')
    return found
  }

  corrections = async (id: string): Promise<Correction[]> => {
    const s = this.read(id), last = this.finishes(s).at(-1) ?? 0
    return s.corrections.map(({ at, ...c }) => ({ ...c, status: at < last ? 'tested' : 'waiting_for_retest' }))
  }
  correct = async (id: string, c: NewCorrection) => {
    const s = this.expect(id, 'ready')
    if (c.kind === 'answer' && c.right_answer.includes('wrong')) throw new ApiError('not_in_files')
    const made = { id: `k${Date.now()}`, question: c.question, kind: c.kind, expected: c.kind === 'answer' ? c.right_answer : '', source: c.kind === 'answer' ? s.files[0]?.name ?? '' : '', quote: c.kind === 'answer' ? c.right_answer : '', at: Date.now() }
    this.write({ ...s, corrections: [...s.corrections.filter((x) => plain(x.question) !== plain(c.question)), made] })
    return (await this.corrections(id)).at(-1)!
  }
  removeCorrection = async (id: string, correctionId: string) => {
    const s = this.expect(id, 'ready')
    this.write({ ...s, corrections: s.corrections.filter((c) => c.id !== correctionId) })
  }

  versions = async (id: string): Promise<Version[]> => {
    const s = this.read(id), current = this.currentVersion(s)
    return this.finishes(s).map((at, i) => {
      const version = i + 1, r = this.recorded(version)
      return { version, score: r.score, verdict: r.verdict!, test_set: r.test_set, created_at: at / 1000, based_on: i || null, current: version === current }
    }).reverse()
  }
  changes = async (_id: string, version: number, since = version - 1): Promise<Changes> => {
    if (since < 1) throw new ApiError('first_version')
    const old = new Map(this.recorded(since).questions.map((q) => [q.case_id, q])), now = this.recorded(version).questions
    const pick = (passed: boolean) => now.filter((q) => q.passed === passed && old.get(q.case_id)!.passed !== passed).map((q) => ({ question: q.question, before: old.get(q.case_id)!.answer, after: q.answer }))
    const both = (passed: boolean) => now.filter((q) => q.passed === passed && old.get(q.case_id)!.passed === passed).length
    return { version, since, better: pick(true), worse: pick(false), unchanged: { passed: both(true), failed: both(false) }, out_of_date: [], new: [], same_test_set: true }
  }
  restore = async (id: string, version: number) => {
    const s = this.expect(id, ...EDITABLE)
    this.write({ ...s, picked: { finished: this.finishes(s).length, version }, filesChangedAt: 0 })
    return this.agent(id)
  }

  // ------------------------------------------------------------------- events
  follow(id: string, after: number, on: Follower): () => void {
    let sent = after, timer: ReturnType<typeof setTimeout> | undefined, down: 'not yet' | 'now' | 'was' = 'not yet'
    const pump = () => {
      if (down === 'now') return // the timer is what ends the outage
      clearTimeout(timer)
      if (!sessionStorage.getItem(this.key(id))) return
      const saved = this.read(id), now = Date.now() // one moment for both, or an event due in between is lost
      for (const e of this.happened(saved, now)) {
        if (e.id <= sent) continue
        sent = e.id
        on.event(e)
        if (this.scenario === 'offline' && down === 'not yet' && e.type === 'question' && e.done === 9) {
          down = 'now'
          on.online(false)
          timer = setTimeout(() => {
            down = 'was'
            on.online(true)
            pump()
          }, 5000 / this.speed)
          return
        }
      }
      const next = saved.log.find((e) => e.at > now)
      if (next) timer = setTimeout(pump, Math.max(0, next.at - Date.now()))
    }
    this.listeners.add(pump)
    timer = setTimeout(pump, 0)
    return () => {
      clearTimeout(timer)
      this.listeners.delete(pump)
    }
  }
}

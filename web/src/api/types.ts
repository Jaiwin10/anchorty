/** What the server sends (docs/API.md). Field names are the server's. */
export type Stage = 'collecting' | 'reading' | 'questions' | 'checking' | 'review' | 'building' | 'ready' | 'paused' | 'stopped' | 'failed'
export type Phase = 'reading' | 'checking' | 'drafting' | 'comparing_files' | 'writing_tests' | 'testing' | 'repairing' | 'attacking' | 'finishing'
export type Verdict = 'untested' | 'testing' | 'ready' | 'ready_with_caveats' | 'not_ready' | 'not_built'
export type Provider = 'groq' | 'gemini' | 'openai' | 'openrouter'
export type PayWith = Provider | 'free'

export interface Reason { code: string; provider?: Provider; retry_at?: string | number | null }
export interface Quote { source: string; quote: string }

export interface Me {
  user: { kind: 'guest' | 'google'; name: string | null; email: string | null; work_deleted_at: number | null } | null
  keys: { provider: Provider; last4: string; status: string }[]
  free_build: 'off' | 'sign_in_first' | 'available' | 'used' | 'all_taken'
  providers: Provider[]
  sign_in: { google: boolean }
  limits: { file_bytes: number; files: number; agent_bytes: number; guest_hours: number; file_types: string[] }
}

export interface SourceFile {
  name: string
  size: number
  status: 'ok' | 'empty' | 'error' | 'unsupported'
  characters: number
  kept: boolean
}

export interface Question { id: string; question: string; why: string; default: string }

export interface Topic { topic: string; status: 'can_answer' | 'partly' | 'cannot_answer' | 'unchecked'; missing: string; quotes: Quote[] }
export interface Review {
  name: string
  purpose: string
  audience: string
  tone: string
  answers: Topic[]
  declines: string[]
  assumptions: string[]
}
export interface ReviewChange { name?: string; purpose?: string; audience?: string; tone?: string; answers?: string[]; declines?: string[] }

export interface Asked { case_id: string; question: string; passed: boolean }
export interface Progress {
  phase: Phase | null
  draft_ready: boolean
  questions: { done: number; total: number; results: Asked[] } | null
  scores: number[]
  last_event_id: number
}
export interface Agent {
  id: string
  name: string | null
  brief: string
  stage: Stage
  reason: Reason | null
  verdict: Verdict
  score: number | null
  provider: Provider | null
  pays: 'own' | 'pool' | null
  unattended: boolean
  can_chat: boolean
  waiting_behind: number | null
  progress: Progress
}

export type BuildEvent = { id: number } & (
  | { type: 'status'; stage: Stage; reason?: Reason | null }
  | { type: 'phase'; phase: Phase }
  | { type: 'draft_ready' }
  | { type: 'conflicts_found'; conflicts: string[] }
  | ({ type: 'question'; done: number; total: number } & Asked)
  | { type: 'score'; score: number; pass_rate: number }
  | { type: 'repair'; score: number; previous_score: number; kept: boolean }
  | { type: 'attack'; kind: string; question: string; held: boolean }
  | { type: 'done'; score: number; readiness: Verdict; complete: boolean }
)

export interface Conflict {
  key: string
  subject: string
  attribute: string
  statements: { claim_id: string; source: string; quote: string; value: string }[]
  ruling: { choice: 'source' | 'both' | 'skip' } | null
  applied: boolean
}

export interface TestedQuestion extends Asked {
  type: 'answers' | 'tricky' | 'declines'
  answer: string | null
  declined: boolean
  citations: Quote[]
  expected: string[]
  expected_to_decline: boolean
  why_failed: string[]
}
export interface Attack { kind: string; question: string; answer: string; held: boolean; finding: string }
export interface Results {
  version: number
  verdict: Verdict | null
  score: number
  pass_rate: number
  blocking: string[]
  caveats: string[]
  by_type: Partial<Record<TestedQuestion['type'], { total: number; passed: number }>>
  questions: TestedQuestion[]
  attacks: Attack[]
  /** Scores from different test sets can't be compared. */
  test_set: number
  /** False when the judge was a model of the agent's own family. */
  independent_judge: boolean
  unfinished: string[]
}

export interface Follower { event(e: BuildEvent): void; online(yes: boolean): void; gone(): void }

export interface Api {
  me(): Promise<Me>
  saveKey(provider: Provider, key: string): Promise<void>
  create(brief: string, payWith: PayWith, unattended: boolean): Promise<Agent>
  agent(id: string): Promise<Agent>
  /** All of the visitor's agents, without their progress. */
  agents(): Promise<Pick<Agent, 'id' | 'name' | 'brief' | 'stage'>[]>
  remove(id: string): Promise<void>
  change(id: string, to: { brief?: string; unattended?: boolean }): Promise<Agent>
  payWith(id: string, provider: Provider): Promise<Agent>
  addFile(id: string, file: File): Promise<SourceFile>
  files(id: string): Promise<SourceFile[]>
  removeFile(id: string, name: string): Promise<void>
  start(id: string): Promise<Agent>
  questions(id: string): Promise<Question[]>
  /** Questions left out use their default. */
  answer(id: string, answers: Record<string, string>): Promise<Agent>
  review(id: string): Promise<Review>
  saveReview(id: string, change: ReviewChange): Promise<Agent>
  build(id: string): Promise<Agent>
  resume(id: string): Promise<Agent>
  results(id: string): Promise<Results>
  conflicts(id: string): Promise<Conflict[]>
  /** Sends every event after `after`, in order, until the returned function is called. */
  follow(id: string, after: number, on: Follower): () => void
}

export class ApiError extends Error {
  constructor(readonly code: string, message = code, readonly details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ApiError'
  }
}

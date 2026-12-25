/** What the server sends (docs/API.md). Field names are the server's. */
export type Stage = 'collecting' | 'reading' | 'questions' | 'checking' | 'review' | 'building' | 'ready' | 'paused' | 'stopped' | 'failed'
export type Phase = 'reading' | 'checking' | 'drafting' | 'comparing_files' | 'writing_tests' | 'testing' | 'repairing' | 'attacking' | 'finishing'
export type Verdict = 'untested' | 'testing' | 'ready' | 'ready_with_caveats' | 'not_ready' | 'not_built'
export type Provider = 'groq' | 'gemini' | 'openai' | 'openrouter'
export type PayWith = Provider | 'free'

export interface Reason { code: string; provider?: Provider; retry_at?: string | number | null; version?: number }
/** `url` if it comes from a web page. */
export interface Quote { source: string; quote: string; url?: string | null }

export interface Me {
  user: { kind: 'guest' | 'google'; name: string | null; email: string | null; work_deleted_at: number | null } | null
  keys: { provider: Provider; last4: string; status: string }[]
  free_build: 'off' | 'sign_in_first' | 'available' | 'used' | 'all_taken'
  providers: Provider[]
  sign_in: { google: boolean }
  /** Who runs this site, for the privacy and terms pages. Empty until they fill it in. */
  operator?: { name: string; contact: string }
  limits: { file_bytes: number; files: number; agent_bytes: number; guest_hours: number; file_types: string[] }
}

export interface SourceFile {
  name: string
  size: number
  status: 'ok' | 'empty' | 'error' | 'unsupported'
  characters: number
  kept: boolean
  /** Where a web page came from. */
  url?: string | null
  /** It's no longer there. Its last text is kept. */
  gone?: boolean
  /** Since when it hasn't been possible to read it. Its last text is kept. */
  unread_since?: number | null
  /** Pages that are only pictures. They're read when the agent is built or tested. */
  scanned_pages?: number
  /** Scanned pages that couldn't be read. Every build tries them again. */
  failed_pages?: number
  warnings?: string[]
}
/** What to do about web pages that change. */
export type Watch = 'off' | 'notify' | 'retest'
/** File names. */
export interface PageCheck { changed: string[]; gone: string[]; failed: string[] }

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
  /** The finished version people talk to. Null until the first test is over. */
  version: number | null
  /** The owner changed something the current version wasn't tested with. */
  needs_retest?: boolean
  example?: boolean
  watch?: Watch
  /** The AI model the owner chose, if any. */
  model?: string | null
  provider: Provider | null
  pays: 'own' | 'pool' | null
  unattended: boolean
  can_chat: boolean
  waiting_behind: number | null
  progress: Progress
}

/** An agent as lists show it. */
export type AgentCard = Omit<Agent, 'progress' | 'can_chat' | 'waiting_behind'>

export interface ShareChange { enabled: boolean; show_details: boolean; daily_messages: number; embed: boolean; /** Websites that may show it. Empty: any. */ embed_sites: string[]; /** Visitors may leave a message, and questions offered to them. */ contact?: boolean; suggested?: string[] }
export interface Share extends ShareChange { slug: string | null; url: string | null; proof_url: string | null; embed_code: string | null }
/** Lets another program ask the agent. The key itself is only known once, when it's made. */
export interface ProgramKey { id: string; name: string; last4: string; daily_messages: number; created_at: number; last_used_at: number | null }

/** What anyone with the link may know. */
export interface Proof {
  slug: string
  name: string | null
  purpose: string | null
  verdict: Verdict
  score: number
  by_type: Results['by_type']
  attacks: { total: number; held: number }
  weak_spots: { failed_by_type: Partial<Record<TestedQuestion['type'], number>>; attacks_that_worked: string[]; blocking: string[]; caveats: string[] }
  tested_at: string
  models: Results['models']
  independent_judge: boolean
  /** The owner gets to see single questions it couldn't answer, never who asked. */
  questions_seen_by_owner?: boolean
  suggested?: string[]
  /** Visitors may leave the owner a message. */
  takes_messages?: boolean
  details: { questions: TestedQuestion[]; attacks: Attack[]; files: string[] } | null
}
export interface PublicReply { id: number; role: 'assistant'; text: string; declined: boolean; citations: (Omit<Quote, 'source'> & { source: string | null })[] }

/** Questions that mean the same and weren't answered, or not well. */
export interface Gap { question: string; times: number; last_asked_at: number; reasons: ('declined' | 'not_helpful')[]; also: string[] }
export interface Insights { days: number; questions: number; conversations: number; answered: number; helpful: number; not_helpful: number; gaps: Gap[]; /** False if there were more than the server counts. */ complete: boolean }
/** Something a visitor left for the owner. The conversation is there only if they sent it along. */
export interface Letter { id: number; contact: string; note: string; created_at: number; conversation: { role: 'user' | 'assistant'; text: string }[] }

export interface TrialResult { score: number; pass_rate: number; by_type: Results['by_type']; tokens_per_answer: number; seconds_per_answer: number | null }
export interface Trial {
  id: number
  release: number
  model: string
  status: TrialStatus
  created_at: number
  result: (TrialResult & { tokens_used: number; better: string[]; worse: string[] }) | { code: string } | null
  /** Asked the same questions as the version in use, so the two can be compared. */
  current_version?: boolean
}
export interface Trials { current: (TrialResult & { model: string | null }) | null; trials: Trial[] }

export type BuildEvent = { id: number } & (
  | { type: 'status'; stage: Stage; reason?: Reason | null }
  | { type: 'phase'; phase: Phase }
  | { type: 'draft_ready' }
  | { type: 'conflicts_found'; conflicts: string[] }
  | ({ type: 'question'; done: number; total: number } & Asked)
  | { type: 'score'; score: number; pass_rate: number }
  | { type: 'repair'; score: number; previous_score: number; kept: boolean }
  | { type: 'attack'; kind: string; question: string; held: boolean }
  | ({ type: 'scan' } & Scan)
  | ({ type: 'pages_changed' } & PageNews)
  | { type: 'trial'; trial_id: number; model: string; status: TrialStatus; done: number; total: number }
  | { type: 'done'; score: number; readiness: Verdict; complete: boolean }
)

/** File names of web pages: new text, vanished, or not to be read for days. */
export interface PageNews { changed: string[]; gone: string[]; unreadable?: string[] }
/** Scanned pages being read, counted over all files. `file` is the one it has got to. */
export interface Scan { file: string; done: number; total: number }
export type TrialStatus = 'waiting' | 'running' | 'done' | 'stopped' | 'failed'

export interface Conflict {
  key: string
  subject: string
  attribute: string
  statements: { claim_id: string; source: string; quote: string; value: string }[]
  ruling: { choice: 'source' | 'both' | 'skip'; source?: string; quote?: string } | null
  applied: boolean
}
export type Ruling = { choice: 'source'; claim_id: string } | { choice: 'both' | 'skip' }

export interface Reply {
  id: number
  role: 'assistant'
  text: string
  declined: boolean
  citations: Quote[]
  tested: boolean
  /** Undecided conflicts behind this answer. */
  conflicts: string[]
  version: number | null
}
export type ChatMessage = Reply | { id: number; role: 'user'; text: string }
export interface ChatSummary { id: string; title: string; created_at: number }

export interface Correction {
  id: string
  question: string
  kind: 'answer' | 'decline'
  expected: string
  source: string
  quote: string
  status: 'waiting_for_retest' | 'tested' | 'out_of_date'
}
export type NewCorrection = { question: string; kind: 'answer'; right_answer: string } | { question: string; kind: 'decline' }

export interface Version { version: number; score: number; verdict: Verdict; test_set: number; created_at: number; based_on: number | null; current: boolean }
export interface Change { question: string; before: string | null; after: string | null }
export interface Changes {
  version: number
  since: number
  better: Change[]
  worse: Change[]
  unchanged: { passed: number; failed: number }
  out_of_date: string[]
  new: { question: string; passed: boolean }[]
  same_test_set: boolean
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
  tested_at: string
  models: { role: string; model: string }[]
  /** False when the judge was a model of the agent's own family. */
  independent_judge: boolean
  unfinished: string[]
}

export interface Follower { event(e: BuildEvent): void; online(yes: boolean): void; gone(): void }

export interface Api {
  me(): Promise<Me>
  /** Leaves for Google and comes back to `next`. */
  signIn(next: string): void
  signOut(): Promise<void>
  /** Everything goes: agents, files, keys, links. */
  deleteAccount(): Promise<void>
  removeKey(provider: Provider): Promise<void>
  saveKey(provider: Provider, key: string): Promise<void>
  create(brief: string, payWith: PayWith, unattended: boolean): Promise<Agent>
  agent(id: string): Promise<Agent>
  /** All of the visitor's agents, without their progress. */
  agents(): Promise<AgentCard[]>
  /** Finished agents anyone may look at. */
  examples(): Promise<Pick<Agent, 'id' | 'name'>[]>
  remove(id: string): Promise<void>
  change(id: string, to: { brief?: string; unattended?: boolean }): Promise<Agent>
  payWith(id: string, provider: Provider): Promise<Agent>
  /** `replaces` swaps a file, unless the new one can't be read. */
  addFile(id: string, file: File, replaces?: string): Promise<SourceFile>
  /** A public web page as a file. */
  addPage(id: string, url: string): Promise<SourceFile>
  watch(id: string, mode: Watch): Promise<Agent>
  /** Looks at the web pages now. */
  checkPages(id: string): Promise<PageCheck>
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
  stop(id: string): Promise<Agent>
  results(id: string, version?: number): Promise<Results>
  reportUrl(id: string): string
  conflicts(id: string): Promise<Conflict[]>
  rule(id: string, key: string, ruling: Ruling): Promise<Conflict>
  /** `messageId` stays the same when the same message is sent again (see message.ts). */
  say(id: string, text: string, chatId?: string, messageId?: string): Promise<{ chat_id: string; message: Reply }>
  chats(id: string): Promise<ChatSummary[]>
  chat(id: string, chatId: string): Promise<{ id: string; messages: ChatMessage[] }>
  corrections(id: string): Promise<Correction[]>
  correct(id: string, correction: NewCorrection): Promise<Correction>
  removeCorrection(id: string, correctionId: string): Promise<void>
  versions(id: string): Promise<Version[]>
  /** Compared with `since`, or with the version it was made from. */
  changes(id: string, version: number, since?: number): Promise<Changes>
  restore(id: string, version: number): Promise<Agent>
  share(id: string): Promise<Share>
  /** `understood`: the owner has been told that answers quote their files. Nothing is public without it. */
  saveShare(id: string, to: ShareChange, understood: boolean): Promise<Share>
  programKeys(id: string): Promise<ProgramKey[]>
  addProgramKey(id: string, name: string, dailyMessages: number): Promise<ProgramKey & { key: string }>
  removeProgramKey(id: string, keyId: string): Promise<void>
  proof(slug: string): Promise<Proof>
  askPublic(slug: string, text: string, chatId?: string, messageId?: string): Promise<{ chat_id: string; message: PublicReply }>
  vote(slug: string, chatId: string, messageId: number, helpful: boolean): Promise<void>
  leaveMessage(slug: string, letter: { contact: string; note: string; chat_id?: string }): Promise<void>
  insights(id: string): Promise<Insights>
  inbox(id: string): Promise<Letter[]>
  removeLetter(id: string, letterId: number): Promise<void>
  /** Questions it answers well, to offer to visitors. */
  suggestions(id: string): Promise<string[]>
  /** What a saved key can use. */
  models(provider: Provider): Promise<string[]>
  trials(id: string): Promise<Trials>
  startTrial(id: string, model: string): Promise<Trial>
  /** From the next test on. */
  /** An empty name goes back to the provider's usual one. */
  switchModel(id: string, model: string): Promise<Agent>
  /** Sends every event after `after`, in order, until the returned function is called. */
  follow(id: string, after: number, on: Follower): () => void
}

export class ApiError extends Error {
  constructor(readonly code: string, message = code, readonly details: Record<string, unknown> = {}) {
    super(message)
    this.name = 'ApiError'
  }
}

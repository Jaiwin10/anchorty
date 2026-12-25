import { ApiError, type Agent, type AgentCard, type Api, type BuildEvent, type Changes, type ChatMessage, type ChatSummary, type Conflict, type Correction, type Follower, type Insights, type Letter, type Me, type NewCorrection, type PageCheck, type PayWith, type ProgramKey, type Proof, type Provider, type PublicReply, type Question, type Reply, type Results, type Review, type ReviewChange, type Ruling, type Share, type ShareChange, type SourceFile, type Trial, type Trials, type Version, type Watch } from '../types'

const BASE = '/api/v1'
const RETRY_MS = 3000
/** The server ends each stream after a while and the browser opens the next. Only a longer silence is worth mentioning. */
const PATIENCE_MS = 6000
const enc = encodeURIComponent

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const form = body instanceof FormData
  let response: Response
  try {
    response = await fetch(BASE + path, {
      method,
      credentials: 'same-origin',
      headers: body === undefined || form ? {} : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : form ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('offline')
  }
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (response.ok && data !== null) return data as T
  const error = data?.error
  if (error?.code) throw new ApiError(error.code, error.message, error.details)
  throw new ApiError('server_unreachable')
}

export class HttpApi implements Api {
  me = () => call<Me>('GET', '/me')
  saveKey = async (provider: Provider, key: string) => { await call('PUT', `/keys/${provider}`, { key }) }
  signIn = (next: string) => { location.assign(`${BASE}/auth/google/start?next=${enc(next)}`) }
  signOut = () => call<void>('POST', '/auth/sign-out')
  deleteAccount = () => call<void>('DELETE', '/me')
  removeKey = (provider: Provider) => call<void>('DELETE', `/keys/${provider}`)
  create = (brief: string, payWith: PayWith, unattended: boolean) => call<Agent>('POST', '/agents', { brief, pay_with: payWith, unattended })
  agent = (id: string) => call<Agent>('GET', `/agents/${enc(id)}`)
  examples = () => call<Agent[]>('GET', '/examples')
  agents = () => call<AgentCard[]>('GET', '/agents')
  remove = (id: string) => call<void>('DELETE', `/agents/${enc(id)}`)
  change = (id: string, to: { brief?: string; unattended?: boolean }) => call<Agent>('PUT', `/agents/${enc(id)}`, to)
  payWith = (id: string, provider: Provider) => call<Agent>('PUT', `/agents/${enc(id)}/pay-with`, { pay_with: provider })
  addFile = (id: string, file: File, replaces?: string) => {
    const form = new FormData()
    form.append('file', file)
    return call<SourceFile>('POST', `/agents/${enc(id)}/files${replaces ? `?replaces=${enc(replaces)}` : ''}`, form)
  }
  addPage = (id: string, url: string) => call<SourceFile>('POST', `/agents/${enc(id)}/pages`, { url })
  watch = (id: string, mode: Watch) => call<Agent>('PUT', `/agents/${enc(id)}/watch`, { mode })
  checkPages = (id: string) => call<PageCheck>('POST', `/agents/${enc(id)}/pages/check`)
  files = (id: string) => call<SourceFile[]>('GET', `/agents/${enc(id)}/files`)
  removeFile = (id: string, name: string) => call<void>('DELETE', `/agents/${enc(id)}/files/${enc(name)}`)
  start = (id: string) => call<Agent>('POST', `/agents/${enc(id)}/start`)
  questions = (id: string) => call<Question[]>('GET', `/agents/${enc(id)}/questions`)
  answer = (id: string, answers: Record<string, string>) => call<Agent>('POST', `/agents/${enc(id)}/questions`, { answers })
  review = (id: string) => call<Review>('GET', `/agents/${enc(id)}/review`)
  saveReview = (id: string, change: ReviewChange) => call<Agent>('PUT', `/agents/${enc(id)}/review`, change)
  build = (id: string) => call<Agent>('POST', `/agents/${enc(id)}/build`)
  resume = (id: string) => call<Agent>('POST', `/agents/${enc(id)}/resume`)
  stop = (id: string) => call<Agent>('POST', `/agents/${enc(id)}/stop`)
  results = (id: string, version?: number) => call<Results>('GET', `/agents/${enc(id)}/results${version ? `?version=${version}` : ''}`)
  reportUrl = (id: string) => `${BASE}/agents/${enc(id)}/report`
  rule = (id: string, key: string, ruling: Ruling) => call<Conflict>('PUT', `/agents/${enc(id)}/conflicts/${enc(key)}`, ruling)
  say = (id: string, text: string, chatId?: string, messageId?: string) => call<{ chat_id: string; message: Reply }>('POST', `/agents/${enc(id)}/chat`, { text, chat_id: chatId, client_id: messageId })
  chats = (id: string) => call<ChatSummary[]>('GET', `/agents/${enc(id)}/chats`)
  chat = (id: string, chatId: string) => call<{ id: string; messages: ChatMessage[] }>('GET', `/agents/${enc(id)}/chats/${enc(chatId)}`)
  corrections = (id: string) => call<Correction[]>('GET', `/agents/${enc(id)}/corrections`)
  correct = (id: string, correction: NewCorrection) => call<Correction>('POST', `/agents/${enc(id)}/corrections`, correction)
  removeCorrection = (id: string, correctionId: string) => call<void>('DELETE', `/agents/${enc(id)}/corrections/${enc(correctionId)}`)
  versions = (id: string) => call<Version[]>('GET', `/agents/${enc(id)}/versions`)
  changes = (id: string, version: number, since?: number) => call<Changes>('GET', `/agents/${enc(id)}/versions/${version}/changes${since ? `?since=${since}` : ''}`)
  restore = (id: string, version: number) => call<Agent>('POST', `/agents/${enc(id)}/versions/${version}/restore`)
  share = (id: string) => call<Share>('GET', `/agents/${enc(id)}/share`)
  saveShare = (id: string, to: ShareChange, understood: boolean) => call<Share>('PUT', `/agents/${enc(id)}/share`, { ...to, understood_quotes: understood })
  programKeys = (id: string) => call<ProgramKey[]>('GET', `/agents/${enc(id)}/api-keys`)
  addProgramKey = (id: string, name: string, dailyMessages: number) => call<ProgramKey & { key: string }>('POST', `/agents/${enc(id)}/api-keys`, { name, daily_messages: dailyMessages })
  removeProgramKey = (id: string, keyId: string) => call<void>('DELETE', `/agents/${enc(id)}/api-keys/${enc(keyId)}`)
  vote = (slug: string, chatId: string, messageId: number, helpful: boolean) => call<void>('POST', `/public/${enc(slug)}/feedback`, { chat_id: chatId, message_id: messageId, helpful })
  leaveMessage = async (slug: string, letter: { contact: string; note: string; chat_id?: string }) => { await call('POST', `/public/${enc(slug)}/contact`, letter) }
  insights = (id: string) => call<Insights>('GET', `/agents/${enc(id)}/insights`)
  inbox = (id: string) => call<Letter[]>('GET', `/agents/${enc(id)}/inbox`)
  removeLetter = (id: string, letterId: number) => call<void>('DELETE', `/agents/${enc(id)}/inbox/${letterId}`)
  suggestions = (id: string) => call<string[]>('GET', `/agents/${enc(id)}/suggestions`)
  models = (provider: Provider) => call<string[]>('GET', `/keys/${provider}/models`)
  trials = (id: string) => call<Trials>('GET', `/agents/${enc(id)}/trials`)
  startTrial = (id: string, model: string) => call<Trial>('POST', `/agents/${enc(id)}/trials`, { model })
  switchModel = (id: string, model: string) => call<Agent>('PUT', `/agents/${enc(id)}/model`, { model })
  proof = (slug: string) => call<Proof>('GET', `/public/${enc(slug)}`)
  askPublic = (slug: string, text: string, chatId?: string, messageId?: string) => call<{ chat_id: string; message: PublicReply }>('POST', `/public/${enc(slug)}/chat`, { text, chat_id: chatId, client_id: messageId })
  conflicts = (id: string) => call<Conflict[]>('GET', `/agents/${enc(id)}/conflicts`)

  follow(id: string, after: number, on: Follower): () => void {
    let last = after, stream: EventSource, retry: ReturnType<typeof setTimeout> | undefined, worry: ReturnType<typeof setTimeout> | undefined, stopped = false
    const stop = () => {
      stopped = true
      clearTimeout(retry)
      clearTimeout(worry)
      stream.close()
    }
    const open = () => {
      stream = new EventSource(`${BASE}/agents/${enc(id)}/events?after=${last}`)
      stream.addEventListener('open', () => {
        clearTimeout(worry)
        worry = undefined
        on.online(true)
      })
      stream.addEventListener('message', (m) => {
        const e = JSON.parse((m as MessageEvent<string>).data) as BuildEvent
        last = Math.max(last, e.id)
        on.event(e)
      })
      stream.addEventListener('gone', () => {
        stop()
        on.gone()
      })
      stream.addEventListener('error', () => {
        if (stopped) return
        worry ??= setTimeout(() => on.online(false), PATIENCE_MS)
        // A browser reconnects by itself, except after an answer such as 502, when it closes the stream for good.
        if (stream.readyState === EventSource.CLOSED) {
          clearTimeout(retry)
          retry = setTimeout(open, RETRY_MS)
          this.agent(id).catch((e) => {
            if (stopped || !(e instanceof ApiError) || e.code !== 'not_found') return
            stop()
            on.gone()
          })
        }
      })
    }
    open()
    return stop
  }
}

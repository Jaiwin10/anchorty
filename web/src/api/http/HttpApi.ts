import { ApiError, type Agent, type Api, type BuildEvent, type Conflict, type Follower, type Me, type PayWith, type Provider, type Question, type Results, type Review, type ReviewChange, type SourceFile } from '../types'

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
  create = (brief: string, payWith: PayWith, unattended: boolean) => call<Agent>('POST', '/agents', { brief, pay_with: payWith, unattended })
  agent = (id: string) => call<Agent>('GET', `/agents/${enc(id)}`)
  agents = () => call<Agent[]>('GET', '/agents')
  remove = (id: string) => call<void>('DELETE', `/agents/${enc(id)}`)
  change = (id: string, to: { brief?: string; unattended?: boolean }) => call<Agent>('PUT', `/agents/${enc(id)}`, to)
  payWith = (id: string, provider: Provider) => call<Agent>('PUT', `/agents/${enc(id)}/pay-with`, { pay_with: provider })
  addFile = (id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return call<SourceFile>('POST', `/agents/${enc(id)}/files`, form)
  }
  files = (id: string) => call<SourceFile[]>('GET', `/agents/${enc(id)}/files`)
  removeFile = (id: string, name: string) => call<void>('DELETE', `/agents/${enc(id)}/files/${enc(name)}`)
  start = (id: string) => call<Agent>('POST', `/agents/${enc(id)}/start`)
  questions = (id: string) => call<Question[]>('GET', `/agents/${enc(id)}/questions`)
  answer = (id: string, answers: Record<string, string>) => call<Agent>('POST', `/agents/${enc(id)}/questions`, { answers })
  review = (id: string) => call<Review>('GET', `/agents/${enc(id)}/review`)
  saveReview = (id: string, change: ReviewChange) => call<Agent>('PUT', `/agents/${enc(id)}/review`, change)
  build = (id: string) => call<Agent>('POST', `/agents/${enc(id)}/build`)
  resume = (id: string) => call<Agent>('POST', `/agents/${enc(id)}/resume`)
  results = (id: string) => call<Results>('GET', `/agents/${enc(id)}/results`)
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

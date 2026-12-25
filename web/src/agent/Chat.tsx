import { useCallback, useEffect, useRef, useState } from 'react'
import { currentVisit } from '../account/visit'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import { answered, messageId } from '../api/message'
import { ApiError, type ChatMessage, type ChatSummary, type Me, type Provider } from '../api/types'
import { KeyForm } from '../create/PayWith'
import { octopusOf } from '../helpers/octopus'
import { useKept } from '../create/useKept'
import { AskBox } from '../ui/AskBox'
import { Button } from '../ui/Button'
import { still } from '../ui/motion'
import { Notice } from '../ui/Notice'
import s from './Chat.module.css'
import { Answer } from './Message'
import { useAgentScreen } from './useAgentScreen'

const KEY_TROUBLE = ['key_refused', 'key_needed', 'free_chats_used_up']
const BUSY = ['reading', 'checking', 'building']
interface Pending { text: string; /** See api/message.ts. */ key: string; error?: unknown }

const slot = (what: 'chat' | 'unsent', id: string) => `anchorty-${what}-${id}`
function keep(what: 'chat' | 'unsent', id: string, value?: string) {
  try {
    if (value) sessionStorage.setItem(slot(what, id), value)
    else sessionStorage.removeItem(slot(what, id))
  } catch { /* it still works, just not after a reload */ }
}
function kept(what: 'chat' | 'unsent', id: string): string | undefined {
  try { return sessionStorage.getItem(slot(what, id)) ?? undefined } catch { return undefined }
}
/** A message without its answer yet, kept so that leaving the page loses nothing. */
function keptUnsent(id: string): Pending | undefined {
  try { return JSON.parse(kept('unsent', id) ?? 'null') ?? undefined } catch { return undefined }
}
/** Messages on their way, by agent, so leaving the page and coming back doesn't lose track of them. */
const underway = new Map<string, Promise<unknown>>()

/** "7m12.5s" as the provider writes it, in words. */
function soon(e: unknown): string {
  const raw = e instanceof ApiError ? String(e.details.retry_after ?? '') : '', m = raw.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?$/)
  if (!raw || !m) return ''
  const minutes = Math.ceil(Number(m[1] ?? 0) * 60 + Number(m[2] ?? 0) + Number(m[3] ?? 0) / 60)
  return minutes >= 90 ? ` Try again in about ${Math.round(minutes / 60)} hours.` : ` Try again in about ${minutes === 1 ? 'a minute' : `${minutes} minutes`}.`
}

export function Chat() {
  const api = useApi(), { agent, refresh } = useAgentScreen(), id = agent.id
  const [chat, setChat] = useState<string>(), [messages, setMessages] = useState<ChatMessage[]>([]), [pending, setPending] = useState<Pending>()
  const [earlier, setEarlier] = useState<ChatSummary[]>([]), [ideas, setIdeas] = useState<string[]>([]), [text, setText] = useKept(`anchorty-typing-${id}`, ''), [problem, setProblem] = useState<string>()
  const [me, setMe] = useState<Me>(), [otherKey, setOtherKey] = useState(false)
  const [missed, setMissed] = useState<Pending & { chat?: string }>() // it failed after the person had moved on
  const box = useRef<HTMLTextAreaElement>(null), end = useRef<HTMLDivElement>(null)
  const open = useRef(0), here = useRef(false) // open counts conversations, so a late answer can't land in the wrong one

  const adopt = useCallback((c: { id: string; messages: ChatMessage[] }) => {
    setChat(c.id)
    keep('chat', id, c.id)
    setMessages(c.messages)
    setPending(undefined)
    keep('unsent', id)
  }, [id])

  /** Did these words arrive after all, with only the reply lost on the way back? */
  const arrived = useCallback(async (words: string, chatId: string | undefined, known: number) => {
    const isLast = (c: { messages: ChatMessage[] }) => c.messages.length > known && c.messages.at(-2)?.role === 'user' && c.messages.at(-2)!.text === words
    if (chatId) {
      const c = await api.chat(id, chatId)
      return isLast(c) ? c : undefined
    }
    const [newest] = await api.chats(id)
    if (!newest || newest.title !== words.slice(0, 80) || Date.now() / 1000 - newest.created_at > 900) return undefined
    const c = await api.chat(id, newest.id)
    return isLast(c) ? c : undefined
  }, [api, id])

  const show = useCallback((chatId?: string) => {
    const mine = ++open.current, current = () => open.current === mine
    setChat(chatId)
    setMessages([])
    setPending(undefined)
    setProblem(undefined)
    keep('chat', id, chatId)
    if (!chatId) return Promise.resolve()
    return api.chat(id, chatId).then((c) => { if (current()) setMessages(c.messages) }, (e) => {
      if (!current()) return
      if (codeOf(e) !== 'not_found') return setProblem(sentence(e))
      keep('chat', id)
      setChat(undefined)
    })
  }, [api, id])

  useEffect(() => {
    here.current = true
    const unsent = keptUnsent(id), words = unsent?.text
    void (async () => {
      const loaded = show(kept('chat', id)), mine = open.current
      if (unsent) setPending(unsent)
      await underway.get(id)?.catch(() => {})
      await loaded
      if (!here.current || open.current !== mine) return
      if (!unsent || !words) return
      if (!kept('unsent', id)) return void show(kept('chat', id)) // it was answered meanwhile
      const found = await arrived(words, kept('chat', id), 0).catch(() => undefined)
      if (!here.current || open.current !== mine) return
      if (found) adopt(found)
      else setPending({ ...unsent, error: new ApiError('interrupted') })
    })()
    return () => {
      here.current = false
      open.current++
    }
  }, [adopt, arrived, id, show])
  useEffect(() => { api.chats(id).then(setEarlier, () => {}) }, [api, id, messages.length])
  const tested = !!agent.version || !!agent.example
  useEffect(() => {
    if (tested) api.results(id).then((r) => setIdeas([...r.questions].filter((q) => q.passed && !q.expected_to_decline).slice(0, 3).map((q) => q.question)), () => {})
  }, [api, id, tested])
  useEffect(() => { if (messages.length || pending) end.current?.scrollIntoView?.({ block: 'nearest', behavior: still() ? 'auto' : 'smooth' }) }, [messages.length, pending])

  const code = pending?.error === undefined ? undefined : codeOf(pending.error)
  // Whoever pays can't change while a build runs. For a free agent that means waiting, whatever key is offered.
  const mustWait = agent.pays === 'pool' && BUSY.includes(agent.stage) && !!code && KEY_TROUBLE.includes(code)
  const askKey = !!code && !mustWait && (KEY_TROUBLE.includes(code) || otherKey)
  useEffect(() => { if (askKey) api.me().then(setMe, () => {}) }, [api, askKey])

  async function send(words: string, key = messageId()) {
    const mine = open.current, visit = currentVisit()
    setPending({ text: words, key })
    setOtherKey(false)
    keep('unsent', id, JSON.stringify({ text: words, key }))
    const work = (async () => {
      const r = await answered(() => api.say(id, words, chat, key))
      if (keptUnsent(id)?.key === key) keep('unsent', id) // there may be newer ones by now
      if (currentVisit() !== visit) return
      if (!here.current) return keep('chat', id, r.chat_id) // for when they come back
      if (open.current !== mine) return
      setChat(r.chat_id)
      keep('chat', id, r.chat_id)
      setMessages((m) => [...m, { id: r.message.id - 0.5, role: 'user', text: words }, r.message])
      setPending(undefined)
    })()
    underway.set(id, work)
    try {
      await work
    } catch (error) {
      if (open.current === mine) setPending({ text: words, key, error })
      else if (here.current && currentVisit() === visit) setMissed({ text: words, key, error, chat })
    }
    if (underway.get(id) === work) underway.delete(id)
  }
  async function payWithKey(provider: Provider, { text: words, key }: Pending) {
    try {
      if (!agent.example && (agent.pays !== 'own' || agent.provider !== provider)) {
        await api.payWith(id, provider)
        await refresh().catch(() => {})
      }
    } catch (e) {
      setOtherKey(false)
      return setPending({ text: words, key, error: codeOf(e) === 'wrong_stage' ? new ApiError('key_waits') : e })
    }
    void send(words, key)
  }
  function goBack({ chat: where, ...failed }: Pending & { chat?: string }) {
    setMissed(undefined)
    void show(where)
    setPending(failed)
    keep('unsent', id, JSON.stringify({ text: failed.text, key: failed.key }))
  }
  function startAfresh() {
    if (pending?.error !== undefined && !text) setText(pending.text) // unsent words move back into the box
    keep('unsent', id)
    void show()
    box.current?.focus()
  }
  const waiting = !!pending && pending.error === undefined
  const others = earlier.filter((c) => c.id !== chat), empty = !messages.length && !pending

  return (
    <div className={s.chat}>
      <h1 className="sr-only">Chat with {agent.name ?? 'your agent'}</h1>
      {(others.length > 0 || !empty) && (
        <div className={s.past}>
          {!empty && <Button kind="quiet" onClick={startAfresh}>New conversation</Button>}
          {others.length > 0 && (
            <details key={chat ?? 'new'}>
              <summary>Earlier conversations</summary>
              <ul className="felt">{others.map((c) => <li key={c.id}><button type="button" onClick={() => { keep('unsent', id); void show(c.id) }}>{c.title}</button></li>)}</ul>
            </details>
          )}
        </div>
      )}
      {missed && <Notice tone="warn" action={<Button kind="quiet" onClick={() => goBack(missed)}>Go back to it</Button>}>A message in another conversation didn’t go through: “{missed.text.length > 80 ? `${missed.text.slice(0, 77)}…` : missed.text}”</Notice>}
      {problem && <Notice tone="warn" action={<Button kind="quiet" onClick={() => void show(kept('chat', id))}>Try again</Button>}>{problem}</Notice>}
      <div role="log" aria-label="Conversation" aria-busy={waiting}>
        <ul className={s.talk}>
          {messages.map((m, i) => (m.role === 'user' ? <li key={m.id} className={`${s.mine} felt`}>{m.text}</li>
            : <Answer key={m.id} reply={m} question={messages[i - 1]?.text ?? ''} agentId={id} canCorrect={agent.stage === 'ready' && !agent.example} readOnly={!!agent.example} />))}
          {pending && <li className={`${s.mine} felt`}>{pending.text}</li>}
          {waiting && <li className={s.wait}><img src={octopusOf(agent.name, id)} alt="" width="64" /> Looking through its files…</li>}
        </ul>
      </div>
      {pending?.error !== undefined && (
        <div className={s.failed}>
          <Notice tone="warn" action={
            <span className={s.row}>
              {!KEY_TROUBLE.includes(code!) && <Button kind="quiet" onClick={() => void send(pending.text, pending.key)}>Send again</Button>}
              {mustWait && <Button kind="quiet" onClick={() => void send(pending.text, pending.key)}>Send again</Button>}
              {code === 'allowance_used_up' && !otherKey && !agent.example && <Button kind="quiet" onClick={() => setOtherKey(true)}>Use another key</Button>}
            </span>
          }>
            <b>Not sent.</b> {mustWait ? 'The free messages are used up. You can switch to your own key once its test is over.' : sentence(pending.error)}{soon(pending.error)}
          </Notice>
          {askKey && me && <KeyForm me={me} provider={agent.provider} onSaved={(provider) => payWithKey(provider, pending)} />}
        </div>
      )}
      {empty && !problem && (
        <div className={s.start}>
          <h2>Ask it something</h2>
          {ideas.length > 0 && <ul aria-label="Try asking">{ideas.map((q) => <li key={q}><button type="button" onClick={() => void send(q)}>{q}</button></li>)}</ul>}
        </div>
      )}
      <div ref={end} />
      <AskBox ref={box} text={text} onText={setText} waiting={!!pending} onAsk={(words) => { void send(words); setText('') }} placeholder="Ask a question about its files" />
    </div>
  )
}

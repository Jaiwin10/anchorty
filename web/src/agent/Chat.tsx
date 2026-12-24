import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import { ApiError, type ChatMessage, type ChatSummary, type Me } from '../api/types'
import { KeyForm } from '../create/PayWith'
import { Button } from '../ui/Button'
import { still } from '../ui/motion'
import { Notice } from '../ui/Notice'
import s from './Chat.module.css'
import { Answer } from './Message'
import { useAgentScreen } from './useAgentScreen'

const LONGEST = 4000
const KEY_TROUBLE = ['key_refused', 'key_needed', 'free_chats_used_up']
interface Pending { text: string; error?: unknown }

function remember(id: string, chat?: string) {
  try {
    if (chat) sessionStorage.setItem(`anchorty-chat-${id}`, chat)
    else sessionStorage.removeItem(`anchorty-chat-${id}`)
  } catch { /* it still works, just not after a reload */ }
}
function remembered(id: string): string | undefined {
  try { return sessionStorage.getItem(`anchorty-chat-${id}`) ?? undefined } catch { return undefined }
}
/** "7m12.5s" as the provider writes it, in words. */
function soon(e: unknown): string {
  const raw = e instanceof ApiError ? String(e.details.retry_after ?? '') : '', m = raw.match(/^(?:(\d+)h)?(?:(\d+)m)?(?:([\d.]+)s)?$/)
  if (!raw || !m) return ''
  const minutes = Math.ceil(Number(m[1] ?? 0) * 60 + Number(m[2] ?? 0) + Number(m[3] ?? 0) / 60)
  return minutes >= 90 ? ` Try again in about ${Math.round(minutes / 60)} hours.` : ` Try again in about ${minutes === 1 ? 'a minute' : `${minutes} minutes`}.`
}

export function Chat() {
  const api = useApi(), { agent } = useAgentScreen(), id = agent.id
  const [chat, setChat] = useState(() => remembered(id)), [messages, setMessages] = useState<ChatMessage[]>([]), [pending, setPending] = useState<Pending>()
  const [earlier, setEarlier] = useState<ChatSummary[]>([]), [ideas, setIdeas] = useState<string[]>([]), [text, setText] = useState(''), [problem, setProblem] = useState<string>()
  const [me, setMe] = useState<Me>()
  const box = useRef<HTMLTextAreaElement>(null), end = useRef<HTMLDivElement>(null), open = useRef(0) // counts conversations, so a late answer can't land in the wrong one

  const show = (chatId?: string) => {
    const mine = ++open.current
    setChat(chatId)
    setMessages([])
    setPending(undefined)
    setProblem(undefined)
    remember(id, chatId)
    if (chatId)
      api.chat(id, chatId).then((c) => { if (open.current === mine) setMessages(c.messages) }, (e) => {
        if (open.current !== mine) return
        if (codeOf(e) !== 'not_found') return setProblem(sentence(e))
        remember(id)
        setChat(undefined)
      })
  }
  useEffect(() => {
    show(remembered(id))
    return () => { open.current++ }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once per agent
  }, [api, id])
  useEffect(() => { api.chats(id).then(setEarlier, () => {}) }, [api, id, messages.length])
  const tested = agent.version
  useEffect(() => {
    if (tested) api.results(id).then((r) => setIdeas([...r.questions].filter((q) => q.passed && !q.expected_to_decline).slice(0, 3).map((q) => q.question)), () => {})
  }, [api, id, tested])
  useEffect(() => { if (messages.length || pending) end.current?.scrollIntoView?.({ block: 'nearest', behavior: still() ? 'auto' : 'smooth' }) }, [messages.length, pending])

  const keyTrouble = pending?.error !== undefined && KEY_TROUBLE.includes(codeOf(pending.error))
  useEffect(() => { if (keyTrouble) api.me().then(setMe, () => {}) }, [api, keyTrouble])

  async function send(words: string) {
    const mine = open.current
    setPending({ text: words })
    try {
      const r = await api.say(id, words, chat)
      if (open.current !== mine) return
      setChat(r.chat_id)
      remember(id, r.chat_id)
      setMessages((m) => [...m, { id: r.message.id - 0.5, role: 'user', text: words }, r.message])
      setPending(undefined)
    } catch (error) {
      if (open.current === mine) setPending({ text: words, error })
    }
  }
  const waiting = !!pending && pending.error === undefined, over = text.length - LONGEST, can = !!text.trim() && over <= 0 && !pending
  function ask(e?: FormEvent) {
    e?.preventDefault()
    if (!can) return
    void send(text.trim())
    setText('')
  }
  const enter = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
    e.preventDefault()
    ask()
  }
  const others = earlier.filter((c) => c.id !== chat), empty = !messages.length && !pending

  return (
    <div className={s.chat}>
      <h1 className="sr-only">Chat with {agent.name ?? 'your agent'}</h1>
      {(others.length > 0 || !empty) && (
        <div className={s.past}>
          {!empty && <Button kind="quiet" onClick={() => { show(); box.current?.focus() }}>New conversation</Button>}
          {others.length > 0 && (
            <details key={chat ?? 'new'}>
              <summary>Earlier conversations</summary>
              <ul className="felt">{others.map((c) => <li key={c.id}><button type="button" onClick={() => show(c.id)}>{c.title}</button></li>)}</ul>
            </details>
          )}
        </div>
      )}
      {problem && <Notice tone="warn" action={<Button kind="quiet" onClick={() => show(chat)}>Try again</Button>}>{problem}</Notice>}
      <div role="log" aria-label="Conversation" aria-busy={waiting}>
        <ul className={s.talk}>
          {messages.map((m, i) => (m.role === 'user' ? <li key={m.id} className={`${s.mine} felt`}>{m.text}</li>
            : <Answer key={m.id} reply={m} question={messages[i - 1]?.text ?? ''} agentId={id} canCorrect={agent.stage === 'ready' && !agent.example} />))}
          {pending && <li className={`${s.mine} felt`}>{pending.text}</li>}
          {waiting && <li className={s.wait}><img src="/art/octo-cream.webp" alt="" width="64" /> Looking through its files…</li>}
        </ul>
      </div>
      {pending?.error !== undefined && (
        <div className={s.failed}>
          <Notice tone="warn" action={!keyTrouble && <Button kind="quiet" onClick={() => void send(pending.text)}>Send again</Button>}><b>Not sent.</b> {sentence(pending.error)}{soon(pending.error)}</Notice>
          {keyTrouble && me && <KeyForm me={me} provider={agent.provider} onSaved={async (provider) => { if (!agent.example) await api.payWith(id, provider); void send(pending.text) }} />}
        </div>
      )}
      {empty && !problem && (
        <div className={s.start}>
          <h2>Ask it something</h2>
          {ideas.length > 0 && <ul aria-label="Try asking">{ideas.map((q) => <li key={q}><button type="button" onClick={() => void send(q)}>{q}</button></li>)}</ul>}
        </div>
      )}
      <div ref={end} />
      <form className={s.ask} onSubmit={ask}>
        <label className="sr-only" htmlFor="question">Your question</label>
        <textarea ref={box} id="question" rows={1} placeholder="Ask a question about its files" value={text} onChange={(e) => setText(e.target.value)} onKeyDown={enter} aria-describedby={over > 0 ? 'too-long' : undefined} />
        <Button type="submit" kind="light" disabled={!can}>Ask</Button>
        {over > 0 && <p id="too-long" className={s.over}>{over === 1 ? '1 character too many' : `${over.toLocaleString('en')} characters too many`}</p>}
      </form>
    </div>
  )
}

import { useEffect, useRef, useState } from 'react'
import { useParams, useSearchParams } from 'react-router'
import { useApi } from '../api/context'
import { answered, messageId } from '../api/message'
import { codeOf, sentence } from '../api/errors'
import { ApiError, type PublicReply } from '../api/types'
import chat from '../agent/Chat.module.css'
import { Quotes } from '../agent/Quotes'
import { useKept } from '../create/useKept'
import { octopusOf } from '../helpers/octopus'
import { LegalLinks } from '../legal/Legal'
import { AskBox } from '../ui/AskBox'
import { Button, ButtonLink } from '../ui/Button'
import { still } from '../ui/motion'
import { framed } from '../ui/framed'
import { Notice } from '../ui/Notice'
import { Page } from '../ui/Page'
import { Sheet } from '../ui/Sheet'
import { VerdictTag } from '../ui/VerdictTag'
import { LeaveMessage } from './LeaveMessage'
import s from './PublicChat.module.css'
import { LinkProblem, offered, tally, useProof } from './useProof'

/** After these, the question may have arrived all the same. */
const UNSURE = ['offline', 'server_unreachable', 'interrupted']
type Said = (PublicReply & { /** How this visitor marked it. */ helpful?: boolean; /** The conversation it was given in. */ chat?: string }) | { id: number; role: 'user'; text: string }
interface Unsent { text: string; /** See api/message.ts. */ key: string }
interface Talk { chat?: string; /** The conversation this visitor has sent to the owner. */ passedOn?: string; messages: Said[] }

/** The shared link. On another website it's this same page without anything that leads away. */
export function PublicChat() {
  const { slug = '' } = useParams(), [asked] = useSearchParams(), embedded = framed || asked.get('embed') === '1'
  const api = useApi(), { proof: p, error, load } = useProof(slug)
  // The server has no way to give a stranger their conversation back, so this tab keeps it.
  const [talk, setTalk] = useKept<Talk>(`anchorty-public-${slug}`, { messages: [] }), [text, setText] = useState(''), [writing, setWriting] = useState(false)
  const [unsent, setUnsent, forget] = useKept<Unsent | null>(`anchorty-public-unsent-${slug}`, null)
  const [pending, setPending] = useState<(Unsent & { error?: unknown }) | undefined>(unsent ? { ...unsent, error: new ApiError('interrupted') } : undefined), run = useRef(0), end = useRef<HTMLDivElement>(null), box = useRef<HTMLTextAreaElement>(null)
  useEffect(() => { if (talk.messages.length || pending) end.current?.scrollIntoView?.({ block: 'nearest', behavior: still() ? 'auto' : 'smooth' }) }, [talk.messages.length, pending])
  useEffect(() => () => { run.current++ }, [slug])

  const now = useRef(talk) // an answer can come after marks and messages it knows nothing of
  now.current = talk
  function change(to: (talk: Talk) => Talk) {
    now.current = to(now.current)
    setTalk(now.current)
  }

  async function send(words: string, key = messageId()) {
    const mine = ++run.current, chatId = now.current.chat
    setPending({ text: words, key })
    setUnsent({ text: words, key })
    try {
      const r = await answered(() => api.askPublic(slug, words, chatId, key)).catch((e) => {
        if (codeOf(e) !== 'not_found' || !chatId) throw e
        return api.askPublic(slug, words, undefined, key) // conversations are deleted after a while; this one starts again
      })
      if (run.current !== mine) return
      change((t) => ({ ...t, chat: r.chat_id === t.passedOn ? undefined : r.chat_id, messages: [...t.messages, { id: r.message.id - 0.5, role: 'user', text: words }, { ...r.message, chat: r.chat_id }] }))
      setPending(undefined)
      forget()
    } catch (e) {
      if (run.current === mine) setPending({ text: words, key, error: e })
    }
  }
  function startAfresh() {
    run.current++
    if (pending?.error !== undefined && !text) setText(pending.text)
    setPending(undefined)
    forget()
    setTalk({ messages: [] })
    box.current?.focus()
  }
  const lost = pending?.error !== undefined && ['link_off', 'not_found'].includes(codeOf(pending.error))
  if (error || lost) return <LinkProblem error={error ?? pending!.error} bare={embedded} onRetry={() => void load()} />
  if (!p) return <Page water="deep" title="Chat" aside={null} bare={embedded}>{null}</Page>
  const { passed, total } = tally(p), name = p.name ?? 'This agent', waiting = !!pending && pending.error === undefined, empty = !talk.messages.length && !pending
  const ideas = offered(p)
  function mark(id: number, helpful: boolean) {
    const m = now.current.messages.find((x) => x.id === id), given = (m?.role === 'assistant' && m.chat) || now.current.chat
    if (!given) return
    change((t) => ({ ...t, messages: t.messages.map((x) => (x.id === id && x.role === 'assistant' ? { ...x, helpful } : x)) }))
    api.vote(slug, given, id, helpful).catch(() => {}) // a mark that got lost isn't worth interrupting anyone for
  }
  return (
    <Page water="deeper" title={`Chat with ${name}`} aside={<ButtonLink kind="quiet" to="/">What is Anchorty?</ButtonLink>} bare={embedded}>
      <div className={`${chat.chat} ${s.chat}`}>
        <div className={s.who}>
          <img src={octopusOf(p.name, slug)} alt="" width={embedded ? 72 : 112} />
          <div>
            <h1>{name}</h1>
            {p.purpose && <p>{p.purpose}</p>}
            <p className={s.tested}><VerdictTag verdict={p.verdict} /> <ButtonLink kind="quiet" to={`/p/${slug}`} {...(embedded ? { target: '_blank', rel: 'noreferrer' } : {})}>{`Tested: ${passed} of ${total} passed`}</ButtonLink></p>
          </div>
        </div>
        {!empty && <div><Button kind="quiet" onClick={startAfresh}>New conversation</Button></div>}
        <div role="log" aria-label="Conversation" aria-busy={waiting}>
          <ul className={chat.talk}>
            {talk.messages.map((m) => (m.role === 'user' ? <li key={m.id} className={`${chat.mine} felt`}>{m.text}</li> : (
              <Sheet as="li" key={m.id} className={chat.answer}>
                <p className={chat.text}>{m.text}</p>
                <Quotes quotes={m.citations.filter((c) => c.quote)} />
                {m.declined && <p className={chat.declined}>Declined: outside its files</p>}
                <p className={s.votes}>
                  {[true, false].map((good) => (
                    <button key={String(good)} type="button" aria-pressed={m.helpful === good} onClick={() => mark(m.id, good)}>
                      <img key={String(m.helpful === good)} src={`/art/fish-${m.helpful !== good ? 'wait' : good ? 'pass' : 'fail'}.webp`} alt="" width="32" />{good ? 'Helpful' : 'Not helpful'}
                    </button>
                  ))}
                </p>
              </Sheet>
            )))}
            {pending && <li className={`${chat.mine} felt`}>{pending.text}</li>}
            {waiting && <li className={chat.wait}><img src={octopusOf(p.name, slug)} alt="" width="64" /> Looking through its files…</li>}
          </ul>
        </div>
        {pending?.error !== undefined && <Notice tone="warn" action={<Button kind="quiet" onClick={() => void send(pending.text, pending.key)}>Send again</Button>}>{UNSURE.includes(codeOf(pending.error)) ? codeOf(pending.error) !== 'interrupted' && <b>It may not have gone through. </b> : <b>Not sent. </b>}{sentence(pending.error)}</Notice>}
        {empty && ideas.length > 0 && <div className={chat.start}><ul aria-label="Try asking">{ideas.map((q) => <li key={q}><button type="button" onClick={() => void send(q)}>{q}</button></li>)}</ul></div>}
        {p.takes_messages && <LeaveMessage slug={slug} chatId={talk.chat} onWriting={setWriting} onPassedOn={(chatId) => change((t) => ({ ...t, chat: undefined, passedOn: chatId }))} />}
        <p className={s.small}>It answers from its owner’s files and can be wrong. Conversations are deleted after 30 days.{p.questions_seen_by_owner && ` Its owner can see questions it couldn’t answer or that weren’t helpful, but not who asked${talk.passedOn ? ', apart from the conversation you sent along' : ''}.`} <LegalLinks newTab /></p>
        <div ref={end} />
        {!writing && <AskBox ref={box} text={text} onText={setText} waiting={waiting} onAsk={(words) => { setText(''); void send(words) }} placeholder="Ask it a question" />}
      </div>
    </Page>
  )
}

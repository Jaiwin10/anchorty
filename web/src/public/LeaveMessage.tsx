import { useEffect, useRef, useState, type FormEvent } from 'react'
import paper from '../agent/Letters.module.css'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import { Button } from '../ui/Button'
import { Field } from '../ui/Field'
import { Notice } from '../ui/Notice'
import { Wave } from '../ui/Wave'
import s from './PublicChat.module.css'

const PROBLEMS: Record<string, string> = { too_fast: 'You’ve sent several messages already. Try again in an hour.', link_off: 'This agent has just been switched off, so its owner can’t be reached here.' }

/** For a visitor the agent couldn't help. */
export function LeaveMessage({ slug, chatId, onWriting, onPassedOn }: { slug: string; chatId?: string; /** The owner keeps seeing this conversation, so what follows needs one of its own. */ onPassedOn(chatId: string): void; /** The question bar makes room meanwhile. */ onWriting(writing: boolean): void }) {
  const api = useApi(), [state, setState] = useState<'closed' | 'open' | 'sent'>('closed')
  const [contact, setContact] = useState(''), [note, setNote] = useState(''), [along, setAlong] = useState(true), [busy, setBusy] = useState(false), [error, setError] = useState<string>()
  const next = useRef<HTMLHeadingElement & HTMLParagraphElement>(null), offer = useRef<HTMLDivElement>(null), [passed, setPassed] = useState(false)
  useEffect(() => {
    onWriting(state === 'open')
    if (state !== 'closed') next.current?.focus()
  }, [state, onWriting])
  async function send(e: FormEvent) {
    e.preventDefault()
    if (busy || contact.trim().length < 3) return
    setBusy(true)
    setError(undefined)
    try {
      await api.leaveMessage(slug, { contact: contact.trim(), note: note.trim(), chat_id: along ? chatId : undefined })
      if (along && chatId) {
        setPassed(true)
        onPassedOn(chatId)
      }
      setState('sent')
    } catch (err) {
      setError(PROBLEMS[codeOf(err)] ?? sentence(err))
    }
    setBusy(false)
  }
  if (state === 'closed') return <div ref={offer} className={s.offer}><img src="/art/bottle.webp" alt="" /><Button kind="quiet" onClick={() => setState('open')}>Leave a message for its owner</Button></div>
  if (state === 'sent')
    return (
      <div className={s.sent}>
        <img src="/art/mid.jpg" alt="" />
        <p ref={next} tabIndex={-1}>Sent. The owner sees it with what you wrote to reach you{passed && ', and this conversation. What you ask from now on isn’t part of it'}.</p>
        <Wave kind="far" className={s.far} />
        <span className={s.adrift} aria-hidden="true"><img src="/art/bottle.webp" alt="" /></span>
        <Wave kind="mid" className={s.mid} />
      </div>
    )
  return (
    <section aria-label="A message for its owner" className={`${paper.scroll} ${s.letter}`}>
      <img src="/art/bottle.webp" alt="" className={s.beside} />
      <div className={`${paper.page} felt`}>
        <h2 ref={next} tabIndex={-1}>A message for its owner</h2>
        <form onSubmit={send}>
          <Field label="How can they reach you?" hint="An email address or a phone number." maxLength={200} value={contact} onChange={(e) => setContact(e.target.value)} />
          <Field label="Anything to add?" multiline rows={3} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
          {chatId && <label className={s.along}><input type="checkbox" checked={along} onChange={(e) => setAlong(e.target.checked)} /> Send this conversation along</label>}
          {error && <Notice tone="warn">{error}</Notice>}
          <p className={s.kept}>It’s kept for 90 days at most.</p>
          <div className={s.row}><Button type="submit" busy={busy} disabled={contact.trim().length < 3}>Send message</Button><Button kind="quiet" onClick={() => { setState('closed'); requestAnimationFrame(() => offer.current?.querySelector('button')?.focus()) }}>Never mind</Button></div>
        </form>
      </div>
    </section>
  )
}

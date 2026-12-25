import { useId } from 'react'
import type { Letter } from '../api/types'
import { Button } from '../ui/Button'
import { Sheet } from '../ui/Sheet'
import s from './Letters.module.css'

export const day = (at: number) => new Date(at * 1000).toLocaleDateString('en', { day: 'numeric', month: 'long' })
/** Somewhere to write or call, if that's what it is. */
export function reach(contact: string): string | undefined {
  if (/^[^\s@<>"?&]+@[^\s@<>"?&]+\.[^\s@<>"?&]+$/.test(contact)) return `mailto:${contact}`
  if (/^\+?[\d\s()./-]{6,30}$/.test(contact)) return `tel:${contact.replace(/[^\d+]/g, '')}`
}

/** Short enough for a tag: an address without where it's kept. */
const short = (contact: string) => (reach(contact)?.startsWith('mailto:') ? contact.split('@')[0]! : contact)

/** Messages in bottles, between the waves. */
export function Bottles({ letters, open, onOpen }: { letters: Letter[]; open?: Letter; onOpen(l: Letter): void }) {
  return (
    <ul aria-label="Messages for you" className={s.bottles}>
      {letters.map((l, i) => (
        <li key={l.id} style={{ '--i': i } as object}>
          <button type="button" aria-pressed={l === open} aria-label={`${l.contact}, ${day(l.created_at)}`} onClick={() => onOpen(l)}>
            <span>{short(l.contact)}</span>
            <img src="/art/bottle.webp" alt="" width="98" height="185" />
          </button>
        </li>
      ))}
    </ul>
  )
}

/** What was in the bottle. */
export function Page({ letter: l, onDelete }: { letter: Letter; onDelete(): void }) {
  const id = useId(), to = reach(l.contact)
  return (
    <section aria-labelledby={id} className={s.scroll}>
      <span id={id} hidden>{`Message from ${l.contact}`}</span>
      <div className={`${s.page} felt`}>
        <Words letter={l} />
        <p className={s.row}>
          {to && <a className={s.answer} href={to}>{to.startsWith('tel:') ? 'Call them' : 'Write back'}</a>}
          <Button kind="danger" aria-label={`Delete the message from ${l.contact}`} onClick={onDelete}>Delete</Button>
        </p>
      </div>
    </section>
  )
}
/** A full inbox is easier to read as a list. */
export function LetterList({ letters, onDelete }: { letters: Letter[]; onDelete(l: Letter): void }) {
  return (
    <ul aria-label="Messages for you" className={s.list}>
      {letters.map((l) => <Sheet as="li" key={l.id}><Words letter={l} /><Button kind="danger" aria-label={`Delete the message from ${l.contact}`} onClick={() => onDelete(l)}>Delete</Button></Sheet>)}
    </ul>
  )
}
function Words({ letter: l }: { letter: Letter }) {
  const to = reach(l.contact)
  return (
    <>
      <p className={s.from}><b>{to ? <a href={to}>{l.contact}</a> : l.contact}</b><small>{day(l.created_at)}</small></p>
      {l.note && <p className={s.note}>{l.note}</p>}
      {l.conversation.length > 0 && (
        <details>
          <summary>Their conversation</summary>
          <ul className={s.talk}>{l.conversation.map((m, i) => <li key={i} data-from={m.role}><b className="sr-only">{m.role === 'user' ? 'Visitor:' : 'Agent:'}</b> {m.text}</li>)}</ul>
        </details>
      )}
    </>
  )
}

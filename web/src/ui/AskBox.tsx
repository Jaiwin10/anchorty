import type { FormEvent, KeyboardEvent, Ref } from 'react'
import s from './AskBox.module.css'
import { Button } from './Button'

const LONGEST = 4000
/** The line to ask from, always within reach at the bottom. Enter sends, Shift and Enter makes a new line. */
export function AskBox({ ref, text, onText, waiting, onAsk, placeholder }: { ref?: Ref<HTMLTextAreaElement>; text: string; onText(text: string): void; /** Something is still on its way. */ waiting: boolean; onAsk(words: string): void; placeholder: string }) {
  const over = text.length - LONGEST, can = !!text.trim() && over <= 0 && !waiting
  function ask(e?: FormEvent) {
    e?.preventDefault()
    if (can) onAsk(text.trim())
  }
  const enter = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
    e.preventDefault()
    ask()
  }
  return (
    <form className={s.ask} onSubmit={ask}>
      <label className="sr-only" htmlFor="question">Your question</label>
      <textarea ref={ref} id="question" rows={1} placeholder={placeholder} value={text} onChange={(e) => onText(e.target.value)} onKeyDown={enter} aria-describedby={over > 0 ? 'too-long' : undefined} />
      <Button type="submit" kind="light" disabled={!can}>Ask</Button>
      {over > 0 && <p id="too-long" className={s.over}>{over === 1 ? '1 character too many' : `${over.toLocaleString('en')} characters too many`}</p>}
    </form>
  )
}

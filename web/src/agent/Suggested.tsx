import { useEffect, useState, type FormEvent } from 'react'
import { useApi } from '../api/context'
import { Button } from '../ui/Button'
import { Field } from '../ui/Field'
import s from './Share.module.css'

const MOST = 4
/** Questions offered to visitors who don't know what to ask. */
export function Suggested({ id, chosen, busy, onChange }: { id: string; chosen: string[]; busy: boolean; /** Whether it worked. */ onChange(questions: string[]): Promise<boolean> }) {
  const api = useApi(), [good, setGood] = useState<string[]>([]), [text, setText] = useState('')
  useEffect(() => { api.suggestions(id).then(setGood, () => {}) }, [api, id])
  const full = chosen.length >= MOST, offers = good.filter((q) => !chosen.includes(q) && q.length <= 160).slice(0, 4), own = text.trim()
  async function add(e: FormEvent) {
    e.preventDefault()
    if (busy || own.length < 3) return
    if (chosen.includes(own) || (await onChange([...chosen, own]))) setText((now) => (now.trim() === own ? '' : now))
  }
  return (
    <div className={s.suggested}>
      <h2>Questions to offer</h2>
      {!chosen.length && <p>For visitors who don’t know where to start.</p>}
      {chosen.length > 0 && <ul aria-label="Questions you offer" className={s.keys}>{chosen.map((q) => <li key={q}><span>{q}</span><Button kind="quiet" aria-label={`Remove ${q}`} disabled={busy} onClick={() => void onChange(chosen.filter((x) => x !== q))}>Remove</Button></li>)}</ul>}
      {full ? <p>Four is the most. Remove one to offer another.</p> : (
        <>
          {offers.length > 0 && <><p>It answers these well. Pick what to offer.</p><ul aria-label="It answers these well" className={s.offers}>{offers.map((q) => <li key={q}><button type="button" disabled={busy} onClick={() => void onChange([...chosen, q])}>{q}</button></li>)}</ul></>}
          <form className={s.save} onSubmit={add}>
            <Field label="Or write one" maxLength={160} value={text} onChange={(e) => setText(e.target.value)} />
            <Button type="submit" disabled={busy || own.length < 3}>Offer it</Button>
          </form>
        </>
      )}
    </div>
  )
}

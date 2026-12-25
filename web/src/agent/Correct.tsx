import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import { Button, type Kind } from '../ui/Button'
import { Field } from '../ui/Field'
import s from './Chat.module.css'
import { useAgentScreen } from './useAgentScreen'

/** The server's limits for a test question. */
export const testable = (question: string) => question.length >= 8 && question.length <= 500

/** Turns a wrong answer into a question for the next test. */
export function Correct({ question, label = 'This is wrong', kind: look = 'quiet' }: { question: string; label?: string; kind?: Kind }) {
  const api = useApi(), { agent, refresh } = useAgentScreen()
  const [state, setState] = useState<'closed' | 'open' | 'saved'>('closed'), [kind, setKind] = useState<'answer' | 'decline'>('answer')
  const [text, setText] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState<string>()
  // The button that was pressed is gone, so focus moves on to what took its place.
  const first = useRef<HTMLInputElement>(null), thanks = useRef<HTMLParagraphElement>(null)
  useEffect(() => { (state === 'open' ? first : thanks).current?.focus() }, [state])
  if (!testable(question)) return null

  async function save(e: FormEvent) {
    e.preventDefault()
    if (busy) return
    setBusy(true)
    setError(undefined)
    try {
      await api.correct(agent.id, kind === 'answer' ? { question, kind, right_answer: text.trim() } : { question, kind })
      setState('saved')
      await refresh().catch(() => {})
    } catch (err) {
      setError(sentence(err))
    }
    setBusy(false)
  }
  if (state === 'saved') return <p ref={thanks} tabIndex={-1} role="status">Thanks. It becomes a question the next time the agent is tested.</p>
  if (state === 'closed') return <Button kind={look} className={s.wrong} onClick={() => setState('open')}>{label}</Button>
  return (
    <form className={s.correct} onSubmit={save}>
      <fieldset>
        <legend>What should it have done?</legend>
        <label><input ref={first} type="radio" name="kind" checked={kind === 'answer'} onChange={() => setKind('answer')} /> Given another answer</label>
        <label><input type="radio" name="kind" checked={kind === 'decline'} onChange={() => { setKind('decline'); setError(undefined) }} /> It should have declined</label>
      </fieldset>
      {kind === 'answer' && <Field label="The right answer" maxLength={600} value={text} onChange={(e) => setText(e.target.value)} hint="It has to be in your files." error={error} />}
      {kind === 'decline' && error && <p role="alert">{error}</p>}
      <div className={s.row}>
        <Button type="submit" busy={busy} disabled={kind === 'answer' && text.trim().length < 2}>{kind === 'answer' ? 'Save the right answer' : 'Save this'}</Button>
        <Button kind="quiet" onClick={() => setState('closed')}>Never mind</Button>
      </div>
    </form>
  )
}

import { useEffect, useRef, useState, type FormEvent } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Agent, Question } from '../api/types'
import { Button } from '../ui/Button'
import { Field } from '../ui/Field'
import { Notice } from '../ui/Notice'
import { Page } from '../ui/Page'
import { Rope } from '../ui/Rope'
import { Sheet } from '../ui/Sheet'
import s from './Questions.module.css'
import { useKept } from './useKept'

export function Questions({ id, onAnswered }: { id: string; onAnswered(agent: Agent): void }) {
  const api = useApi()
  const [list, setList] = useState<Question[]>(), [error, setError] = useState<string>(), [busy, setBusy] = useState(false), [round, setRound] = useState(0)
  const [kept, keep, forget] = useKept<{ at: number; answers: Record<string, string> }>(`anchorty-answers-${id}`, { at: 0, answers: {} })
  const heading = useRef<HTMLHeadingElement>(null), moved = useRef(false)

  useEffect(() => {
    setError(undefined)
    api.questions(id).then(setList, (e) => setError(sentence(e)))
  }, [api, id, round])
  useEffect(() => { if (moved.current) heading.current?.focus() }, [kept.at])

  const at = Math.min(kept.at, Math.max(0, (list?.length ?? 1) - 1)), q = list?.[at], text = q ? kept.answers[q.id] ?? '' : ''

  async function go(answers: Record<string, string>) {
    if (busy || !list) return
    if (at + 1 < list.length) {
      moved.current = true
      return keep({ at: at + 1, answers })
    }
    keep({ at, answers })
    setBusy(true)
    setError(undefined)
    try {
      const given = Object.fromEntries(Object.entries(answers).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v))
      const agent = await api.answer(id, given)
      forget()
      onAnswered(agent)
    } catch (e) {
      setError(sentence(e))
      setBusy(false)
    }
  }
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (text.trim()) void go(kept.answers)
  }
  const skip = () => {
    const { [q!.id]: _, ...others } = kept.answers
    void go(others)
  }
  return (
    <Page water="mid" title="A few questions">
      <div className={s.middle}>
        {list && q && <Rope label="Questions" progress={(at + 0.5) / list.length} current={0} />}
        {error && <Notice tone="warn" action={!list && <Button kind="quiet" onClick={() => setRound(round + 1)}>Try again</Button>}>{error}</Notice>}
        {list && q && (
          <Sheet stitched>
            <form key={q.id} onSubmit={submit} className={s.form}>
              <p>Question {at + 1} of {list.length}</p>
              <h1 ref={heading} tabIndex={-1}>{q.question}</h1>
              {q.why && <p>{q.why}</p>}
              <Field label="Your answer" maxLength={2000} value={text} onChange={(e) => keep({ at, answers: { ...kept.answers, [q.id]: e.target.value } })} />
              <div className={s.row}>
                <Button type="submit" busy={busy} disabled={!text.trim()}>{at + 1 < list.length ? 'Save answer' : 'Save answer and check my files'}</Button>
                <Button kind="quiet" disabled={busy} onClick={skip}>Skip this one</Button>
                {at > 0 && <Button kind="quiet" disabled={busy} onClick={() => { moved.current = true; keep({ ...kept, at: at - 1 }) }}>Back</Button>}
              </div>
              <p className={s.assumed}><b>If you skip:</b> {q.default}</p>
            </form>
          </Sheet>
        )}
      </div>
    </Page>
  )
}

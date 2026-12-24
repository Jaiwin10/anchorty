import { useState, type KeyboardEvent } from 'react'
import type { TestedQuestion } from '../api/types'
import s from './School.module.css'

/** One kind of question as a row of fish. Tab stops once; the arrow keys move along. */
export function School({ label, questions, picked, onPick }: { label: string; questions: TestedQuestion[]; picked?: string; onPick(q: TestedQuestion): void }) {
  const [stop, setStop] = useState(0), passed = questions.filter((q) => q.passed).length
  const at = Math.min(stop, questions.length - 1)
  function keys(e: KeyboardEvent<HTMLUListElement>) {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key]
    if (!step) return
    e.preventDefault()
    const next = (at + step + questions.length) % questions.length
    setStop(next)
    e.currentTarget.querySelectorAll('button')[next]?.focus()
  }
  return (
    <div role="group" aria-label={`${label}: ${passed} of ${questions.length} passed`}>
      <p className={s.label}><b>{label}</b> <span>{passed} of {questions.length}</span></p>
      <ul className={s.fish} onKeyDown={keys}>
        {questions.map((q, i) => (
          <li key={q.case_id}>
            <button type="button" tabIndex={i === at ? 0 : -1} aria-pressed={picked === q.case_id} aria-label={`${q.passed ? 'Passed' : 'Failed'}: ${q.question}`} onClick={() => { setStop(i); onPick(q) }}>
              <img src={`/art/fish-${q.passed ? 'pass' : 'fail'}.webp`} alt="" width="46" />
            </button>
          </li>
        ))}
      </ul>
    </div>
  )
}

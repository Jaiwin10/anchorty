import { useEffect, useRef } from 'react'
import type { TestedQuestion } from '../api/types'
import { Sheet } from '../ui/Sheet'
import type { FishState } from './buildState'
import s from './QuestionCard.module.css'

function why(q: TestedQuestion): string {
  if (q.passed) return q.expected_to_decline ? 'Passed. It was right to decline.' : 'Passed.'
  if (q.expected_to_decline && !q.declined) return 'Failed. It should have declined, because your files don’t cover this.'
  if (q.declined) return 'Failed. It declined, but your files do answer this.'
  return 'Failed. The answer missed or got wrong something your files say.'
}

export function QuestionCard({ fish, tested, onClose }: { fish: FishState; tested?: TestedQuestion; onClose(): void }) {
  const close = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    const before = document.activeElement
    close.current?.focus({ preventScroll: true })
    const key = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    addEventListener('keydown', key)
    return () => {
      removeEventListener('keydown', key)
      if (before instanceof HTMLElement && before !== document.body) before.focus({ preventScroll: true })
    }
  }, [onClose])
  const missing = tested && !tested.passed && !tested.expected_to_decline ? tested.expected : []
  return (
    <Sheet stitched className={s.card} role="dialog" aria-labelledby="question-title">
      <button ref={close} type="button" className={s.close} aria-label="Close" onClick={onClose}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" aria-hidden="true"><path d="M2 2l12 12M14 2L2 14" /></svg>
      </button>
      <div className={s.scroll}>
        <h2 id="question-title">{fish.question ?? 'Not asked yet'}</h2>
        {tested ? (
          <>
            <p>{tested.answer ? `“${tested.answer}”` : 'It gave no answer.'}</p>
            {tested.citations.map((c, i) => c.quote && <blockquote key={i} className="felt">“{c.quote}”<cite>{c.source}</cite></blockquote>)}
            <p><b>{why(tested)}</b></p>
            {missing.length > 0 && <><p>A full answer includes:</p><ul>{missing.map((m) => <li key={m}>{m}</li>)}</ul></>}
          </>
        ) : fish.state === 'waiting' ? (
          <p>This question is waiting its turn.</p>
        ) : (
          <>
            <p><b>{fish.state === 'passed' ? 'Passed so far.' : 'Failed so far.'}</b></p>
            <p>The full answer shows here once testing is finished.</p>
          </>
        )}
      </div>
    </Sheet>
  )
}

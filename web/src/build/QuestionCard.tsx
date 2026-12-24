import { useEffect, useRef } from 'react'
import type { TestedQuestion } from '../api/types'
import { Sheet } from '../ui/Sheet'
import { QuestionBody } from './QuestionBody'
import type { FishState } from './buildState'
import s from './QuestionCard.module.css'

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
  return (
    <Sheet stitched className={s.card} role="dialog" aria-labelledby="question-title">
      <button ref={close} type="button" className={s.close} aria-label="Close" onClick={onClose}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" aria-hidden="true"><path d="M2 2l12 12M14 2L2 14" /></svg>
      </button>
      <div className={s.scroll}>
        <h2 id="question-title">{fish.question ?? 'Not asked yet'}</h2>
        {tested ? (
          <QuestionBody q={tested} />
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

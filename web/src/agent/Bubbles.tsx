import type { Gap } from '../api/types'
import s from './Bubbles.module.css'

const SMALLEST = 162, LARGEST = 248
/** In pixels. The area tells how often, so twice as often looks twice as big. */
export const bubbleSize = (times: number, most: number) => Math.round(Math.max(SMALLEST, LARGEST * Math.sqrt(times / Math.max(1, most, 3))))
const often = (n: number) => (n === 1 ? 'Asked once' : `Asked ${n} times`)

/** Questions that came up from below: the bigger, the more people asked. */
export function Bubbles({ label, gaps, picked, onPick }: { label: string; gaps: Gap[]; picked?: Gap; onPick(g: Gap): void }) {
  const most = Math.max(...gaps.map((g) => g.times))
  return (
    <ul aria-label={label} className={s.bubbles}>
      {gaps.map((g, i) => (
        <li key={g.question} style={{ '--size': `${bubbleSize(g.times, most)}px`, '--i': i } as object}>
          <button type="button" aria-pressed={g === picked} onClick={() => onPick(g)}>
            {g.times > 1 && <b aria-hidden="true">{g.times}×</b>}
            <span>{g.question}</span>{' '}
            <i className="sr-only">{often(g.times)}</i>
            {g.reasons.includes('not_helpful') && <img src="/art/fish-fail.webp" alt="" width="34" />}
          </button>
        </li>
      ))}
    </ul>
  )
}

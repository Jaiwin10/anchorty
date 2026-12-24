import type { Results, TestedQuestion } from '../api/types'
import s from './TypeBars.module.css'

export const TYPES: Record<TestedQuestion['type'], string> = { answers: 'Answers found in the files', tricky: 'Tricky or misleading questions', declines: 'Questions it should decline' }

/** How it did on each kind of question. */
export function TypeBars({ types }: { types: Results['by_type'] }) {
  return (
    <div className={s.types}>
      {(Object.keys(TYPES) as TestedQuestion['type'][]).map((type) => {
        const t = types[type]
        if (!t) return null
        return (
          <div key={type}>
            <span>{TYPES[type]}</span><b>{t.passed} of {t.total}</b>
            <i aria-hidden="true">{Array.from({ length: t.total }, (_, i) => <u key={i} className={i < t.passed ? '' : s.miss} />)}</i>
          </div>
        )
      })}
    </div>
  )
}

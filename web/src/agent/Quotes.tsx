import type { Quote } from '../api/types'
import s from './Quotes.module.css'

/** What the files say, word for word. */
export function Quotes({ quotes }: { quotes: Quote[] }) {
  return quotes.map((q, i) => (
    <blockquote key={i} className={`${s.quote} felt`}>
      {q.quote && <p>“{q.quote}”</p>}
      <cite>{q.source}</cite>
    </blockquote>
  ))
}

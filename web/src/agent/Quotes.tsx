import s from './Quotes.module.css'

/** What the files say, word for word. Strangers may not get to know which file. */
export function Quotes({ quotes }: { quotes: { source: string | null; quote: string }[] }) {
  return quotes.map((q, i) => (
    <blockquote key={i} className={`${s.quote} felt`}>
      {q.quote && <p>“{q.quote}”</p>}
      {q.source && <cite>{q.source}</cite>}
    </blockquote>
  ))
}

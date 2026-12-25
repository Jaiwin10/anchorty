import type { PublicReply } from '../api/types'
import { shortAddress } from '../create/address'
import s from './Quotes.module.css'

/** What the files say, word for word. Strangers may not get to know which file. */
export function Quotes({ quotes }: { quotes: PublicReply['citations'] }) {
  return quotes.map((q, i) => (
    <blockquote key={i} className={`${s.quote} felt`}>
      {q.quote && <p>“{q.quote}”</p>}
      {q.url ? <cite><a href={q.url} target="_blank" rel="noreferrer">{shortAddress(q.url)}</a></cite> : q.source && <cite>{q.source}</cite>}
    </blockquote>
  ))
}

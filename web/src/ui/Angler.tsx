import type { Scan } from '../api/types'
import s from './Angler.module.css'

/** Holds its lamp over the page that is being read. The words around it say the same, so this is only for the eye. */
export function Angler({ scan }: { scan: Scan }) {
  return (
    <div className={s.dive} aria-hidden="true">
      <div key={`${scan.file}-${scan.done}`} className={`${s.page} felt`}><b>{scan.done}</b><span>of {scan.total}</span></div>
      <i className={s.light} />
      <div className={s.fish}><img src="/art/angler.webp" alt="" width="200" height="176" /><i /></div>
    </div>
  )
}

import s from './Crab.module.css'

/** Looks after web pages. Walks along whatever it sits on while one is being read. */
export function Crab({ busy }: { busy: boolean }) {
  return <span className={s.edge} data-busy={busy || undefined} aria-hidden="true"><span><img src="/art/crab.webp" alt="" width="92" height="55" /></span></span>
}

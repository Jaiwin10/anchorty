import { useEffect, type ReactNode } from 'react'
import { Link } from 'react-router'
import s from './Page.module.css'

export type Water = 'low' | 'mid' | 'high' | 'deep' | 'deeper' | 'floor'
const DARK: Water[] = ['deep', 'deeper', 'floor']

export function useTitle(title: string) {
  useEffect(() => { document.title = `${title} · Anchorty` }, [title])
}

/** A working screen: calm, with a still picture of the sea at the height that fits the step. */
export function Page({ water, title, aside, children }: { water: Water; title: string; aside?: ReactNode; children: ReactNode }) {
  useTitle(title)
  return (
    <div className={`${s.page} ${DARK.includes(water) ? s.dark : ''}`}>
      <img key={water} src={`/art/${water}.jpg`} alt="" className={s.sea} />
      <header className={s.top}>
        <Link to="/" className={s.brand}>anchorty</Link>
        {aside}
      </header>
      <main className={s.main}>{children}</main>
    </div>
  )
}

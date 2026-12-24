import { useEffect, type ReactNode } from 'react'
import { Link } from 'react-router'
import s from './Page.module.css'
import { Who } from './Who'

export type Water = 'low' | 'mid' | 'high' | 'deep' | 'deeper' | 'floor'
const DARK: Water[] = ['deep', 'deeper', 'floor']

export function useTitle(title: string) {
  useEffect(() => { document.title = `${title} · Anchorty` }, [title])
}

/** `aside`: in place of the way to the visitor's own things.
 *  `framed`: the content brings its own main area.
 *  A working screen: calm, with a still picture of the sea at the height that fits the step. */
export function Page({ water, title, aside, framed = false, bare = false, children }: { /** No header, for inside another website. */ bare?: boolean; water: Water; title: string; aside?: ReactNode; framed?: boolean; children: ReactNode }) {
  useTitle(title)
  return (
    <div className={`${s.page} ${DARK.includes(water) ? s.dark : ''}`}>
      <img key={water} src={`/art/${water}.jpg`} alt="" className={s.sea} />
      {!bare && <header className={s.top}>
        <Link to="/" className={s.brand}>anchorty</Link>
        {aside === undefined ? <Who /> : aside}
      </header>}
      {framed ? children : <main className={s.main}>{children}</main>}
    </div>
  )
}

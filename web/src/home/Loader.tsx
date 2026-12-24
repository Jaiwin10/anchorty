import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { still } from '../ui/motion'
import { Rope } from '../ui/Rope'
import s from './Loader.module.css'

const SHORTEST_MS = 1300, LONGEST_MS = 4000, KEY = 'anchorty-greeted'

/** True once per tab, for people who don't mind movement. */
export function shouldGreet(): boolean {
  if (still()) return false
  try {
    return !sessionStorage.getItem(KEY)
  } catch {
    return true
  }
}

/** The anchor being stitched together while the sea is fetched. It lies over the page, which is already usable. */
export function Loader({ progress, onDone }: { progress: number; onDone(): void }) {
  const [shown, setShown] = useState(0), real = useRef(progress), done = useRef(onDone)
  real.current = Math.max(real.current, progress)
  done.current = onDone
  useEffect(() => {
    const began = performance.now()
    let frame = 0, now = 0, over = false
    const end = () => {
      if (over) return
      over = true
      cancelAnimationFrame(frame)
      clearTimeout(limit)
      try { sessionStorage.setItem(KEY, '1') } catch { /* then it greets again after a reload */ }
      done.current()
    }
    const limit = setTimeout(end, LONGEST_MS)
    const loop = (t: number) => {
      // It can't run ahead of what has really arrived, nor be over before anyone has seen it.
      now = Math.max(now, Math.min(real.current, (t - began) / SHORTEST_MS))
      setShown(now)
      if (now >= 1) return end()
      frame = requestAnimationFrame(loop)
    }
    frame = requestAnimationFrame(loop)
    // The click, not the press before it: were the loader gone by then, the click would land on the page below.
    const events = ['keydown', 'click', 'wheel', 'touchmove'] as const
    for (const e of events) addEventListener(e, end, { passive: true })
    return () => {
      over = true
      cancelAnimationFrame(frame)
      clearTimeout(limit)
      for (const e of events) removeEventListener(e, end)
    }
  }, [])
  return createPortal(
    <div className={`${s.loader} felt`}>
      <div className={s.middle}>
        <div className={s.anchor} style={{ '--knit': `${shown * 100}%` } as object}><img src="/art/anchor.webp" alt="" width="260" /></div>
        <Rope label="Loading" progress={shown} current={-1} />
        <p className={s.number} aria-hidden="true">{Math.round(shown * 100)}%</p>
      </div>
    </div>,
    document.body,
  )
}

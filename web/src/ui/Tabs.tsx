import { useId, useState, type KeyboardEvent, type ReactNode } from 'react'
import s from './Tabs.module.css'

/** One of several things at a time. The arrow keys move along. */
export function Tabs({ label, tabs }: { label: string; tabs: { name: string; content: ReactNode }[] }) {
  const id = useId(), [at, setAt] = useState(0)
  function keys(e: KeyboardEvent<HTMLDivElement>) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key]
    if (!step) return
    e.preventDefault()
    const next = (at + step + tabs.length) % tabs.length
    setAt(next)
    e.currentTarget.querySelectorAll<HTMLElement>('[role=tab]')[next]?.focus()
  }
  return (
    <div className={s.tabs}>
      <div role="tablist" aria-label={label} onKeyDown={keys}>
        {tabs.map((t, i) => <button key={t.name} type="button" role="tab" id={`${id}-tab-${i}`} aria-selected={i === at} aria-controls={`${id}-panel`} tabIndex={i === at ? 0 : -1} onClick={() => setAt(i)}>{t.name}</button>)}
      </div>
      <div role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-tab-${at}`} key={at}>{tabs[at]!.content}</div>
    </div>
  )
}

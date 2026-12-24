import type { ReactNode } from 'react'
import s from './Switch.module.css'

export function Switch({ label, hint, big = false, on, busy = false, onChange }: { label: ReactNode; hint?: ReactNode; /** It stands in for a heading. */ big?: boolean; on: boolean; busy?: boolean; onChange(on: boolean): void }) {
  return (
    <label className={s.row}>
      <span><b className={big ? s.big : ''}>{label}</b>{hint && <small aria-hidden="true">{hint}</small>}</span>
      <button type="button" role="switch" aria-checked={on} aria-label={typeof label === 'string' ? label : undefined} aria-description={typeof hint === 'string' ? hint : undefined} aria-busy={busy || undefined} className={s.switch} onClick={() => { if (!busy) onChange(!on) }}><i /></button>
    </label>
  )
}

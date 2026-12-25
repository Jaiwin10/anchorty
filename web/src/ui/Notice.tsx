import type { ReactNode } from 'react'
import s from './Notice.module.css'

export function Notice({ tone, action, children }: { tone: 'info' | 'warn'; action?: ReactNode; children: ReactNode }) {
  return (
    <div className={`${s.notice} ${s[tone]} felt`} role={tone === 'warn' ? 'alert' : 'status'}>
      <div>{children}</div>
      {action}
    </div>
  )
}

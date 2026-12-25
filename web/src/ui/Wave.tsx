import s from './Wave.module.css'

/** A felt wave drifting by. What lies between two of them floats. */
export function Wave({ kind, className = '' }: { kind: 'far' | 'mid' | 'near'; className?: string }) {
  return <div className={`${s.wave} ${s[kind]} ${className}`} aria-hidden="true"><i /></div>
}

import type { ButtonHTMLAttributes, Ref } from 'react'
import { Link, type LinkProps } from 'react-router'
import s from './Button.module.css'

/** main: the one action on cream. light: the same underwater. quiet: everything else. */
export type Kind = 'main' | 'light' | 'quiet' | 'danger'
const look = (kind: Kind) => `${s[kind]} ${kind === 'main' || kind === 'light' ? `${s.filled} felt` : s.plain}`

type Props = ButtonHTMLAttributes<HTMLButtonElement> & { kind?: Kind; busy?: boolean; ref?: Ref<HTMLButtonElement> }
export function Button({ kind = 'main', busy = false, className = '', type = 'button', onClick, disabled, 'aria-disabled': off, ...rest }: Props) {
  // aria-disabled keeps a busy button focused, so keyboard users don't lose their place.
  return (
    <button {...rest} type={type} disabled={disabled} aria-busy={busy || undefined} aria-disabled={busy || off || undefined}
      onClick={(e) => (busy ? e.preventDefault() : onClick?.(e))} className={`${look(kind)} ${className}`} />
  )
}

export function ButtonLink({ kind = 'main', className = '', ...rest }: LinkProps & { kind?: Kind }) {
  return <Link {...rest} className={`${look(kind)} ${className}`} />
}

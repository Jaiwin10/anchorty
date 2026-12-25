import { useEffect, useRef, type KeyboardEvent, type ReactNode, type RefObject } from 'react'
import { createPortal } from 'react-dom'
import s from './Dialog.module.css'
import { Sheet } from './Sheet'

interface Props { role?: 'dialog' | 'alertdialog'; labelledBy: string; describedBy: string; /** Gets the focus first. */ first: RefObject<HTMLElement | null>; busy?: boolean; onClose(): void; returnTo?: RefObject<HTMLElement | null>; className?: string; children: ReactNode }

/** A piece of felt over everything else, until it's answered or closed. */
export function Dialog({ role = 'dialog', labelledBy, describedBy, first, busy = false, onClose, returnTo, className = '', children }: Props) {
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const before = document.activeElement
    first.current?.focus()
    return () => (before instanceof HTMLElement && before.isConnected ? before : returnTo?.current)?.focus()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when it opens
  }, [])
  function keys(e: KeyboardEvent) {
    if (e.key === 'Escape' && !busy) onClose()
    if (e.key !== 'Tab') return
    const buttons = [...box.current!.querySelectorAll('button')], edge = e.shiftKey ? buttons[0] : buttons.at(-1)
    if (document.activeElement !== edge) return
    e.preventDefault()
    ;(e.shiftKey ? buttons.at(-1) : buttons[0])?.focus()
  }
  return createPortal(
    <div className={s.cover} onKeyDown={keys} onClick={(e) => { if (e.target === e.currentTarget && !busy) onClose() }}>
      <div ref={box} tabIndex={-1} role={role} aria-modal="true" aria-labelledby={labelledBy} aria-describedby={describedBy} className={s.box}>
        <Sheet stitched className={className}>{children}</Sheet>
      </div>
    </div>,
    document.body,
  )
}

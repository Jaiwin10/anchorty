import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode, type RefObject } from 'react'
import { sentence } from '../api/errors'
import { Button } from './Button'
import s from './Confirm.module.css'
import { Notice } from './Notice'
import { Sheet } from './Sheet'

interface Props { title: string; yes: string; no: string; onYes(): Promise<void> | void; onClose(): void; /** Takes focus if what opened this is gone afterwards. */ returnTo?: RefObject<HTMLElement | null>; children?: ReactNode }

/** Asks once more before something that can't be undone. */
export function Confirm({ title, yes, no, onYes, onClose, returnTo, children }: Props) {
  const id = useId(), box = useRef<HTMLDivElement>(null), safe = useRef<HTMLButtonElement>(null)
  const [busy, setBusy] = useState(false), [error, setError] = useState<string>()
  useEffect(() => {
    const before = document.activeElement
    safe.current?.focus()
    return () => (before instanceof HTMLElement && before.isConnected ? before : returnTo?.current)?.focus()
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once, when it opens
  }, [])
  async function go() {
    setBusy(true)
    setError(undefined)
    try {
      await onYes()
      onClose()
    } catch (e) {
      setError(sentence(e))
      setBusy(false)
    }
  }
  function keys(e: KeyboardEvent) {
    if (e.key === 'Escape' && !busy) onClose()
    if (e.key !== 'Tab') return
    const buttons = [...box.current!.querySelectorAll('button')], edge = e.shiftKey ? buttons[0] : buttons.at(-1)
    if (document.activeElement !== edge) return
    e.preventDefault()
    ;(e.shiftKey ? buttons.at(-1) : buttons[0])?.focus()
  }
  return (
    <div className={s.cover} onKeyDown={keys} onClick={(e) => { if (e.target === e.currentTarget && !busy) onClose() }}>
      <div ref={box} tabIndex={-1} role="alertdialog" aria-modal="true" aria-labelledby={`${id}-title`} aria-describedby={`${id}-text`} className={s.box}>
        <Sheet stitched>
          <h2 id={`${id}-title`}>{title}</h2>
          <div id={`${id}-text`} className={s.text}>{children}</div>
          {error && <Notice tone="warn">{error}</Notice>}
          <div className={s.row}>
            <Button ref={safe} disabled={busy} onClick={onClose}>{no}</Button>
            <Button kind="danger" busy={busy} onClick={() => void go()}>{yes}</Button>
          </div>
        </Sheet>
      </div>
    </div>
  )
}

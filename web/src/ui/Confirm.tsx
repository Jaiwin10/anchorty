import { useId, useRef, useState, type ReactNode, type RefObject } from 'react'
import { sentence } from '../api/errors'
import { Button } from './Button'
import s from './Confirm.module.css'
import { Dialog } from './Dialog'
import { Notice } from './Notice'

interface Props { title: string; yes: string; no: string; onYes(): Promise<void> | void; onClose(): void; /** Takes focus if what opened this is gone afterwards. */ returnTo?: RefObject<HTMLElement | null>; children?: ReactNode }

/** Asks once more before something that can't be undone. */
export function Confirm({ title, yes, no, onYes, onClose, returnTo, children }: Props) {
  const id = useId(), safe = useRef<HTMLButtonElement>(null)
  const [busy, setBusy] = useState(false), [error, setError] = useState<string>()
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
  return (
    <Dialog role="alertdialog" labelledBy={`${id}-title`} describedBy={`${id}-text`} first={safe} busy={busy} onClose={onClose} returnTo={returnTo}>
      <h2 id={`${id}-title`}>{title}</h2>
      <div id={`${id}-text`} className={s.text}>{children}</div>
      {error && <Notice tone="warn">{error}</Notice>}
      <div className={s.row}>
        <Button ref={safe} disabled={busy} onClick={onClose}>{no}</Button>
        <Button kind="danger" busy={busy} onClick={() => void go()}>{yes}</Button>
      </div>
    </Dialog>
  )
}

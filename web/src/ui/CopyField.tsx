import { useEffect, useId, useRef, useState } from 'react'
import { Button } from './Button'
import s from './CopyField.module.css'

/** Something to take elsewhere. If the browser won't copy it, it's selected so the person can. */
export function CopyField({ label, value, button, multiline = false, focus = false }: { /** For something that has just appeared because it was asked for. */ focus?: boolean; label: string; value: string; button: string; multiline?: boolean }) {
  const id = useId(), field = useRef<HTMLInputElement & HTMLTextAreaElement>(null), [said, setSaid] = useState('')
  useEffect(() => { if (focus) field.current?.focus() }, [focus])
  useEffect(() => {
    if (!said) return
    const timer = setTimeout(() => setSaid(''), 4000)
    return () => clearTimeout(timer)
  }, [said])
  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      setSaid('Copied')
    } catch {
      field.current?.select()
      setSaid('Selected. Copy it with your keyboard or a long press.')
    }
  }
  const shared = { id, ref: field, readOnly: true, value, className: s.value, onFocus: () => field.current?.select() }
  return (
    <div className={s.field}>
      <label htmlFor={id}>{label}</label>
      <div className={multiline ? s.tall : s.row}>
        {multiline ? <textarea rows={4} {...shared} /> : <input {...shared} />}
        <Button onClick={() => void copy()}>{button}</Button>
      </div>
      <p role="status" className={s.said}>{said}</p>
    </div>
  )
}

import { useState, type FormEvent } from 'react'
import { Button } from '../ui/Button'
import { Crab } from '../ui/Crab'
import { Field } from '../ui/Field'
import s from './AddPage.module.css'
import type { useFiles } from './useFiles'

/** A public web page as one more source. The crab fetches it. */
export function AddPage({ files, disabled = false, crab = true }: { files: ReturnType<typeof useFiles>; disabled?: boolean; /** Not if there's one on this screen already. */ crab?: boolean }) {
  const [text, setText] = useState(''), [problem, setProblem] = useState<string>()
  function add(e: FormEvent) {
    e.preventDefault()
    if (disabled || !text.trim()) return
    const no = files.addPage(text.trim())
    setProblem(no)
    if (!no) setText('')
  }
  return (
    <form className={`${s.page} ${crab ? s.withCrab : ''} felt`} onSubmit={add}>
      {crab && <Crab busy={files.items.some((i) => i.address && i.state === 'uploading')} />}
      <Field label="Or add a web page" inputMode="url" autoCapitalize="none" autoCorrect="off" spellCheck={false} maxLength={2000} placeholder="https://" value={text} onChange={(e) => { setText(e.target.value); setProblem(undefined) }} error={problem} />
      <Button type="submit" disabled={disabled || text.trim().length < 4}>Add page</Button>
    </form>
  )
}

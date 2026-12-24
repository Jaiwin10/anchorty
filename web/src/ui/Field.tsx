import { useId, type InputHTMLAttributes, type ReactNode, type TextareaHTMLAttributes } from 'react'
import s from './Field.module.css'

type Common = { label: ReactNode; hint?: ReactNode; error?: ReactNode }
type Props = Common & (({ multiline?: false } & InputHTMLAttributes<HTMLInputElement>) | ({ multiline: true } & TextareaHTMLAttributes<HTMLTextAreaElement>))

export function Field({ label, hint, error, className = '', ...props }: Props) {
  const id = useId()
  const shared = { id, className: s.input, 'aria-invalid': error ? true : undefined, 'aria-describedby': [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ') || undefined }
  const { multiline, ...rest } = props
  return (
    <div className={`${s.field} ${className}`}>
      <label htmlFor={id}>{label}</label>
      {multiline ? <textarea {...(rest as TextareaHTMLAttributes<HTMLTextAreaElement>)} {...shared} /> : <input {...(rest as InputHTMLAttributes<HTMLInputElement>)} {...shared} />}
      {hint && <p id={`${id}-hint`} className={s.hint}>{hint}</p>}
      {error && <p id={`${id}-error`} className={s.error} role="alert">{error}</p>}
    </div>
  )
}

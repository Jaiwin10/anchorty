import { useState, type FormEvent } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Me, Provider } from '../api/types'
import { Button } from '../ui/Button'
import { Field } from '../ui/Field'
import s from './Describe.module.css'

export const PROVIDERS: Record<Provider, string> = { groq: 'Groq', gemini: 'Gemini', openai: 'OpenAI', openrouter: 'OpenRouter' }
export const usableKey = (me: Me) => me.keys.find((k) => k.status !== 'refused')

/** Asks for an AI key, checks it and forgets it. */
export function KeyForm({ me, onSaved, onCancel }: { me: Me; onSaved(provider: Provider): Promise<void> | void; onCancel?(): void }) {
  const api = useApi()
  const [provider, setProvider] = useState<Provider>(me.providers[0] ?? 'groq')
  const [key, setKey] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState<string>()
  async function save(e: FormEvent) {
    e.preventDefault()
    if (busy || !key.trim()) return
    setBusy(true)
    setError(undefined)
    try {
      await api.saveKey(provider, key.trim())
      setKey('')
      await onSaved(provider)
    } catch (err) {
      setError(sentence(err))
    }
    setBusy(false)
  }
  return (
    <form className={s.key} onSubmit={save}>
      <p>Building runs on your own AI key. It’s stored encrypted and never shown again.</p>
      <label htmlFor="provider">Key from</label>
      <select id="provider" value={provider} onChange={(e) => setProvider(e.target.value as Provider)}>
        {me.providers.map((p) => <option key={p} value={p}>{PROVIDERS[p]}</option>)}
      </select>
      <Field label="Your key" type="password" autoComplete="off" value={key} onChange={(e) => setKey(e.target.value)} error={error} />
      <div className={s.row}>
        <Button type="submit" busy={busy} disabled={key.trim().length < 10}>Save key</Button>
        {onCancel && <Button kind="quiet" onClick={onCancel}>Keep what I had</Button>}
      </div>
    </form>
  )
}

/** Whose AI account the build uses. */
export function PayWith({ me, onSaved }: { me: Me; onSaved(): Promise<void> }) {
  const [open, setOpen] = useState(false), saved = usableKey(me), free = me.free_build === 'available'
  if ((saved || free) && !open)
    return (
      <p className={s.pay}>
        {saved ? `Using your ${PROVIDERS[saved.provider]} key ending ${saved.last4}. ` : 'This uses your free build. '}
        <Button kind="quiet" onClick={() => setOpen(true)}>{saved ? 'Use another key' : 'Use my own key instead'}</Button>
      </p>
    )
  return <KeyForm me={me} onSaved={async () => { setOpen(false); await onSaved() }} onCancel={saved || free ? () => setOpen(false) : undefined} />
}

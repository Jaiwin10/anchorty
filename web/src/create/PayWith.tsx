import { useState, type FormEvent } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Me, Provider } from '../api/types'
import { Button } from '../ui/Button'
import { Field } from '../ui/Field'
import s from './Describe.module.css'

export const PROVIDERS: Record<Provider, string> = { groq: 'Groq', gemini: 'Gemini', openai: 'OpenAI', openrouter: 'OpenRouter' }
/** The key a build would use: the chosen one if it still works, otherwise any that does. */
export function usableKey(me: Me, chosen?: Provider) {
  const working = me.keys.filter((k) => k.status !== 'refused')
  return working.find((k) => k.provider === chosen) ?? working[0]
}

/** Asks for an AI key, checks it and forgets it. */
export function KeyForm({ me, provider: first, onSaved, onCancel, plain = false }: { /** Without its own sheet, for where it's already on one. */ plain?: boolean; me: Me; provider?: Provider | null; onSaved(provider: Provider): Promise<void> | void; onCancel?(): void }) {
  const api = useApi()
  const [provider, setProvider] = useState<Provider>(first ?? me.providers[0] ?? 'groq')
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
    <form className={`${s.key} ${plain ? s.flat : ''}`} onSubmit={save}>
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
export function PayWith({ me, chosen, onChoose, onSaved }: { me: Me; chosen?: Provider; onChoose(provider: Provider): void; onSaved(): Promise<void> }) {
  const [open, setOpen] = useState(false), used = usableKey(me, chosen), free = me.free_build === 'available'
  if ((used || free) && !open)
    return (
      <p className={s.pay}>
        {used ? `Using your ${PROVIDERS[used.provider]} key ending ${used.last4}. ` : 'This uses your free build. '}
        <Button kind="quiet" onClick={() => setOpen(true)}>{used ? 'Use another key' : 'Use my own key instead'}</Button>
      </p>
    )
  const others = me.keys.filter((k) => k.status !== 'refused' && k !== used)
  return (
    <div>
      {others.length > 0 && (
        <p className={s.pay}>
          Use a saved one:{' '}
          {others.map((k) => <Button key={k.provider} kind="quiet" onClick={() => { onChoose(k.provider); setOpen(false) }}>{`${PROVIDERS[k.provider]} key ending ${k.last4}`}</Button>)}
        </p>
      )}
      <KeyForm me={me} onSaved={async (provider) => { onChoose(provider); setOpen(false); await onSaved() }} onCancel={used || free ? () => setOpen(false) : undefined} />
    </div>
  )
}

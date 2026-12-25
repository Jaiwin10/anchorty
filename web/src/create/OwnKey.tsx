import { useState } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Agent, Me, Provider } from '../api/types'
import { Button } from '../ui/Button'
import { Notice } from '../ui/Notice'
import { KeyForm, PROVIDERS, usableKey } from './PayWith'

/** Moves an agent that was built for free to the owner's own key: a saved one, or a new one. */
export function OwnKey({ agent, me, onDone }: { agent: Agent; me: Me; onDone(): Promise<void> }) {
  const api = useApi(), saved = usableKey(me), [busy, setBusy] = useState(false), [error, setError] = useState<string>()
  async function pay(provider: Provider) {
    setBusy(true)
    setError(undefined)
    try {
      await api.payWith(agent.id, provider)
      await onDone()
    } catch (e) {
      setError(sentence(e))
    }
    setBusy(false)
  }
  return (
    <>
      {error && <Notice tone="warn">{error}</Notice>}
      {saved && <div><Button busy={busy} onClick={() => void pay(saved.provider)}>{`Use my ${PROVIDERS[saved.provider]} key ending ${saved.last4}`}</Button></div>}
      <KeyForm me={me} provider={agent.provider} onSaved={pay} plain />
    </>
  )
}

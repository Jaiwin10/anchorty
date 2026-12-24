import { useEffect, useState } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Agent, Me } from '../api/types'
import { KeyForm } from '../create/PayWith'
import { Button, ButtonLink } from '../ui/Button'
import { Notice } from '../ui/Notice'
import type { Stopped } from './captions'
import s from './BuildPage.module.css'

export function StoppedPanel({ agent, why, onResume }: { agent: Agent; why: Stopped; onResume(): Promise<void> }) {
  const api = useApi()
  const [busy, setBusy] = useState(false), [error, setError] = useState<string>(), [me, setMe] = useState<Me>()
  const asksKey = why.next === 'key'
  useEffect(() => { if (asksKey) api.me().then(setMe, (e) => setError(sentence(e))) }, [api, asksKey])

  async function go(before?: () => Promise<boolean>) {
    if (busy) return
    setBusy(true)
    setError(undefined)
    try {
      if (!before || (await before())) await onResume()
    } catch (e) {
      setError(sentence(e))
    }
    setBusy(false)
  }
  return (
    <div className={s.stopped}>
      <h1>{why.title}</h1>
      <p>{why.body}</p>
      {error && <Notice tone="warn">{error}</Notice>}
      {asksKey && me && (
        <KeyForm me={me} onSaved={(provider) => go(async () => {
          // Saving a key can wake a waiting build by itself.
          const now = await api.agent(agent.id)
          if (!['paused', 'stopped', 'failed'].includes(now.stage)) return false
          await api.payWith(agent.id, provider)
          return true
        })} />
      )}
      {why.next === 'resume' && <div className={s.row}><Button kind="light" busy={busy} onClick={() => void go()}>{why.label}</Button></div>}
      {why.next === 'new' && <div className={s.row}><ButtonLink kind="light" to="/new">{why.label}</ButtonLink></div>}
    </div>
  )
}

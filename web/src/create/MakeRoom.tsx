import { useEffect, useState } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Agent } from '../api/types'
import { Button } from '../ui/Button'
import { Notice } from '../ui/Notice'
import { Sheet } from '../ui/Sheet'
import s from './Describe.module.css'

type Kept = Pick<Agent, 'id' | 'name' | 'brief'>
const label = (a: Kept) => a.name ?? (a.brief.length > 60 ? `${a.brief.slice(0, 57)}…` : a.brief)

/** The visitor has as many agents as they may keep, so one has to go before a new one fits. */
export function MakeRoom({ onRoom }: { onRoom(): void }) {
  const api = useApi()
  const [agents, setAgents] = useState<Kept[]>([]), [asking, setAsking] = useState<string>(), [error, setError] = useState<string>()
  useEffect(() => { api.agents().then(setAgents, (e) => setError(sentence(e))) }, [api])
  async function remove(id: string) {
    try {
      await api.remove(id)
      onRoom()
    } catch (e) {
      setError(sentence(e))
    }
  }
  return (
    <Sheet as="section" aria-label="Make room">
      <h2>You have as many agents as you can keep</h2>
      <p>Delete one to make room for this one.</p>
      {error && <Notice tone="warn">{error}</Notice>}
      <ul className={s.room}>
        {agents.map((a) => (
          <li key={a.id}>
            <span>{label(a)}</span>
            {asking === a.id
              ? <span className={s.row}><Button kind="quiet" onClick={() => setAsking(undefined)}>Keep it</Button><Button kind="danger" onClick={() => void remove(a.id)}>Yes, delete it for good</Button></span>
              : <Button kind="danger" aria-label={`Delete ${label(a)}`} onClick={() => setAsking(a.id)}>Delete</Button>}
          </li>
        ))}
      </ul>
    </Sheet>
  )
}

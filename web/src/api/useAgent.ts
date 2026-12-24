import { useCallback, useEffect, useState } from 'react'
import { useApi } from './context'
import { ApiError, type Agent } from './types'

/** An agent that stays up to date as it moves from stage to stage. */
export function useAgent(id: string) {
  const api = useApi()
  const [agent, setAgent] = useState<Agent>(), [error, setError] = useState<unknown>(), [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let left = false, stop = () => {}
    const refresh = async () => {
      const now = await api.agent(id)
      if (!left) setAgent(now)
      return now
    }
    setError(undefined)
    refresh().then((first) => {
      if (left) return
      stop = api.follow(id, first.progress.last_event_id, {
        event: (e) => { if (e.type === 'status') refresh().catch(() => {}) },
        online: (yes) => { if (yes) refresh().catch(() => {}) },
        gone: () => setError(new ApiError('not_found')),
      })
    }).catch((e) => { if (!left) setError(e) })
    return () => {
      left = true
      stop()
    }
  }, [api, id, attempt])
  return { agent: agent?.id === id ? agent : undefined, setAgent, error, retry: useCallback(() => setAttempt((n) => n + 1), []) }
}

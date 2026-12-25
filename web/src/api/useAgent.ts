import { useCallback, useEffect, useState } from 'react'
import { useApi } from './context'
import { ApiError, type Agent, type PageNews, type Scan } from './types'

const NEWS = ['status', 'draft_ready', 'conflicts_found', 'pages_changed', 'done']

/** An agent that stays up to date as it moves from stage to stage. */
export function useAgent(id: string) {
  const api = useApi()
  const [agent, setAgent] = useState<Agent>(), [error, setError] = useState<unknown>(), [attempt, setAttempt] = useState(0), [scan, setScan] = useState<Scan>(), [news, setNews] = useState<PageNews>()
  useEffect(() => {
    let left = false, stop = () => {}, soon: ReturnType<typeof setTimeout> | undefined
    const refresh = async () => {
      const now = await api.agent(id)
      if (!left) setAgent(now)
      return now
    }
    setError(undefined)
    setNews(undefined)
    refresh().then((first) => {
      if (left) return
      stop = api.follow(id, first.progress.last_event_id, {
        event: (e) => {
          if (e.type === 'scan') setScan({ file: e.file, done: e.done, total: e.total })
          else if (e.type === 'status' || e.type === 'phase') setScan(undefined)
          if (e.type === 'pages_changed') setNews({ changed: e.changed, gone: e.gone, unreadable: e.unreadable })
          if (NEWS.includes(e.type)) refresh().catch(() => {})
          // Answers come quickly. One look every so often keeps the count close enough.
          else if (e.type === 'question') soon ??= setTimeout(() => { soon = undefined; refresh().catch(() => {}) }, 1500)
        },
        online: (yes) => { if (yes) refresh().catch(() => {}) },
        gone: () => setError(new ApiError('not_found')),
      })
    }).catch((e) => { if (!left) setError(e) })
    return () => {
      left = true
      clearTimeout(soon)
      stop()
    }
  }, [api, id, attempt])
  const refresh = useCallback(async () => setAgent(await api.agent(id)), [api, id])
  return { refresh, scan, news, agent: agent?.id === id ? agent : undefined, setAgent, error, retry: useCallback(() => setAttempt((n) => n + 1), []) }
}

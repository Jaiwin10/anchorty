import { useCallback, useEffect, useReducer, useState } from 'react'
import { useApi } from '../api/context'
import type { Agent, BuildEvent, Results } from '../api/types'
import { emptyBuild, fromAgent, reduceBuild, type BuildState } from './buildState'

type Action = { snapshot: Agent } | { event: BuildEvent }
const step = (s: BuildState, a: Action): BuildState => ('snapshot' in a ? fromAgent(a.snapshot) : reduceBuild(s, a.event))
const EARLY = ['reading', 'checking', 'drafting']

/** A build, live: the state on arrival, then every event since. */
export function useBuild(id: string) {
  const api = useApi()
  const [state, dispatch] = useReducer(step, emptyBuild)
  const [agent, setAgent] = useState<Agent>(), [arrived, setArrived] = useState<'live' | 'midway' | 'finished'>('live')
  const [online, setOnline] = useState(true), [gone, setGone] = useState(false), [error, setError] = useState<unknown>()
  const [results, setResults] = useState<Results>(), [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let left = false, stop = () => {}
    setAgent(undefined)
    setError(undefined)
    setGone(false)
    const refresh = () => api.agent(id).then((a) => { if (!left) setAgent(a) }).catch(() => {})
    api.agent(id).then((a) => {
      if (left) return
      dispatch({ snapshot: a })
      setAgent(a)
      setArrived(a.stage !== 'building' && a.stage !== 'reading' && a.stage !== 'checking' ? 'finished' : !a.progress.draft_ready && EARLY.includes(a.progress.phase ?? 'reading') ? 'live' : 'midway')
      stop = api.follow(id, a.progress.last_event_id, {
        event: (event) => {
          dispatch({ event })
          if (event.type === 'status' || event.type === 'draft_ready') void refresh()
        },
        online: setOnline,
        gone: () => setGone(true),
      })
    }).catch((e) => { if (!left) setError(e) })
    return () => {
      left = true
      stop()
    }
  }, [api, id, attempt])

  const finished = state.stage === 'ready'
  useEffect(() => {
    if (!finished) return setResults(undefined)
    let left = false
    api.results(id).then((r) => { if (!left) setResults(r) }).catch(() => {})
    return () => { left = true }
  }, [api, id, finished])

  /** Continue a build that is paused, stopped or failed. */
  const resume = useCallback(async () => { setAgent(await api.resume(id)) }, [api, id])
  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  return { state, agent, name: agent?.name ?? null, loaded: !!agent, online, gone, error, arrived, results, resume, retry }
}

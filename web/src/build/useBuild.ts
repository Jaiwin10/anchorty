import { useCallback, useEffect, useReducer, useState } from 'react'
import { useApi } from '../api/context'
import type { Agent, BuildEvent, Results } from '../api/types'
import { emptyBuild, fromAgent, reduceBuild, type BuildState } from './buildState'

type Action = { snapshot: Agent } | { retest: Agent } | { replay: BuildEvent[] } | { event: BuildEvent } | { results: Results }
function step(s: BuildState, a: Action): BuildState {
  if ('snapshot' in a) return fromAgent(a.snapshot)
  if ('retest' in a) return { ...emptyBuild, stage: a.retest.stage, reason: a.retest.reason, draftReady: true }
  if ('replay' in a) return a.replay.reduce(reduceBuild, { ...emptyBuild, draftReady: true })
  if ('event' in a) return reduceBuild(s, a.event)
  // The results are the final word. A snapshot can end with the answers of a repair that was thrown away.
  const final = a.results.questions.map(({ case_id, question, passed }) => ({ case_id, question, passed }))
  return { ...s, asked: final, kept: final, total: final.length }
}
/** A replay is over when nothing more has come for this long. */
const QUIET_MS = 1000
const EARLY = ['reading', 'checking', 'drafting']

/** A build, live: the state on arrival, then every event since. */
export function useBuild(id: string) {
  const api = useApi()
  const [state, dispatch] = useReducer(step, emptyBuild)
  const [agent, setAgent] = useState<Agent>(), [arrived, setArrived] = useState<'live' | 'midway' | 'finished'>('live')
  const [online, setOnline] = useState(true), [gone, setGone] = useState(false), [error, setError] = useState<unknown>()
  const [results, setResults] = useState<Results>(), [resultsError, setResultsError] = useState<unknown>(), [fetches, setFetches] = useState(0), [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let left = false, stop = () => {}, quiet: ReturnType<typeof setTimeout> | undefined
    setAgent(undefined)
    setError(undefined)
    setGone(false)
    const refresh = () => api.agent(id).then((a) => { if (!left) setAgent(a) }).catch(() => {})
    api.agent(id).then((a) => {
      if (left) return
      // The snapshot of a retest still carries the answers of the finished build before it. The events tell the two
      // apart, so go through them from the start, and show the outcome rather than the old build flying past.
      const again = !!a.version && a.stage !== 'ready'
      let past: BuildEvent[] | undefined = again ? [] : undefined
      dispatch(again ? { retest: a } : { snapshot: a })
      setAgent(a)
      setArrived(a.stage !== 'building' && a.stage !== 'reading' && a.stage !== 'checking' ? 'finished' : !a.progress.draft_ready && EARLY.includes(a.progress.phase ?? 'reading') ? 'live' : 'midway')
      stop = api.follow(id, again ? 0 : a.progress.last_event_id, {
        event: (event) => {
          if (past) {
            past.push(event)
            clearTimeout(quiet)
            quiet = setTimeout(() => {
              dispatch({ replay: past! })
              past = undefined
              void refresh()
            }, QUIET_MS)
            return
          }
          dispatch({ event })
          if (event.type === 'status' || event.type === 'draft_ready') void refresh()
        },
        online: setOnline,
        gone: () => setGone(true),
      })
    }).catch((e) => { if (!left) setError(e) })
    return () => {
      left = true
      clearTimeout(quiet)
      stop()
    }
  }, [api, id, attempt])

  const finished = state.stage === 'ready'
  useEffect(() => {
    if (!finished) return setResults(undefined)
    let left = false
    setResultsError(undefined)
    api.results(id).then((r) => {
      if (left) return
      dispatch({ results: r })
      setResults(r)
    }).catch((e) => { if (!left) setResultsError(e) })
    return () => { left = true }
  }, [api, id, finished, fetches])

  // The place in line changes without an event to say so.
  const queued = state.stage === 'building' && (agent?.waiting_behind ?? 0) > 0
  useEffect(() => {
    if (!queued) return
    const timer = setInterval(() => api.agent(id).then(setAgent).catch(() => {}), 10_000)
    return () => clearInterval(timer)
  }, [api, id, queued])

  /** Continue a build that is paused, stopped or failed. */
  const resume = useCallback(async () => { setAgent(await api.resume(id)) }, [api, id])
  const retry = useCallback(() => setAttempt((n) => n + 1), [])
  return { state, agent, name: agent?.name ?? null, loaded: !!agent, online, gone, error, arrived, results, resultsError, retryResults: useCallback(() => setFetches((n) => n + 1), []), resume, retry }
}

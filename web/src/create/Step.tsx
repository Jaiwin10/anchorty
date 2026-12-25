import { useEffect, useState } from 'react'
import { useLocation, useNavigate, useParams } from 'react-router'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Agent, Scan } from '../api/types'
import { useAgent } from '../api/useAgent'
import { Button, ButtonLink } from '../ui/Button'
import { scanCaption } from '../build/captions'
import { Angler } from '../ui/Angler'
import { Page } from '../ui/Page'
import { Questions } from './Questions'
import { ReviewForm } from './Review'
import s from './Step.module.css'

export function addressOf(agent: Pick<Agent, 'id' | 'stage' | 'unattended'>): string {
  if (agent.stage === 'collecting') return '/new'
  if (agent.stage === 'reading' && agent.unattended) return `/agents/${agent.id}/build`
  if (agent.stage === 'checking' && agent.unattended) return `/agents/${agent.id}/build`
  if (agent.stage === 'reading' || agent.stage === 'questions') return `/new/${agent.id}/questions`
  if (agent.stage === 'checking' || agent.stage === 'review') return `/new/${agent.id}/review`
  return `/agents/${agent.id}/build`
}

/** Questions and review. Which one shows depends on how far the agent has got, not on the address. */
export function Step() {
  const { id = '' } = useParams(), { pathname } = useLocation(), navigate = useNavigate(), api = useApi()
  const { agent, setAgent, scan, error, retry } = useAgent(id)
  const [buildNext, setBuildNext] = useState(false), [failed, setFailed] = useState<string>()
  const right = agent && addressOf(agent)

  useEffect(() => { if (right && right !== pathname) navigate(right, { replace: true }) }, [right, pathname, navigate])
  // Removing topics makes the server look at the list again. The owner already said "build", so carry on afterwards.
  useEffect(() => {
    if (agent?.stage !== 'review' || !buildNext) return
    let left = false
    api.build(id).then((a) => { if (!left) setAgent(a) }, (e) => {
      if (left) return
      setFailed(sentence(e))
      setBuildNext(false)
    })
    return () => { left = true }
  }, [agent?.stage, buildNext, api, id, setAgent])

  if (error)
    return (
      <Page water="mid" title="New agent">
        <h1>We couldn’t open this agent</h1>
        <p className={s.lead}>{sentence(error)}</p>
        <div className={s.row}><Button onClick={retry}>Try again</Button><ButtonLink kind="quiet" to="/new">Build a new agent</ButtonLink></div>
      </Page>
    )
  if (!agent || agent.stage === 'reading' || agent.stage === 'checking' || buildNext)
    return <Waiting checking={agent?.stage === 'checking' || buildNext} quiet={!agent} scan={scan} />
  if (agent.stage === 'questions') return <Questions id={id} onAnswered={setAgent} />
  if (agent.stage === 'review') return <ReviewForm id={id} problem={failed} onSaved={(a, build) => { setFailed(undefined); setBuildNext(build && a.stage === 'checking'); setAgent(a) }} />
  return <Waiting quiet />
}

function Waiting({ checking = false, quiet = false, scan }: { checking?: boolean; quiet?: boolean; scan?: Scan }) {
  const caption = scan && !checking ? scanCaption(scan) : undefined
  return (
    <Page water={checking ? 'high' : 'mid'} title={checking ? 'Checking your files' : 'Reading your files'}>
      {!quiet && (
        <div className={s.waiting} role="status">
          {scan && !checking ? <Angler scan={scan} /> : <img src="/art/anchor.webp" alt="" width="190" />}
          <h1>{caption?.title ?? (checking ? 'Checking what they can back up' : 'Reading your files')}</h1>
          <p>{caption?.body ?? (checking ? 'Every topic gets looked up, word for word. This takes a minute or two.' : 'This usually takes under a minute. You can close the page and come back.')}</p>
        </div>
      )}
    </Page>
  )
}

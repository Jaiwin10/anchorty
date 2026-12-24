import { useEffect, useMemo, useState } from 'react'
import { Outlet, useLocation, useNavigate, useParams } from 'react-router'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { Agent, Me } from '../api/types'
import { useAgent } from '../api/useAgent'
import { KeyForm } from '../create/PayWith'
import { addressOf } from '../create/Step'
import { Button, ButtonLink } from '../ui/Button'
import { GuestNote } from '../ui/GuestNote'
import { Notice } from '../ui/Notice'
import { Page, type Water } from '../ui/Page'
import { RopeNav } from '../ui/RopeNav'
import { VerdictTag } from '../ui/VerdictTag'
import s from './AgentFrame.module.css'
import type { AgentScreen } from './useAgentScreen'

const SCREENS: Record<string, { label: string; water: Water }> = {
  chat: { label: 'Chat', water: 'deep' }, results: { label: 'Results', water: 'deeper' }, files: { label: 'Files', water: 'deeper' }, versions: { label: 'Versions', water: 'deeper' }, conflicts: { label: 'Conflicts', water: 'deep' },
}

/** Everything around an agent's screens: where you are, who it is, how far it can be trusted. */
export function AgentFrame() {
  const { id = '' } = useParams(), { pathname } = useLocation(), navigate = useNavigate()
  const { agent, refresh, error, retry } = useAgent(id)
  const at = SCREENS[pathname.split('/')[3] ?? ''] ?? SCREENS.chat!
  // Nothing to talk to yet: back to setting it up, or to the build.
  const elsewhere = agent && !agent.version && !agent.can_chat && !agent.example ? addressOf(agent) : undefined
  useEffect(() => { if (elsewhere) navigate(elsewhere, { replace: true }) }, [elsewhere, navigate])
  const screen = useMemo(() => agent && ({ agent, refresh } satisfies AgentScreen), [agent, refresh])

  if (error)
    return (
      <Page water="deep" title="Agent">
        <h1>We couldn’t open this agent</h1>
        <p className={s.lead}>{sentence(error)}</p>
        <div className={s.row}><Button kind="light" onClick={retry}>Try again</Button><ButtonLink kind="quiet" to="/new">Build a new agent</ButtonLink></div>
      </Page>
    )
  if (!agent || elsewhere) return <Page water="deep" title="Agent">{null}</Page>

  const ready = agent.verdict === 'ready' || agent.verdict === 'ready_with_caveats', later = agent.version || agent.example ? undefined : 'After its first test'
  const name = agent.name ?? 'Your agent'
  return (
    <Page water={at.label === 'Results' && ready ? 'floor' : at.water} title={`${name}: ${at.label.toLowerCase()}`} framed>
      <div className={s.frame}>
        <RopeNav label="This agent" knots={[{ to: 'chat', label: 'Chat' }, { to: 'results', label: 'Results', later }, { to: 'files', label: 'Files' }, { to: 'versions', label: 'Versions', later }]} />
        <main className={s.main}>
          <div className={s.who}>
            <img src="/art/octo-cream.webp" alt="" width="62" />
            <p className={s.name}>{name}</p>
            <VerdictTag verdict={agent.verdict} />
          </div>
          {!agent.example && <Standing agent={agent} onStarted={() => navigate(`/agents/${id}/build`)} />}
          <Outlet context={screen} />
          <GuestNote className={s.guest} />
        </main>
      </div>
    </Page>
  )
}

/** One line on whether what you see is what was tested. */
function Standing({ agent, onStarted }: { agent: Agent; onStarted(): void }) {
  const api = useApi()
  const [busy, setBusy] = useState(false), [error, setError] = useState<string>(), [me, setMe] = useState<Me>(), [askKey, setAskKey] = useState(false)
  useEffect(() => { if (askKey) api.me().then(setMe, (e) => setError(sentence(e))) }, [api, askKey])

  async function test() {
    setBusy(true)
    setError(undefined)
    try {
      await api.resume(agent.id)
      onStarted()
    } catch (e) {
      if (codeOf(e) === 'key_needed') setAskKey(true)
      setError(sentence(e))
      setBusy(false)
    }
  }
  const watch = (label: string) => <ButtonLink kind="quiet" to={`/agents/${agent.id}/build`}>{label}</ButtonLink>
  if (!agent.version) {
    const q = agent.progress.questions, moving = agent.stage === 'building'
    return (
      <div className={s.standing}>
        <Notice tone="info" action={watch(moving ? 'Watch the test' : 'See why')}>
          <b>Untested draft.</b> {q ? `${q.done} of ${q.total} test questions answered so far.` : moving && 'Its test hasn’t started yet.'} {!moving && 'Its test has stopped.'}
        </Notice>
      </div>
    )
  }
  if (agent.stage !== 'ready')
    return (
      <div className={s.standing}>
        <Notice tone="info" action={watch(agent.stage === 'building' ? 'Watch the test' : 'See why')}>
          {agent.stage === 'building' ? 'A new version is being tested.' : agent.stage === 'paused' ? 'Testing the new version has paused.' : 'Testing the new version stopped.'} This is still the current one.
        </Notice>
      </div>
    )
  if (!agent.needs_retest) return null
  return (
    <div className={s.standing}>
      <Notice tone="info" action={!askKey && <Button kind="quiet" busy={busy} onClick={() => (agent.pays === 'pool' ? setAskKey(true) : void test())}>Test the changes</Button>}>
        You’ve made changes it hasn’t been tested with.
      </Notice>
      {error && <Notice tone="warn">{error}</Notice>}
      {askKey && me && <KeyForm me={me} provider={agent.provider} onSaved={async (provider) => { await api.payWith(agent.id, provider); await test() }} />}
    </div>
  )
}

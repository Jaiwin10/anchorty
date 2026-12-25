import { useEffect, useMemo, useState } from 'react'
import { Outlet, useLocation, useNavigate, useParams } from 'react-router'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import { ApiError, type Agent, type Me, type PageNews as PageNewsEvent, type Provider, type SourceFile } from '../api/types'
import { useAgent } from '../api/useAgent'
import { shortAddress } from '../create/address'
import { KeyForm, PROVIDERS, usableKey } from '../create/PayWith'
import { addressOf } from '../create/Step'
import { octopusOf } from '../helpers/octopus'
import { Button, ButtonLink } from '../ui/Button'
import { Confirm } from '../ui/Confirm'
import { GuestNote } from '../ui/GuestNote'
import { Notice } from '../ui/Notice'
import { Page, type Water } from '../ui/Page'
import { RopeNav } from '../ui/RopeNav'
import { Sheet } from '../ui/Sheet'
import { GoogleButton } from '../ui/SignIn'
import { VerdictTag } from '../ui/VerdictTag'
import s from './AgentFrame.module.css'
import type { AgentScreen } from './useAgentScreen'

const SCREENS: Record<string, { label: string; water: Water }> = {
  chat: { label: 'Chat', water: 'deep' }, results: { label: 'Results', water: 'deeper' }, files: { label: 'Files', water: 'deeper' }, versions: { label: 'Versions', water: 'deeper' }, share: { label: 'Share', water: 'deeper' }, visitors: { label: 'Visitors', water: 'deeper' }, models: { label: 'AI models', water: 'deeper' }, conflicts: { label: 'Conflicts', water: 'deep' },
}

/** Everything around an agent's screens: where you are, who it is, how far it can be trusted. */
export function AgentFrame() {
  const { id = '' } = useParams(), { pathname } = useLocation(), navigate = useNavigate(), api = useApi()
  const { agent, refresh, news, error, retry } = useAgent(id)
  const [lost, setLost] = useState<Me>() // an agent that isn't found may just mean the session has ended
  useEffect(() => { if (error && codeOf(error) === 'not_found') api.me().then(setLost, () => {}) }, [api, error])
  const at = SCREENS[pathname.split('/')[3] ?? ''] ?? SCREENS.chat!
  // Nothing to talk to yet: back to setting it up, or to the build.
  const elsewhere = agent && !agent.version && !agent.can_chat && !agent.example ? addressOf(agent) : undefined
  useEffect(() => { if (elsewhere) navigate(elsewhere, { replace: true }) }, [elsewhere, navigate])
  const screen = useMemo(() => agent && ({ agent, refresh, news } satisfies AgentScreen), [agent, refresh, news])

  if (error && lost?.user === null && lost.sign_in.google)
    return (
      <Page water="deep" title="Signed out">
        <h1>You’re signed out</h1>
        <p className={s.lead}>Sign in again to get back to your agents.</p>
        <Sheet className={s.again}><GoogleButton /></Sheet>
      </Page>
    )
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
    <Page water={at.label === 'Results' && ready ? 'floor' : at.water} title={`${name}: ${at.label === 'AI models' ? at.label : at.label.toLowerCase()}`} framed>
      <div className={s.frame}>
        <RopeNav label="This agent" knots={[{ to: 'chat', label: 'Chat' }, { to: 'results', label: 'Results', later }, { to: 'files', label: 'Files' }, ...(agent.example ? [] : [{ to: 'versions', label: 'Versions', later }, { to: 'share', label: 'Share', later }, { to: 'visitors', label: 'Visitors', later }])]} />
        <main className={s.main}>
          <div className={s.who}>
            <img src={octopusOf(agent.name, id)} alt="" width="62" />
            <p className={s.name}>{name}</p>
            <VerdictTag verdict={agent.verdict} />
          </div>
          {!agent.example && <Standing agent={agent} news={news} onStarted={() => navigate(`/agents/${id}/build`)} onChanged={refresh} />}
          <Outlet context={screen} />
          <GuestNote className={s.guest} />
        </main>
      </div>
    </Page>
  )
}

/** One line on whether what you see is what was tested. */
function Standing({ agent, news, onStarted, onChanged }: { agent: Agent; news?: PageNewsEvent; onStarted(): void; onChanged(): Promise<void> }) {
  const api = useApi()
  const [busy, setBusy] = useState(false), [error, setError] = useState<string>(), [me, setMe] = useState<Me>(), [askKey, setAskKey] = useState(false), [round, setRound] = useState(0), [dropping, setDropping] = useState(false)
  useEffect(() => { if (askKey) api.me().then((m) => { setMe(m); setError(undefined) }, (e) => setError(sentence(e))) }, [api, askKey, round])

  async function stop() {
    setBusy(true)
    setError(undefined)
    try {
      await api.stop(agent.id)
      await onChanged()
    } catch (e) {
      setError(sentence(e))
    }
    setBusy(false)
  }
  async function payAndTest(provider: Provider) {
    try {
      await api.payWith(agent.id, provider)
    } catch (e) {
      return setError(sentence(e))
    }
    await test()
  }

  async function test() {
    setBusy(true)
    setError(undefined)
    try {
      const { stage } = await api.resume(agent.id)
      if (stage === 'ready') throw new ApiError('busy')
      onStarted()
    } catch (e) {
      if (codeOf(e) === 'key_needed') setAskKey(true)
      setError(codeOf(e) === 'busy' ? 'It’s trying another AI model right now. Test your changes once that’s over, or stop it under AI models.' : sentence(e))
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
  if (agent.stage !== 'ready') {
    const active = agent.stage === 'building' || agent.stage === 'paused'
    return (
      <div className={s.standing}>
        <Notice tone="info" action={
          <span className={s.row}>
            {watch(agent.stage === 'building' ? 'Watch the test' : 'See why')}
            {active ? <Button kind="quiet" busy={busy} onClick={() => void stop()}>Stop it</Button> : <Button kind="quiet" onClick={() => setDropping(true)}>Drop the new version</Button>}
          </span>
        }>
          {agent.stage === 'building' ? 'A new version is being tested.' : agent.stage === 'paused' ? 'Testing the new version has paused.' : 'Testing the new version stopped.'} This is still the current one.
        </Notice>
        {error && <Notice tone="warn">{error}</Notice>}
        {dropping && (
          <Confirm title="Drop the new version?" yes="Drop it" no="Keep it" onClose={() => setDropping(false)} onYes={async () => { await api.restore(agent.id, agent.version!); await onChanged() }}>
            Its files go back to the ones version {agent.version} was tested with. Your corrections and your choices between files stay for the next test.
          </Confirm>
        )}
      </div>
    )
  }
  const held = agent.reason?.code === 'new_version_held_back' ? agent.reason.version : undefined, watched = agent.watch && agent.watch !== 'off'
  if (!held && !agent.needs_retest) return null
  const saved = me && usableKey(me), again = () => (agent.pays === 'pool' ? setAskKey(true) : void test())
  return (
    <div className={s.standing}>
      {held ? (
        <Notice tone="info" action={<span className={s.row}><Button kind="quiet" onClick={() => setDropping(true)}>{`Use version ${held} anyway`}</Button>{!askKey && <Button kind="quiet" busy={busy} onClick={again}>Test again</Button>}</span>}>
          Something it reads on the web has changed, so version {held} was tested. It did worse, so version {agent.version} is still the current one. Another test includes everything you’ve changed since.
        </Notice>
      ) : (
        <Notice tone="info" action={!askKey && <Button kind="quiet" busy={busy} onClick={again}>Test the changes</Button>}>
          {watched ? 'Its web pages or something you changed are new since its last test.' : 'You’ve made changes it hasn’t been tested with.'}
        </Notice>
      )}
      <PageNews agentId={agent.id} news={news} />
      {error && <Notice tone="warn" action={askKey && !me && <Button kind="quiet" onClick={() => setRound(round + 1)}>Try again</Button>}>{error}</Notice>}
      {askKey && me && (
        <>
          <p>A retest runs on your own AI key.</p>
          {saved && <div><Button kind="light" busy={busy} onClick={() => void payAndTest(saved.provider)}>{`Use my ${PROVIDERS[saved.provider]} key ending ${saved.last4}`}</Button></div>}
          <KeyForm me={me} provider={agent.provider} onSaved={payAndTest} />
        </>
      )}
      {held && dropping && (
        <Confirm title={`Use version ${held}?`} yes="Use it" no={`Keep version ${agent.version}`} onClose={() => setDropping(false)} onYes={async () => { await api.restore(agent.id, held); await onChanged() }}>
          It knows the new text of your web pages, but did worse in its test. Files and pages you’ve added, replaced or removed since that test are dropped, and there’s no way to get them back here. You can go back to version {agent.version} under Versions.
        </Confirm>
      )}
    </div>
  )
}

/** Which web pages are new, as long as the news came while someone was here. */
function PageNews({ agentId, news }: { agentId: string; news?: PageNewsEvent }) {
  const api = useApi(), [files, setFiles] = useState<SourceFile[]>()
  useEffect(() => { if (news) api.files(agentId).then(setFiles, () => {}) }, [api, agentId, news])
  if (!news || !files) return null
  const named = (names: string[]) => names.map((n) => files.find((x) => x.name === n)?.url ?? n).map(shortAddress).join(', '), parts: string[] = []
  if (news.changed.length) parts.push(`${named(news.changed)} ${news.changed.length === 1 ? 'has' : 'have'} changed on the web.`)
  if (news.gone.length) parts.push(`${named(news.gone)} ${news.gone.length === 1 ? 'is' : 'are'} gone from the web.`)
  if (news.unreadable?.length) parts.push(`${named(news.unreadable)} couldn’t be read for days.`)
  return parts.length ? <p role="status">{parts.join(' ')}</p> : null
}

import { useCallback, useEffect, useMemo, useRef, useState, type MouseEvent, type PointerEvent } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Conflict } from '../api/types'
import { PROVIDERS } from '../create/PayWith'
import { addressOf } from '../create/Step'
import { SceneView, type SceneHandle } from '../scene/SceneView'
import { Button, ButtonLink } from '../ui/Button'
import { Angler } from '../ui/Angler'
import { GuestNote } from '../ui/GuestNote'
import { Notice } from '../ui/Notice'
import { Page, useTitle } from '../ui/Page'
import { Rope } from '../ui/Rope'
import { Sheet } from '../ui/Sheet'
import { useStill } from '../ui/useStill'
import s from './BuildPage.module.css'
import { fish, FROM, passed } from './buildState'
import { captionFor, whyStopped } from './captions'
import { QuestionCard } from './QuestionCard'
import { ResultPanel } from './ResultPanel'
import { StoppedPanel } from './StoppedPanel'
import { useBuild } from './useBuild'

const STOPS = [{ label: 'Read', from: 0 }, { label: 'Check', from: FROM.checking }, { label: 'Draft', from: FROM.drafting }, { label: 'Test', from: FROM.testing }, { label: 'Repair', from: FROM.repairing }, { label: 'Attack', from: FROM.attacking }]
const STUCK = ['paused', 'stopped', 'failed']

export function BuildPage() {
  const { id = '' } = useParams(), navigate = useNavigate(), api = useApi(), still = useStill()
  const { state, agent, loaded, online, gone, error, arrived, results, resultsError, retryResults, resume, retry } = useBuild(id)
  const [files, setFiles] = useState<string[]>([]), [conflicts, setConflicts] = useState<Conflict[]>([]), [picked, setPicked] = useState<string>(), [skipped, setSkipped] = useState(false), [under, setUnder] = useState(false)
  const scene = useRef<SceneHandle>(null)
  const finished = state.stage === 'ready', stuck = STUCK.includes(state.stage)
  const queued = state.stage === 'building' && !!agent?.waiting_behind && (!state.phase || state.phase === 'reading' || state.phase === 'checking')
  const why = whyStopped(state.reason, state.asked.length, { provider: agent?.provider ? PROVIDERS[agent.provider] : undefined, free: agent?.pays === 'pool' })
  const caption = queued
    ? { title: 'Waiting its turn', body: `${agent!.waiting_behind === 1 ? 'One build is' : `${agent!.waiting_behind} builds are`} ahead of yours. You can close this page and come back.` }
    : captionFor(state, conflicts)
  useTitle(agent?.name ? `${agent.name}: ${finished ? caption.title.toLowerCase() : 'building'}` : 'Building')

  const elsewhere = agent && addressOf({ ...agent, stage: state.stage })
  useEffect(() => { if (elsewhere && elsewhere !== `/agents/${id}/build`) navigate(elsewhere, { replace: true }) }, [elsewhere, id, navigate])
  useEffect(() => { if (loaded && arrived === 'live') api.files(id).then((f) => setFiles(f.map((x) => x.name))).catch(() => {}) }, [api, id, loaded, arrived])
  const disputed = state.conflicts.length > 0 || state.draftReady || !!agent?.version // a page opened later doesn't get the event
  useEffect(() => { if (disputed) api.conflicts(id).then(setConflicts).catch(() => {}) }, [api, id, disputed])

  const undecided = conflicts.find((c) => !c.ruling)
  const school = useMemo(() => fish(state), [state]), asked = school.filter((f) => f.state !== 'waiting')
  const card = school.find((f) => f.key === picked)
  const close = useCallback(() => setPicked(undefined), [])

  if (error || gone)
    return (
      <Page water="deep" title="Building">
        <h1>We couldn’t open this agent</h1>
        <p className={s.lead}>{gone ? 'It was deleted.' : sentence(error)}</p>
        <div className={s.row}>{!gone && <Button kind="light" onClick={retry}>Try again</Button>}<ButtonLink kind="quiet" to="/new">Build a new agent</ButtonLink></div>
      </Page>
    )

  const stop = STOPS.findLastIndex((x) => state.progress >= x.from)
  // Only a mouse or finger lands here. Keyboards use the list, which opens the same cards.
  const tap = (e: MouseEvent) => setPicked(scene.current?.fishAt(e.clientX, e.clientY))
  const hover = (e: PointerEvent<HTMLElement>) => { e.currentTarget.toggleAttribute('data-hot', !!scene.current?.fishAt(e.clientX, e.clientY)) }

  return (
    <div className={`${s.page} ${under ? s.under : ''}`}>
      {loaded && <SceneView ref={scene} startAt={arrived === 'live' ? 'beginning' : 'now'} build={state} files={files} still={still} panel={finished && !!results} picked={picked} onUnder={setUnder} />}
      <div className={s.sea} data-testid="sea" onClick={tap} onPointerMove={hover} />
      <header className={s.top}>
        <Link to="/" className={s.brand}>anchorty</Link>
        <div className={s.row}>
          {!finished && undecided && <ButtonLink kind="quiet" to={`/agents/${id}/conflicts/${encodeURIComponent(undecided.key)}`}>Your files disagree</ButtonLink>}
          {(state.draftReady || !!agent?.version) && !finished && <ButtonLink kind="quiet" to={`/agents/${id}/chat`}>{agent?.version ? 'Chat with the current version' : 'Chat with the draft'}</ButtonLink>}
          {loaded && !finished && !stuck && !still && !skipped && <Button kind="quiet" onClick={() => { scene.current?.jump(); setSkipped(true) }}>Skip the animation</Button>}
        </div>
      </header>
      {loaded && (
        <main className={s.main}>
          <p className="sr-only" role="status" aria-label="Build news">{stuck ? why.title : caption.title}</p>
          {finished ? results ? <ResultPanel id={id} retested={(agent?.version ?? 0) > 1} state={state} results={results} onOpen={setPicked} /> : (
            <Sheet as="section" aria-label="Result" className={s.pending}>
              <h1>{caption.title}</h1>
              {resultsError ? <Notice tone="warn" action={<Button kind="quiet" onClick={retryResults}>Try again</Button>}>{sentence(resultsError)}</Notice> : <p>Fetching the details…</p>}
            </Sheet>
          )
            : stuck && agent ? <StoppedPanel agent={agent} key={state.reason?.code} why={why} onResume={resume} />
            : (
              <div className={s.say}>
                {!online && <Notice tone="warn">Connection lost. Your build is still running.</Notice>}
                <h1 key={caption.title}>{caption.title}</h1>
                <p key={caption.body}>{caption.body}</p>
                <GuestNote className={s.guest} />
              </div>
            )}
          {!finished && !stuck && state.scan && <div className={s.lamp}><Angler scan={state.scan} /></div>}
          {!finished && !stuck && asked.length > 0 && (
            <div className={s.tally}>
              <span className={s.number} aria-hidden="true">{passed(state)}</span>
              <p>{`${passed(state)} of ${asked.length} passed${asked.length < state.total ? ` so far, out of ${state.total}` : ''}`}</p>
              <details>
                <summary>Questions so far</summary>
                <ul aria-label="Test questions" className={`${s.list} felt`}>
                  {asked.map((f) => (
                    <li key={f.key}>
                      <button type="button" aria-label={`${f.state === 'passed' ? 'Passed' : 'Failed'}: ${f.question}`} onClick={() => setPicked(f.key)}>
                        <img src={`/art/fish-${f.state === 'passed' ? 'pass' : 'fail'}.webp`} alt="" width="34" /><span>{f.question}</span>
                      </button>
                    </li>
                  ))}
                </ul>
              </details>
            </div>
          )}
          {!finished && <div className={s.line}><Rope onDark label="Build progress" progress={state.progress} current={stop} stops={STOPS} /></div>}
        </main>
      )}
      {card && <QuestionCard key={card.key} fish={card} tested={results?.questions.find((q) => q.case_id === card.key)} onClose={close} />}
    </div>
  )
}

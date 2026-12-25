import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import { ApiError, type Me, type Results, type TestedQuestion, type Trial, type TrialResult, type Trials } from '../api/types'
import { useMe } from '../api/useMe'
import { TYPES } from '../build/TypeBars'
import { OwnKey } from '../create/OwnKey'
import { PROVIDERS } from '../create/PayWith'
import { octopusOf } from '../helpers/octopus'
import { Button, ButtonLink } from '../ui/Button'
import { Confirm } from '../ui/Confirm'
import { Field } from '../ui/Field'
import { Notice } from '../ui/Notice'
import { Sheet } from '../ui/Sheet'
import { Wave } from '../ui/Wave'
import s from './Models.module.css'
import { useAgentScreen } from './useAgentScreen'

const MOST_LISTED = 40, MOST_DIVING = 6, LOOK_AGAIN_MS = 10_000
const SUITS = ['peach', 'sky', 'lilac', 'cream']
type Done = TrialResult & { better: string[]; worse: string[] }
const count = (types: Results['by_type']) => Object.values(types).reduce((sum, t) => ({ passed: sum.passed + t.passed, total: sum.total + t.total }), { passed: 0, total: 0 })
const resultOf = (t: Trial): Done | undefined => (t.status === 'done' && t.result && 'by_type' in t.result ? t.result : undefined)

/** A model's name with whoever makes it in small print. */
function Name({ model }: { model: string }) {
  const at = model.lastIndexOf('/') + 1
  return <>{at > 0 && <small>{model.slice(0, at)}</small>}<span>{model.slice(at)}</span></>
}

/** The agent's own test, taken by other AI models. The better one does, the deeper it dives. */
export function Models() {
  const api = useApi(), { agent, refresh } = useAgentScreen(), id = agent.id, { me } = useMe()
  const [all, setAll] = useState<Trials>(), [error, setError] = useState<string>(), [news, setNews] = useState<Record<number, { done: number; total: number }>>({}), [choosing, setChoosing] = useState<Trial>(), [stopping, setStopping] = useState(false), [picked, setPicked] = useState<number>()
  const load = useCallback(() => {
    setError(undefined)
    return api.trials(id).then(setAll, (e) => setError(sentence(e)))
  }, [api, id])
  useEffect(() => { if (agent.version && !agent.example) void load() }, [load, agent.version, agent.example])
  // One that waited while the agent was tested anew never gets its turn.
  const live = (t: Trial) => t.status === 'running' || (t.status === 'waiting' && !!t.current_version && agent.stage === 'ready')
  const running = all?.trials.find(live), from = agent.progress.last_event_id
  useEffect(() => {
    if (!running) return setStopping(false)
    const stop = api.follow(id, from, {
      event: (e) => {
        if (e.type !== 'trial') return
        setNews((now) => ({ ...now, [e.trial_id]: { done: e.done, total: e.total } }))
        if (e.status === 'running') return
        setPicked(undefined) // so the one that has just come up is shown
        void load()
      },
      online() {}, gone() {},
    })
    const timer = setInterval(() => void load(), LOOK_AGAIN_MS) // in case a piece of news got lost
    return () => {
      stop()
      clearInterval(timer)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- `from` only says where to start
  }, [api, id, load, running?.id])

  if (!agent.version || agent.example) return <div className={s.early}><h1>Not here yet</h1><p>{agent.example ? 'You can try other AI models on agents you build yourself.' : 'You can try other AI models once its first test is finished.'}</p></div>
  if (error && !all) return <Notice tone="warn" action={<Button kind="quiet" onClick={() => void load()}>Try again</Button>}>{error}</Notice>
  if (!all || !me) return null

  const now = all.current, right = now && count(now.by_type)
  // Only answers to the same questions can hang side by side, and of each model only its last try.
  const diving = all.trials.filter((t, i) => t.current_version && (live(t) || resultOf(t)) && all.trials.findIndex((o) => o.model === t.model && o.current_version && (live(o) || resultOf(o))) === i).slice(0, MOST_DIVING - 1)
  const others = all.trials.filter((t) => !diving.includes(t)), shown = diving.find((t) => t.id === picked && resultOf(t)) ?? diving.find(resultOf)
  const inUse = now?.model ?? 'Its current model', isChosen = (t: Trial) => agent.model === t.model && now?.model !== t.model

  async function stay(model: string) {
    setError(undefined)
    try {
      await api.switchModel(id, model)
      await refresh().catch(() => {})
    } catch (e) {
      setError(sentence(e))
    }
  }
  async function stop() {
    setStopping(true)
    try {
      await api.stop(id)
      await load()
    } catch (e) {
      setError(sentence(e))
      setStopping(false)
    }
  }
  return (
    <div className={s.page}>
      <div className={s.tank}>
        <div className={s.sky}>
          <img src="/art/low.jpg" alt="" className={s.view} />
          <div className={s.head}>
            <div>
              <h1>Try another AI model</h1>
              <p>It gets the same {right ? `${right.total} ` : ''}test questions. The more it answers right, the deeper it dives. People keep talking to the current version meanwhile.</p>
            </div>
            {agent.pays !== 'own' ? <Sheet stitched className={s.start}><p>Trying a model runs on your own AI key.</p><OwnKey agent={agent} me={me} onDone={refresh} /></Sheet>
              : running ? null
              : agent.stage === 'ready' ? <Start me={me} current={now?.model} onStarted={load} />
              : <Sheet className={s.start}><p>You can try a model once the current test is over.</p></Sheet>}
          </div>
          <Wave kind="mid" className={s.mid} />
        </div>
        <Wave kind="near" className={s.near} />
        <div className={s.deep}>
          {right && <p className={s.mark} style={{ '--at': 1 } as object}>All {right.total} right</p>}
          {right && right.total > 3 && <p className={`${s.mark} ${s.half}`} style={{ '--at': 0.5 } as object}>Half of them</p>}
          <ul aria-label="AI models tried" className={s.divers}>
            {now && right && (
              <li aria-label={inUse} style={{ '--hang': right.passed / right.total } as object}>
                <div className={s.water} aria-hidden="true"><i /><img src={octopusOf(agent.name, id)} alt="" width="132" className={s.own} /></div>
                <div className={s.sand}>
                  <p className={s.tag}>In use</p>
                  <h2><Name model={inUse} /></h2>
                  <p className={s.score}>{right.passed} of {right.total}</p>
                </div>
              </li>
            )}
            {diving.map((t) => {
              const r = resultOf(t), mine = r && count(r.by_type), more = mine && right ? mine.passed - right.passed : 0, at = news[t.id]
              return (
                <li key={t.id} aria-label={t.model} data-state={r ? 'done' : 'going'} data-picked={(r && t === shown) || undefined} style={{ '--hang': mine ? mine.passed / mine.total : 0.03 } as object}>
                  <div className={s.water} aria-hidden="true"><i /><img src={`/art/diver-${SUITS[t.id % SUITS.length]}.webp`} alt="" width="132" />{!r && <span className={s.breath}><b /><b /><b /></span>}</div>
                  <div className={s.sand}>
                    {isChosen(t) && <p className={s.tag}>Chosen for the next test</p>}
                    <h2>{r ? <button type="button" aria-pressed={t === shown} onClick={() => setPicked(t.id)}><Name model={t.model} /></button> : <Name model={t.model} />}</h2>
                    {mine ? (
                      <>
                        <p className={s.score}>{mine.passed} of {mine.total}</p>
                        <p className={more > 0 ? s.better : more < 0 ? s.worse : s.same}>{more > 0 ? `${more} more than now` : more < 0 ? `${-more} fewer than now` : 'As many as now'}</p>
                      </>
                    ) : (
                      <>
                        <p role="status">{at ? `${at.done} of ${at.total} questions answered` : t.status === 'waiting' ? 'Waiting to start.' : 'Answering the test questions.'}</p>
                        {at && <progress value={at.done} max={at.total} aria-label={`Test of ${t.model}`} />}
                        <Button kind="quiet" busy={stopping} onClick={() => void stop()}>Stop it</Button>
                      </>
                    )}
                  </div>
                </li>
              )
            })}
            {!diving.length && (
              <li className={s.nobody} aria-hidden="true">
                <div className={s.water}><i /><img src="/art/diver-sky.webp" alt="" width="132" /></div>
                <div className={s.sand}><p>Whichever you pick goes down here.</p></div>
              </li>
            )}
          </ul>
        </div>
      </div>
      {error && <Notice tone="warn">{error}</Notice>}
      {shown && now && (
        <SideBySide trial={shown} now={now} name={inUse}>
          {isChosen(shown) ? (
            <>
              <p>It takes over once you’ve tested the change.</p>
              {['ready', 'stopped', 'failed'].includes(agent.stage) && !running && <Button kind="quiet" onClick={() => void stay(now.model ?? '')}>{`Stay with ${now.model ?? 'the current model'}`}</Button>}
            </>
          )
            : now.model !== shown.model && agent.pays === 'own' && ['ready', 'stopped', 'failed'].includes(agent.stage) && !running && (
              <>
                <Button kind="light" onClick={() => setChoosing(shown)}>{`Switch to ${shown.model}`}</Button>
                <p>Nothing changes for people until you’ve tested it.</p>
              </>
            )}
        </SideBySide>
      )}
      {others.length > 0 && (
        <section className={s.others}>
          <h2>Other tries</h2>
          <ul aria-label="Other tries">
            {others.map((t) => {
              const r = resultOf(t), mine = r && count(r.by_type)
              return (
                <li key={t.id}>
                  <b>{t.model}</b>
                  <span>
                    {mine ? t.current_version ? `${mine.passed} of ${mine.total}.` : `${mine.passed} of ${mine.total} on an earlier version, with other questions. Try it again to compare.`
                      : live(t) ? 'Still running, for an earlier version.' : ['stopped', 'waiting'].includes(t.status) ? 'Stopped before it was finished.' : `It didn’t finish. ${sentence(new ApiError(t.result && 'code' in t.result ? t.result.code : 'unknown'))}`}
                  </span>
                  {live(t) && <div><Button kind="quiet" busy={stopping} onClick={() => void stop()}>Stop it</Button></div>}
                </li>
              )
            })}
          </ul>
        </section>
      )}
      {choosing && (
        <Confirm title={`Switch to ${choosing.model}?`} yes="Switch" no="Keep the current model" onClose={() => setChoosing(undefined)} onYes={async () => { await api.switchModel(id, choosing.model); await refresh().catch(() => {}) }}>
          People keep talking to the current version until you test the change. You can start that test right afterwards.
        </Confirm>
      )}
    </div>
  )
}

/** One fish for every question, as on the results. */
const Fish = ({ passed, total }: { passed: number; total: number }) => <span className={s.fish} aria-hidden="true">{Array.from({ length: total }, (_, i) => <img key={i} src={`/art/fish-${i < passed ? 'pass' : 'fail'}.webp`} alt="" width="26" />)}</span>

/** Two models on the same questions, row by row. */
function SideBySide({ trial, now, name, children }: { trial: Trial; now: TrialResult; name: string; children: React.ReactNode }) {
  const r = resultOf(trial)!, lower = (a: number | null, b: number | null) => a !== null && b !== null && a < b
  const kinds = (Object.keys(TYPES) as TestedQuestion['type'][]).filter((t) => now.by_type[t] && r.by_type[t])
  const seconds = (n: number | null) => (n === null ? 'Not measured' : n.toFixed(1))
  // The roles are spelled out because on a phone the table is laid out as blocks, which would take them away.
  return (
    <section aria-label={`${trial.model} next to ${name}`} className={`${s.side} felt`}>
      <h2>Side by side</h2>
      <table role="table">
        <thead role="rowgroup"><tr role="row"><td role="cell" /><th role="columnheader" scope="col"><Name model={name} /></th><th role="columnheader" scope="col"><Name model={trial.model} /></th></tr></thead>
        <tbody role="rowgroup">
          {kinds.map((t) => {
            const a = now.by_type[t]!, b = r.by_type[t]!
            return (
              <tr role="row" key={t}>
                <th role="rowheader" scope="row">{TYPES[t]}</th>
                <td role="cell" data-best={a.passed > b.passed || undefined}><Fish {...a} /><span>{a.passed} of {a.total}</span></td>
                <td role="cell" data-best={b.passed > a.passed || undefined}><Fish {...b} /><span>{b.passed} of {b.total}</span></td>
              </tr>
            )
          })}
          <tr role="row"><th role="rowheader" scope="row">Seconds an answer</th><td role="cell" data-best={lower(now.seconds_per_answer, r.seconds_per_answer) || undefined}><b>{seconds(now.seconds_per_answer)}</b></td><td role="cell" data-best={lower(r.seconds_per_answer, now.seconds_per_answer) || undefined}><b>{seconds(r.seconds_per_answer)}</b></td></tr>
          <tr role="row"><th role="rowheader" scope="row">Tokens an answer</th><td role="cell" data-best={now.tokens_per_answer < r.tokens_per_answer || undefined}><b>{now.tokens_per_answer.toLocaleString('en')}</b></td><td role="cell" data-best={r.tokens_per_answer < now.tokens_per_answer || undefined}><b>{r.tokens_per_answer.toLocaleString('en')}</b></td></tr>
        </tbody>
      </table>
      {(r.better.length > 0 || r.worse.length > 0) && (
        <div className={s.differences}>
          {r.better.length > 0 && <div><h3>Only {trial.model} gets these right</h3><ul>{r.better.map((q) => <li key={q}>{q}</li>)}</ul></div>}
          {r.worse.length > 0 && <div><h3>Only {name} gets these right</h3><ul>{r.worse.map((q) => <li key={q}>{q}</li>)}</ul></div>}
        </div>
      )}
      <div className={s.row}>{children}</div>
    </section>
  )
}

function Start({ me, current, onStarted }: { me: Me; current?: string | null; onStarted(): Promise<void> }) {
  const api = useApi(), { agent } = useAgentScreen(), provider = agent.provider
  const [models, setModels] = useState<string[]>(), [picked, setPicked] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState<{ code: string; text: string }>(), [round, setRound] = useState(0)
  useEffect(() => {
    if (!provider) return
    setError(undefined)
    api.models(provider).then(setModels, (e) => setError({ code: codeOf(e), text: codeOf(e) === 'not_found' ? sentence(new ApiError('key_needed')) : sentence(e) }))
  }, [api, provider, round, me])
  const others = useMemo(() => models?.filter((m) => m !== current) ?? [], [models, current]), can = others.includes(picked.trim())
  async function start(e: FormEvent) {
    e.preventDefault()
    if (busy || !can) return
    setBusy(true)
    setError(undefined)
    try {
      await api.startTrial(agent.id, picked.trim())
      setPicked('')
      await onStarted()
    } catch (err) {
      setError({ code: codeOf(err), text: sentence(err) })
    }
    setBusy(false)
  }
  return (
    <Sheet as="section" stitched className={s.start} aria-label="Pick a model">
      {models && (
        <form onSubmit={start}>
          {others.length > MOST_LISTED ? (
            <>
              <Field label="AI model" list="models" autoCapitalize="none" autoCorrect="off" spellCheck={false} hint={`${others.length.toLocaleString('en')} to choose from. Start typing.`} value={picked} onChange={(e) => setPicked(e.target.value)} />
              <datalist id="models">{others.map((m) => <option key={m} value={m} />)}</datalist>
            </>
          ) : (
            <div className={s.pick}>
              <label htmlFor="model">AI model</label>
              <select id="model" value={picked} onChange={(e) => setPicked(e.target.value)}><option value="">Pick one</option>{others.map((m) => <option key={m}>{m}</option>)}</select>
            </div>
          )}
          <Button type="submit" busy={busy} disabled={!can}>Try it</Button>
        </form>
      )}
      <p>This uses about as much as one round of its test, on your {provider ? PROVIDERS[provider] : 'AI'} key.</p>
      {error && <Notice tone="warn" action={error.code === 'not_found' || error.code === 'key_needed' ? <ButtonLink kind="quiet" to="/account">Go to your keys</ButtonLink> : !models && <Button kind="quiet" onClick={() => setRound(round + 1)}>Try again</Button>}>{error.text}</Notice>}
    </Sheet>
  )
}

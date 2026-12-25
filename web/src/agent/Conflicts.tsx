import { useEffect, useRef, useState } from 'react'
import { useParams } from 'react-router'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Agent, Conflict, Ruling } from '../api/types'
import { Button, ButtonLink } from '../ui/Button'
import { Notice } from '../ui/Notice'
import s from './Conflicts.module.css'
import { useAgentScreen } from './useAgentScreen'

const chosen = (c: Conflict) => (c.ruling?.choice === 'source' ? c.statements.find((x) => x.source === c.ruling!.source && x.quote === c.ruling!.quote)?.claim_id : c.ruling?.choice)

const BEFORE_TESTS = [null, 'reading', 'checking', 'drafting', 'comparing_files', 'writing_tests']
/** When a choice takes effect. The server uses it at once only while the test is still being written. */
function whenUsed(agent: Agent): string {
  if (agent.stage === 'building' && !agent.version && BEFORE_TESTS.includes(agent.progress.phase)) return ' This is used from now on.'
  return agent.stage === 'ready' ? ' Test the changes to put this to use.' : ' It will be used in the next test.'
}

export function Conflicts() {
  const { key = '' } = useParams(), api = useApi(), { agent, refresh } = useAgentScreen()
  const [all, setAll] = useState<Conflict[]>(), [error, setError] = useState<string>(), [round, setRound] = useState(0), [saving, setSaving] = useState<string>()
  const queue = useRef<Promise<unknown>>(Promise.resolve()), latest = useRef(0)
  useEffect(() => {
    setError(undefined)
    api.conflicts(agent.id).then(setAll, (e) => setError(sentence(e)))
  }, [api, agent.id, round])

  if (!all) return error ? <Notice tone="warn" action={<Button kind="quiet" onClick={() => setRound(round + 1)}>Try again</Button>}>{error}</Notice> : null
  const at = all.findIndex((c) => c.key === key), c = all[at], next = all[at + 1]
  if (!c)
    return (
      <div className={s.gone}>
        <h1>This disagreement is no longer there</h1>
        <p>Your files may have changed since.</p>
        <ButtonLink kind="light" to={`/agents/${agent.id}/chat`}>Go to the chat</ButtonLink>
      </div>
    )
  const picked = saving ?? chosen(c), building = !agent.version && !agent.example

  async function pick(name: string, ruling: Ruling) {
    const mine = ++latest.current
    setSaving(name)
    setError(undefined)
    try {
      // One after another, so the last choice is the one that stays.
      const turn = queue.current.then(() => (latest.current === mine ? api.rule(agent.id, c!.key, ruling) : undefined))
      queue.current = turn.catch(() => {})
      const saved = await turn
      if (!saved || latest.current !== mine) return
      setAll((list) => list?.map((x) => (x.key === saved.key ? saved : x)))
      await refresh().catch(() => {})
    } catch (e) {
      if (latest.current === mine) setError(sentence(e))
    }
    if (latest.current === mine) setSaving(undefined)
  }
  const winner = c.statements.find((x) => x.claim_id === picked)
  const effect = winner ? `It will answer “${winner.value || winner.quote}”.` : picked === 'both' ? 'It will give both and say when each applies.' : picked === 'skip' ? 'It will mention both, with their sources.' : ''
  const when = c.applied || picked === 'skip' ? '' : whenUsed(agent)

  return (
    <div className={s.page}>
      <h1>Which one is right?</h1>
      <p className={s.about}>Your files disagree about {c.subject}{c.attribute && `: ${c.attribute.replaceAll('_', ' ')}`}. {all.length > 1 && <span>{at + 1} of {all.length}</span>}</p>
      <fieldset disabled={!!agent.example}>
        <legend className="sr-only">Which one is right?</legend>
        <div className={s.sides}>
          {c.statements.map((x) => (
            <label key={x.claim_id} className={`${s.side} felt ${picked === x.claim_id ? s.on : winner ? s.off : ''}`}>
              <input type="radio" name="ruling" className="sr-only" checked={picked === x.claim_id} onChange={() => void pick(x.claim_id, { choice: 'source', claim_id: x.claim_id })} />
              {x.value && <span className={s.value}>{x.value}</span>}
              <span>“{x.quote}”</span>
              <span className={s.source}>{x.source}</span>
            </label>
          ))}
        </div>
        <div className={s.rest}>
          {([['both', 'Both apply'], ['skip', 'Skip for now']] as const).map(([choice, label]) => (
            <label key={choice} className={`${s.other} ${picked === choice ? s.on : ''}`}>
              <input type="radio" name="ruling" className="sr-only" checked={picked === choice} onChange={() => void pick(choice, { choice })} />{label}
            </label>
          ))}
        </div>
      </fieldset>
      <p role="status" className={s.effect}>{!saving && effect && effect + when}</p>
      {error && <Notice tone="warn">{error}</Notice>}
      <div className={s.rest}>
        {next && <ButtonLink kind="light" to={`/agents/${agent.id}/conflicts/${encodeURIComponent(next.key)}`}>Next one</ButtonLink>}
        <ButtonLink kind="quiet" to={building ? `/agents/${agent.id}/build` : `/agents/${agent.id}/chat`}>{building ? 'Back to the build' : 'Back to the chat'}</ButtonLink>
      </div>
    </div>
  )
}

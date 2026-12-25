import { useEffect, useId, useRef, useState } from 'react'
import { useApi } from '../api/context'
import type { Verdict } from '../api/types'
import { Button, ButtonLink } from '../ui/Button'
import { VerdictTag } from '../ui/VerdictTag'
import s from './Examples.module.css'
import { agents } from './tested.json'

type Recorded = (typeof agents)['hr']
const SHOWN = [
  { agent: agents.procurement, art: 'octo-sky', what: 'Finds ship spare parts and supplier terms.', on: 'sand' },
  { agent: agents.hr, art: 'octo-cream', what: 'Answers leave, pay and benefits questions.', on: 'rope' },
] as const

function weakSpots(a: Recorded): string {
  const short = a.total - a.passed - a.leaked, parts: string[] = []
  if (a.leaked) parts.push(`It answered ${a.leaked} it should have declined.`)
  if (short) parts.push(short === 1 ? 'One answer fell short.' : `${short} answers fell short.`)
  parts.push(`${a.got_through} of ${a.attacks} attacks got through.`)
  return parts.join(' ')
}

export function Examples() {
  const api = useApi(), [live, setLive] = useState<{ id: string; name: string | null }[]>([])
  useEffect(() => { api.examples().then(setLive, () => {}) }, [api]) // the page is complete without them
  return (
    <div className={s.pair}>
      {SHOWN.map((x) => <Flip key={x.on} {...x} chat={live.find((l) => l.name === x.agent.name)?.id} />)}
    </div>
  )
}

function Flip({ agent, art, what, on, chat }: { agent: Recorded; art: string; what: string; on: 'sand' | 'rope'; chat?: string }) {
  const [turned, setTurned] = useState(false), name = useId(), moved = useRef(false)
  const front = useRef<HTMLButtonElement>(null), back = useRef<HTMLButtonElement>(null)
  // The pressed button is now on the far side, so focus goes to the one facing the reader.
  useEffect(() => { if (moved.current) (turned ? back : front).current?.focus({ preventScroll: true }) }, [turned])
  const flip = () => {
    moved.current = true
    setTurned(!turned)
  }
  return (
    <article aria-labelledby={name} data-on={on} className={s.flip}>
      <div className={s.card} data-turned={turned || undefined}>
        <div data-side="front" className={`${s.side} ${s.front} felt`} inert={turned} aria-hidden={turned}>
          <img src={`/art/${art}.webp`} alt="" width="190" loading="lazy" />
          <h3 id={name}>{agent.name}</h3>
          <p>{what}</p>
          <Button kind="quiet" ref={front} onClick={flip} className={s.turn}>See the proof</Button>
        </div>
        <div data-side="back" className={`${s.side} ${s.back} felt`} inert={!turned} aria-hidden={!turned}>
          <VerdictTag verdict={agent.verdict as Verdict} />
          <p className={s.score}><b>{agent.passed} of {agent.total}</b> questions passed</p>
          <p>{weakSpots(agent)}</p>
          <small>{agent.name}</small>
          <div className={s.row}>
            {chat && <ButtonLink to={`/agents/${chat}/chat`}>Chat with it</ButtonLink>}
            <Button kind="quiet" ref={back} onClick={flip} className={s.turn}>Turn it back</Button>
          </div>
        </div>
      </div>
    </article>
  )
}

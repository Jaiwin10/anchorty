import { useCallback, useEffect, useState } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Version } from '../api/types'
import { Button } from '../ui/Button'
import { Confirm } from '../ui/Confirm'
import { Notice } from '../ui/Notice'
import { VerdictTag } from '../ui/VerdictTag'
import { Changes } from './Changes'
import { useAgentScreen } from './useAgentScreen'
import s from './Versions.module.css'

const MOST_HANGING = 6, MOST_WITH_SEAS = 8
/** How deep a version hangs, 0 to 1. Only a ready one touches the bottom. */
export function hang(v: Version): number {
  if (v.verdict === 'ready' || v.verdict === 'ready_with_caveats') return 1
  return 0.12 + 0.72 * Math.min(1, Math.max(0, v.score))
}

export function Versions() {
  const api = useApi(), { agent, refresh } = useAgentScreen(), id = agent.id
  const [all, setAll] = useState<Version[]>(), [error, setError] = useState<string>(), [back, setBack] = useState<Version>(), [compare, setCompare] = useState<Version>()
  const load = useCallback(() => {
    setError(undefined)
    return api.versions(id).then(setAll, (e) => setError(sentence(e)))
  }, [api, id])
  useEffect(() => { void load() }, [load, agent.version])

  if (error) return <Notice tone="warn" action={<Button kind="quiet" onClick={() => void load()}>Try again</Button>}>{error}</Notice>
  if (!all) return null
  if (!all.length) return <div className={s.page}><h1>No versions yet</h1><p className={s.lead}>Its first version is kept here once its test is finished.</p></div>
  const current = all.find((v) => v.current), sets = [...new Set(all.map((v) => v.test_set))], movable = !agent.example && ['ready', 'stopped', 'failed'].includes(agent.stage)

  return (
    <div className={s.page}>
      <h1>{all.length === 1 ? 'Its first version' : 'How deep it got'}</h1>
      <p className={s.lead}>Deeper is better, and only a version that’s ready touches the bottom.</p>
      {sets.map((set, i) => {
        const mine = all.filter((v) => v.test_set === set), hanging = mine.length <= MOST_HANGING && all.length <= MOST_WITH_SEAS
        return (
          <div key={set}>
            {i > 0 && (sets.length === 2 || i === 1) && <p className={s.apart}>{sets.length === 2 ? 'These' : 'Each group below'} {sets.length === 2 ? 'were' : 'was'} tested on different questions, so their scores can’t be compared.</p>}
            <ul aria-label={`Tested on question set ${set}`} data-look={hanging ? 'hanging' : 'list'} className={hanging ? s.sea : `${s.list} felt`}>
              {mine.map((v) => (
                <li key={v.version} style={hanging ? { '--hang': hang(v) } as object : undefined}>
                  {hanging && <><i className={s.rope} aria-hidden="true" /><img src={`/art/octo-${v.current ? 'cream' : 'sky'}.webp`} alt="" width="120" /></>}
                  <div className={s.what}>
                    <h2>Version {v.version}</h2>
                    <p className={s.tags}>{v.current && <span className={s.current}>In use</span>}<VerdictTag verdict={v.verdict} /></p>
                    <p>{Math.round(v.score * 100)} out of 100, {new Date(v.created_at * 1000).toLocaleDateString('en', { day: 'numeric', month: 'short' })}</p>
                  </div>
                  {!v.current && (
                    <div className={s.tools}>
                      {movable && <Button kind="quiet" aria-label={`Go back to version ${v.version}`} onClick={() => setBack(v)}>Go back</Button>}
                      {current?.test_set === set && <Button kind="quiet" aria-label={`Compare version ${v.version} with the current one`} onClick={() => setCompare(v)}>Compare</Button>}
                    </div>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )
      })}
      {compare && current && <Changes id={id} version={current.version} since={compare.version} takeFocus title={`From version ${compare.version} to version ${current.version}`} />}
      {back && (
        <Confirm title={`Go back to version ${back.version}?`} yes="Go back" no="Keep the current one" onClose={() => setBack(undefined)} onYes={async () => { await api.restore(id, back.version); setCompare(undefined); await Promise.all([load(), refresh().catch(() => {})]) }}>
          Its files come back too. Changes you haven’t tested are dropped.
        </Confirm>
      )}
    </div>
  )
}

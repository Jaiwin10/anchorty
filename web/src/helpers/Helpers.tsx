import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { AgentCard, Stage } from '../api/types'
import { useMe } from '../api/useMe'
import { clearDraft, loadDraft, saveDraft } from '../create/draftStore'
import { addressOf } from '../create/Step'
import { Button, ButtonLink } from '../ui/Button'
import { Confirm } from '../ui/Confirm'
import { Field } from '../ui/Field'
import { GuestNote } from '../ui/GuestNote'
import { Notice } from '../ui/Notice'
import { Page } from '../ui/Page'
import { VerdictTag } from '../ui/VerdictTag'
import s from './Helpers.module.css'
import { octopusOf } from './octopus'

const MOST_HANGING = 8, LOOK_AGAIN_MS = 5000
const MOVING: Stage[] = ['reading', 'checking', 'building']
const BEFORE: Partial<Record<Stage, number>> = { collecting: 0, reading: 0.06, questions: 0.12, checking: 0.18, review: 0.24, stopped: 0.34, failed: 0.34, paused: 0.42, building: 0.42 }

/** How far down one hangs, 0 to 1. Only a ready one touches the bottom. */
export function depthOf(a: AgentCard): number {
  if (!a.version) return BEFORE[a.stage] ?? 0
  return a.verdict === 'ready' || a.verdict === 'ready_with_caveats' ? 1 : 0.5 + 0.34 * Math.min(1, Math.max(0, a.score ?? 0))
}
const NEW: Record<Stage, string> = {
  collecting: 'Not started yet', reading: 'Reading your files', questions: 'Has questions for you', checking: 'Checking what it can answer', review: 'Waiting for your review',
  building: 'Being built and tested', paused: 'Paused', stopped: 'Stopped before it was finished', failed: 'Something went wrong while building', ready: 'Finished',
}
const AGAIN: Partial<Record<Stage, string>> = { building: 'A new version is being tested', paused: 'Testing a new version is paused', stopped: 'Testing a new version stopped', failed: 'Testing a new version failed' }
export function statusOf(a: AgentCard): string {
  if (!a.version) return NEW[a.stage]
  return AGAIN[a.stage] ?? (a.score === null ? 'Tested' : `Scored ${Math.round(a.score * 100)} out of 100`)
}
const nameOf = (a: AgentCard) => a.name ?? (a.brief.length > 60 ? `${a.brief.slice(0, 57)}…` : a.brief)

export function Helpers() {
  const api = useApi(), { me } = useMe()
  const [all, setAll] = useState<AgentCard[]>(), [error, setError] = useState<string>(), [find, setFind] = useState(''), [deleting, setDeleting] = useState<AgentCard>()
  const title = useRef<HTMLHeadingElement>(null), deletions = useRef(0)
  /** A list asked for before something was deleted would bring it back. */
  const look = useCallback(() => {
    const before = deletions.current
    return api.agents().then((found) => { if (deletions.current === before) setAll(found) })
  }, [api])
  const load = useCallback(() => {
    setError(undefined)
    return look().catch((e) => setError(sentence(e)))
  }, [look])
  useEffect(() => { void load() }, [load])
  const moving = all?.some((a) => MOVING.includes(a.stage))
  useEffect(() => {
    if (!moving) return
    const timer = setInterval(() => { if (!document.hidden) look().catch(() => {}) }, LOOK_AGAIN_MS)
    return () => clearInterval(timer)
  }, [look, moving])

  const hanging = !!all && all.length <= MOST_HANGING, words = hanging ? '' : find.trim().toLowerCase()
  const shown = all?.filter((a) => !words || `${a.name ?? ''} ${a.brief}`.toLowerCase().includes(words)) ?? []
  /** One that was never started goes on where descriptions are written. */
  function open(a: AgentCard) {
    if (a.stage !== 'collecting') return
    const old = loadDraft()
    // Words that belong to no agent yet wait on the home page.
    if (!old.id && old.description.trim()) try { sessionStorage.setItem('anchorty-idea', JSON.stringify(old.description)) } catch { /* nothing to be done */ }
    clearDraft()
    saveDraft({ id: a.id, description: a.brief, provider: a.pays === 'own' && a.provider ? a.provider : undefined })
  }
  return (
    <Page water="deeper" title="Your helpers">
      <div className={s.head}>
        <h1 ref={title} tabIndex={-1}>{all?.length === 0 ? 'No helpers yet' : 'Your helpers'}</h1>
        {!!all?.length && <ButtonLink kind="light" to="/new">Build an agent</ButtonLink>}
      </div>
      {error && <Notice tone="warn" action={<Button kind="quiet" onClick={() => void load()}>Try again</Button>}>{error}</Notice>}
      {all?.length === 0 && (
        <div className={s.none}>
          <img src="/art/octo-sky.webp" alt="" width="220" />
          <p>Give one your files and say what it should answer. It’s tested before anyone relies on it.</p>
          <ButtonLink kind="light" to="/new">Build an agent</ButtonLink>
        </div>
      )}
      {!!all?.length && !hanging && <Field className={s.find} label="Find one" type="search" value={find} onChange={(e) => setFind(e.target.value)} />}
      {!!all?.length && !shown.length && <p>None of your helpers match “{find.trim()}”.</p>}
      {shown.length > 0 && (
        <ul aria-label="Your helpers" data-look={hanging ? 'hanging' : 'list'} className={hanging ? s.sea : `${s.list} felt`}>
          {shown.map((a) => (
            <li key={a.id} style={hanging ? { '--hang': depthOf(a) } as object : undefined}>
              {hanging && <div className={s.water} aria-hidden="true"><i /><img src={octopusOf(a.name, a.id)} alt="" width="124" /></div>}
              <div className={hanging ? s.sand : s.what}>
                <h2><Link to={a.version ? `/agents/${a.id}/chat` : addressOf(a)} onClick={() => open(a)}>{nameOf(a)}</Link></h2>
                <VerdictTag verdict={a.verdict} />
                <p>{statusOf(a)}</p>
                <Button kind="danger" aria-label={`Delete ${nameOf(a)}`} className={s.delete} onClick={() => setDeleting(a)}>Delete</Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {me && !!all?.length && <GuestNote me={me} className={s.guest} />}
      {me?.user?.kind === 'guest' && <p className={s.data}><ButtonLink kind="quiet" to="/account">Your keys and data</ButtonLink></p>}
      {deleting && (
        <Confirm title={`Delete ${nameOf(deleting)}?`} yes="Delete it" no="Keep it" returnTo={title} onClose={() => setDeleting(undefined)} onYes={async () => { await api.remove(deleting.id); deletions.current++; setAll((now) => now?.filter((a) => a.id !== deleting.id)) }}>
          Its files, chats and results go with it, and a link you shared stops working. This can’t be undone.
        </Confirm>
      )}
    </Page>
  )
}

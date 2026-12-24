import { useCallback, useEffect, useState } from 'react'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { Agent, Me } from '../api/types'
import { FileSheets } from '../create/FileSheets'
import { KeyForm } from '../create/PayWith'
import { useFiles } from '../create/useFiles'
import { Button } from '../ui/Button'
import { GuestNote } from '../ui/GuestNote'
import { Notice } from '../ui/Notice'
import type { Stopped } from './captions'
import s from './BuildPage.module.css'

/** A build that isn't moving: why, and the one thing that gets it going again. */
export function StoppedPanel({ agent, why, onResume }: { agent: Agent; why: Stopped; onResume(): Promise<void> }) {
  const api = useApi()
  const [busy, setBusy] = useState(false), [error, setError] = useState<string>(), [me, setMe] = useState<Me>(), [needsKey, setNeedsKey] = useState(why.next === 'key')
  const wantsFiles = why.next === 'files' && !needsKey
  useEffect(() => { if (needsKey || wantsFiles) api.me().then(setMe, (e) => setError(sentence(e))) }, [api, needsKey, wantsFiles])

  async function go(before?: () => Promise<boolean>) {
    if (busy) return
    setBusy(true)
    setError(undefined)
    try {
      if (!before || (await before())) await onResume()
    } catch (e) {
      if (codeOf(e) === 'key_needed') setNeedsKey(true)
      setError(sentence(e))
    }
    setBusy(false)
  }
  return (
    <div className={s.stopped}>
      <h1>{why.title}</h1>
      <p>{why.body}{agent.version && ' The current version keeps working.'}</p>
      {error && <Notice tone="warn">{error}</Notice>}
      {needsKey && me && (
        <KeyForm me={me} provider={agent.provider} onSaved={(provider) => go(async () => {
          // Saving a key can wake a waiting build by itself.
          const now = await api.agent(agent.id)
          if (!['paused', 'stopped', 'failed'].includes(now.stage)) return false
          await api.payWith(agent.id, provider)
          return true
        })} />
      )}
      {wantsFiles && <MoreFiles id={agent.id} limits={me?.limits} busy={busy} label={why.label} onDone={() => void go()} />}
      {why.next === 'resume' && !needsKey && <div className={s.row}><Button kind="light" busy={busy} onClick={() => void go()}>{why.label}</Button></div>}
      <GuestNote me={me} className={s.guest} />
    </div>
  )
}

function MoreFiles({ id, limits, busy, label, onDone }: { id: string; limits?: Me['limits']; busy: boolean; label: string; onDone(): void }) {
  const api = useApi(), itself = useCallback(() => Promise.resolve(id), [id])
  const files = useFiles(limits, !!limits, itself), { restore } = files
  const [before, setBefore] = useState<number>()
  useEffect(() => {
    let left = false
    api.files(id).then((found) => {
      if (left) return
      restore(found)
      setBefore(found.length)
    }).catch(() => { if (!left) setBefore(0) })
    return () => { left = true }
  }, [api, id, restore])
  const ready = files.items.filter((i) => i.state === 'ready').length, pending = files.items.some((i) => i.state === 'waiting' || i.state === 'uploading')
  return (
    <div className={s.more}>
      <FileSheets files={files} limits={limits} />
      <div className={s.row}><Button kind="light" busy={busy} disabled={pending || before === undefined || ready <= before} onClick={onDone}>{label}</Button></div>
    </div>
  )
}

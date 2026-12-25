import { useCallback, useEffect, useRef, useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router'
import { currentVisit } from '../account/visit'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import { ApiError, type Me, type Provider } from '../api/types'
import { Button } from '../ui/Button'
import { Field } from '../ui/Field'
import { GuestNote } from '../ui/GuestNote'
import { Notice } from '../ui/Notice'
import { Page } from '../ui/Page'
import s from './Describe.module.css'
import { AddPage } from './AddPage'
import { clearDraft, loadDraft, saveDraft } from './draftStore'
import { FileSheets } from './FileSheets'
import { MakeRoom } from './MakeRoom'
import { PayWith, usableKey } from './PayWith'
import { useFiles } from './useFiles'

const SHORTEST = 10, LONGEST = 4000, PAUSE_MS = 700

export function Describe() {
  const api = useApi(), navigate = useNavigate()
  const [me, setMe] = useState<Me>(), [text, setText] = useState(() => loadDraft().description)
  const [settled, setSettled] = useState(text.trim().length >= SHORTEST)
  const [busy, setBusy] = useState<'questions' | 'unattended'>(), [error, setError] = useState<string>(), [over, setOver] = useState(false)
  const [chosen, setChosen] = useState(() => loadDraft().provider), [round, setRound] = useState(0), [full, setFull] = useState(false)
  const words = useRef(text), who = useRef(me), pay = useRef(chosen), making = useRef<Promise<string>>(undefined), visit = useRef(currentVisit())
  words.current = text
  who.current = me
  pay.current = chosen

  const loadMe = useCallback(() => api.me().then(setMe), [api])
  /** The agent behind this page, made the first time something needs it. */
  const agentId = useCallback(() => {
    if (currentVisit() !== visit.current) return Promise.reject(new ApiError('no_session'))
    const known = loadDraft().id
    if (known) return Promise.resolve(known)
    return (making.current ??= (async () => {
      const m = who.current, key = m && usableKey(m, pay.current)
      const agent = await api.create(words.current.trim(), key?.provider ?? (m?.free_build === 'available' ? 'free' : m?.providers[0] ?? 'groq'), false)
      if (currentVisit() === visit.current) saveDraft({ id: agent.id })
      return agent.id
    })().catch((e) => {
      if (codeOf(e) === 'too_many_agents') setFull(true)
      throw e
    }).finally(() => { making.current = undefined }))
  }, [api])
  const files = useFiles(me?.limits, settled && !!me, agentId), { restore, resend } = files

  useEffect(() => {
    let left = false
    const failed = (e: unknown) => { if (!left) setError(sentence(e)) }
    setError(undefined)
    loadMe().catch(failed)
    const { id } = loadDraft()
    if (id)
      (async () => {
        const agent = await api.agent(id)
        if (agent.stage !== 'collecting') return clearDraft()
        const found = await api.files(id)
        if (!left) restore(found)
      })().catch((e) => { if (codeOf(e) === 'not_found') saveDraft({ id: undefined }); else failed(e) })
    return () => { left = true }
  }, [api, loadMe, restore, round])

  // Files wait until the description has been still for a moment, so the agent isn't made from half a sentence.
  useEffect(() => {
    saveDraft({ description: text })
    if (text.trim().length < SHORTEST) return setSettled(false)
    const timer = setTimeout(() => setSettled(true), PAUSE_MS)
    return () => clearTimeout(timer)
  }, [text])

  const pending = files.items.some((i) => i.state === 'waiting' || i.state === 'uploading')
  const readable = files.items.some((i) => i.state === 'ready'), described = text.trim().length >= SHORTEST
  const payable = !!me && (!!usableKey(me, chosen) || me.free_build === 'available')
  const can = described && readable && payable && !pending
  const unusable = files.items.length > 0 && !pending && !readable && files.items.every((i) => i.state === 'refused')

  async function begin(how: 'questions' | 'unattended') {
    if (busy) return
    setBusy(how)
    setError(undefined)
    try {
      const id = await agentId(), agent = await api.agent(id), brief = text.trim(), unattended = how === 'unattended', key = usableKey(me!, chosen)
      if (agent.stage === 'collecting') {
        if (agent.brief !== brief || agent.unattended !== unattended) await api.change(id, { brief, unattended })
        if (key && (agent.pays !== 'own' || agent.provider !== key.provider)) await api.payWith(id, key.provider)
        await api.start(id)
      }
      clearDraft()
      navigate(unattended ? `/agents/${id}/build` : `/new/${id}/questions`)
    } catch (e) {
      if (codeOf(e) === 'not_found') {
        saveDraft({ id: undefined })
        resend()
      }
      setError(sentence(e))
      setBusy(undefined)
    }
  }
  function choose(provider: Provider) {
    setChosen(provider)
    saveDraft({ provider })
  }
  function drop(e: DragEvent) {
    e.preventDefault()
    setOver(false)
    files.add(e.dataTransfer.files)
  }
  const mb = (n: number) => Math.round(n / 2 ** 20)

  return (
    <Page water="low" title="New agent">
      <div className={s.two} onDragOver={(e) => { e.preventDefault(); setOver(true) }} onDragLeave={(e) => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setOver(false) }} onDrop={drop}>
        <section>
          <h1>What should it do?</h1>
          <Field className={s.brief} label="In a sentence or two" multiline maxLength={LONGEST} value={text} onChange={(e) => setText(e.target.value)}
            hint="Say who it’s for and anything it must never answer." />
          {me && <PayWith me={me} chosen={chosen} onChoose={choose} onSaved={loadMe} />}
          {full && <MakeRoom onRoom={() => { setFull(false); files.items.forEach((i) => { if (i.state === 'failed') files.retry(i) }) }} />}
          {error && <Notice tone="warn" action={!me && <Button kind="quiet" onClick={() => setRound(round + 1)}>Try again</Button>}>{error}</Notice>}
          <div className={s.row}>
            <Button disabled={!can} busy={busy === 'questions'} onClick={() => begin('questions')}>Read my files</Button>
            <Button kind="quiet" disabled={!can} busy={busy === 'unattended'} onClick={() => begin('unattended')}>Build it without asking me anything</Button>
          </div>
          {!can && !unusable && me && <p className={s.next}>{!described ? 'Describe it first.' : !files.items.length ? 'Add at least one file.' : pending ? 'Reading your files…' : !payable ? 'Add an AI key to carry on.' : ''}</p>}
          {me && <GuestNote me={me} className={s.next} />}
        </section>
        <section aria-label="Files">
          <FileSheets files={files} limits={me?.limits} held={described ? undefined : 'Waiting for your description'} over={over} />
          <AddPage files={files} disabled={!me} />
          {unusable && <Notice tone="warn">None of these files can be read. Add one with text in it.</Notice>}
          {me && <p className={s.limits}>PDF, Word, Excel, PowerPoint, CSV or text{me.limits.file_types.includes('png') && ', also photos and scans'}. Up to {me.limits.files} files, {mb(me.limits.file_bytes)} MB each.</p>}
        </section>
      </div>
    </Page>
  )
}

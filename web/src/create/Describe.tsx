import { useCallback, useEffect, useRef, useState, type DragEvent } from 'react'
import { useNavigate } from 'react-router'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { Me } from '../api/types'
import { Button } from '../ui/Button'
import { Field } from '../ui/Field'
import { Notice } from '../ui/Notice'
import { Page } from '../ui/Page'
import s from './Describe.module.css'
import { clearDraft, loadDraft, saveDraft } from './draftStore'
import { Paper } from './Paper'
import { PayWith, usableKey } from './PayWith'
import { useFiles } from './useFiles'

const SHORTEST = 10, LONGEST = 4000, PAUSE_MS = 700

export function Describe() {
  const api = useApi(), navigate = useNavigate()
  const [me, setMe] = useState<Me>(), [text, setText] = useState(() => loadDraft().description)
  const [settled, setSettled] = useState(text.trim().length >= SHORTEST)
  const [busy, setBusy] = useState<'questions' | 'unattended'>(), [error, setError] = useState<string>(), [over, setOver] = useState(false)
  const words = useRef(text), who = useRef(me), making = useRef<Promise<string>>(undefined)
  words.current = text
  who.current = me

  const loadMe = useCallback(() => api.me().then(setMe), [api])
  /** The agent behind this page, made the first time something needs it. */
  const agentId = useCallback(() => {
    const known = loadDraft().id
    if (known) return Promise.resolve(known)
    return (making.current ??= (async () => {
      const m = who.current, key = m && usableKey(m)
      const agent = await api.create(words.current.trim(), key?.provider ?? (m?.free_build === 'available' ? 'free' : m?.providers[0] ?? 'groq'), false)
      saveDraft({ id: agent.id })
      return agent.id
    })().finally(() => { making.current = undefined }))
  }, [api])
  const files = useFiles(me?.limits, settled && !!me, agentId), { restore } = files

  useEffect(() => {
    let left = false
    loadMe().catch((e) => { if (!left) setError(sentence(e)) })
    const { id } = loadDraft()
    if (id)
      (async () => {
        const agent = await api.agent(id)
        if (agent.stage !== 'collecting') return clearDraft()
        const found = await api.files(id)
        if (!left) restore(found)
      })().catch((e) => { if (codeOf(e) === 'not_found') saveDraft({ id: undefined }) })
    return () => { left = true }
  }, [api, loadMe, restore])

  // Files wait until the description has been still for a moment, so the agent isn't made from half a sentence.
  useEffect(() => {
    saveDraft({ description: text })
    if (text.trim().length < SHORTEST) return setSettled(false)
    const timer = setTimeout(() => setSettled(true), PAUSE_MS)
    return () => clearTimeout(timer)
  }, [text])

  const pending = files.items.some((i) => i.state === 'waiting' || i.state === 'uploading')
  const readable = files.items.some((i) => i.state === 'ready'), described = text.trim().length >= SHORTEST
  const payable = !!me && (!!usableKey(me) || me.free_build === 'available')
  const can = described && readable && payable && !pending
  const unusable = files.items.length > 0 && !pending && !readable && files.items.every((i) => i.state === 'refused')

  async function begin(how: 'questions' | 'unattended') {
    if (busy) return
    setBusy(how)
    setError(undefined)
    try {
      const id = await agentId(), agent = await api.agent(id), brief = text.trim(), unattended = how === 'unattended', key = usableKey(me!)
      if (agent.stage === 'collecting') {
        if (agent.brief !== brief || agent.unattended !== unattended) await api.change(id, { brief, unattended })
        if (key && (agent.pays !== 'own' || agent.provider !== key.provider)) await api.payWith(id, key.provider)
        await api.start(id)
      }
      clearDraft()
      navigate(unattended ? `/agents/${id}/build` : `/new/${id}/questions`)
    } catch (e) {
      if (codeOf(e) === 'not_found') saveDraft({ id: undefined })
      setError(sentence(e))
      setBusy(undefined)
    }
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
          {me && <PayWith me={me} onSaved={loadMe} />}
          {error && <Notice tone="warn">{error}</Notice>}
          <div className={s.row}>
            <Button disabled={!can} busy={busy === 'questions'} onClick={() => begin('questions')}>Read my files</Button>
            <Button kind="quiet" disabled={!can} busy={busy === 'unattended'} onClick={() => begin('unattended')}>Build it without asking me anything</Button>
          </div>
          {!can && !unusable && me && <p className={s.next}>{!described ? 'Describe it first.' : !files.items.length ? 'Add at least one file.' : pending ? 'Reading your files…' : !payable ? 'Add an AI key to carry on.' : ''}</p>}
        </section>
        <section aria-label="Files">
          <ul className={s.papers}>
            {files.items.map((i) => <Paper key={i.key} item={i} onRemove={() => void files.remove(i)} onRetry={() => files.retry(i)} />)}
            <li className={`${s.add} ${over ? s.over : ''}`}>
              <label>
                <input type="file" multiple className="sr-only" disabled={!me} accept={me?.limits.file_types.map((t) => `.${t}`).join(',')}
                  onChange={(e) => { files.add(e.target.files ?? []); e.target.value = '' }} />
                Drop files here or <span>choose files</span>
              </label>
            </li>
          </ul>
          {unusable && <Notice tone="warn">None of these files can be read. Add one with text in it.</Notice>}
          {me && <p className={s.limits}>PDF, Word, Excel, PowerPoint, CSV or text. Up to {me.limits.files} files, {mb(me.limits.file_bytes)} MB each.</p>}
        </section>
      </div>
    </Page>
  )
}

import { useCallback, useEffect, useRef, useState } from 'react'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { Correction, Me, Topic } from '../api/types'
import { AddPage } from '../create/AddPage'
import { shortAddress } from '../create/address'
import { Paper } from '../create/Paper'
import paper from '../create/Paper.module.css'
import { PROBLEMS, useFiles, type Item } from '../create/useFiles'
import { Button } from '../ui/Button'
import { Confirm } from '../ui/Confirm'
import { Notice } from '../ui/Notice'
import { Sheet } from '../ui/Sheet'
import { Changes } from './Changes'
import s from './FilesPage.module.css'
import { WebPages } from './WebPages'
import { useAgentScreen } from './useAgentScreen'

const STANDING: Record<Correction['status'], string> = { waiting_for_retest: 'Waiting for a test', tested: 'Tested', out_of_date: 'Out of date' }

export function FilesPage() {
  const api = useApi(), { agent, refresh, news } = useAgentScreen(), id = agent.id
  const open = !agent.example && ['collecting', 'ready', 'stopped', 'failed'].includes(agent.stage)
  const title = useRef<HTMLHeadingElement>(null), [undoing, setUndoing] = useState(false)
  const [me, setMe] = useState<Me>(), [error, setError] = useState<string>(), [unread, setUnread] = useState(false), [round, setRound] = useState(0), [removing, setRemoving] = useState<Item>(), [swapping, setSwapping] = useState<string>()
  const itself = useCallback(() => Promise.resolve(id), [id]), files = useFiles(me?.limits, open && !!me, itself), { reset } = files
  const reload = useCallback(async (fresh?: Parameters<typeof reset>[1]) => reset(await api.files(id), fresh), [api, id, reset])
  useEffect(() => {
    setError(undefined)
    setUnread(false)
    Promise.all([reload(), api.me().then(setMe)]).catch((e) => {
      setError(sentence(e))
      setUnread(true)
    })
  }, [api, reload, round, agent.version, news])

  const ready = files.items.filter((i) => i.state === 'ready')
  useEffect(() => { if (ready.length) refresh().catch(() => {}) }, [ready.length, refresh]) // a new file means there is something to test

  async function swap(item: Item, file?: File) {
    if (!file) return
    setSwapping(item.key)
    setError(undefined)
    try {
      const found = await api.addFile(id, file, item.name)
      if (!found.kept) setError(`${file.name}: ${found.status === 'ok' ? 'It couldn’t be used.' : PROBLEMS[found.status].replace(' Skipped.', '')} You’re still using ${item.name}.`)
      await reload(found.kept ? { name: found.name, file } : undefined)
      await refresh().catch(() => {})
    } catch (e) {
      setError(sentence(e))
    }
    setSwapping(undefined)
  }
  const accept = me?.limits.file_types.map((t) => `.${t}`).join(',')

  return (
    <div className={s.page}>
      <h1 ref={title} tabIndex={-1}>What it knows</h1>
      {!open && !agent.example && <p className={s.lead}>Files can be changed again once the test is over.</p>}
      {open && ready.length === 1 && <p className={s.lead}>An agent needs at least one file, so this one can only be replaced.</p>}
      {error && <Notice tone="warn" action={unread && <Button kind="quiet" onClick={() => setRound(round + 1)}>Try again</Button>}>{error}</Notice>}
      <ul aria-label="Files" className={s.papers}>
        {files.items.map((i) => (i.state !== 'ready' ? <Paper key={i.key} item={i} tested={!!agent.version} onRemove={() => void files.remove(i)} onRetry={() => files.retry(i)} /> : (
          <Paper key={i.key} item={swapping === i.key ? { ...i, state: 'uploading' } : i} tested={!!agent.version}>
            {open && (
              <span className={s.tools}>
                {!i.url && <label className={s.swap}>
                  <input type="file" className="sr-only" accept={accept} aria-label={`Replace ${i.name}`} disabled={!!swapping} onChange={(e) => { void swap(i, e.target.files?.[0]); e.target.value = '' }} />Replace
                </label>}
                {ready.length > 1 && <Button kind="quiet" aria-label={`Remove ${i.name}`} onClick={() => setRemoving(i)}>Remove</Button>}
              </span>
            )}
          </Paper>
        )))}
        {open && me && (
          <li className={`${paper.add} ${s.add}`}>
            <label><input type="file" multiple className="sr-only" accept={accept} onChange={(e) => { files.add(e.target.files ?? []); e.target.value = '' }} />Add more: <span>choose files</span></label>
          </li>
        )}
      </ul>
      {open && <AddPage files={files} disabled={!me} crab={!ready.some((i) => i.url)} />}
      {!agent.example && ready.some((i) => i.url) && <WebPages key={id} pages={ready} open={open} onChanged={async () => { await reload(); await refresh().catch(() => {}) }} />}
      {open && !!agent.version && (agent.needs_retest || agent.stage !== 'ready') && <div><Button kind="quiet" onClick={() => setUndoing(true)}>Undo file changes</Button></div>}
      {agent.version && agent.version > 1 && <Changes id={id} version={agent.version} title="What the last change did" />}
      <div className={s.two}>
        <Gaps id={id} />
        {!agent.example && <Corrections editable={agent.stage === 'ready'} />}
      </div>
      {removing && (
        <Confirm title={`Remove ${removing.url ? shortAddress(removing.url) : removing.name}?`} yes="Remove it" no="Keep it" returnTo={title} onClose={() => setRemoving(undefined)} onYes={async () => { await api.removeFile(id, removing.name).catch((e) => { if (codeOf(e) !== 'not_found') throw e }); await reload(); await refresh().catch(() => {}) }}>
          The agent forgets what’s in it after the next test. Until then it keeps answering as before.
        </Confirm>
      )}
      {undoing && agent.version && (
        <Confirm title="Undo your file changes?" yes="Undo them" no="Keep them" returnTo={title} onClose={() => setUndoing(false)} onYes={async () => { await api.restore(id, agent.version!); await reload(); await refresh().catch(() => {}) }}>
          The files go back to the ones version {agent.version} was tested with. Your corrections and your choices between files stay, and still need a test.
        </Confirm>
      )}
    </div>
  )
}

function Gaps({ id }: { id: string }) {
  const api = useApi()
  const [topics, setTopics] = useState<Topic[]>([])
  useEffect(() => { api.review(id).then((r) => setTopics(r.answers.filter((t) => t.status === 'partly' || t.status === 'cannot_answer')), () => {}) }, [api, id])
  if (!topics.length) return null
  return (
    <Sheet as="section" colour="sky">
      <h2>Worth adding</h2>
      <p>You asked for these, but your files don’t fully cover them.</p>
      <ul aria-label="Worth adding" className={s.list}>
        {topics.map((t) => <li key={t.topic}><b>{t.topic}</b><small>{t.status === 'cannot_answer' ? `Not in your files${t.missing ? `: ${t.missing}` : ''}` : t.missing ? `Missing: ${t.missing}` : 'Only partly covered'}</small></li>)}
      </ul>
    </Sheet>
  )
}

function Corrections({ editable }: { editable: boolean }) {
  const api = useApi(), { agent, refresh } = useAgentScreen()
  const [list, setList] = useState<Correction[]>([]), [removing, setRemoving] = useState<Correction>()
  const load = useCallback(() => api.corrections(agent.id).then(setList, () => {}), [api, agent.id])
  useEffect(() => { void load() }, [load, agent.version])
  if (!list.length) return null
  return (
    <Sheet as="section">
      <h2>Your corrections</h2>
      <ul aria-label="Your corrections" className={s.list}>
        {list.map((c) => (
          <li key={c.id}>
            <b>{c.question}</b>
            <small>{c.kind === 'decline' ? 'It should decline this.' : `Right answer: ${c.expected}`}</small>
            <span className={s.row}><span className={s.standing}>{STANDING[c.status]}</span>{editable && <Button kind="danger" aria-label={`Remove the correction: ${c.question}`} onClick={() => setRemoving(c)}>Remove</Button>}</span>
          </li>
        ))}
      </ul>
      {removing && <Confirm title="Remove this correction?" yes="Remove it" no="Keep it" onClose={() => setRemoving(undefined)} onYes={async () => { await api.removeCorrection(agent.id, removing.id).catch((e) => { if (codeOf(e) !== 'not_found') throw e }); await load(); await refresh().catch(() => {}) }}>“{removing.question}” won’t be asked in the next test.</Confirm>}
    </Sheet>
  )
}

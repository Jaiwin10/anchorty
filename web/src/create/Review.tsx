import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Agent, Review, ReviewChange, Topic } from '../api/types'
import { Button } from '../ui/Button'
import { Field } from '../ui/Field'
import { Notice } from '../ui/Notice'
import { Page } from '../ui/Page'
import { Sheet } from '../ui/Sheet'
import s from './Review.module.css'
import { useKept } from './useKept'

interface Edits { name: string; answers: Topic[]; declines: string[] }
const same = (a: string[], b: string[]) => a.length === b.length && a.every((x, i) => x === b[i])
const names = (topics: Topic[]) => topics.map((t) => t.topic)

export function ReviewForm({ id, problem, onSaved }: { id: string; problem?: string; onSaved(agent: Agent, build: boolean): void }) {
  const api = useApi()
  const [loaded, setLoaded] = useState<Review>(), [error, setError] = useState<string>(), [round, setRound] = useState(0)
  useEffect(() => {
    setError(undefined)
    api.review(id).then(setLoaded, (e) => setError(sentence(e)))
  }, [api, id, round])
  if (!loaded)
    return <Page water="high" title="Review">{error && <Notice tone="warn" action={<Button kind="quiet" onClick={() => setRound(round + 1)}>Try again</Button>}>{error}</Notice>}</Page>
  return <Form id={id} problem={problem} loaded={loaded} onSaved={onSaved} />
}

function Form({ id, problem, loaded, onSaved }: { id: string; problem?: string; loaded: Review; onSaved(agent: Agent, build: boolean): void }) {
  const api = useApi()
  const [e, edit, forget] = useKept<Edits>(`anchorty-review-${id}`, { name: loaded.name, answers: loaded.answers, declines: loaded.declines })
  const [busy, setBusy] = useState(false), [error, setError] = useState(problem)
  const set = (to: Partial<Edits>) => edit({ ...e, ...to })
  const unchecked = e.answers.some((t) => t.status === 'unchecked'), answerable = e.answers.some((t) => t.status !== 'cannot_answer')
  const nameOk = e.name.trim().length >= 2

  async function save() {
    if (busy) return
    setBusy(true)
    setError(undefined)
    const change: ReviewChange = {}
    if (e.name.trim() !== loaded.name) change.name = e.name.trim()
    if (!same(names(e.answers), names(loaded.answers))) change.answers = names(e.answers)
    if (!same(e.declines, loaded.declines)) change.declines = e.declines
    try {
      let agent = Object.keys(change).length ? await api.saveReview(id, change) : undefined
      forget()
      if (!agent || agent.stage === 'review') agent = await api.build(id)
      onSaved(agent, !unchecked)
    } catch (err) {
      setError(sentence(err))
      setBusy(false)
    }
  }
  /** A topic as last checked, or still to be checked if it is new. */
  const fresh = (topic: string): Topic => loaded.answers.find((t) => t.topic === topic) ?? { topic, status: 'unchecked', missing: '', quotes: [] }
  const taken = (topic: string, except?: Topic) => [...names(e.answers.filter((t) => t !== except)), ...e.declines].some((t) => t.toLowerCase() === topic.toLowerCase())
  const remove = (t: Topic) => set({ answers: e.answers.filter((x) => x !== t) })
  const row = (t: Topic, detail: ReactNode) => (
    <TopicRow key={t.topic} name={t.topic} detail={detail} onRemove={() => remove(t)}
      onRename={(to) => { if (!taken(to, t)) set({ answers: e.answers.map((x) => (x === t ? fresh(to) : x)) }) }}
      onDecline={() => set({ answers: e.answers.filter((x) => x !== t), declines: [...e.declines, t.topic] })} />
  )
  const of = (...states: Topic['status'][]) => e.answers.filter((t) => states.includes(t.status))
  const partly = of('partly'), cannot = of('cannot_answer')

  return (
    <Page water="high" title="Review">
      <div className={s.head}>
        <h1>Here’s what your files can back up</h1>
        <div className={s.actions}>
          <Button busy={busy} disabled={!answerable || !nameOk} onClick={() => void save()}>{unchecked ? 'Check my changes' : 'Build this agent'}</Button>
          <p>{!answerable ? 'Keep at least one thing it can answer.' : !nameOk ? 'Give it a name.' : unchecked ? 'New topics get looked up in your files first.' : 'Building and testing takes a while. You can leave the page.'}</p>
        </div>
      </div>
      {error && <Notice tone="warn">{error}</Notice>}
      <Field className={s.name} label="Its name" maxLength={80} value={e.name} onChange={(x) => set({ name: x.target.value })} />
      <div className={s.columns}>
        <Sheet as="section" aria-label="It can answer">
          <h2>It can answer</h2>
          <ul>{of('can_answer', 'unchecked').map((t) => row(t, t.status === 'unchecked' ? 'Not checked yet' : t.quotes[0] && <>“{t.quotes[0].quote}” <cite>{t.quotes[0].source}</cite></>))}</ul>
          <Add label="Something else it should answer" onAdd={(topic) => { if (!taken(topic)) set({ answers: [...e.answers, fresh(topic)] }) }} />
        </Sheet>
        <Sheet as="section" colour="sky" aria-label="Only partly">
          <h2>Only partly</h2>
          {partly.length ? <ul>{partly.map((t) => row(t, t.missing ? `Missing: ${t.missing}` : 'Only some of this is in your files'))}</ul> : <p>Nothing here. Every topic is either covered or not.</p>}
        </Sheet>
        <Sheet as="section" colour="navy" aria-label="It will decline">
          <h2>It will decline</h2>
          <ul>
            {cannot.map((t) => row(t, 'Not in your files'))}
            {e.declines.map((d) => <TopicRow key={`d-${d}`} name={d} onRemove={() => set({ declines: e.declines.filter((x) => x !== d) })} />)}
          </ul>
          <Add label="Something else to decline" onAdd={(d) => { if (!taken(d)) set({ declines: [...e.declines, d] }) }} />
        </Sheet>
      </div>
    </Page>
  )
}

function TopicRow({ name, detail, onRemove, onRename, onDecline }: { name: string; detail?: ReactNode; onRemove(): void; onRename?(to: string): void; onDecline?(): void }) {
  const [text, setText] = useState<string>()
  const input = useRef<HTMLInputElement>(null), editing = text !== undefined
  useEffect(() => { if (editing) input.current?.select() }, [editing])
  if (editing)
    return (
      <li>
        <form className={s.add} onSubmit={(e) => { e.preventDefault(); const to = text.trim(); if (to.length >= 2 && to !== name) onRename?.(to); setText(undefined) }}>
          <input ref={input} aria-label={`New name for ${name}`} maxLength={200} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === 'Escape') setText(undefined) }} />
          <Button type="submit" kind="quiet">Save</Button>
        </form>
      </li>
    )
  return (
    <li>
      <b>{name}</b>
      {detail && <small>{detail}</small>}
      <div className={s.tools}>
        {onRename && <Button kind="quiet" aria-label={`Rename ${name}`} onClick={() => setText(name)}>Rename</Button>}
        {onDecline && <Button kind="quiet" aria-label={`Decline ${name}`} onClick={onDecline}>Decline</Button>}
        <Button kind="quiet" aria-label={`Remove ${name}`} onClick={onRemove}>Remove</Button>
      </div>
    </li>
  )
}

function Add({ label, onAdd }: { label: string; onAdd(topic: string): void }) {
  const [text, setText] = useState(''), id = label.replaceAll(' ', '-')
  const submit = (e: FormEvent) => {
    e.preventDefault()
    if (text.trim().length < 2) return
    onAdd(text.trim())
    setText('')
  }
  return (
    <form className={s.adding} onSubmit={submit}>
      <label htmlFor={id}>{label}</label>
      <div className={s.add}>
        <input id={id} maxLength={200} value={text} onChange={(e) => setText(e.target.value)} />
        <Button type="submit" kind="quiet">Add</Button>
      </div>
    </form>
  )
}

import { useEffect, useRef, useState } from 'react'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { Change, Changes as Found } from '../api/types'
import { Notice } from '../ui/Notice'
import { Sheet } from '../ui/Sheet'
import s from './Changes.module.css'

/** What going from one version to another did to its answers. Bad news first. */
export function Changes({ id, version, since, title, takeFocus = false }: { id: string; version: number; since?: number; title: string; /** For when someone just asked for it. */ takeFocus?: boolean }) {
  const api = useApi()
  const [c, setC] = useState<Found>(), [error, setError] = useState<unknown>(), heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => { if (c && takeFocus) heading.current?.focus() }, [c, takeFocus])
  useEffect(() => {
    let left = false
    setC(undefined)
    setError(undefined)
    api.changes(id, version, since).then((r) => { if (!left) setC(r) }, (e) => { if (!left) setError(e) })
    return () => { left = true }
  }, [api, id, version, since])
  if (codeOf(error) === 'first_version' || (error && codeOf(error) === 'not_found')) return null // nothing to compare with, or no longer kept
  if (error) return <Notice tone="warn">{sentence(error)}</Notice>
  if (!c) return null
  const same = !c.better.length && !c.worse.length && !c.new.length && !c.out_of_date.length
  const list = (name: string, changes: Change[]) => changes.length > 0 && (
    <>
      <h3>{name} ({changes.length})</h3>
      <ul>
        {changes.map((x) => (
          <li key={x.question}><details><summary>{x.question}</summary><dl><dt>Before</dt><dd>{x.before ? `“${x.before}”` : 'No answer'}</dd><dt>Now</dt><dd>{x.after ? `“${x.after}”` : 'No answer'}</dd></dl></details></li>
        ))}
      </ul>
    </>
  )
  return (
    <Sheet as="section" stitched aria-label={title} className={s.changes}>
      <h2 ref={heading} tabIndex={-1}>{title}</h2>
      {same ? <p>Nothing changed: every question went the same way.</p> : (
        <>
          {list('Now fails', c.worse)}
          {list('Now passes', c.better)}
          {c.new.length > 0 && <><h3>New questions ({c.new.length})</h3><ul>{c.new.map((x) => <li key={x.question} className={s.plain}>{x.question} <b>{x.passed ? 'Passed' : 'Failed'}</b></li>)}</ul></>}
          {c.out_of_date.length > 0 && <><h3>Out of date ({c.out_of_date.length})</h3><p>Your files no longer back these up, so they weren’t asked again.</p><ul>{c.out_of_date.map((q) => <li key={q} className={s.plain}>{q}</li>)}</ul></>}
        </>
      )}
      <p>{c.unchanged.passed} still pass and {c.unchanged.failed} still fail.</p>
      {!c.same_test_set && <p>The two were tested on different questions, so their scores can’t be compared.</p>}
    </Sheet>
  )
}

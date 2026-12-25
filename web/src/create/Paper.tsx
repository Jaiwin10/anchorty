import { Fragment, useEffect, useState, type ReactNode } from 'react'
import { Button } from '../ui/Button'
import { day } from '../ui/day'
import { shortAddress } from './address'
import s from './Paper.module.css'
import type { Item } from './useFiles'

const LINE: Partial<Record<Item['state'], string>> = { waiting: 'Waiting its turn', uploading: 'Reading…' }
const PICTURE = /\.(png|jpe?g|webp)$/i

/** Lets a long file name wrap after its separators rather than in the middle of a word. */
const breakable = (name: string) => name.split(/(?<=[_\-./?&=])/).map((part, i) => <Fragment key={i}>{i > 0 && <wbr />}{part}</Fragment>)
function size(i: Item, tested = false): string {
  if (i.lost) return `${i.lost === 'gone' ? 'It’s gone from the web.' : `It couldn’t be read since ${day(i.lost)}.`} The agent keeps the text it had.`
  if (i.scanned && tested) return `${i.scanned} scanned page${i.scanned === 1 ? '' : 's'} not read yet. The next test reads up to 60.`
  if (i.scanned) return `${i.scanned} scanned page${i.scanned === 1 ? '' : 's'}, read when it’s built${i.scanned > 60 ? '. 60 at a time is the most' : ''}`
  const n = i.characters ?? 0, text = `${n.toLocaleString('en')} character${n === 1 ? '' : 's'}`
  if (i.unreadable) return `${text}. ${i.unreadable} scanned page${i.unreadable === 1 ? '' : 's'} couldn’t be read. The next test tries again.`
  return i.fromScan ? `${text}. Read from a scan, so check its numbers.` : text
}

/** Which site first, then which page on it. */
function Address({ url }: { url: string }) {
  const short = shortAddress(url), cut = short.indexOf('/')
  return cut < 0 ? <b>{breakable(short)}</b> : <><b>{breakable(short.slice(0, cut))}</b><span>{breakable(short.slice(cut))}</span></>
}
/** The picture itself while this page still has it, afterwards a place for one. */
function Photo({ file }: { file?: File }) {
  const [src, setSrc] = useState<string>()
  useEffect(() => {
    if (!file?.type.startsWith('image/')) return
    const url = URL.createObjectURL(file)
    setSrc(url)
    return () => {
      setSrc(undefined)
      URL.revokeObjectURL(url)
    }
  }, [file])
  return <span className={s.photo}><img src={src ?? '/art/low.jpg'} alt="" /></span>
}

/** One source as a piece of felt: a sheet for a file, a little browser for a web page, a print for a photo. */
export function Paper({ item, tested, held, onRemove, onRetry, children }: { item: Item; /** The agent has been through a test. */ tested?: boolean; held?: string; onRemove?(): void; onRetry?(): void; children?: ReactNode }) {
  const bad = item.state === 'refused' || item.state === 'failed', busy = item.state === 'uploading', web = !!(item.url || item.address), photo = !web && !bad && PICTURE.test(item.name)
  const look = [s.paper, bad && s.bad, busy && s.busy, web && s.web, !!item.lost && s.lost, photo && s.print, !photo && !!item.scanned && s.scan, 'felt'].filter(Boolean).join(' ')
  return (
    <li className={look}>
      {photo && <Photo file={item.file} />}
      {item.url ? <a className={s.name} href={item.url} target="_blank" rel="noreferrer"><Address url={item.url} /></a>
        : <span className={s.name} title={item.name}>{item.address ? <Address url={item.name} /> : breakable(item.name)}</span>}
      {!photo && <span className={s.kind} aria-hidden="true">{web ? 'WEB' : (item.name.split('.').pop() ?? '').slice(0, 4).toUpperCase()}</span>}
      <small aria-live="polite">{item.problem ?? (item.state === 'waiting' ? held : undefined) ?? LINE[item.state] ?? size(item, tested)}</small>
      {item.state === 'failed' && <Button kind="quiet" onClick={onRetry}>Try again</Button>}
      {children}
      {onRemove && (
        <button type="button" className={s.remove} aria-label={`Remove ${item.name}`} onClick={onRemove}>
          <svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round" aria-hidden="true"><path d="M2 2l12 12M14 2L2 14" /></svg>
        </button>
      )}
    </li>
  )
}

import { Fragment, type ReactNode } from 'react'
import { Button } from '../ui/Button'
import s from './Paper.module.css'
import type { Item } from './useFiles'

const LINE: Partial<Record<Item['state'], string>> = { waiting: 'Waiting its turn', uploading: 'Reading…' }

/** Lets a long file name wrap after its separators rather than in the middle of a word. */
const breakable = (name: string) => name.split(/(?<=[_\-.])/).map((part, i) => <Fragment key={i}>{i > 0 && <wbr />}{part}</Fragment>)

/** One file as a sheet of felt. */
export function Paper({ item, held, onRemove, onRetry, children }: { item: Item; held?: string; onRemove?(): void; onRetry?(): void; children?: ReactNode }) {
  const bad = item.state === 'refused' || item.state === 'failed'
  return (
    <li className={`${s.paper} ${bad ? s.bad : ''} ${item.state === 'uploading' ? s.busy : ''} felt`}>
      <span className={s.name} title={item.name}>{breakable(item.name)}</span>
      <span className={s.kind} aria-hidden="true">{(item.name.split('.').pop() ?? '').slice(0, 4).toUpperCase()}</span>
      <small aria-live="polite">{item.problem ?? (item.state === 'waiting' ? held : undefined) ?? LINE[item.state] ?? `${(item.characters ?? 0).toLocaleString('en')} character${item.characters === 1 ? '' : 's'}`}</small>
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

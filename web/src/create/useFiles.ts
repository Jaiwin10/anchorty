import { useCallback, useEffect, useRef, useState } from 'react'
import { currentVisit } from '../account/visit'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { Me, SourceFile } from '../api/types'
import { hold, track } from './uploads'

export interface Item {
  key: string
  name: string
  size: number
  state: 'waiting' | 'uploading' | 'ready' | 'refused' | 'failed'
  characters?: number
  /** Why it can't be used, or how the upload failed. */
  problem?: string
  file?: File
}
export const PROBLEMS: Record<Exclude<SourceFile['status'], 'ok'>, string> = {
  empty: 'No text in it, only pictures. Skipped.', error: 'This file is damaged or locked. Skipped.', unsupported: 'This kind of file can’t be used',
}
const mb = (bytes: number) => `${Math.round(bytes / 2 ** 20)} MB`
let next = 0

/** The files of a draft: checked here first, then sent one at a time once there is an agent to send them to. */
export function useFiles(limits: Me['limits'] | undefined, ready: boolean, agentId: () => Promise<string>) {
  const api = useApi()
  const [items, setItems] = useState<Item[]>([])
  const now = useRef(items), sending = useRef(false), visit = useRef(currentVisit())
  const update = useCallback((change: (items: Item[]) => Item[]) => {
    now.current = change(now.current)
    setItems(now.current)
  }, [])
  const patch = useCallback((key: string, to: Partial<Item>) => update((all) => all.map((i) => (i.key === key ? { ...i, ...to } : i))), [update])

  const restore = useCallback((files: SourceFile[]) => {
    update((all) => [...files.map((f): Item => ({ key: `f${next++}`, name: f.name, size: f.size, state: 'ready', characters: f.characters })), ...all])
  }, [update])

  /** Take the server's list as it is now, keeping what is still on its way. */
  const reset = useCallback((files: SourceFile[]) => {
    update((all) => [...files.map((f) => ({ key: all.find((i) => i.state === 'ready' && i.name === f.name)?.key ?? `f${next++}`, name: f.name, size: f.size, state: 'ready' as const, characters: f.characters })), ...all.filter((i) => i.state !== 'ready')])
  }, [update])

  const add = useCallback((files: Iterable<File>) => {
    if (!limits) return
    for (const file of files) {
      const kept = now.current.filter((i) => i.state !== 'refused')
      const ext = file.name.split('.').pop()?.toLowerCase() ?? ''
      const problem = !limits.file_types.includes(ext) ? PROBLEMS.unsupported
        : file.size > limits.file_bytes ? `Over ${mb(limits.file_bytes)}`
        : kept.length >= limits.files ? `${limits.files} files is the most`
        : kept.reduce((sum, i) => sum + i.size, 0) + file.size > limits.agent_bytes ? `${mb(limits.agent_bytes)} in total is the most` : undefined
      update((all) => [...all, { key: `f${next++}`, name: file.name, size: file.size, state: problem ? 'refused' : 'waiting', problem, file: problem ? undefined : file }])
    }
  }, [limits, update])

  const waiting = items.some((i) => i.state === 'waiting')
  const held = ready ? 0 : items.filter((i) => i.state === 'waiting').length
  useEffect(() => {
    hold(held)
    return () => hold(0)
  }, [held])
  useEffect(() => {
    if (!ready || !waiting || sending.current) return
    sending.current = true
    const same = () => currentVisit() === visit.current
    track((async () => {
      let item: Item | undefined
      while (same() && (item = now.current.find((i) => i.state === 'waiting' && i.file))) {
        const { key, file } = item
        patch(key, { state: 'uploading', problem: undefined })
        try {
          const id = await agentId()
          if (!same()) break // someone signed out meanwhile, and what's left is not for whoever comes next
          const found = await api.addFile(id, file!)
          if (!same()) break
          if (!now.current.some((i) => i.key === key)) {
            if (found.kept) await api.removeFile(id, found.name) // removed while it was on its way
          } else if (found.status === 'ok') patch(key, { state: 'ready', name: found.name, characters: found.characters })
          else patch(key, { state: 'refused', problem: PROBLEMS[found.status], file: undefined })
        } catch (e) {
          const code = codeOf(e)
          patch(key, code === 'too_large' || code === 'too_many_files'
            ? { state: 'refused', problem: 'Too large, or one file too many', file: undefined } : { state: 'failed', problem: code === 'offline' ? 'The upload was cut off' : sentence(e) })
        }
      }
      sending.current = false
    })())
  }, [ready, waiting, api, agentId, patch])

  const remove = useCallback(async (item: Item) => {
    update((all) => all.filter((i) => i.key !== item.key))
    if (item.state !== 'ready') return
    try {
      await api.removeFile(await agentId(), item.name)
    } catch (e) {
      if (codeOf(e) !== 'not_found') update((all) => [...all, { ...item, problem: 'Couldn’t be removed. Try again.' }])
    }
  }, [agentId, api, update])

  /** The agent is gone, and its files with it. Send again what this page still has. */
  const resend = useCallback(() => {
    update((all) => all.map((i) => (i.state !== 'ready' ? i : i.file ? { ...i, state: 'waiting' } : { ...i, state: 'refused', problem: 'Add this file again' })))
  }, [update])

  return { items, add, remove, restore, reset, resend, retry: (item: Item) => patch(item.key, { state: 'waiting' }) }
}

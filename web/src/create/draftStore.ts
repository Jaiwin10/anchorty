import type { Provider } from '../api/types'

const KEY = 'anchorty-draft'
export interface Draft { id?: string; provider?: Provider; description: string; answers: Record<string, string> }
const empty = (): Draft => ({ description: '', answers: {} })

/** The agent being described, kept for this tab so a reload loses nothing. Keys and file contents are never stored. */
export function loadDraft(): Draft {
  try {
    return { ...empty(), ...(JSON.parse(sessionStorage.getItem(KEY) ?? '{}') as Partial<Draft>) }
  } catch {
    return empty()
  }
}
export function saveDraft(patch: Partial<Draft>): void {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ ...loadDraft(), ...patch }))
  } catch { /* storage can be full or switched off; the page still works */ }
}
export function clearDraft(): void {
  try {
    sessionStorage.removeItem(KEY)
  } catch { /* as above */ }
}

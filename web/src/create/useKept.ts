import { useCallback, useState } from 'react'

/** State that survives a reload of this tab. */
export function useKept<T>(key: string, initial: T): [T, (next: T) => void, () => void] {
  const [value, setValue] = useState<T>(() => {
    try {
      const raw = sessionStorage.getItem(key)
      return raw === null ? initial : (JSON.parse(raw) as T)
    } catch {
      return initial
    }
  })
  const keep = useCallback((next: T) => {
    setValue(next)
    try { sessionStorage.setItem(key, JSON.stringify(next)) } catch { /* it still works without */ }
  }, [key])
  const forget = useCallback(() => { try { sessionStorage.removeItem(key) } catch { /* as above */ } }, [key])
  return [value, keep, forget]
}

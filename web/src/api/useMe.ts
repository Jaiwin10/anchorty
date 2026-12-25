import { useCallback, useEffect, useState } from 'react'
import { useApi } from './context'
import type { Me } from './types'

/** Who is looking, and with which keys. */
export function useMe(): { me?: Me; error?: unknown; reload(): Promise<void> } {
  const api = useApi(), [me, setMe] = useState<Me>(), [error, setError] = useState<unknown>()
  const reload = useCallback(() => {
    setError(undefined)
    return api.me().then(setMe, setError)
  }, [api])
  useEffect(() => { void reload() }, [reload])
  return { me, error, reload }
}

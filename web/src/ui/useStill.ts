import { useEffect, useState } from 'react'
import { still } from './motion'

export function useStill(): boolean {
  const [value, set] = useState(still)
  useEffect(() => {
    if (typeof matchMedia !== 'function') return
    const query = matchMedia('(prefers-reduced-motion: reduce)'), change = () => set(query.matches)
    query.addEventListener('change', change)
    return () => query.removeEventListener('change', change)
  }, [])
  return value
}

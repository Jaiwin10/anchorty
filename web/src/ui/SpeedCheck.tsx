import { useEffect, useState } from 'react'

/** Shown with ?fps in the address: how fast this computer draws, to be read off and passed on. */
export function SpeedCheck() {
  const [rate, setRate] = useState<number>(), [scene, setScene] = useState<{ detail: number; card: string }>()
  useEffect(() => {
    let frame = 0, count = 0, since = performance.now()
    const loop = (now: number) => {
      count++
      if (now - since >= 1000) {
        setRate(Math.round((count * 1000) / (now - since)))
        count = 0
        since = now
      }
      frame = requestAnimationFrame(loop)
    }
    frame = requestAnimationFrame(loop)
    const hear = (e: Event) => setScene((e as CustomEvent<{ detail: number; card: string }>).detail)
    addEventListener('anchorty-scene', hear)
    return () => {
      cancelAnimationFrame(frame)
      removeEventListener('anchorty-scene', hear)
    }
  }, [])
  return (
    <aside aria-label="Speed check" style={{ pointerEvents: 'none', position: 'fixed', zIndex: 40, right: 12, bottom: 12, maxWidth: 'min(420px, calc(100vw - 24px))', padding: '12px 16px', borderRadius: 14, background: 'var(--deep)', color: 'var(--cream)', font: '600 15px/1.45 var(--text)' }}>
      <p>{rate === undefined ? 'Measuring…' : `${rate} frames a second`}</p>
      {scene ? <><p>Detail {Math.round(scene.detail * 100)}%</p><p>{scene.card}</p></> : <p>No 3D on this page yet</p>}
    </aside>
  )
}

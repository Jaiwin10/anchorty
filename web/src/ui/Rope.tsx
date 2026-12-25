import { useEffect, useRef } from 'react'
import s from './Rope.module.css'
import { RopeDrawing } from './ropeDrawing'

interface Props { label: string; progress: number; current: number; stops?: { label: string; from: number }[]; onDark?: boolean }

/** Progress as a string that can be plucked: lime up to where the work has got, with a light that leans towards the pointer. */
export function Rope({ label, progress, current, stops = [], onDark = false }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null), target = useRef(progress)
  target.current = progress
  useEffect(() => {
    if (!canvas.current) return
    const drawing = new RopeDrawing(canvas.current, onDark ? '#8ea6ee' : '#9bb2ec')
    return drawing.run(() => target.current)
  }, [onDark])
  const percent = Math.round(progress * 100), stop = stops[current]?.label
  return (
    <div className={s.rope}>
      <div role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={percent} aria-valuetext={stop ? `${stop}, ${percent}%` : `${percent}%`}>
        <canvas ref={canvas} aria-hidden="true" />
      </div>
      {stops.length > 0 && (
        <ol className={s.stops}>
          {stops.map((x, i) => (
            <li key={x.label} style={{ left: `${x.from * 100}%` }} className={i < current ? s.done : i === current ? s.now : ''} aria-current={i === current ? 'step' : undefined}>{x.label}</li>
          ))}
        </ol>
      )}
    </div>
  )
}

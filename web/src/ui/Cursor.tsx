import { useEffect, useRef, useState } from 'react'
import './cursor.css'
import { still } from './motion'

const MOUSE = '(hover: hover) and (pointer: fine)'
const hasMouse = () => typeof matchMedia === 'function' && matchMedia(MOUSE).matches

/** A small anchor swinging from the pointer. Text fields keep the normal cursor. */
export function Cursor() {
  const [on, setOn] = useState(hasMouse)
  const root = useRef<HTMLDivElement>(null), line = useRef<SVGLineElement>(null), ring = useRef<SVGCircleElement>(null), anchor = useRef<SVGGElement>(null)

  useEffect(() => {
    if (typeof matchMedia !== 'function') return
    const query = matchMedia(MOUSE), change = () => setOn(query.matches)
    query.addEventListener('change', change)
    return () => query.removeEventListener('change', change)
  }, [])

  useEffect(() => {
    if (!on) return
    const page = document.documentElement
    const at = { x: 0, y: 0 }, weight = { x: 0, y: 22, vx: 0, vy: 0 }
    let radius = 9, hot = false, seen = false, frame = 0
    const move = (e: PointerEvent) => {
      if (e.pointerType !== 'mouse') return
      const over = e.target instanceof Element ? e.target : null
      Object.assign(at, { x: e.clientX, y: e.clientY })
      if (!seen) {
        seen = true
        Object.assign(weight, { x: at.x, y: at.y + 22 })
        page.classList.add('anchor-cursor')
      }
      hot = !!over?.closest('a, button, label, summary, [data-hot]')
      root.current?.classList.toggle('hidden', !!over?.closest('input, textarea, select'))
    }
    const leave = () => root.current?.classList.add('hidden')
    const quiet = still()
    const loop = () => {
      if (quiet) Object.assign(weight, { x: at.x, y: at.y + 22, vx: 0, vy: 0 })
      weight.vx = (weight.vx + (at.x - weight.x) * 0.1) * 0.8
      weight.vy = (weight.vy + (at.y + 22 - weight.y) * 0.1) * 0.8
      weight.x += weight.vx
      weight.y += weight.vy
      const angle = Math.atan2(weight.y - at.y, weight.x - at.x), length = Math.min(58, Math.max(12, Math.hypot(weight.x - at.x, weight.y - at.y)))
      const x = Math.cos(angle) * length, y = Math.sin(angle) * length
      radius += ((hot ? 25 : 9) - radius) * 0.2
      root.current?.style.setProperty('transform', `translate(${at.x}px, ${at.y}px)`)
      line.current?.setAttribute('x2', String(x))
      line.current?.setAttribute('y2', String(y))
      ring.current?.setAttribute('r', String(radius))
      ring.current?.setAttribute('opacity', hot ? '1' : '0')
      anchor.current?.setAttribute('transform', `translate(${x} ${y}) rotate(${(angle * 180) / Math.PI - 90}) scale(${hot ? 0.72 : 0.95})`)
      frame = requestAnimationFrame(loop)
    }
    addEventListener('pointermove', move)
    page.addEventListener('pointerleave', leave)
    frame = requestAnimationFrame(loop)
    return () => {
      cancelAnimationFrame(frame)
      removeEventListener('pointermove', move)
      page.removeEventListener('pointerleave', leave)
      page.classList.remove('anchor-cursor')
    }
  }, [on])

  if (!on) return null
  return (
    <div ref={root} className="cursor" aria-hidden="true">
      <svg>
        <line ref={line} strokeWidth="2.5" strokeLinecap="round" />
        <circle ref={ring} className="ring" fill="none" strokeWidth="3" />
        <circle r="4.5" fill="var(--lime)" strokeWidth="2" />
        <g ref={anchor} fill="none" strokeWidth="3.6" strokeLinecap="round" strokeLinejoin="round">
          <circle cy="4" r="4" />
          <path d="M0 8V28M-6 13H6M-11 18C-11 25-6 29 0 29S11 25 11 18" />
        </g>
      </svg>
    </div>
  )
}

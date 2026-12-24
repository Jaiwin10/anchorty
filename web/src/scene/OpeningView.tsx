import { useEffect, useRef, useState, type RefObject } from 'react'
import s from './OpeningView.module.css'
import type { Scene } from './Scene'

/** What the loader can count: the 3D code is here, the first picture is drawn, or there won't be any. */
export type SceneStep = 'code' | 'drawn' | 'failed'
interface Props { words: RefObject<HTMLElement | null>[]; begun: boolean; still: boolean; onStep(step: SceneStep): void; /** The scene shows the words now, so the page needn't. */ onWords(drawn: boolean): void }

const FADE_MS = 500 // as in the stylesheet

/** The living sea behind the first screen. Until it arrives, or if it can't, a picture of it. */
export function OpeningView({ words, begun, still, onStep, onWords }: Props) {
  const canvas = useRef<HTMLCanvasElement>(null), scene = useRef<Scene>(undefined), [state, setState] = useState<'picture' | 'live' | 'broken'>('picture')
  const latest = useRef({ begun, still }), tell = useRef({ onStep, onWords }), nodes = useRef<HTMLElement[]>([])
  latest.current = { begun, still }
  tell.current = { onStep, onWords }

  useEffect(() => {
    let left = false, over = false, watch: IntersectionObserver | undefined, faded: ReturnType<typeof setTimeout> | undefined
    const broken = () => {
      over = true
      setState('broken')
      tell.current.onWords(false)
      tell.current.onStep('failed')
    }
    void (async () => {
      const { Scene } = await import('./Scene')
      if (left || !canvas.current) return
      tell.current.onStep('code')
      await document.fonts?.ready // the headline is drawn in its own letters
      if (left || !canvas.current) return
      const made = new Scene(canvas.current)
      made.onLost = broken
      scene.current = made
      nodes.current = words.flatMap((w) => (w.current ? [w.current] : []))
      made.set({ mode: 'opening', words: nodes.current, ...latest.current })
      watch = new IntersectionObserver((entries) => made.rest(!entries.at(-1)!.isIntersecting))
      watch.observe(canvas.current)
      setState('live')
      requestAnimationFrame(() => requestAnimationFrame(() => {
        if (left || over) return
        tell.current.onStep('drawn')
        // The page's own headline stays until the canvas has faded in over it.
        faded = setTimeout(() => { if (!over && made.showsWords) tell.current.onWords(true) }, FADE_MS + 100)
      }))
    })().catch(() => { if (!left) broken() })
    return () => {
      left = true
      clearTimeout(faded)
      watch?.disconnect()
      scene.current?.dispose()
      scene.current = undefined
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- once; the words stay the same elements
  }, [])
  useEffect(() => { scene.current?.set({ mode: 'opening', words: nodes.current, begun, still }) }, [begun, still])

  return (
    <div className={s.view} aria-hidden="true">
      <img src="/art/high.jpg" srcSet="/art/high-small.jpg 960w, /art/high.jpg 1600w" sizes="100vw" alt="" className={s.sea} />
      <img src="/art/anchor.webp" alt="" className={s.anchor} />
      {state !== 'broken' && <canvas ref={canvas} className={state === 'live' ? s.live : ''} />}
    </div>
  )
}

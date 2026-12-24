import { useEffect, useRef, useState, type Ref, useImperativeHandle } from 'react'
import type { BuildInput, Scene } from './Scene'
import { depthFor } from './layout'
import s from './SceneView.module.css'

export interface SceneHandle { jump(): void; fishAt(x: number, y: number): string | undefined }

/** The live sea. Loads apart from the rest of the app, and gives way to a still picture where 3D isn't available. */
export function SceneView({ ref, startAt = 'beginning', onUnder, ...input }: Omit<BuildInput, 'mode'> & { ref?: Ref<SceneHandle>; startAt?: 'beginning' | 'now'; onUnder?(under: boolean): void }) {
  const canvas = useRef<HTMLCanvasElement>(null), scene = useRef<Scene>(undefined), latest = useRef(input), jumpFirst = useRef(startAt === 'now')
  const [broken, setBroken] = useState(false), [ready, setReady] = useState(false)
  const told = useRef(onUnder)
  latest.current = input
  told.current = onUnder

  useEffect(() => {
    let left = false
    import('./Scene').then(({ Scene }) => {
      if (left || !canvas.current) return
      const made = new Scene(canvas.current)
      made.onLost = () => setBroken(true)
      made.onUnder = (now) => told.current?.(now)
      scene.current = made
      made.set({ mode: 'build', ...latest.current })
      if (jumpFirst.current) made.jump()
      setReady(true)
    }).catch(() => { if (!left) setBroken(true) })
    return () => {
      left = true
      scene.current?.dispose()
      scene.current = undefined
    }
  }, [])
  useEffect(() => { scene.current?.set({ mode: 'build', ...latest.current }) }, [input.build, input.files, input.still, input.panel, input.picked])
  useImperativeHandle(ref, () => ({
    jump() {
      jumpFirst.current = true
      scene.current?.jump()
    },
    fishAt: (x, y) => scene.current?.fishAt(x, y),
  }), [])

  const depth = depthFor(input.build), pictureOnly = broken || !ready
  useEffect(() => { if (pictureOnly) told.current?.(depth > 0.05) }, [pictureOnly, depth])
  return (
    <div className={s.view} aria-hidden="true">
      <img src={`/art/${depth === 1 ? 'floor' : depth > 0.6 ? 'deeper' : depth > 0.05 ? 'deep' : 'high'}.jpg`} alt="" />
      {!broken && <canvas ref={canvas} className={ready ? s.ready : ''} />}
    </div>
  )
}

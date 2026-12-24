import { useCallback, useEffect, useRef, useState, type FormEvent, type KeyboardEvent, type RefObject } from 'react'
import { useNavigate } from 'react-router'
import { loadDraft } from '../create/draftStore'
import { OpeningView, type SceneStep } from '../scene/OpeningView'
import { Button, ButtonLink } from '../ui/Button'
import { Sheet } from '../ui/Sheet'
import { useStill } from '../ui/useStill'
import { Loader, shouldGreet } from './Loader'
import s from './Opening.module.css'

const WORTH: Record<SceneStep | 'fonts', number> = { fonts: 0.25, code: 0.45, drawn: 0.3, failed: 1 }

/** The first screen: what this is, and a place to start straight away. */
interface Props { idea: string; onIdea(idea: string): void; onBegin(): void; /** What the liquid must not flow over. */ keepClear: RefObject<HTMLElement | null>[] }
export function Opening({ idea, onIdea, onBegin, keepClear }: Props) {
  const navigate = useNavigate(), still = useStill()
  const [greeting, setGreeting] = useState(shouldGreet), [progress, setProgress] = useState(0), [drawn, setDrawn] = useState(false)
  const [draft] = useState(loadDraft)
  const title = useRef<HTMLHeadingElement>(null), lead = useRef<HTMLParagraphElement>(null)

  const step = useCallback((what: SceneStep | 'fonts') => setProgress((p) => Math.min(1, p + WORTH[what])), [])
  useEffect(() => {
    if (document.fonts) void document.fonts.ready.then(() => step('fonts'))
    else step('fonts')
  }, [step])

  useEffect(() => { if (still) setGreeting(false) }, [still]) // animations can be switched off at any moment

  function start(e?: FormEvent) {
    e?.preventDefault()
    onBegin()
    navigate('/new')
  }
  const enter = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing) return
    e.preventDefault()
    start()
  }
  const underway = !!(draft.id || draft.description.trim())
  return (
    <section className={s.opening} data-drawn={drawn || undefined}>
      <OpeningView words={[title, lead, ...keepClear]} begun={!greeting} still={still} onStep={step} onWords={setDrawn} />
      <div className={s.content}>
        <div className={s.words}>
          <h1 ref={title}>Build an agent that holds.</h1>
          <p ref={lead}>Describe it, add your files, and watch it get tested before anyone relies on it.</p>
        </div>
        <Sheet stitched className={s.compose}>
          <form onSubmit={start}>
            <label htmlFor="what">What should it do?</label>
            <textarea id="what" rows={2} maxLength={4000} placeholder="Answer HR questions for our staff, using our policies" value={idea} onChange={(e) => onIdea(e.target.value)} onKeyDown={enter} />
            <div className={s.row}>
              <Button type="submit" className={s.go}>Build this agent</Button>
              {underway && <ButtonLink kind="quiet" to="/new">Carry on where you left off</ButtonLink>}
            </div>
          </form>
        </Sheet>
      </div>
      {greeting && <Loader progress={progress} onDone={() => setGreeting(false)} />}
    </section>
  )
}

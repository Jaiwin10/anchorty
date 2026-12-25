import { useRef, type ReactNode } from 'react'
import { clearDraft, loadDraft, saveDraft } from '../create/draftStore'
import { useKept } from '../create/useKept'
import { LegalLinks } from '../legal/Legal'
import { ButtonLink } from '../ui/Button'
import { useTitle } from '../ui/Page'
import { Who } from '../ui/Who'
import { Carousel } from './Carousel'
import { Examples } from './Examples'
import s from './Home.module.css'
import { Opening } from './Opening'
import { Steps } from './Steps'

export function Home() {
  useTitle('Agents tested before you share them')
  const [idea, setIdea, forget] = useKept('anchorty-idea', '')
  const brand = useRef<HTMLSpanElement>(null), link = useRef<HTMLSpanElement>(null)

  /** Every way to start takes what was typed along. A new idea gets a new agent, not the files of the last one. */
  function begin() {
    const words = idea.trim(), old = loadDraft()
    if (!words) return
    if (old.id && old.description.trim() !== words) {
      clearDraft()
      if (old.provider) saveDraft({ provider: old.provider })
    }
    saveDraft({ description: words })
    forget()
  }
  return (
    <div className={s.home}>
      <header className={s.top}>
        <span ref={brand} className={s.brand}>anchorty</span>
        <span ref={link} className={s.links}><span className={s.build}><ButtonLink kind="quiet" to="/new" onClick={begin}>Build an agent</ButtonLink></span><Who /></span>
      </header>
      <main>
        <Opening idea={idea} onIdea={setIdea} onBegin={begin} keepClear={[brand, link]} />
        <Water picture="deep" className={s.wide}>
          <div className={s.words}><h2>Every answer here was really tested</h2><p>These are real questions two example agents were asked. The ones they got wrong are here too.</p></div>
          <Carousel />
        </Water>
        <Water picture="deeper"><h2>Down it goes</h2><Steps /></Water>
        <Water picture="floor" className={s.floor}>
          <div className={`${s.sand} felt`} aria-hidden="true" />
          <h2>One is ready. One isn’t.</h2>
          <Examples />
          <div className={s.end}><ButtonLink to="/new" onClick={begin} className={s.biggest}>Build an agent</ButtonLink></div>
          <footer className={s.foot}><LegalLinks /></footer>
        </Water>
      </main>
    </div>
  )
}

/** A stretch of sea whose stitched top edge laps over the one above. */
function Water({ picture, className = '', children }: { picture: string; className?: string; children: ReactNode }) {
  return (
    <section className={`${s.water} ${className}`}>
      <div className={s.sea} aria-hidden="true"><img src={`/art/${picture}.jpg`} alt="" loading="lazy" /></div>
      <svg className={s.seam} viewBox="0 0 1200 60" preserveAspectRatio="none" aria-hidden="true"><path d="M0 34C150 4 300 4 450 30S750 62 900 34 1100 10 1200 34" /></svg>
      {children}
    </section>
  )
}

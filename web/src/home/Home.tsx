import type { ReactNode } from 'react'
import { ButtonLink } from '../ui/Button'
import { useTitle } from '../ui/Page'
import { Carousel } from './Carousel'
import { Examples } from './Examples'
import s from './Home.module.css'
import { Opening } from './Opening'
import { Steps } from './Steps'

export function Home() {
  useTitle('Agents tested before you share them')
  return (
    <div className={s.home}>
      <header className={s.top}>
        <span className={s.brand}>anchorty</span>
        <ButtonLink kind="quiet" to="/new">Build an agent</ButtonLink>
      </header>
      <main>
        <Opening />
        <Water picture="deep" className={s.wide}>
          <div className={s.words}><h2>Every answer here was really tested</h2><p>These are real questions two example agents were asked. The ones they got wrong are here too.</p></div>
          <Carousel />
        </Water>
        <Water picture="deeper"><h2>Down it goes</h2><Steps /></Water>
        <Water picture="floor" className={s.floor}>
          <div className={`${s.sand} felt`} aria-hidden="true" />
          <h2>One is ready. One isn’t.</h2>
          <Examples />
          <div className={s.end}><ButtonLink to="/new" className={s.biggest}>Build an agent</ButtonLink></div>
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

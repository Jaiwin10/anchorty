import { NavLink } from 'react-router'
import s from './RopeNav.module.css'

export interface Knot { to: string; label: string; /** Why it can't be opened yet. */ later?: string }

/** The way around an agent: knots on a rope, down the side or across the top of a phone. */
export function RopeNav({ label, knots }: { label: string; knots: Knot[] }) {
  return (
    <nav aria-label={label} className={s.rope}>
      <ul>
        {knots.map((k) => (
          <li key={k.to}>
            {k.later ? <span className={s.later}>{k.label}<small>{k.later}</small></span> : <NavLink to={k.to} className={({ isActive }) => (isActive ? s.on! : '')}>{k.label}</NavLink>}
          </li>
        ))}
      </ul>
      <img src="/art/anchor.webp" alt="" />
    </nav>
  )
}

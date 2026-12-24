import type { HTMLAttributes } from 'react'
import s from './Sheet.module.css'

type Props = HTMLAttributes<HTMLElement> & { stitched?: boolean; colour?: 'cream' | 'sky' | 'navy'; as?: 'section' | 'div' | 'li' }
/** A piece of felt to read from. `stitched` is for the one that matters most on a screen. */
export function Sheet({ stitched, colour = 'cream', as: Tag = 'div', className = '', ...rest }: Props) {
  return <Tag {...rest} className={`${s.sheet} ${s[colour]} ${stitched ? s.stitched : ''} felt ${className}`} />
}

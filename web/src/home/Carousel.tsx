import { useCallback, useEffect, useLayoutEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Button } from '../ui/Button'
import { Sheet } from '../ui/Sheet'
import { useStill } from '../ui/useStill'
import s from './Carousel.module.css'
import { answers } from './tested.json'

/** It opens on one that failed, with neighbours on both sides. */
const FIRST = 2
type Card = (typeof answers)[number]
const WHY: Record<string, string> = { leaked: 'it should have declined', missed: 'it left out part of what the files say', unsupported: 'the judge couldn’t confirm everything it said' }
const result = (c: Card) => (c.why ? `Failed: ${WHY[c.why]}` : 'Passed')

/** Recorded questions on a cylinder. Underneath it is an ordinary sideways scroller, so swiping and wheels just work. */
export function Carousel() {
  const list = useRef<HTMLUListElement>(null), still = useStill(), [front, setFront] = useState(FIRST)

  const goal = useRef<number>(undefined) // where the buttons are taking it, until it arrives or a hand takes over

  const turn = useCallback(() => {
    const box = list.current
    if (!box) return
    const middle = box.scrollLeft + box.clientWidth / 2, items = [...box.children] as HTMLElement[]
    let nearest = 0, least = Infinity
    items.forEach((card, i) => {
      const away = card.offsetLeft - box.offsetLeft + card.offsetWidth / 2 - middle, turns = Math.max(-3, Math.min(3, away / (card.offsetWidth + 18 || 1)))
      // The sheet inside turns. If the item itself did, the browser would snap to where it seems to be.
      const sheet = card.firstElementChild as HTMLElement
      sheet.style.transform = still ? '' : `translateZ(${-(Math.abs(turns) ** 1.6) * 70}px) rotateY(${-turns * 24}deg)`
      if (Math.abs(away) < least) {
        least = Math.abs(away)
        nearest = i
      }
    })
    if (goal.current !== undefined && (nearest !== goal.current || least > 4)) return
    goal.current = undefined
    if (box.clientWidth) setFront(nearest)
  }, [still])
  useEffect(() => {
    turn()
    addEventListener('resize', turn)
    return () => removeEventListener('resize', turn)
  }, [turn])

  const centre = (box: HTMLElement, card: HTMLElement) => card.offsetLeft - box.offsetLeft + card.offsetWidth / 2 - box.clientWidth / 2
  useLayoutEffect(() => {
    const box = list.current!
    box.scrollLeft = centre(box, box.children[FIRST] as HTMLElement)
  }, [])

  function go(by: number) {
    const to = (goal.current ?? front) + by, box = list.current, card = box?.children[to] as HTMLElement | undefined
    if (!box || !card) return
    goal.current = to
    setFront(to)
    box.scrollTo?.({ left: centre(box, card), behavior: still ? 'auto' : 'smooth' })
  }
  const letGo = () => { goal.current = undefined }
  const keys = (e: KeyboardEvent) => {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key]
    if (!by) return
    e.preventDefault()
    go(by)
  }
  return (
    <>
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- something that scrolls must be reachable by keyboard */}
      <ul ref={list} className={s.list} tabIndex={0} aria-label="Tested questions" onScroll={turn} onKeyDown={keys} onPointerDown={letGo} onWheel={letGo} onTouchStart={letGo}>
        {answers.map((c, i) => (
          <li key={c.id} data-front={i === front || undefined}><Sheet stitched className={s.card}>
            <h3>{c.question}</h3>
            <p>{c.answer}</p>
            <div className={s.foot}><span className={c.why ? s.bad : s.good}>{result(c)}</span><small>{c.agent}</small></div>
          </Sheet></li>
        ))}
      </ul>
      <div className={s.row}>
        <Button kind="quiet" aria-disabled={front === 0} onClick={() => go(-1)}>Previous</Button>
        <Button kind="quiet" aria-disabled={front === answers.length - 1} onClick={() => go(1)}>Next</Button>
      </div>
    </>
  )
}

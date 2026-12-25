import s from './Steps.module.css'

const STEPS = [
  ['Describe it', 'One sentence and your files. It asks five questions at most.'],
  ['Talk to it', 'A draft is ready to chat with before testing starts. It’s marked untested until then.'],
  ['Watch it get tested', 'It answers questions written from your own files, then gets repaired where it failed.'],
  ['Share the proof', 'A link anyone can chat with, next to a page showing the score and the weak spots.'],
] as const
const ART: Record<number, string[]> = { 1: ['octo-cream'], 2: ['fish-pass', 'fish-fail', 'fish-pass'], 3: ['octo-sky'] }

export function Steps() {
  return (
    <ol className={s.steps} aria-label="How it works">
      {STEPS.map(([title, text], i) => (
        <li key={title}>
          <div><h3>{title}</h3><p>{text}</p></div>
          {ART[i] && <div className={s.art} aria-hidden="true">{ART[i].map((a, k) => <img key={k} src={`/art/${a}.webp`} alt="" loading="lazy" />)}</div>}
        </li>
      ))}
    </ol>
  )
}

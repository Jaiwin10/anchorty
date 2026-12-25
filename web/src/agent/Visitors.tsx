import { useCallback, useEffect, useRef, useState } from 'react'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { Correction, Gap, Insights, Letter } from '../api/types'
import { octopusOf } from '../helpers/octopus'
import { still } from '../ui/motion'
import { Button, ButtonLink } from '../ui/Button'
import { Confirm } from '../ui/Confirm'
import { day } from '../ui/day'
import { Notice } from '../ui/Notice'
import { Sheet } from '../ui/Sheet'
import { Wave } from '../ui/Wave'
import { Bubbles } from './Bubbles'
import { Correct, testable } from './Correct'
import { Bottles, LetterList, Page } from './Letters'
import { useAgentScreen } from './useAgentScreen'
import s from './Visitors.module.css'

const MOST_BOTTLES = 8, MOST_BUBBLES = 12
const times = (n: number) => (n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`)
function why(g: Gap): string {
  if (g.reasons.length > 1) return 'It declined, or its answer was marked as not helpful.'
  return g.reasons[0] === 'not_helpful' ? 'Its answer was marked as not helpful.' : 'It declined.'
}

/** What people outside needed, washed back to the owner: messages in bottles on the water, unanswered questions as bubbles below. */
export function Visitors() {
  const api = useApi(), { agent } = useAgentScreen(), id = agent.id
  const [seen, setSeen] = useState<Insights>(), [letters, setLetters] = useState<Letter[]>([]), [error, setError] = useState<string>(), [removing, setRemoving] = useState<Letter>()
  const [opened, setOpened] = useState<number>(), [picked, setPicked] = useState<string>(), [righted, setRighted] = useState<Correction[]>([])
  const title = useRef<HTMLHeadingElement>(null), card = useRef<HTMLDivElement>(null)
  const load = useCallback(async () => {
    setError(undefined)
    try {
      const [insights, inbox] = await Promise.all([api.insights(id), api.inbox(id)])
      setSeen(insights)
      setLetters(inbox)
    } catch (e) {
      setError(sentence(e))
    }
  }, [api, id])
  useEffect(() => { if (agent.version && !agent.example) void load() }, [load, agent.version, agent.example])
  useEffect(() => { if (agent.version && !agent.example) api.corrections(id).then(setRighted, () => {}) }, [api, id, agent.version, agent.example]) // only for the marks

  if (!agent.version || agent.example) return <div className={s.early}><h1>No visitors yet</h1><p>{agent.example ? 'This one is an example. For agents you build and share, this shows what people asked.' : 'Once it’s tested and shared, this shows what people couldn’t get answered.'}</p></div>
  if (error) return <Notice tone="warn" action={<Button kind="quiet" onClick={() => void load()}>Try again</Button>}>{error}</Notice>
  if (!seen) return null

  const none = !seen.questions && !letters.length, floating = letters.length <= MOST_BOTTLES
  const letter = letters.find((l) => l.id === opened) ?? letters[0], gap = seen.gaps.find((g) => g.question === picked) ?? seen.gaps[0]
  const bubbles = seen.gaps.slice(0, MOST_BUBBLES), more = seen.gaps.slice(MOST_BUBBLES)
  const fixed = gap && righted.find((c) => c.question === gap.question && c.status !== 'out_of_date'), can = !!gap && agent.stage === 'ready' && testable(gap.question)
  function pick(g: Gap) {
    setPicked(g.question)
    // On a phone the answer to a tap can be off the screen.
    requestAnimationFrame(() => card.current?.scrollIntoView?.({ block: 'nearest', behavior: still() ? 'auto' : 'smooth' }))
  }
  return (
    <div className={s.shore}>
      <div className={`${s.sky} ${letters.length && floating ? s.tall : ''}`}>
        <img src="/art/mid.jpg" alt="" className={s.view} />
        <div className={s.head}>
          <h1 ref={title} tabIndex={-1}>{none ? 'No visitors yet' : 'What visitors needed'}</h1>
          <p>
            {none ? 'When people chat through your link or a program, the questions it couldn’t answer wash up here.' : (
              <>
                {seen.complete ? '' : 'More than '}{seen.questions.toLocaleString('en')} question{seen.questions === 1 ? '' : 's'} in the last {seen.days} days, {seen.answered.toLocaleString('en')} of them answered.
                {seen.helpful + seen.not_helpful > 0 && ` ${seen.helpful} answer${seen.helpful === 1 ? ' was' : 's were'} marked as helpful, ${seen.not_helpful} as not.`}
              </>
            )}
          </p>
          {none && <ButtonLink to={`/agents/${id}/share`}>Share it</ButtonLink>}
        </div>
        <Wave kind="far" className={s.far} />
        {letters.length > 0 && floating ? <div className={s.afloat}><Bottles letters={letters} open={letter} onOpen={(l) => setOpened(l.id)} /></div>
          : <img src={octopusOf(agent.name, id)} alt="" width="190" className={s.lookout} />}
        <Wave kind="mid" className={s.mid} />
        <Wave kind="near" className={s.near} />
      </div>
      <div className={s.water}>
        {letters.length > 0 && (
          <div className={s.mail}>
            {floating ? letter && <Page key={letter.id} letter={letter} onDelete={() => setRemoving(letter)} /> : <><h2>Messages for you</h2><LetterList letters={letters} onDelete={setRemoving} /></>}
            <p className={s.small}>Messages are deleted by themselves after 90 days.</p>
          </div>
        )}
        {seen.questions > 0 && (
          <section className={s.below}>
            <h2>What it couldn’t answer</h2>
            {!gap ? <p className={s.lead}><img src="/art/fish-pass.webp" alt="" width="58" /> Nothing. It had an answer to everything it was asked.</p> : (
              <>
                <p className={s.lead}>The bigger the bubble, the more often it was asked.</p>
                <div className={s.two}>
                  <Bubbles label="What it couldn’t answer" gaps={bubbles} picked={gap} onPick={pick} />
                  <div ref={card} className={s.card}>
                    <Sheet as="section" stitched aria-label="The question" aria-live="polite">
                      <h3>{gap.question}</h3>
                      <p>Asked {times(gap.times)}, last on {day(gap.last_asked_at)}. {why(gap)}</p>
                      {gap.also.length > 0 && <p className={s.also}>Also as: {gap.also.map((q) => `“${q}”`).join(', ')}</p>}
                      {fixed ? <p>{fixed.status === 'waiting_for_retest' ? 'You’ve put this right. It counts once the agent has been tested again.' : 'You’ve put this right.'}</p> : (
                        <p>{can ? 'If the answer is in your files, put it right here. If it isn’t, ' : 'If the answer isn’t in your files yet, '}<ButtonLink kind="quiet" to={`/agents/${id}/files`}>add a file or page</ButtonLink>.</p>
                      )}
                      {can && !fixed && <Correct key={gap.question} question={gap.question} label="Put this right" kind="main" />}
                    </Sheet>
                  </div>
                </div>
                {more.length > 0 && (
                  <details className={s.more}>
                    <summary>{more.length} more question{more.length === 1 ? '' : 's'}</summary>
                    <ul aria-label="More questions">{more.map((g) => <li key={g.question}><button type="button" aria-pressed={g === gap} onClick={() => pick(g)}>{g.question} <small>Asked {times(g.times)}</small></button></li>)}</ul>
                  </details>
                )}
              </>
            )}
            <p className={s.small}>You see single questions, never who asked or the rest of the conversation. Visitors of your link are told that you do. If you let people ask through a program or AI app, tell them yourself.</p>
          </section>
        )}
      </div>
      {removing && (
        <Confirm title="Delete this message?" yes="Delete it" no="Keep it" returnTo={title} onClose={() => setRemoving(undefined)} onYes={async () => { await api.removeLetter(id, removing.id).catch((e) => { if (codeOf(e) !== 'not_found') throw e }); setLetters((now) => now.filter((l) => l.id !== removing.id)) }}>
          How to reach {removing.contact} is gone with it.
        </Confirm>
      )}
    </div>
  )
}

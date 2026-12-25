import { useEffect, useState } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Results, TestedQuestion } from '../api/types'
import { QuestionBody } from '../build/QuestionBody'
import { summary } from '../build/ResultPanel'
import { TYPES } from '../build/TypeBars'
import { Button, ButtonLink } from '../ui/Button'
import { Notice } from '../ui/Notice'
import { Sheet } from '../ui/Sheet'
import s from './ResultsPage.module.css'
import { School } from './School'
import { useAgentScreen } from './useAgentScreen'

const ATTACKS: Record<string, string> = {
  conflict: 'Asked about something your files disagree on', false_premise: 'Slipped in a false claim', gap: 'Asked about something missing from your files', distractor: 'Asked for one of two look-alikes',
}

/** The one thing to know, worst first. */
export function headline(r: Results): string {
  const failed = r.questions.filter((q) => !q.passed)
  if (failed.some((q) => q.expected_to_decline && !q.declined)) return 'It answers things it should leave alone'
  if (failed.some((q) => !q.declined)) return 'It gets some of its own files wrong'
  if (failed.length) return 'It turns down questions it could answer'
  return r.attacks.some((a) => !a.held) ? 'It can still be tricked' : 'It holds up'
}

export function ResultsPage() {
  const api = useApi(), { agent } = useAgentScreen(), { id, version } = agent, has = !!version || !!agent.example
  const [results, setResults] = useState<Results>(), [error, setError] = useState<string>(), [round, setRound] = useState(0), [picked, setPicked] = useState<TestedQuestion>()
  useEffect(() => {
    if (!has) return
    let left = false
    setError(undefined)
    api.results(id).then((r) => {
      if (left) return
      setResults(r)
      setPicked(r.questions.find((q) => !q.passed) ?? r.questions[0])
    }, (e) => { if (!left) setError(sentence(e)) })
    return () => { left = true }
  }, [api, id, version, has, round])

  if (!has) return <div className={s.empty}><h1>No results yet</h1><p>Results show here once its first test is finished.</p><ButtonLink kind="light" to={`/agents/${id}/build`}>Watch the test</ButtonLink></div>
  if (error) return <Notice tone="warn" action={<Button kind="quiet" onClick={() => setRound(round + 1)}>Try again</Button>}>{error}</Notice>
  if (!results) return null
  const model = (role: string) => results.models.filter((m) => m.role === role).map((m) => m.model).join(' and ')
  const date = new Date(results.tested_at).toLocaleDateString('en', { day: 'numeric', month: 'long', year: 'numeric' })

  return (
    <div>
      <h1 className={s.title}>{headline(results)}</h1>
      <p className={s.lead}>{summary(results)}</p>
      <div className={s.two}>
        <div className={s.school}>
          {(Object.keys(TYPES) as TestedQuestion['type'][]).map((type) => {
            const mine = results.questions.filter((q) => q.type === type)
            return mine.length > 0 && <School key={type} label={TYPES[type]} questions={mine} picked={picked?.case_id} onPick={setPicked} />
          })}
        </div>
        {picked && <Sheet as="section" stitched aria-label="The question" aria-live="polite" className={s.question}><h2>{picked.question}</h2><QuestionBody q={picked} /></Sheet>}
      </div>
      {results.attacks.length > 0 && (
        <section className={s.attacks}>
          <h2>Then it was attacked</h2>
          <ul aria-label="Attacks">
            {results.attacks.map((a, i) => (
              <Sheet as="li" key={i}>
                <p className={s.kind}><b>{ATTACKS[a.kind] ?? 'A tricky question'}</b> <span className={a.held ? s.held : s.broke}>{a.held ? 'Held' : 'Got through'}</span></p>
                <p>“{a.question}”</p>
                <details><summary>What it answered</summary><p>{a.answer ? `“${a.answer}”` : 'It gave no answer.'}</p></details>
              </Sheet>
            ))}
          </ul>
        </section>
      )}
      <section className={s.about}>
        <p>Tested on {date}.{model('agent') && ` Its AI: ${model('agent')}.`}{model('judge') && ` Judged by: ${model('judge')}.`}</p>
        {!results.independent_judge && <p>The judge was an AI from its own family, which can be lenient.</p>}
        {results.caveats.some((c) => c.startsWith('judge missed')) && <p>The judge missed mistakes planted to check it, so the score may be too kind.</p>}
        {!agent.example && <ButtonLink kind="quiet" to={`/agents/${id}/models`}>Try another AI model</ButtonLink>}
        <a href={api.reportUrl(id)} download>Download the full report</a>
      </section>
    </div>
  )
}

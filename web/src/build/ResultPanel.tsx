import type { Results } from '../api/types'
import { GuestNote } from '../ui/GuestNote'
import { ButtonLink } from '../ui/Button'
import { Sheet } from '../ui/Sheet'
import { captionFor } from './captions'
import type { BuildState } from './buildState'
import s from './ResultPanel.module.css'
import { TypeBars } from './TypeBars'

const count = (n: number, one: string, many: string) => (n === 1 ? one : many.replace('#', String(n)))

/** What a person should know first, built only from the numbers in the results. */
export function summary(r: Results): string {
  const failed = r.questions.filter((q) => !q.passed), leaked = failed.filter((q) => q.expected_to_decline && !q.declined).length, short = failed.length - leaked
  const parts = [`It passed ${r.questions.length - failed.length} of ${r.questions.length} questions.`]
  if (leaked) parts.push(count(leaked, 'It answered one it should have declined.', 'It answered # it should have declined.'))
  if (short) parts.push(count(short, 'One answer fell short.', '# answers fell short.'))
  const broke = r.attacks.filter((a) => !a.held).length
  if (r.attacks.length) parts.push(broke ? `${broke} of ${r.attacks.length} attacks got through.` : `None of ${r.attacks.length} attacks got through.`)
  if (r.unfinished.length) parts.push('Some steps didn’t run, because the build ran out of AI allowance.')
  return parts.join(' ')
}

export function ResultPanel({ id, state, results, retested = false, onOpen }: { id: string; retested?: boolean; state: BuildState; results: Results; onOpen(key: string): void }) {
  return (
    <Sheet as="section" aria-label="Result" className={s.panel}>
      <h1>{captionFor(state).title}</h1>
      {state.reason?.code === 'new_version_held_back' && <p>{`Version ${state.reason.version} did worse in its test, so version ${results.version} is still the current one. This is how version ${results.version} did:`}</p>}
      <p>{summary(results)}</p>
      {!results.independent_judge && <p className={s.note}>It was judged by an AI from its own family, which can be lenient.</p>}
      <TypeBars types={results.by_type} />
      <div className={s.row}><ButtonLink to={`/agents/${id}/chat`}>Chat with it</ButtonLink><ButtonLink kind="quiet" to={`/agents/${id}/results`}>See everything</ButtonLink>{retested ? <ButtonLink kind="quiet" to={`/agents/${id}/files`}>See what changed</ButtonLink> : <ButtonLink kind="quiet" to="/new">Build another</ButtonLink>}</div>
      <GuestNote className={s.note} />
      <h2>Every question, failures first</h2>
      <ul aria-label="Test questions" className={s.list}>
        {results.questions.map((q) => (
          <li key={q.case_id}>
            <button type="button" onClick={() => onOpen(q.case_id)} aria-label={`${q.passed ? 'Passed' : 'Failed'}: ${q.question}`}>
              <img src={`/art/fish-${q.passed ? 'pass' : 'fail'}.webp`} alt="" width="38" /><span>{q.question}</span>
            </button>
          </li>
        ))}
      </ul>
    </Sheet>
  )
}

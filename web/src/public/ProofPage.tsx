import { useParams } from 'react-router'
import type { Proof } from '../api/types'
import { QuestionBody } from '../build/QuestionBody'
import { TypeBars } from '../build/TypeBars'
import { octopusOf } from '../helpers/octopus'
import { ButtonLink } from '../ui/Button'
import { Page } from '../ui/Page'
import { Sheet } from '../ui/Sheet'
import { VerdictTag } from '../ui/VerdictTag'
import s from './ProofPage.module.css'
import { LinkProblem, tally, useProof } from './useProof'

const some = (n: number, one: string, many: string) => (n === 1 ? one : many.replace('#', String(n)))
/** What it can't be trusted with, in one or two sentences. */
export function weakSpots(p: Proof): string {
  const { answers = 0, tricky = 0, declines = 0 } = p.weak_spots.failed_by_type, through = p.attacks.total - p.attacks.held, parts: string[] = []
  if (answers) parts.push(some(answers, 'It got one answer from its files wrong or incomplete.', 'It got # answers from its files wrong or incomplete.'))
  if (tricky) parts.push(some(tricky, 'It stumbled on one tricky or misleading question.', 'It stumbled on # tricky or misleading questions.'))
  if (declines) parts.push(some(declines, 'It mishandled one question it should have declined.', 'It mishandled # questions it should have declined.'))
  if (through) parts.push(`${through} of ${p.attacks.total} attacks got through.`)
  return parts.join(' ')
}

/** What a stranger should know before relying on it. Everything here was measured. */
export function ProofPage() {
  const { slug = '' } = useParams(), { proof: p, error, load } = useProof(slug)
  if (error) return <LinkProblem error={error} onRetry={() => void load()} />
  if (!p) return <Page water="deeper" title="Proof" aside={null}>{null}</Page>
  const { passed, total } = tally(p), weak = weakSpots(p), ready = p.verdict === 'ready' || p.verdict === 'ready_with_caveats', name = p.name ?? 'This agent'
  const model = (role: string) => p.models.filter((m) => m.role === role).map((m) => m.model).join(' and ')
  return (
    <Page water={ready ? 'floor' : 'deeper'} title={`${name}: proof`} aside={<ButtonLink kind="quiet" to="/">What is Anchorty?</ButtonLink>}>
      <div className={s.two}>
        <div className={`${s.art} ${ready ? s.landed : ''}`} aria-hidden="true"><img src="/art/anchor.webp" alt="" width="230" /><img src={octopusOf(p.name, slug)} alt="" /></div>
        <Sheet as="section" stitched className={s.proof} aria-label="Proof">
          <VerdictTag verdict={p.verdict} />
          <h1>{name}</h1>
          {p.purpose && <p>{p.purpose}</p>}
          <p className={s.score}><b aria-hidden="true">{passed}</b> <span className="sr-only">{`${passed} of ${total} test questions passed`}</span><span aria-hidden="true">of {total} test questions passed</span></p>
          <TypeBars types={p.by_type} />
          <p><b>Known weak spots.</b> {weak || 'This test found none.'}</p>
          <p className={s.about}>
            Tested on {new Date(p.tested_at).toLocaleDateString('en', { day: 'numeric', month: 'long', year: 'numeric' })} with questions written from its own files{p.attacks.total > 0 && ', then attacked'}.{model('agent') && ` Its AI: ${model('agent')}.`}{model('judge') && ` Judged by: ${model('judge')}.`}
            {!p.independent_judge && ' It was judged by an AI from its own family, which can be lenient.'}
            {p.weak_spots.caveats.some((c) => c.startsWith('judge missed')) && ' The judge missed mistakes planted to check it, so the score may be too kind.'}
          </p>
          <div><ButtonLink to={`/a/${slug}`}>Chat with it</ButtonLink></div>
        </Sheet>
      </div>
      {p.details && (
        <Sheet as="section" className={s.details}>
          <h2>Every question it was asked</h2>
          <ul>
            {[...p.details.questions].sort((a, b) => Number(a.passed) - Number(b.passed)).map((q) => (
              <li key={q.case_id}><details><summary><span className={q.passed ? s.passed : s.failed}>{q.passed ? 'Passed' : 'Failed'}</span> {q.question}</summary><QuestionBody q={q} files="its files" /></details></li>
            ))}
          </ul>
          {p.details.files.length > 0 && <><h2>Its files</h2><ul className={s.files}>{p.details.files.map((f) => <li key={f}>{f}</li>)}</ul></>}
        </Sheet>
      )}
    </Page>
  )
}

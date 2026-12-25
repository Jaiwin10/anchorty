import { Quotes } from '../agent/Quotes'
import type { TestedQuestion } from '../api/types'
import s from './QuestionBody.module.css'

function why(q: TestedQuestion, files: string): string {
  if (q.passed) return q.expected_to_decline ? 'Passed. It was right to decline.' : 'Passed.'
  if (q.expected_to_decline && !q.declined) return `Failed. It should have declined, because ${files} don’t cover this.`
  if (q.declined) return `Failed. It declined, but ${files} do answer this.`
  return `Failed. The answer missed or got wrong something ${files} say.`
}

/** One test question after the test: what it answered, on what grounds, and why that passed or failed. */
export function QuestionBody({ q, files = 'your files' }: { q: TestedQuestion; /** Whose they are, for the reader. */ files?: string }) {
  const missing = !q.passed && !q.expected_to_decline ? q.expected : []
  return (
    <div className={s.body}>
      <p>{q.answer ? `“${q.answer}”` : 'It gave no answer.'}</p>
      <Quotes quotes={q.citations.filter((c) => c.quote)} />
      <p><b>{why(q, files)}</b></p>
      {missing.length > 0 && <><p>A full answer includes:</p><ul>{missing.map((m) => <li key={m}>{m}</li>)}</ul></>}
    </div>
  )
}

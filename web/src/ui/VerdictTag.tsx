import type { Verdict } from '../api/types'
import s from './VerdictTag.module.css'

export const VERDICTS: Record<Verdict, string> = {
  untested: 'Untested', testing: 'Testing', ready: 'Ready', ready_with_caveats: 'Ready, with caveats', not_ready: 'Not ready', not_built: 'Not built',
}
const TONE: Record<Verdict, string> = { untested: 'open', testing: 'open', ready: 'good', ready_with_caveats: 'good', not_ready: 'bad', not_built: 'bad' }

export function VerdictTag({ verdict }: { verdict: Verdict }) {
  return <span className={`${s.tag} ${s[TONE[verdict]]}`}>{VERDICTS[verdict]}</span>
}

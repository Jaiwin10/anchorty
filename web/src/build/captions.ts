import type { Conflict, Phase, Reason, Scan } from '../api/types'
import type { BuildState } from './buildState'

export interface Caption { title: string; body: string }

const PHASES: Record<Phase, Caption> = {
  reading: { title: 'Pulling in your files', body: 'Every page gets read from start to finish.' },
  checking: { title: 'Checking what they can back up', body: 'Topics your files don’t cover become things it declines.' },
  drafting: { title: 'Putting it together', body: 'It’s being given its instructions and your files. You’ll be able to chat with a draft shortly.' },
  comparing_files: { title: 'Looking for contradictions', body: 'Your files are compared with each other, word for word.' },
  writing_tests: { title: 'Writing its test', body: 'The questions come from your own files, including some it should refuse.' },
  testing: { title: 'Now it gets tested', body: 'Each fish is one question. Passes light up, failures sink. Click one to read it.' },
  repairing: { title: 'Repairing what failed', body: 'Its instructions get a targeted fix, then every question is asked again.' },
  attacking: { title: 'Now trying to break it', body: 'False claims, missing topics and trick questions, aimed at its weak spots.' },
  finishing: { title: 'Writing the report', body: 'Almost there.' },
}

export const scanCaption = (s: Scan): Caption => ({ title: 'Reading scanned pages', body: `Page ${s.done} of ${s.total}, now ${s.file}. Scans take longer than text.` })

export function captionFor(s: BuildState, conflicts: Conflict[] = []): Caption {
  if (s.stage === 'ready') {
    if (s.reason?.code === 'new_version_held_back') return { title: 'The new version isn’t used', body: '' }
    if (s.verdict === 'ready') return { title: 'It’s ready', body: '' }
    if (s.verdict === 'ready_with_caveats') return { title: 'Ready, with caveats', body: '' }
    return { title: 'Not ready yet', body: '' }
  }
  if (s.phase === 'comparing_files' && s.conflicts.length) {
    const first = conflicts.find((c) => c.key === s.conflicts[0]), more = s.conflicts.length - 1
    const said = first?.statements.map((x) => `${x.source} says ${x.value}`).join(', and ')
    return {
      title: s.conflicts.length === 1 ? 'Two files disagree' : `Your files disagree in ${s.conflicts.length} places`,
      body: `${said ? `On ${first!.subject.toLowerCase()}, ${said}.` : ''}${more > 0 ? ` There ${more === 1 ? 'is one more' : `are ${more} more`}.` : ''} It will mention both unless you decide.`.trim(),
    }
  }
  if (s.phase === 'repairing' && s.lastRepair)
    return s.lastRepair.kept
      ? { title: 'That repair helped', body: 'The better version stays. One more look at what still fails.' }
      : { title: 'That repair made it worse', body: 'So it was thrown away, and the earlier version stays.' }
  if (s.scan) return scanCaption(s.scan)
  return s.phase ? PHASES[s.phase] : { title: 'Getting started', body: 'You can close this page. The build carries on, and shows here when you come back.' }
}

export interface Stopped extends Caption { next: 'resume' | 'key' | 'files'; label: string }

function when(at: Reason['retry_at']): string {
  if (at === null || at === undefined) return ''
  const time = new Date(typeof at === 'number' ? at * 1000 : at)
  if (Number.isNaN(time.getTime())) return ''
  const today = time.toDateString() === new Date().toDateString()
  return ` It continues by itself ${today ? 'at' : 'on'} ${time.toLocaleString('en', { ...(today ? {} : { weekday: 'long' }), hour: 'numeric', minute: '2-digit' })}.`
}

/** Why a build isn't moving, and the one thing to do about it. */
export function whyStopped(reason: Reason | null, answered: number, payer: { provider?: string; free?: boolean } = {}): Stopped {
  const saved = answered ? `The ${answered} answers so far are saved.` : 'Everything finished so far is saved.'
  const again = { next: 'resume', label: 'Try again now' } as const
  switch (reason?.code) {
    case 'allowance_used_up':
      return { title: 'Resting for now', body: `Your AI key has used up its allowance. ${saved}${when(reason.retry_at)}`, ...again }
    case 'provider_unavailable':
      return { title: 'Resting for now', body: `The AI provider isn’t answering. ${saved}${when(reason.retry_at)}`, ...again }
    case 'key_refused':
      return { title: 'Your key was refused', body: `${payer.provider ?? 'The provider'} no longer accepts it. ${saved} Add a working key to carry on.`, next: 'key', label: 'Save key' }
    case 'key_missing':
      return { title: 'It needs an AI key', body: `The key this build was using is gone. ${saved} Add one to carry on.`, next: 'key', label: 'Save key' }
    case 'stopped_by_user':
      return { title: 'You stopped this build', body: `${saved} It can carry on from there.`, next: 'resume', label: 'Carry on' }
    case 'token_budget_spent':
      if (payer.free) return { title: 'The free build is used up', body: `It ran out before the end. ${saved} Add your own AI key to finish it.`, next: 'key', label: 'Save key' }
      return { title: 'It reached its spending limit', body: `This build used all the AI tokens one build is allowed. ${saved} Carrying on allows it half as much again.`, next: 'resume', label: 'Carry on' }
    case 'too_little_material':
      return { title: 'Not enough to test it on', body: 'Your files are too short to write a fair test from. Add more here, then build it again.', next: 'files', label: 'Build it again' }
    case 'no_readable_files':
      return { title: 'None of the files can be read', body: 'There was no text in any of them. Add some that have text in them.', next: 'files', label: 'Build it again' }
    case 'model_answer_unusable':
      return { title: 'The AI got muddled', body: `It kept giving answers that couldn’t be used. ${saved} Trying again usually works.`, next: 'resume', label: 'Build it again' }
    default:
      return { title: 'Something broke on our side', body: `The build stopped before it was finished. ${saved}`, next: 'resume', label: 'Build it again' }
  }
}

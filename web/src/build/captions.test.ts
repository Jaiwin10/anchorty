import { expect, test } from 'vitest'
import { captionFor, whyStopped } from './captions'
import { emptyBuild, type BuildState } from './buildState'

const at = (s: Partial<BuildState>) => captionFor({ ...emptyBuild, ...s })
test.each<[string, Partial<BuildState>, string]>([
  ['reading', { phase: 'reading' }, 'Pulling in your files'],
  ['checking', { phase: 'checking' }, 'Checking what they can back up'],
  ['drafting', { phase: 'drafting' }, 'Putting it together'],
  ['a conflict', { phase: 'comparing_files', conflicts: ['k0'] }, 'Two files disagree'],
  ['testing', { phase: 'testing' }, 'Now it gets tested'],
  ['the first repair', { phase: 'repairing' }, 'Repairing what failed'],
  ['a thrown-away repair', { phase: 'repairing', lastRepair: { kept: false, score: 0.7 } }, 'That repair made it worse'],
  ['a repair that was kept', { phase: 'repairing', lastRepair: { kept: true, score: 0.8 } }, 'That repair helped'],
  ['attacks', { phase: 'attacking' }, 'Now trying to break it'],
  ['not ready', { stage: 'ready', verdict: 'not_ready' }, 'Not ready yet'],
  ['ready', { stage: 'ready', verdict: 'ready' }, 'It’s ready'],
  ['ready with caveats', { stage: 'ready', verdict: 'ready_with_caveats' }, 'Ready, with caveats'],
])('%s', (_name, state, title) => { expect(at(state).title).toBe(title) })

test('the conflict names both sides once they are known', () => {
  const { body } = captionFor({ ...emptyBuild, phase: 'comparing_files', conflicts: ['k0'] }, [{ key: 'k0', subject: 'Annual leave', attribute: 'days', ruling: null, applied: false, statements: [
    { claim_id: 'a', source: 'handbook.pdf', quote: '', value: '22 days' }, { claim_id: 'b', source: 'leave.pdf', quote: '', value: '24 days' }] }])
  expect(body).toContain('handbook.pdf says 22 days')
  expect(body).toContain('leave.pdf says 24 days')
})

test('no caption uses the words of the machinery', () => {
  const all = ['reading', 'checking', 'drafting', 'comparing_files', 'writing_tests', 'testing', 'repairing', 'attacking', 'finishing'] as const
  for (const phase of all) expect(Object.values(at({ phase })).join(' ')).not.toMatch(/groundab|undertow|iteration|\beval|red-team/i)
})

test.each(['allowance_used_up', 'provider_unavailable', 'key_refused', 'key_missing', 'stopped_by_user', 'token_budget_spent', 'too_little_material', 'no_readable_files', 'model_answer_unusable', 'worker_lost', 'internal_error', 'something_new'])('%s gives a reason and a next step', (code) => {
  const why = whyStopped({ code }, 13)
  expect(why.title.length).toBeGreaterThan(5)
  expect(why.body.length).toBeGreaterThan(20)
  expect(['resume', 'key', 'files']).toContain(why.next)
})

test('a pause says what is saved, and when it continues only if that is known', () => {
  const at3 = new Date()
  at3.setHours(15, 5, 0, 0)
  expect(whyStopped({ code: 'allowance_used_up', retry_at: at3.toISOString() }, 13).body).toMatch(/13 answers so far are saved.*(3:05|15:05)/s)
  expect(whyStopped({ code: 'allowance_used_up', retry_at: null }, 13).body).not.toMatch(/\d:\d\d/)
  expect(whyStopped({ code: 'allowance_used_up', retry_at: at3.getTime() / 1000 }, 0).body).toMatch(/3:05|15:05/)
})

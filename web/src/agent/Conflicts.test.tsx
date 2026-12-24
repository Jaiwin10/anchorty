import { screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type { Conflict } from '../api/types'
import { anAgent, pretend } from './testing'

vi.mock('../scene/SceneView', () => ({ SceneView: () => null }))
const side = (name: RegExp) => screen.findByRole('radio', { name })

async function open(change?: (c: Conflict) => Conflict[]) {
  const made = await anAgent(), [c] = await made.api.conflicts(made.id)
  if (change) made.api.conflicts = async () => change(c!)
  return { ...made, c: c!, rule: vi.spyOn(made.api, 'rule') }
}

test('both sides show what they say, word for word, and where', async () => {
  const { c, show } = await open()
  show(`conflicts/${c.key}`)
  for (const s of c.statements) {
    const el = await side(new RegExp(s.value))
    const label = el.closest('label')!
    expect(within(label).getByText(new RegExp(s.quote.slice(0, 30)))).toBeVisible()
    expect(within(label).getByText(s.source)).toBeVisible()
  }
})

test('picking a side says what it will answer, and is still there next time', async () => {
  const { api, id, c, show, u, rule } = await open()
  const app = show(`conflicts/${c.key}`)
  await u.click(await side(/24 working days/))
  await waitFor(() => expect(rule).toHaveBeenCalledWith(id, c.key, { choice: 'source', claim_id: c.statements[1]!.claim_id }))
  expect(await screen.findByText(/It will answer “24 working days per calendar year”/)).toBeVisible()
  expect(screen.getByText(/Test the changes to put this to use/)).toBeVisible()
  expect((await api.agent(id)).needs_retest).toBe(true)
  app.unmount()
  show(`conflicts/${c.key}`)
  await waitFor(async () => expect(await side(/24 working days/)).toBeChecked())
  await u.click(await side(/22 working days/))
  await waitFor(() => expect(rule).toHaveBeenLastCalledWith(id, c.key, { choice: 'source', claim_id: c.statements[0]!.claim_id }))
})

test.each([['Both apply', 'both', /give both and say when each applies/], ['Skip for now', 'skip', /mention both/]] as const)('%s', async (name, choice, words) => {
  const { id, c, show, u, rule } = await open()
  show(`conflicts/${c.key}`)
  await u.click(await screen.findByRole('radio', { name }))
  await waitFor(() => expect(rule).toHaveBeenCalledWith(id, c.key, { choice }))
  expect(await screen.findByText(words)).toBeVisible()
})

test('during a build the choice is used right away', async () => {
  const { api, c, show, u } = await open()
  const now = await api.agent((await api.agents())[0]!.id)
  pretend(api, { stage: 'building', version: null, progress: { ...now.progress, phase: 'comparing_files' } })
  show(`conflicts/${c.key}`)
  await u.click(await screen.findByRole('radio', { name: 'Both apply' }))
  expect(await screen.findByText(/used from now on/)).toBeVisible()
})

test('three statements, two of them from one file, can each be picked', async () => {
  const { show, u, id, rule, c } = await open((x) => [{ ...x, statements: [...x.statements, { claim_id: 'third', source: x.statements[0]!.source, quote: 'Annual leave 25 days after five years', value: '25 days' }] }])
  show(`conflicts/${c.key}`)
  expect((await screen.findAllByRole('radio')).length).toBe(5)
  await u.click(await side(/25 days after five years/))
  await waitFor(() => expect(rule).toHaveBeenCalledWith(id, c.key, { choice: 'source', claim_id: 'third' }))
})

test('with several disagreements one leads to the next', async () => {
  const { id, c, show, u } = await open((x) => [x, { ...x, key: 'k9', subject: 'Overtime' }])
  const app = show(`conflicts/${c.key}`)
  expect(await screen.findByText('1 of 2')).toBeVisible()
  await u.click(screen.getByRole('link', { name: 'Next one' }))
  await waitFor(() => expect(app.address()).toBe(`/agents/${id}/conflicts/k9`))
  expect(await screen.findByText(/overtime/i)).toBeVisible()
})

test('one that is no longer there says so', async () => {
  const { show } = await open()
  show('conflicts/unknown')
  expect(await screen.findByText(/no longer there/)).toBeVisible()
})

test.each([
  ['testing has begun', { stage: 'building', version: null }, 'testing'], ['the build is paused', { stage: 'paused', version: null }, 'testing'], ['a retest is running', { stage: 'building', version: 1 }, 'testing'],
] as const)('when %s, the choice waits for the next test', async (_name, more, phase) => {
  const { api, c, show, u } = await open()
  const real = await api.agent((await api.agents())[0]!.id)
  pretend(api, { ...more, progress: { ...real.progress, phase } })
  show(`conflicts/${c.key}`)
  await u.click(await screen.findByRole('radio', { name: 'Both apply' }))
  expect(await screen.findByText(/It will be used in the next test/)).toBeVisible()
})

test('quick changes of mind end with the last one', async () => {
  const { api, id, c, show, u } = await open()
  const real = api.rule.bind(api)
  let n = 0
  api.rule = async (...a) => { await new Promise((r) => setTimeout(r, n++ ? 5 : 80)); return real(...a) }
  show(`conflicts/${c.key}`)
  await u.click(await side(/22 working days/))
  await u.click(await side(/24 working days/))
  await waitFor(async () => expect((await api.conflicts(id))[0]!.ruling?.quote).toBe(c.statements[1]!.quote))
  await new Promise((r) => setTimeout(r, 150))
  expect((await api.conflicts(id))[0]!.ruling?.quote).toBe(c.statements[1]!.quote)
  expect(await side(/24 working days/)).toBeChecked()
})

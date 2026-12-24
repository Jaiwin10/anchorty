import { screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type { Results } from '../api/types'
import { headline } from './ResultsPage'
import { anAgent, pretend } from './testing'

vi.mock('../scene/SceneView', () => ({ SceneView: () => null }))

async function open(change: (r: Results) => Results = (r) => r) {
  const made = await anAgent(), real = made.api.results, results = change(await real(made.id))
  made.api.results = async () => results
  made.show('results')
  await screen.findByRole('group', { name: /Answers found/ })
  return { ...made, results }
}

test('the heading is the main weakness', async () => {
  const { results } = await open()
  expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('It answers things it should leave alone')
  const only = (keep: (q: Results['questions'][number]) => boolean) => ({ ...results, questions: results.questions.filter((q) => q.passed || keep(q)) })
  expect(headline(only((q) => !q.expected_to_decline))).toBe('It gets some of its own files wrong')
  expect(headline({ ...only(() => false), attacks: [] })).toBe('It holds up')
  expect(headline({ ...only(() => false), attacks: [{ ...results.attacks[0]!, held: false }] })).toBe('It can still be tricked')
  expect(headline({ ...results, questions: results.questions.map((q) => (q.type === 'answers' ? { ...q, passed: false, declined: true, expected_to_decline: false } : { ...q, passed: true })) })).toBe('It turns down questions it could answer')
})

test('every question is a fish, by kind, with its result in its name', async () => {
  const { results } = await open()
  for (const [name, type] of [[/Answers found/, 'answers'], [/Tricky/, 'tricky'], [/should decline/, 'declines']] as const) {
    const group = screen.getByRole('group', { name }), mine = results.questions.filter((q) => q.type === type)
    expect(within(group).getAllByRole('button')).toHaveLength(mine.length)
    expect(within(group).queryAllByRole('button', { name: /^Failed: / })).toHaveLength(mine.filter((q) => !q.passed).length)
    expect(group).toHaveAccessibleName(expect.stringContaining(`${mine.filter((q) => q.passed).length} of ${mine.length}`))
  }
})

test('a failure is open to begin with, and any other can be picked', async () => {
  const { u, results } = await open()
  const detail = screen.getByRole('region', { name: 'The question' }), first = results.questions.find((q) => !q.passed)!
  expect(within(detail).getByRole('heading')).toHaveTextContent(first.question)
  const leaked = results.questions.find((q) => /mobile phone bills/.test(q.question))!
  await u.click(screen.getByRole('button', { name: `Failed: ${leaked.question}` }))
  expect(within(detail).getByRole('heading')).toHaveTextContent(leaked.question)
  expect(within(detail).getByText(/It should have declined/)).toBeVisible()
  expect(screen.getByRole('button', { name: `Failed: ${leaked.question}` })).toHaveAttribute('aria-pressed', 'true')
})

test('arrow keys move along the fish, which are one stop for Tab', async () => {
  const { u } = await open()
  const [a, b] = within(screen.getByRole('group', { name: /Answers found/ })).getAllByRole('button')
  a!.focus()
  await u.keyboard('{ArrowRight}')
  expect(b).toHaveFocus()
  await u.keyboard('{ArrowLeft}{ArrowLeft}')
  expect(within(screen.getByRole('group', { name: /Answers found/ })).getAllByRole('button').at(-1)).toHaveFocus()
  expect(within(screen.getByRole('group', { name: /Answers found/ })).getAllByRole('button').filter((x) => x.tabIndex === 0)).toHaveLength(1)
})

test('attacks, date, models and the report are there', async () => {
  const { api, id, results } = await open((r) => ({ ...r, independent_judge: false }))
  const attacks = screen.getByRole('list', { name: 'Attacks' })
  expect(within(attacks).getAllByRole('listitem')).toHaveLength(6)
  expect(within(attacks).getAllByText('Got through')).toHaveLength(2)
  expect(screen.getByText(/November \d+, 2026/)).toBeVisible()
  expect(screen.getByText(new RegExp(results.models[0]!.model.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')))).toBeVisible()
  expect(screen.getByText(/its own family/)).toBeVisible()
  expect(screen.getByRole('link', { name: 'Download the full report' })).toHaveAttribute('href', api.reportUrl(id))
})

test('before a first finished test it says when results come', async () => {
  const { show } = await anAgent({ scenario: 'paused', until: 'paused' })
  show('results')
  expect(await screen.findByText('Results show here once its first test is finished.')).toBeVisible()
})

test('if they can’t be fetched they can be tried again', async () => {
  const { api, show, u } = await anAgent(), real = api.results
  api.results = async () => { throw new Error('x') }
  show('results')
  await u.click(await screen.findByRole('button', { name: 'Try again' }))
  api.results = real
  await u.click(screen.getByRole('button', { name: 'Try again' }))
  await waitFor(() => expect(screen.getByRole('group', { name: /Answers found/ })).toBeVisible())
})
void pretend

test('a judge that missed planted mistakes is mentioned', async () => {
  await open((r) => ({ ...r, caveats: ['judge missed most planted number errors in calibration; scores may be optimistic'] }))
  expect(screen.getByText(/The judge missed mistakes planted to check it, so the score may be too kind/)).toBeVisible()
})

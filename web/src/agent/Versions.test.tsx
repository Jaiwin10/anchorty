import { screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import type { Version } from '../api/types'
import { anAgent, LONG } from './testing'
import { hang } from './Versions'

vi.mock('../scene/SceneView', () => ({ SceneView: () => null }))
const v = (version: number, score: number, more: Partial<Version> = {}): Version => ({ version, score, verdict: 'not_ready', test_set: 1, created_at: 1_798_000_000 + version * 86400, based_on: version - 1 || null, current: false, ...more })
async function open(list: Version[]) {
  const made = await anAgent()
  made.api.versions = async () => list
  made.show('versions')
  return made
}

test('only a ready version touches the bottom, and deeper is better', () => {
  expect(hang(v(1, 0.99, { verdict: 'ready' }))).toBe(1)
  expect(hang(v(1, 1))).toBeLessThan(1)
  expect(hang(v(1, 0.8))).toBeGreaterThan(hang(v(1, 0.6)))
  expect(hang(v(1, 0))).toBeGreaterThan(0)
})

test('versions tested on different questions are kept apart', async () => {
  await open([v(3, 0.9, { test_set: 2, current: true, verdict: 'ready' }), v(2, 0.8), v(1, 0.7)])
  const groups = await screen.findAllByRole('list', { name: /^Tested on/ }, LONG)
  expect(groups).toHaveLength(2)
  expect(within(groups[0]!).getAllByRole('listitem')).toHaveLength(1)
  expect(within(groups[1]!).getAllByRole('listitem')).toHaveLength(2)
  expect(screen.getByText('These were tested on different questions, so their scores can’t be compared.')).toBeVisible()
  expect(within(groups[0]!).getByText('In use')).toBeVisible()
  expect(within(groups[0]!).getByText(/90 out of 100/)).toBeVisible()
})

test('going back asks first, says what it means, and then does it', async () => {
  const { api, id, u } = await open([v(2, 0.8, { current: true }), v(1, 0.7)])
  const restore = vi.spyOn(api, 'restore').mockImplementation(async () => { api.versions = async () => [v(2, 0.8), v(1, 0.7, { current: true })]; return api.agent(id) })
  await u.click(await screen.findByRole('button', { name: 'Go back to version 1' }, LONG))
  const ask = screen.getByRole('alertdialog')
  expect(ask).toHaveTextContent('Its files come back too. Changes you haven’t tested are dropped.')
  expect(within(ask).getByRole('button', { name: 'Keep the current one' })).toHaveFocus()
  await u.click(within(ask).getByRole('button', { name: 'Go back' }))
  await waitFor(() => expect(restore).toHaveBeenCalledWith(id, 1))
  expect(await screen.findByRole('button', { name: 'Go back to version 2' })).toBeVisible()
})

test('the current version offers no way back to itself', async () => {
  await open([v(1, 0.7, { current: true })])
  await screen.findByText('In use', {}, LONG)
  expect(screen.queryByRole('button', { name: /Go back/ })).toBeNull()
})

test('many versions become a list that says the score in words', async () => {
  await open(Array.from({ length: 30 }, (_, i) => v(30 - i, 0.5 + i / 100, { current: i === 0 })))
  const list = await screen.findByRole('list', { name: /^Tested on/ }, LONG)
  expect(within(list).getAllByRole('listitem')).toHaveLength(30)
  expect(list).toHaveAttribute('data-look', 'list')
  expect(within(list).getAllByText(/out of 100/)).toHaveLength(30)
})

test('two versions of one set can be compared', async () => {
  const { api, id, u } = await open([v(3, 0.9, { current: true }), v(2, 0.8), v(1, 0.7)])
  const changes = vi.spyOn(api, 'changes').mockResolvedValue({ version: 3, since: 1, better: [{ question: 'Which one?', before: 'a', after: 'b' }], worse: [], unchanged: { passed: 20, failed: 3 }, out_of_date: [], new: [], same_test_set: true })
  await u.click(await screen.findByRole('button', { name: 'Compare version 1 with the current one' }, LONG))
  expect(await screen.findByText('Which one?')).toBeVisible()
  expect(changes).toHaveBeenCalledWith(id, 3, 1)
})

test('a comparison takes focus, so it is found wherever it appears', async () => {
  const { api, u } = await open([v(2, 0.8, { current: true }), v(1, 0.7)])
  api.changes = async () => ({ version: 2, since: 1, better: [], worse: [], unchanged: { passed: 20, failed: 3 }, out_of_date: [], new: [], same_test_set: true })
  await u.click(await screen.findByRole('button', { name: 'Compare version 1 with the current one' }, LONG))
  await waitFor(() => expect(screen.getByRole('heading', { name: 'From version 1 to version 2' })).toHaveFocus())
})

test('many versions in many sets are lists, not a sea each', async () => {
  await open(Array.from({ length: 12 }, (_, i) => v(12 - i, 0.5, { test_set: 12 - i, current: i === 0 })))
  const lists = await screen.findAllByRole('list', { name: /^Tested on/ }, LONG)
  expect(lists).toHaveLength(12)
  for (const l of lists) expect(l).toHaveAttribute('data-look', 'list')
  expect(screen.getAllByText(/can’t be compared/)).toHaveLength(1)
})

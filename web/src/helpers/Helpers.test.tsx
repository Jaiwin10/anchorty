import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError, type AgentCard } from '../api/types'
import { loadDraft } from '../create/draftStore'
import { open } from '../test-app'
import { depthOf, statusOf } from './Helpers'

const card = (id: string, change: Partial<AgentCard> = {}): AgentCard => ({ id, name: `Agent ${id}`, brief: `Helps with ${id}`, stage: 'ready', reason: null, verdict: 'ready', score: 0.9, version: 1, provider: 'groq', pays: 'own', unattended: false, example: false, ...change })
const at = async (cards: AgentCard[] | Error) => {
  const api = await DemoApi.load('hr')
  let now = cards
  api.agents = vi.fn(async () => { if (now instanceof Error) throw now; return now })
  api.remove = vi.fn(async (id: string) => { now = (now as AgentCard[]).filter((c) => c.id !== id) })
  return { api, app: open('/agents', api), u: userEvent.setup(), set: (c: AgentCard[]) => { now = c } }
}
const list = async () => within(await screen.findByRole('list', { name: 'Your helpers' }))

test('they hang by how far they’ve got, and only a ready one touches the bottom', () => {
  const at_ = (c: Partial<AgentCard>) => depthOf(card('x', c)), fresh = { version: null, score: null, verdict: 'untested' as const }
  const order = [at_({ ...fresh, stage: 'collecting' }), at_({ ...fresh, stage: 'questions' }), at_({ ...fresh, stage: 'review' }), at_({ ...fresh, stage: 'building', verdict: 'testing' }), at_({ verdict: 'not_ready', score: 1 }), at_({})]
  expect([...order].sort((a, b) => a - b)).toEqual(order)
  expect(order.filter((d) => d === 1)).toHaveLength(1)
  expect(at_({ verdict: 'ready_with_caveats' })).toBe(1)
})

test('each says in words where it stands', () => {
  const says = (c: Partial<AgentCard>) => statusOf(card('x', c))
  expect(says({ stage: 'review', version: null })).toBe('Waiting for your review')
  expect(says({ stage: 'questions', version: null })).toBe('Has questions for you')
  expect(says({ stage: 'building', version: null })).toBe('Being built and tested')
  expect(says({ stage: 'building', version: 2 })).toBe('A new version is being tested')
  expect(says({ stage: 'paused', version: null })).toBe('Paused')
  expect(says({ score: 0.825 })).toBe('Scored 83 out of 100')
})

test('each opens where it left off', async () => {
  await at([card('a'), card('b', { stage: 'review', version: null, verdict: 'untested' }), card('c', { stage: 'building', version: null, verdict: 'testing' }), card('d', { stage: 'failed' })])
  const l = await list()
  expect(l.getByRole('link', { name: 'Agent a' })).toHaveAttribute('href', '/agents/a/chat')
  expect(l.getByRole('link', { name: 'Agent b' })).toHaveAttribute('href', '/new/b/review')
  expect(l.getByRole('link', { name: 'Agent c' })).toHaveAttribute('href', '/agents/c/build')
  expect(l.getByRole('link', { name: 'Agent d' })).toHaveAttribute('href', '/agents/d/chat')
})

test('one that was never started goes back to its description', async () => {
  const { api, app, u } = await at([card('half', { stage: 'collecting', version: null, name: null, verdict: 'untested', brief: 'Something about ships' })])
  api.agent = async () => ({ ...card('half', { stage: 'collecting' }), brief: 'Something about ships' }) as never
  api.files = async () => []
  await u.click((await list()).getByRole('link', { name: 'Something about ships' }))
  await waitFor(() => expect(app.address()).toBe('/new'))
  expect(loadDraft()).toMatchObject({ id: 'half', description: 'Something about ships' })
})

test('deleting asks once and then it’s gone', async () => {
  const { api, u } = await at([card('a'), card('b')])
  await u.click((await list()).getByRole('button', { name: 'Delete Agent a' }))
  expect(api.remove).not.toHaveBeenCalled()
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Delete it' }))
  await waitFor(() => expect(screen.queryByRole('link', { name: 'Agent a' })).toBeNull())
  expect(screen.getByRole('link', { name: 'Agent b' })).toBeVisible()
  expect(screen.getByRole('heading', { level: 1 })).toHaveFocus()
})

test('more than eight become a list that can be searched', async () => {
  const { u } = await at(Array.from({ length: 9 }, (_, i) => card(`n${i}`, i === 4 ? { name: 'Payroll helper' } : {})))
  expect(await screen.findByRole('list', { name: 'Your helpers' })).toHaveAttribute('data-look', 'list')
  await u.type(screen.getByLabelText('Find one'), 'payroll')
  expect(screen.getAllByRole('listitem')).toHaveLength(1)
  await u.clear(screen.getByLabelText('Find one'))
  await u.type(screen.getByLabelText('Find one'), 'zebra')
  expect(screen.getByText('None of your helpers match “zebra”.')).toBeVisible()
})

test('none yet leads to building one', async () => {
  await at([])
  expect(await screen.findByRole('heading', { name: 'No helpers yet' })).toBeVisible()
  expect(within(screen.getByRole('main')).getByRole('link', { name: 'Build an agent' })).toHaveAttribute('href', '/new')
})

test('a problem can be tried again', async () => {
  const { u, set } = await at(new ApiError('offline'))
  await screen.findByText(/can’t reach Anchorty/)
  set([card('a')])
  await u.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByRole('link', { name: 'Agent a' })).toBeVisible()
})

test('one that is being built is followed', async () => {
  const { api, set } = await at([card('a', { stage: 'building', version: null, verdict: 'testing' })])
  await screen.findByText('Being built and tested')
  set([card('a')])
  expect(await screen.findByText('Scored 90 out of 100', {}, { timeout: 7000 })).toBeVisible()
  expect(api.agents).toHaveBeenCalledTimes(2)
}, 9000)

test('deleting while searching never leaves an empty page', async () => {
  const { u } = await at(Array.from({ length: 9 }, (_, i) => card(`n${i}`, i === 4 ? { name: 'Payroll helper' } : {})))
  await u.type(await screen.findByLabelText('Find one'), 'payroll')
  await u.click(screen.getByRole('button', { name: 'Delete Payroll helper' }))
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Delete it' }))
  await waitFor(() => expect(screen.getAllByRole('listitem')).toHaveLength(8))
})

test('a deleted one doesn’t come back with a slow list', async () => {
  const { api, u } = await at([card('a'), card('b', { stage: 'building', version: null })])
  await list()
  let answer = (_: AgentCard[]) => {}
  api.agents = vi.fn(() => new Promise<AgentCard[]>((r) => { answer = r }))
  await waitFor(() => expect(api.agents).toHaveBeenCalled(), { timeout: 6000 })
  await u.click(screen.getByRole('button', { name: 'Delete Agent a' }))
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Delete it' }))
  await waitFor(() => expect(screen.queryByRole('link', { name: 'Agent a' })).toBeNull())
  answer([card('a'), card('b')])
  await new Promise((r) => setTimeout(r, 30))
  expect(screen.queryByRole('link', { name: 'Agent a' })).toBeNull()
}, 9000)

test('a guest finds the way to their keys here, also on a phone', async () => {
  await at([card('a')])
  await list()
  expect(within(screen.getByRole('main')).getByRole('link', { name: 'Your keys and data' })).toHaveAttribute('href', '/account')
})

test('opening a half-made one keeps other words for later', async () => {
  sessionStorage.setItem('anchorty-draft', JSON.stringify({ description: 'Another idea', answers: {} }))
  const { u } = await at([card('half', { stage: 'collecting', version: null, name: null, brief: 'Something about ships' })])
  await u.click((await list()).getByRole('link', { name: 'Something about ships' }))
  expect(JSON.parse(sessionStorage.getItem('anchorty-idea')!)).toBe('Another idea')
})

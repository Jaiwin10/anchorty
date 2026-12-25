import { act, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError, type Follower } from '../api/types'
import { open } from '../test-app'
import { anAgent, LONG, pretend, reaches } from './testing'

vi.mock('../scene/SceneView', () => ({ SceneView: () => null }))
const nav = () => screen.findByRole('navigation', { name: 'This agent' })

test('an agent opens on its chat, and the navigation shows where you are', async () => {
  const { id, show, u } = await anAgent()
  const app = show()
  await waitFor(() => expect(app.address()).toBe(`/agents/${id}/chat`))
  await waitFor(async () => expect(within(await nav()).getByRole('link', { name: 'Chat' })).toHaveAttribute('aria-current', 'page'))
  await u.click(within(await nav()).getByRole('link', { name: 'Files' }))
  expect(app.address()).toBe(`/agents/${id}/files`)
  expect(within(await nav()).getByRole('link', { name: 'Files' })).toHaveAttribute('aria-current', 'page')
  expect(screen.getByText('Not ready')).toBeVisible()
  expect(screen.getByText('HR Policy Assistant')).toBeVisible()
})

test('before the first finished test, results and versions wait', async () => {
  const { show } = await anAgent({ scenario: 'paused', until: 'paused' })
  show('chat')
  const n = within(await nav())
  expect(n.queryByRole('link', { name: 'Results' })).toBeNull()
  expect(n.getByText('Results').closest('li')).toHaveTextContent('After its first test')
  expect(n.queryByRole('link', { name: 'Versions' })).toBeNull()
})

test('an agent still being set up goes back to its step', async () => {
  const api = await DemoApi.load('procurement', 800)
  const { id } = await api.create('An assistant for spares', 'groq', false)
  await api.addFile(id, new File(['x'], 'a.txt'))
  await api.start(id)
  await reaches(api, id, 'questions')
  const app = open(`/agents/${id}/chat`, api)
  await waitFor(() => expect(app.address()).toBe(`/new/${id}/questions`))
})

test('untested changes are pointed out once, and can be tested', async () => {
  const { api, id, show, u } = await anAgent()
  await api.removeFile(id, 'leave_policy.pdf')
  const app = show('chat')
  expect(await screen.findAllByText('You’ve made changes it hasn’t been tested with.')).toHaveLength(1)
  await u.click(screen.getByRole('button', { name: 'Test the changes' }))
  await waitFor(() => expect(app.address()).toBe(`/agents/${id}/build`))
})

test('an agent built for free needs a key before a retest', async () => {
  const { api, id, show, u } = await anAgent()
  await api.removeFile(id, 'leave_policy.pdf')
  pretend(api, { pays: 'pool' })
  const resume = vi.spyOn(api, 'resume'), pay = vi.spyOn(api, 'payWith')
  show('chat')
  await u.click(await screen.findByRole('button', { name: 'Test the changes' }))
  expect(resume).not.toHaveBeenCalled()
  await u.type(await screen.findByLabelText('Your key'), 'gsk_mine_12345678')
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  await waitFor(() => expect(resume).toHaveBeenCalled())
  expect(pay).toHaveBeenCalledWith(id, 'groq')
})

test('if a retest can’t start, it says why', async () => {
  const { api, id, show, u } = await anAgent()
  await api.removeFile(id, 'leave_policy.pdf')
  api.resume = async () => { throw new ApiError('offline') }
  show('chat')
  await u.click(await screen.findByRole('button', { name: 'Test the changes' }))
  expect(await screen.findByText(/can’t reach Anchorty/)).toBeVisible()
})

test.each([
  ['building', 'A new version is being tested. This is still the current one.', 'Watch the test'],
  ['paused', 'Testing the new version has paused. This is still the current one.', 'See why'],
  ['failed', 'Testing the new version stopped. This is still the current one.', 'See why'],
] as const)('while a retest is %s, the current version stays open', async (stage, words, link) => {
  const { api, id, show } = await anAgent()
  pretend(api, { stage })
  const app = show('chat')
  expect(await screen.findByText(words)).toBeVisible()
  expect(screen.getByRole('link', { name: link })).toHaveAttribute('href', `/agents/${id}/build`)
  expect(app.address()).toBe(`/agents/${id}/chat`)
  expect(within(await nav()).getByRole('link', { name: 'Results' })).toBeVisible()
})

test('an agent that isn’t there says so', async () => {
  open('/agents/nope/chat', await DemoApi.load('hr'))
  expect(await screen.findByText(/doesn’t exist any more/, {}, LONG)).toBeVisible()
})

test.each(['building', 'paused'] as const)('a retest that is %s can be stopped', async (stage) => {
  const { api, id, show, u } = await anAgent()
  pretend(api, { stage })
  const stop = vi.spyOn(api, 'stop').mockResolvedValue({} as never)
  show('chat')
  await u.click(await screen.findByRole('button', { name: 'Stop it' }))
  expect(stop).toHaveBeenCalledWith(id)
})

test('a retest that failed can be dropped for the version in use', async () => {
  const { api, id, show, u } = await anAgent()
  pretend(api, { stage: 'failed' })
  const restore = vi.spyOn(api, 'restore').mockResolvedValue({} as never)
  show('chat')
  await u.click(await screen.findByRole('button', { name: 'Drop the new version' }))
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Drop it' }))
  await waitFor(() => expect(restore).toHaveBeenCalledWith(id, 1))
})

test('an agent built for free uses a key that is already saved', async () => {
  const { api, id, show, u } = await anAgent()
  await api.removeFile(id, 'leave_policy.pdf')
  pretend(api, { pays: 'pool', provider: 'gemini' })
  const pay = vi.spyOn(api, 'payWith')
  const app = show('chat')
  await u.click(await screen.findByRole('button', { name: 'Test the changes' }))
  await u.click(await screen.findByRole('button', { name: 'Use my Groq key ending 4f2a' }))
  await waitFor(() => expect(app.address()).toBe(`/agents/${id}/build`))
  expect(pay).toHaveBeenCalledWith(id, 'groq')
})

test('the draft’s count keeps up with its test', async () => {
  const { api, id, show } = await anAgent({ scenario: 'paused', until: 'paused' })
  const real = await api.agent(id)
  let done = 0
  api.agent = async () => ({ ...real, stage: 'building', progress: { ...real.progress, questions: done ? { done, total: 24, results: [] } : null } })
  let on!: Follower
  api.follow = (_i, _a, f) => { on = f; return () => {} }
  show('chat')
  expect(await screen.findByText(/hasn’t started yet/)).toBeVisible()
  done = 9
  act(() => on.event({ id: 999, type: 'question', done: 9, total: 24, case_id: 'x', question: 'x', passed: true }))
  expect(await screen.findByText(/9 of 24 test questions/, {}, LONG)).toBeVisible()
})

test('an example agent offers nothing that can’t be done', async () => {
  const { api, id, show, u } = await anAgent()
  pretend(api, { example: true, version: null })
  show('chat')
  const n = within(await nav())
  expect(n.queryByText('Versions')).toBeNull()
  expect(await screen.findByRole('list', { name: 'Try asking' })).toBeVisible()
  await u.click(n.getByRole('link', { name: 'Files' }))
  await screen.findByText('leave_policy.pdf')
  expect(screen.queryByRole('button', { name: /Remove|Replace/ })).toBeNull()
  void id
})

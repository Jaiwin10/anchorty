import { screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError } from '../api/types'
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

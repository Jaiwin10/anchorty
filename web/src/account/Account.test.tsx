import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError, type Me } from '../api/types'
import { open } from '../test-app'

vi.mock('../scene/OpeningView', () => ({ OpeningView: () => null }))
beforeEach(() => { sessionStorage.setItem('anchorty-greeted', '1') })
const ada = { kind: 'google' as const, name: 'Ada', email: 'ada@example.com', work_deleted_at: null }
const at = async (change: Partial<Me> = { user: ada }) => {
  const api = await DemoApi.load('hr'), real = api.me
  api.me = async () => ({ ...(await real()), ...change })
  return { api, app: open('/account', api), u: userEvent.setup() }
}
const ask = () => within(screen.getByRole('alertdialog'))

test('it lists the keys by their last characters, and says when one was refused', async () => {
  await at({ user: ada, keys: [{ provider: 'groq', last4: '4f2a', status: 'working' }, { provider: 'gemini', last4: 'c81e', status: 'refused' }] })
  const keys = within(await screen.findByRole('list', { name: 'Your AI keys' }))
  expect(keys.getByText(/Ending 4f2a/)).toBeVisible()
  expect(keys.getByText(/Ending c81e.*didn’t accept it/)).toBeVisible()
})

test('a key can be added and removed, after asking once', async () => {
  const { api, u } = await at()
  await u.selectOptions(await screen.findByLabelText('Key from'), 'openai')
  await u.type(screen.getByLabelText('Your key'), 'sk-something-9999')
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/Ending 9999/)).toBeVisible()
  const remove = vi.spyOn(api, 'removeKey')
  await u.click(screen.getByRole('button', { name: 'Remove your OpenAI key' }))
  await u.click(ask().getByRole('button', { name: 'Remove key' }))
  expect(remove).toHaveBeenCalledWith('openai')
  await waitFor(() => expect(screen.queryByText(/Ending 9999/)).toBeNull())
})

test('signing out leaves nothing behind in the tab', async () => {
  const { api, app, u } = await at()
  sessionStorage.setItem('anchorty-draft', JSON.stringify({ description: 'Secret plan' }))
  sessionStorage.setItem('anchorty-typing-a1', '"half a question"')
  const out = vi.spyOn(api, 'signOut')
  await u.click(await screen.findByRole('button', { name: 'Sign out' }))
  await waitFor(() => expect(app.address()).toBe('/'))
  expect(out).toHaveBeenCalled()
  expect(Object.keys(sessionStorage).filter((k) => /draft|typing/.test(k))).toEqual([])
})

test('deleting the account asks first, and says so if it fails', async () => {
  const { api, app, u } = await at()
  const gone = vi.spyOn(api, 'deleteAccount').mockRejectedValueOnce(new ApiError('offline')).mockResolvedValue()
  await u.click(await screen.findByRole('button', { name: 'Delete my account and everything in it' }))
  expect(gone).not.toHaveBeenCalled()
  await u.click(ask().getByRole('button', { name: 'Delete everything' }))
  expect(await ask().findByText(/can’t reach Anchorty/)).toBeVisible()
  await u.click(ask().getByRole('button', { name: 'Delete everything' }))
  await waitFor(() => expect(app.address()).toBe('/'))
})

test('a guest is told what signing in would keep', async () => {
  await at({})
  expect(await screen.findByRole('heading', { name: 'You’re a guest' })).toBeVisible()
  expect(screen.getAllByRole('button', { name: /^Sign in/ }).length).toBeGreaterThan(0)
  expect(screen.queryByRole('button', { name: 'Sign out' })).toBeNull()
})

test.each([['available', /You have one free build/], ['used', /You’ve used your free build/], ['all_taken', /all taken/], ['sign_in_first', /Sign in to get one free build/]] as const)('free build: %s', async (free_build, text) => {
  await at({ user: ada, free_build })
  expect(await screen.findByText(text)).toBeVisible()
})
test('no free builds, no mention of them', async () => {
  await at({ user: ada, free_build: 'off' })
  await screen.findByRole('heading', { name: 'AI keys' })
  expect(screen.queryByText(/free build/i)).toBeNull()
})

// ---------------------------------------------------------------- after the review
test.each(['Sign out', 'Delete my account and everything in it'])('“%s” during an upload stops it, so nothing reaches the next person', async (way) => {
  const api = await DemoApi.load('hr'), real = api.me
  api.me = async () => ({ ...(await real()), user: ada })
  let let_go = () => {}
  const add = api.addFile
  api.addFile = vi.fn(async (...a: Parameters<typeof add>) => { await new Promise<void>((r) => { let_go = r }); return add(...a).catch(() => ({ name: 'x', size: 1, status: 'ok' as const, characters: 1, kept: true })) })
  const create = vi.spyOn(api, 'create'), u = userEvent.setup({ applyAccept: false })
  const app = open('/new', api)
  await u.type(await screen.findByLabelText('In a sentence or two'), 'My private plans for the company')
  await u.upload(document.querySelector<HTMLInputElement>('input[type=file]')!, [new File(['1'], 'one.txt'), new File(['2'], 'two.txt'), new File(['3'], 'three.txt')])
  await waitFor(() => expect(api.addFile).toHaveBeenCalledTimes(1), { timeout: 3000 })
  await u.click(await screen.findByRole('link', { name: 'Account' }))
  await u.click(await screen.findByRole('button', { name: way }))
  if (way !== 'Sign out') await u.click(ask().getByRole('button', { name: 'Delete everything' }))
  await waitFor(() => expect(app.address()).toBe('/'))
  let_go()
  await new Promise((r) => setTimeout(r, 100))
  expect(api.addFile).toHaveBeenCalledTimes(1)
  expect(create).toHaveBeenCalledTimes(1)
  expect(sessionStorage.getItem('anchorty-draft')).toBeNull()
})

test('someone whose session has ended is told so', async () => {
  const { api, u } = await at()
  api.deleteAccount = async () => { throw new ApiError('no_session') }
  await u.click(await screen.findByRole('button', { name: 'Delete my account and everything in it' }))
  await u.click(ask().getByRole('button', { name: 'Delete everything' }))
  expect(await ask().findByText(/You’re signed out/)).toBeVisible()
})

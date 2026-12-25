import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import type { Me } from '../api/types'
import { open } from '../test-app'

vi.mock('../scene/OpeningView', () => ({ OpeningView: () => null }))
beforeEach(() => { sessionStorage.setItem('anchorty-greeted', '1') })
const at = async (path: string, change: Partial<Me> = {}) => {
  const api = await DemoApi.load('hr'), real = api.me
  api.me = async () => ({ ...(await real()), ...change })
  const signIn = vi.spyOn(api, 'signIn').mockImplementation(() => {})
  return { api, signIn, app: open(path, api), u: userEvent.setup() }
}
const banner = () => within(screen.getByRole('banner'))

test('signing in is explained first, and leads back to where you were', async () => {
  const { signIn, u } = await at('/new?x=1')
  await u.click(await banner().findByRole('button', { name: 'Sign in' }))
  const box = within(screen.getByRole('dialog', { name: 'Keep your work' }))
  expect(box.getByText(/deleted (today|tomorrow) at/)).toBeVisible()
  await u.click(box.getByRole('button', { name: 'Sign in with Google' }))
  expect(signIn).toHaveBeenCalledWith('/new?x=1')
})

test('from the home page it leads to your helpers', async () => {
  const { signIn, u } = await at('/')
  await u.click(await banner().findByRole('button', { name: 'Sign in' }))
  await u.click(screen.getByRole('button', { name: 'Sign in with Google' }))
  expect(signIn).toHaveBeenCalledWith('/agents')
})

test('a guest can carry on as a guest', async () => {
  const { signIn, u } = await at('/new')
  const button = await banner().findByRole('button', { name: 'Sign in' })
  await u.click(button)
  await u.click(screen.getByRole('button', { name: 'Carry on as a guest' }))
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(button).toHaveFocus()
  expect(signIn).not.toHaveBeenCalled()
})

test('nothing offers it where it isn’t set up', async () => {
  await at('/new', { sign_in: { google: false } })
  await screen.findByText(/You’re not signed in/)
  expect(screen.queryByRole('button', { name: /Sign in/ })).toBeNull()
})

test('the note about losing work offers to keep it', async () => {
  const { u } = await at('/new')
  await screen.findByText(/You’re not signed in/)
  await u.click(screen.getByRole('button', { name: 'Sign in to keep it' }))
  expect(screen.getByRole('dialog', { name: 'Keep your work' })).toBeVisible()
})

test('someone signed in sees their account instead', async () => {
  const { app, u } = await at('/new', { user: { kind: 'google', name: 'Ada', email: 'ada@example.com', work_deleted_at: null } })
  await u.click(await banner().findByRole('link', { name: 'Account' }))
  await waitFor(() => expect(app.address()).toBe('/account'))
  expect(screen.queryByRole('button', { name: 'Sign in' })).toBeNull()
})

test.each([['cancelled', 'You didn’t sign in, so nothing has changed.'], ['failed', 'Google couldn’t confirm it was you.'], ['expired', 'Signing in took too long.']])('coming back %s is explained once', async (code, text) => {
  const { signIn, app, u } = await at(`/new?x=1&sign_in=${code}`)
  const note = await screen.findByText(new RegExp(text))
  await waitFor(() => expect(app.search()).toBe('?x=1'))
  expect(note).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Sign in again' }))
  expect(signIn).toHaveBeenCalledWith('/new?x=1')
  await u.click(screen.getByRole('button', { name: 'Close this message' }))
  expect(screen.queryByText(new RegExp(text))).toBeNull()
})

test('signing in waits until files have finished uploading', async () => {
  const { api, signIn } = await at('/new'), u = userEvent.setup({ applyAccept: false })
  let done = () => {}
  const add = api.addFile
  api.addFile = async (...a) => { await new Promise<void>((r) => { done = r }); return add(...a) }
  await u.type(await screen.findByLabelText('In a sentence or two'), 'An assistant for HR questions')
  await u.upload(document.querySelector<HTMLInputElement>('input[type=file]')!, [new File(['1'], 'one.txt')])
  await screen.findByText('one.txt')
  await new Promise((r) => setTimeout(r, 900))
  await u.click(banner().getByRole('button', { name: 'Sign in' }))
  await u.click(screen.getByRole('button', { name: 'Sign in with Google' }))
  expect(screen.getByRole('button', { name: 'Finishing your uploads…' })).toBeVisible()
  expect(signIn).not.toHaveBeenCalled()
  done()
  await waitFor(() => expect(signIn).toHaveBeenCalledOnce())
})

test('files that can’t be saved yet are mentioned before leaving', async () => {
  await at('/new')
  const u = userEvent.setup({ applyAccept: false })
  await screen.findByText(/You’re not signed in/)
  await u.upload(document.querySelector<HTMLInputElement>('input[type=file]')!, [new File(['1'], 'one.txt')])
  await u.click(await banner().findByRole('button', { name: 'Sign in' }))
  expect(screen.getByText(/The files you’ve added aren’t saved until you describe your agent/)).toBeVisible()
})

test.each([['/a/x', {}], ['/p/x', {}], ['/new', { sign_in: { google: false } }]] as const)('a made-up problem in the address is ignored on %s', async (path, change) => {
  const { app } = await at(`${path}?sign_in=failed`, change)
  await waitFor(() => expect(app.search()).toBe(''))
  await new Promise((r) => setTimeout(r, 50))
  expect(screen.queryByText(/Google couldn’t confirm/)).toBeNull()
})

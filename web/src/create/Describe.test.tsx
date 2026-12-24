import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError } from '../api/types'
import { open } from '../test-app'

const TEXT = 'An assistant that answers HR questions'
const MB = 2 ** 20
const file = (name: string, size = 100) => {
  const f = new File(['x'], name)
  Object.defineProperty(f, 'size', { value: size })
  return f
}
const picker = () => screen.getByLabelText(/choose files/i)
const describeBox = () => screen.getByLabelText('In a sentence or two')
const go = () => screen.getByRole('button', { name: 'Read my files' })
const user = () => userEvent.setup({ applyAccept: false })
const start = async (scenario: 'hr' | 'nokey' = 'hr') => {
  const api = await DemoApi.load(scenario)
  const app = open('/new', api)
  await screen.findByText(/Up to 20 files/)
  return { api, app, u: user() }
}

test('reading starts only with a description and one readable file', async () => {
  const { app, u } = await start()
  expect(go()).toBeDisabled()
  await u.type(describeBox(), TEXT)
  expect(go()).toBeDisabled()
  await u.upload(picker(), file('leave.txt'))
  await waitFor(() => expect(go()).toBeEnabled())
  await u.click(go())
  await waitFor(() => expect(app.address()).toMatch(/^\/new\/demo-.+\/questions$/))
})

test('files can be added before the description is written', async () => {
  const { api, u } = await start()
  const add = vi.spyOn(api, 'addFile')
  await u.upload(picker(), file('leave.txt'))
  expect(screen.getByText('Waiting for your description')).toBeVisible()
  expect(add).not.toHaveBeenCalled()
  await u.type(describeBox(), TEXT)
  await waitFor(() => expect(go()).toBeEnabled(), { timeout: 3000 })
  expect(add).toHaveBeenCalledOnce()
})

test('what is sent is the description as it reads at the end', async () => {
  const { api, u } = await start()
  const change = vi.spyOn(api, 'change')
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await waitFor(() => expect(go()).toBeEnabled())
  await u.type(describeBox(), ' for shore staff')
  await u.click(go())
  await waitFor(() => expect(change).toHaveBeenCalledWith(expect.any(String), { brief: `${TEXT} for shore staff`, unattended: false }))
})

test('a file with no text says why, and does not block the others', async () => {
  const { u } = await start()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), [file('scan.pdf'), file('leave.txt')])
  expect(await screen.findByText('No text in it, only pictures. Skipped.')).toBeVisible()
  await waitFor(() => expect(go()).toBeEnabled())
})

test('with only unreadable files it says what to add', async () => {
  const { u } = await start()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('scan.pdf'))
  expect(await screen.findByText('None of these files can be read. Add one with text in it.')).toBeVisible()
  expect(go()).toBeDisabled()
})

test('files over the limits are refused without being sent', async () => {
  const { api, u } = await start()
  const add = vi.spyOn(api, 'addFile')
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), [file('big.pdf', 26 * MB), file('photo.heic')])
  expect(screen.getByText('Over 25 MB')).toBeVisible()
  expect(screen.getByText('This kind of file can’t be used')).toBeVisible()
  expect(add).not.toHaveBeenCalled()
})

test('the 21st file is refused', async () => {
  const { u } = await start()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), Array.from({ length: 21 }, (_, i) => file(`f${i}.txt`)))
  expect(await screen.findByText('20 files is the most')).toBeVisible()
})

test('files that are too large together are refused', async () => {
  const { u } = await start()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), Array.from({ length: 5 }, (_, i) => file(`f${i}.txt`, 24 * MB)))
  expect(await screen.findByText('100 MB in total is the most')).toBeVisible()
})

test('the description and files are still there after a reload', async () => {
  const { api, app, u } = await start()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await waitFor(() => expect(go()).toBeEnabled())
  app.unmount()
  open('/new', api)
  expect(describeBox()).toHaveValue(TEXT)
  expect(await screen.findByText('leave.txt')).toBeVisible()
  await waitFor(() => expect(go()).toBeEnabled())
})

test('a failed upload can be tried again and leaves the others alone', async () => {
  const { api, u } = await start()
  const real = api.addFile
  let failed = false
  api.addFile = async (id, f) => {
    if (f.name === 'a.txt' && !failed) { failed = true; throw new ApiError('offline') }
    return real(id, f)
  }
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), [file('a.txt'), file('b.txt')])
  const card = (await screen.findByText('a.txt')).closest('li')!
  await u.click(await within(card).findByRole('button', { name: 'Try again' }))
  await waitFor(() => expect(within(card).queryByRole('button', { name: 'Try again' })).toBeNull())
  expect(within(screen.getByText('b.txt').closest('li')!).getByText(/character/)).toBeVisible()
})

test('a file can be removed', async () => {
  const { api, u } = await start()
  const remove = vi.spyOn(api, 'removeFile')
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await screen.findByText(/characters$/)
  await u.click(screen.getByRole('button', { name: 'Remove leave.txt' }))
  await waitFor(() => expect(screen.queryByText('leave.txt')).toBeNull())
  expect(remove).toHaveBeenCalledWith(expect.any(String), 'leave.txt')
})

test('without a key it asks for one, forgets it from the page, and never stores it', async () => {
  const { u } = await start('nokey')
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  const key = await screen.findByLabelText('Your key')
  expect(go()).toBeDisabled()
  await u.type(key, 'gsk_secret_value_9876')
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/key ending 9876/)).toBeVisible()
  expect(screen.queryByLabelText('Your key')).toBeNull()
  expect(JSON.stringify({ ...sessionStorage })).not.toContain('gsk_secret_value')
  await waitFor(() => expect(go()).toBeEnabled())
})

test('a refused key says so and stays to be corrected', async () => {
  const { u } = await start('nokey')
  await u.type(await screen.findByLabelText('Your key'), 'gsk_wrong_key_1234')
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/didn’t accept this key/)).toBeVisible()
  expect(screen.getByLabelText('Your key')).toHaveValue('gsk_wrong_key_1234')
})

test('a free build is offered only when there is one', async () => {
  const api = await DemoApi.load('nokey')
  const me = await api.me()
  api.me = async () => ({ ...me, free_build: 'available' })
  const create = vi.spyOn(api, 'create')
  open('/new', api)
  await screen.findByText(/free build/i)
  const u = user()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await waitFor(() => expect(go()).toBeEnabled())
  expect(create).toHaveBeenCalledWith(TEXT, 'free', false)
})

test('building without questions goes straight to the build', async () => {
  const { app, u } = await start()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await waitFor(() => expect(go()).toBeEnabled())
  await u.click(screen.getByRole('button', { name: 'Build it without asking me anything' }))
  await waitFor(() => expect(app.address()).toMatch(/^\/agents\/demo-.+\/build$/))
})

test('when starting fails, the page says why and keeps everything', async () => {
  const { api, u } = await start()
  api.start = async () => { throw new ApiError('offline') }
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await waitFor(() => expect(go()).toBeEnabled())
  await u.click(go())
  expect(await screen.findByText(/can’t reach Anchorty/)).toBeVisible()
  expect(describeBox()).toHaveValue(TEXT)
})

test('a newly added key is the one that is used, and saved keys can be switched between', async () => {
  const { api, u } = await start()
  const create = vi.spyOn(api, 'create')
  await u.click(screen.getByRole('button', { name: 'Use another key' }))
  await u.selectOptions(screen.getByLabelText('Key from'), 'openai')
  await u.type(screen.getByLabelText('Your key'), 'sk-new-key-7777')
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/OpenAI key ending 7777/)).toBeVisible()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await waitFor(() => expect(create).toHaveBeenCalledWith(TEXT, 'openai', false))
  await u.click(screen.getByRole('button', { name: 'Use another key' }))
  await u.click(screen.getByRole('button', { name: 'Groq key ending 4f2a' }))
  expect(await screen.findByText(/Using your Groq key ending 4f2a/)).toBeVisible()
  const pay = vi.spyOn(api, 'payWith')
  await waitFor(() => expect(go()).toBeEnabled())
  await u.click(go())
  await waitFor(() => expect(pay).toHaveBeenCalledWith(expect.any(String), 'groq'))
})

test('at the limit, an agent can be deleted right here', async () => {
  const { api, u } = await start()
  await api.create('An old assistant for the canteen', 'groq', false)
  const real = api.create
  let full = true
  api.create = async (...a) => { if (full) throw new ApiError('too_many_agents'); return real(...a) }
  const remove = vi.spyOn(api, 'remove').mockImplementation(async () => { full = false })
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await u.click(await screen.findByRole('button', { name: 'Delete An old assistant for the canteen' }))
  expect(remove).not.toHaveBeenCalled()
  await u.click(screen.getByRole('button', { name: 'Yes, delete it for good' }))
  expect(remove).toHaveBeenCalled()
  await waitFor(() => expect(go()).toBeEnabled())
})

test('a guest is told how long their work is kept', async () => {
  await start()
  expect(screen.getByText(/not signed in/i)).toBeVisible()
})

test('a file waiting behind another doesn’t blame the description', async () => {
  const { api, u } = await start()
  api.addFile = () => new Promise(() => {})
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), [file('a.txt'), file('b.txt')])
  await waitFor(() => expect(screen.getByText('Reading…')).toBeVisible())
  expect(screen.getByText('Waiting its turn')).toBeVisible()
})

test('if the page can’t load what it needs, it can be tried again', async () => {
  const api = await DemoApi.load('hr'), real = api.me
  api.me = async () => { throw new ApiError('offline') }
  open('/new', api)
  await screen.findByText(/can’t reach Anchorty/)
  api.me = real
  await user().click(screen.getByRole('button', { name: 'Try again' }))
  expect(await screen.findByText(/Up to 20 files/)).toBeVisible()
  expect(screen.queryByText(/can’t reach Anchorty/)).toBeNull()
})

test('if the agent behind the page has expired, its files are sent again', async () => {
  const { api, u } = await start()
  await u.type(describeBox(), TEXT)
  await u.upload(picker(), file('leave.txt'))
  await waitFor(() => expect(go()).toBeEnabled())
  const old = Object.keys(sessionStorage).find((k) => k.startsWith('demo:'))!
  sessionStorage.removeItem(old)
  const add = vi.spyOn(api, 'addFile')
  await u.click(go())
  expect(await screen.findByText(/doesn’t exist any more/)).toBeVisible()
  await waitFor(() => expect(add).toHaveBeenCalled(), { timeout: 3000 })
  await waitFor(() => expect(go()).toBeEnabled())
})

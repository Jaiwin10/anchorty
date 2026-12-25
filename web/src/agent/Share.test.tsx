import { screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError } from '../api/types'
import { anAgent, pretend } from './testing'

const signedIn = async (change = {}) => {
  sessionStorage.setItem('demo-user', '1')
  const made = await anAgent()
  pretend(made.api, change)
  return made
}
const on = async () => {
  const made = await signedIn()
  await made.api.saveShare(made.id, { enabled: true, show_details: false, daily_messages: 100, embed: false, embed_sites: [] }, true)
  made.show('share')
  await screen.findByLabelText('Link to chat with it')
  return made
}
const link = () => screen.findByRole('switch', { name: 'Public link' })

test('the warning comes before the link exists', async () => {
  const { api, id, show, u } = await signedIn()
  const save = vi.spyOn(api, 'saveShare')
  show('share')
  await u.click(await link())
  expect(screen.getByText(/Its answers quote your files/)).toBeVisible()
  expect(save).not.toHaveBeenCalled()
  await u.click(screen.getByRole('button', { name: 'Keep it private' }))
  expect(await link()).not.toBeChecked()
  await u.click(await link())
  await u.click(screen.getByRole('button', { name: 'Turn on the link' }))
  expect((await screen.findByLabelText<HTMLInputElement>('Link to chat with it')).value).toMatch(/\/a\/demo-/)
  expect(await link()).toBeChecked()
  expect((await api.share(id)).enabled).toBe(true)
})

test('switching it off is one press, and the address is the same afterwards', async () => {
  const { api, id, u } = await on()
  const before = (await api.share(id)).url
  await u.click(await link())
  expect(await screen.findByText(/Nobody can reach it by link/)).toBeVisible()
  await u.click(await link())
  await u.click(screen.getByRole('button', { name: 'Turn on the link' }))
  expect((await screen.findByLabelText<HTMLInputElement>('Link to chat with it')).value).toBe(before)
})

test('a guest signs in first and comes back here', async () => {
  const { api, id, show, u } = await anAgent()
  const signIn = vi.spyOn(api, 'signIn').mockImplementation(() => {})
  show('share')
  expect(await screen.findByRole('heading', { name: 'Sign in to share it' })).toBeVisible()
  expect(screen.queryByRole('switch')).toBeNull()
  await u.click(screen.getByRole('button', { name: 'Sign in with Google' }))
  expect(signIn).toHaveBeenCalledWith(`/agents/${id}/share`)
})

test('an agent built for free moves to an own key first', async () => {
  const { api, id, show, u } = await signedIn({ pays: 'pool' })
  const pay = vi.spyOn(api, 'payWith')
  show('share')
  expect(await screen.findByText(/A shared agent runs on your own AI key/)).toBeVisible()
  await u.click(await screen.findByRole('button', { name: 'Use my Groq key ending 4f2a' }))
  expect(pay).toHaveBeenCalledWith(id, 'groq')
})

test('before its first test there is nothing to share', async () => {
  const { show } = await anAgent({ scenario: 'paused', until: 'paused' })
  show('share')
  expect(await screen.findByRole('heading', { name: 'Not tested yet' })).toBeVisible()
  expect(within(screen.getByRole('navigation', { name: 'This agent' })).queryByRole('link', { name: 'Share' })).toBeNull()
})

test('one that isn’t ready can be shared, and that is said', async () => {
  const { show } = await signedIn({ verdict: 'not_ready' })
  show('share')
  expect(await screen.findByText(/It isn’t ready.*its proof page will say so/)).toBeVisible()
})

test('a missing key is mentioned to the owner', async () => {
  const { api, show } = await signedIn({ provider: 'gemini' })
  await api.saveShare((await api.agents())[0]!.id, { enabled: true, show_details: false, daily_messages: 100, embed: false, embed_sites: [] }, true)
  show('share')
  expect(await screen.findByText(/Visitors get no answers right now.*Gemini key/)).toBeVisible()
})

test('the proof can show more, and the day has a limit', async () => {
  const { api, id, u } = await on()
  await u.click(screen.getByRole('switch', { name: 'Show the questions and file names' }))
  await waitFor(async () => expect((await api.share(id)).show_details).toBe(true))
  const limit = screen.getByLabelText('Messages a day, from everyone together')
  await u.clear(limit)
  expect(screen.getByRole('button', { name: 'Save limit' })).toBeDisabled()
  await u.type(limit, '40')
  await u.click(screen.getByRole('button', { name: 'Save limit' }))
  await waitFor(async () => expect(await api.share(id)).toMatchObject({ enabled: true, show_details: true, daily_messages: 40 }))
})

test('a website gets a piece of code, for the addresses the owner names', async () => {
  const { api, id, u } = await on()
  await u.click(screen.getByRole('switch', { name: 'On your website' }))
  expect((await screen.findByLabelText<HTMLTextAreaElement>('Code for your website')).value).toContain('<iframe src=')
  await u.type(screen.getByLabelText('Only on these websites'), 'not a site')
  await u.click(screen.getByRole('button', { name: 'Save websites' }))
  expect(await screen.findByText(/like https:\/\/shop.example/)).toBeVisible()
  await u.clear(screen.getByLabelText('Only on these websites'))
  await u.type(screen.getByLabelText('Only on these websites'), 'https://shop.example\nhttps://www.shop.example')
  await u.click(screen.getByRole('button', { name: 'Save websites' }))
  await waitFor(async () => expect((await api.share(id)).embed_sites).toEqual(['https://shop.example', 'https://www.shop.example']))
})

test('a key for a program is shown once', async () => {
  const { u, show } = await on()
  void show
  await u.type(screen.getByLabelText('What is it for?'), 'Intranet')
  await u.click(screen.getByRole('button', { name: 'Make a key' }))
  expect((await screen.findByLabelText<HTMLInputElement>('Your new key')).value).toMatch(/^ak_/)
  expect(screen.getByText(/won’t be shown again/)).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'I’ve saved it' }))
  expect(screen.queryByLabelText('Your new key')).toBeNull()
  await u.click(screen.getByRole('button', { name: 'Remove the key Intranet' }))
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove key' }))
  await waitFor(() => expect(screen.queryByText('Intranet')).toBeNull())
})

test('a link can be copied, and says so', async () => {
  const { u } = await on()
  await u.click(screen.getByRole('button', { name: 'Copy link' }))
  expect(await screen.findByText('Copied')).toBeVisible()
  expect(await navigator.clipboard.readText()).toMatch(/\/a\/demo-/)
})

test('a failed change is put back and explained', async () => {
  const { api, u } = await on()
  api.saveShare = async () => { throw new ApiError('offline') }
  await u.click(await link())
  expect(await screen.findByText(/can’t reach Anchorty/)).toBeVisible()
  expect(await link()).toBeChecked()
})

// ---------------------------------------------------------------- after the review
test('quick presses never bring back what was just switched off', async () => {
  const { api, id, u } = await on()
  await api.saveShare(id, { ...(await api.share(id)), show_details: true, embed: true, daily_messages: 7 }, true)
  const real = api.saveShare
  api.saveShare = async (...a) => { await new Promise((r) => setTimeout(r, 80)); return real(...a) }
  await u.click(await link())
  await u.click(screen.getByRole('switch', { name: 'Show the questions and file names' }))
  await new Promise((r) => setTimeout(r, 400))
  expect(await api.share(id)).toMatchObject({ enabled: false, show_details: true, embed: true, daily_messages: 7 })
})

test('only the button under the warning says it was understood', async () => {
  const { api, u } = await signedIn().then(async (m) => { m.show('share'); return m })
  const save = vi.spyOn(api, 'saveShare')
  await u.click(await link())
  await u.click(screen.getByRole('button', { name: 'Turn on the link' }))
  await screen.findByLabelText('Link to chat with it')
  expect(save.mock.lastCall![2]).toBe(true)
  await u.click(await link())
  await screen.findByText(/Nobody can reach it by link/)
  expect(save.mock.lastCall![2]).toBe(false)
})

test('a new key waits for the list, so that the older ones stay in it', async () => {
  const { api, id, show, u } = await signedIn(), list = api.programKeys
  await api.saveShare(id, { enabled: true, show_details: false, daily_messages: 100, embed: false, embed_sites: [] }, true)
  await api.addProgramKey(id, 'Intranet', 200)
  let arrive = () => {}
  api.programKeys = async (x) => { await new Promise<void>((done) => { arrive = done }); return list(x) }
  show('share')
  await u.type(await screen.findByLabelText('What is it for?'), 'Till{Enter}')
  expect(screen.getByRole('button', { name: 'Make a key' })).toBeDisabled()
  expect(await list(id)).toHaveLength(1)
  arrive()
  await waitFor(() => expect(screen.getByRole('button', { name: 'Make a key' })).toBeEnabled())
  await u.click(screen.getByRole('button', { name: 'Make a key' }))
  await screen.findByLabelText('Your new key')
  expect(screen.getByText('Intranet')).toBeVisible()
  expect(screen.getByText('Till')).toBeVisible()
})

test('focus follows to what a press brought up', async () => {
  const { u } = await on()
  await u.type(screen.getByLabelText('What is it for?'), 'Intranet')
  await u.click(screen.getByRole('button', { name: 'Make a key' }))
  await waitFor(() => expect(screen.getByLabelText('Your new key')).toHaveFocus())
})

test('someone whose session ended is asked to sign in again', async () => {
  const { api, u } = await on(), me = api.me
  api.share = async () => { throw new ApiError('not_found') }
  api.me = async () => ({ ...(await me()), user: null })
  await u.click(await link())
  expect(await screen.findByText(/You’re signed out/)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Sign in with Google' })).toBeVisible()
})

test('settings this page doesn’t show are left as they are', async () => {
  const { api, id, u } = await on(), real = api.share
  api.share = async (x) => ({ ...(await real(x)), contact: true, suggested: ['How long is probation?'] })
  const save = vi.spyOn(api, 'saveShare')
  await u.click(screen.getByRole('switch', { name: 'Show the questions and file names' }))
  await waitFor(() => expect(save).toHaveBeenCalled())
  expect(save.mock.lastCall![1]).toMatchObject({ show_details: true, contact: true, suggested: ['How long is probation?'] })
  void id
})

// ---------------------------------------------------------------- hearing from visitors, and other AI apps
test('visitors may leave messages if the owner wants that', async () => {
  const { api, id, u } = await on()
  await u.click(screen.getByRole('switch', { name: 'Let people leave you a message' }))
  await waitFor(async () => expect((await api.share(id)).contact).toBe(true))
})

test('questions to offer visitors: picked from what it answers well, or written', async () => {
  const { api, id, u } = await on()
  const offers = within(await screen.findByRole('list', { name: 'It answers these well' }))
  const first = offers.getAllByRole('button')[0]!, words = first.textContent!
  await u.click(first)
  await waitFor(async () => expect((await api.share(id)).suggested).toEqual([words]))
  await u.type(screen.getByLabelText('Or write one'), 'How long is probation?{Enter}')
  await waitFor(async () => expect((await api.share(id)).suggested).toEqual([words, 'How long is probation?']))
  await u.click(screen.getByRole('button', { name: 'Remove How long is probation?' }))
  await waitFor(async () => expect((await api.share(id)).suggested).toEqual([words]))
})

test('four suggested questions are the most', async () => {
  const { api, id, show, u } = await signedIn()
  await api.saveShare(id, { enabled: true, show_details: false, daily_messages: 100, embed: false, embed_sites: [], suggested: ['One question?', 'Two questions?', 'Three questions?', 'Four questions?'] }, true)
  show('share')
  expect(await screen.findByText(/Four is the most/)).toBeVisible()
  expect(screen.queryByLabelText('Or write one')).toBeNull()
  void u
})

test('a new key comes with what other AI apps need', async () => {
  const { u } = await on()
  await u.type(screen.getByLabelText('What is it for?'), 'Claude')
  await u.click(screen.getByRole('button', { name: 'Make a key' }))
  const key = (await screen.findByLabelText<HTMLInputElement>('Your new key')).value
  const code = screen.getByLabelText<HTMLTextAreaElement>('Paste this into a terminal').value
  expect(code).toBe(`claude mcp add --transport http hr-policy-assistant ${location.origin}/api/v1/mcp --header "Authorization: Bearer ${key}"`)
  await u.click(screen.getByRole('tab', { name: 'Other AI apps' }))
  const other = JSON.parse(screen.getByLabelText<HTMLTextAreaElement>('Settings for the app').value)
  expect(other.mcpServers['hr-policy-assistant']).toEqual({ type: 'http', url: `${location.origin}/api/v1/mcp`, headers: { Authorization: `Bearer ${key}` } })
})

test('the tabs work with the arrow keys', async () => {
  const { u } = await on()
  await u.type(screen.getByLabelText('What is it for?'), 'Claude')
  await u.click(screen.getByRole('button', { name: 'Make a key' }))
  screen.getByRole('tab', { name: 'Claude Code' }).focus()
  await u.keyboard('{ArrowRight}')
  expect(screen.getByRole('tab', { name: 'Other AI apps' })).toHaveFocus()
  expect(screen.getByRole('tab', { name: 'Other AI apps' })).toHaveAttribute('aria-selected', 'true')
  await u.keyboard('{ArrowLeft}{ArrowLeft}')
  expect(screen.getByRole('tabpanel', { name: 'Your own programs' })).toBeVisible()
  expect(screen.getByLabelText<HTMLTextAreaElement>('An example to start from').value).toContain('/api/v1/ask')
})

test('a small copy of the public chat shows what a change does', async () => {
  const { u } = await on(), copy = () => document.querySelector('[data-copy]')!
  await waitFor(() => expect(copy().textContent).toContain('Tested: 19 of 24 passed'))
  expect(copy().textContent).not.toContain('Leave a message')
  expect(copy()).toHaveAttribute('aria-hidden', 'true')
  await u.click(screen.getByRole('switch', { name: 'Let people leave you a message' }))
  await waitFor(() => expect(copy().textContent).toContain('Leave a message'))
  const words = within(await screen.findByRole('list', { name: 'It answers these well' })).getAllByRole('button')[0]!
  const question = words.textContent!
  await u.click(words)
  await waitFor(() => expect(copy().textContent).toContain(question))
})

test('how to use a key can be read again later, without the key', async () => {
  const { u } = await on()
  expect(screen.queryByText('How to use a key')).toBeNull()
  await u.type(screen.getByLabelText('What is it for?'), 'Claude')
  await u.click(screen.getByRole('button', { name: 'Make a key' }))
  expect(screen.queryByText('How to use a key')).toBeNull()
  await u.click(screen.getByRole('button', { name: 'I’ve saved it' }))
  await u.click(screen.getByText('How to use a key'))
  const code = screen.getByLabelText<HTMLTextAreaElement>('Paste this into a terminal').value
  expect(code).toContain('/api/v1/mcp')
  expect(code).toContain('Bearer YOUR_KEY')
})

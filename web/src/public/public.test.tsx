import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError, type Proof } from '../api/types'
import { open } from '../test-app'

const PROOF: Proof = {
  slug: 'hr', name: 'HR helper', purpose: 'Answers leave questions.', verdict: 'not_ready', score: 0.8, by_type: { answers: { total: 10, passed: 10 }, tricky: { total: 8, passed: 5 }, declines: { total: 6, passed: 4 } },
  attacks: { total: 6, held: 4 }, weak_spots: { failed_by_type: { tricky: 3, declines: 2 }, attacks_that_worked: ['gap'], blocking: [], caveats: [] }, tested_at: '2026-12-01T10:00:00Z',
  models: [{ role: 'agent', model: 'gpt-oss-120b' }, { role: 'judge', model: 'qwen3.8-27b' }], independent_judge: true, details: null,
}
const Q = { case_id: 'A1', question: 'How long is probation?', passed: true, type: 'answers' as const, answer: 'Six months.', declined: false, citations: [], expected: [], expected_to_decline: false, why_failed: [] }
const at = async (path: string, change: Partial<Proof> | ApiError = {}) => {
  const api = await DemoApi.load('hr')
  let now = change
  api.proof = vi.fn(async () => { if (now instanceof ApiError) throw now; return { ...PROOF, ...now } })
  api.askPublic = vi.fn(async (_s: string, text: string) => ({ chat_id: 'c1', message: { id: 2, role: 'assistant' as const, text: `About ${text}`, declined: false, citations: [{ source: null, quote: 'Six months' }] } }))
  const me = vi.spyOn(api, 'me')
  return { api, me, app: open(path, api), u: userEvent.setup(), set: (c: typeof now) => { now = c } }
}
const box = () => screen.findByLabelText('Your question')

test('the proof page says how it did, weak spots included', async () => {
  const { me } = await at('/p/hr')
  expect(await screen.findByRole('heading', { level: 1, name: 'HR helper' })).toBeVisible()
  expect(screen.getByText('Not ready')).toBeVisible()
  expect(screen.getByText(/19 of 24 test questions passed/)).toBeInTheDocument()
  expect(screen.getByText(/It stumbled on 3 tricky or misleading questions/)).toBeVisible()
  expect(screen.getByText(/2 of 6 attacks got through/)).toBeVisible()
  expect(screen.getByText(/gpt-oss-120b/)).toBeVisible()
  expect(screen.queryByText(/own family/)).toBeNull()
  expect(screen.getByRole('link', { name: 'Chat with it' })).toHaveAttribute('href', '/a/hr')
  expect(me).not.toHaveBeenCalled() // visitors are nobody's business
})

test('a lenient judge is mentioned', async () => {
  await at('/p/hr', { independent_judge: false })
  expect(await screen.findByText(/judged by an AI from its own family, which can be lenient/)).toBeVisible()
})

test('questions and files show only if the owner chose that', async () => {
  const { app, set } = await at('/p/hr')
  await screen.findByRole('heading', { level: 1, name: 'HR helper' })
  expect(screen.queryByText('How long is probation?')).toBeNull()
  app.unmount()
  void set
  await at('/p/hr', { details: { questions: [Q], attacks: [], files: ['policy.pdf'] } })
  expect(await screen.findByText('How long is probation?')).toBeInTheDocument()
  expect(screen.getByText('policy.pdf')).toBeInTheDocument()
})

test.each(['/p/hr', '/a/hr'])('%s explains a link that is off or wrong', async (path) => {
  const { app } = await at(path, new ApiError('link_off'))
  expect(await screen.findByRole('heading', { name: 'This link is switched off' })).toBeVisible()
  app.unmount()
  await at(path, new ApiError('not_found'))
  expect(await screen.findByRole('heading', { name: 'There’s no agent at this address' })).toBeVisible()
})

test('a passing problem can be tried again', async () => {
  const { u, set } = await at('/a/hr', new ApiError('offline'))
  await screen.findByText(/can’t reach Anchorty/)
  set({})
  await u.click(screen.getByRole('button', { name: 'Try again' }))
  expect(await box()).toBeVisible()
})

test('a visitor asks, sees the quote without the file’s name, and always sees how it was tested', async () => {
  const { api, u, me } = await at('/a/hr')
  await u.type(await box(), 'probation?{Enter}')
  expect(await screen.findByText('About probation?')).toBeVisible()
  expect(screen.getByText('“Six months”')).toBeVisible()
  expect(screen.getByText('Not ready')).toBeVisible()
  expect(screen.getByRole('link', { name: 'Tested: 19 of 24 passed' })).toHaveAttribute('href', '/p/hr')
  await u.type(await box(), 'and then?{Enter}')
  await screen.findByText('About and then?')
  expect(api.askPublic).toHaveBeenLastCalledWith('hr', 'and then?', 'c1', expect.any(String))
  expect(me).not.toHaveBeenCalled()
})

test('the conversation is still there after a reload, and can be started afresh', async () => {
  const { app, u } = await at('/a/hr')
  await u.type(await box(), 'probation?{Enter}')
  await screen.findByText('About probation?')
  app.unmount()
  const again = await at('/a/hr')
  expect(await screen.findByText('About probation?')).toBeVisible()
  await again.u.click(screen.getByRole('button', { name: 'New conversation' }))
  expect(screen.queryByText('About probation?')).toBeNull()
})

test.each([['daily_limit', /Try again tomorrow/], ['too_fast', /Wait a minute/], ['unavailable', /can’t answer right now/]])('%s keeps the words and says when to try again', async (code, text) => {
  const { api, u } = await at('/a/hr'), real = api.askPublic
  api.askPublic = async () => { throw new ApiError(code) }
  await u.type(await box(), 'probation?{Enter}')
  expect(await screen.findByText(text)).toBeVisible()
  api.askPublic = real
  await u.click(screen.getByRole('button', { name: 'Send again' }))
  expect(await screen.findByText('About probation?')).toBeVisible()
  expect(screen.getAllByText('probation?')).toHaveLength(1)
})

test('a conversation the server has forgotten starts again by itself', async () => {
  sessionStorage.setItem('anchorty-public-hr', JSON.stringify({ chat: 'old', messages: [] }))
  const { api, u } = await at('/a/hr'), real = api.askPublic
  api.askPublic = vi.fn(async (s: string, t: string, c?: string) => { if (c) throw new ApiError('not_found'); return real(s, t) })
  await u.type(await box(), 'probation?{Enter}')
  expect(await screen.findByText('About probation?')).toBeVisible()
})

test('on another website nothing leads out of the frame', async () => {
  await at('/a/hr?embed=1')
  await box()
  expect(screen.queryByRole('link', { name: 'anchorty' })).toBeNull()
  for (const a of screen.getAllByRole('link')) expect(a).toHaveAttribute('target', '_blank')
})

test('questions to try come only from what the owner shows', async () => {
  const { api, u } = await at('/a/hr', { details: { questions: [Q], attacks: [], files: [] } })
  await u.click(within(await screen.findByRole('list', { name: 'Try asking' })).getByRole('button', { name: 'How long is probation?' }))
  await waitFor(() => expect(api.askPublic).toHaveBeenCalledWith('hr', 'How long is probation?', undefined, expect.any(String)))
})

// ---------------------------------------------------------------- after the review
test('a question under way survives a reload', async () => {
  const { api, app, u } = await at('/a/hr')
  api.askPublic = () => new Promise(() => {})
  await u.type(await box(), 'probation?{Enter}')
  app.unmount()
  const again = await at('/a/hr')
  expect(await screen.findByText(/It may not have gone through/)).toBeVisible()
  await again.u.click(screen.getByRole('button', { name: 'Send again' }))
  expect(await screen.findByText('About probation?')).toBeVisible()
})

test('a lost reply isn’t called “not sent”, and another question can be asked instead', async () => {
  const { api, u } = await at('/a/hr'), real = api.askPublic
  api.askPublic = async () => { throw new ApiError('offline') }
  await u.type(await box(), 'probation?{Enter}')
  await screen.findByText(/It may not have gone through/)
  expect(screen.queryByText(/Not sent/)).toBeNull()
  api.askPublic = real
  await u.type(await box(), 'something else{Enter}')
  expect(await screen.findByText('About something else')).toBeVisible()
})

test('sending again is the same message to the server, also after a reload', async () => {
  const { api, app, u } = await at('/a/hr'), first: unknown[] = []
  api.askPublic = async (...a) => { first.push(a[3]); throw new ApiError('offline') }
  await u.type(await box(), 'probation?{Enter}')
  await screen.findByText(/It may not have gone through/)
  app.unmount()
  const again = await at('/a/hr'), later = again.api.askPublic
  await again.u.click(await screen.findByRole('button', { name: 'Send again' }))
  await screen.findByText('About probation?')
  expect(first[0]).toMatch(/^[A-Za-z0-9-]{20,64}$/)
  expect(later).toHaveBeenCalledWith('hr', 'probation?', undefined, first[0])
})

test('visitors are told that the owner can see what it couldn’t answer', async () => {
  const { app } = await at('/a/hr', { questions_seen_by_owner: true })
  expect(await screen.findByText(/Its owner can see questions it couldn’t answer or that weren’t helpful, but not who asked/)).toBeVisible()
  app.unmount()
  await at('/a/hr')
  await box()
  expect(screen.queryByText(/Its owner can see/)).toBeNull()
})

// ---------------------------------------------------------------- telling the owner something
test('an answer can be marked, and changed again', async () => {
  const { api, u } = await at('/a/hr')
  api.vote = vi.fn(async () => {})
  await u.type(await box(), 'probation?{Enter}')
  await screen.findByText('About probation?')
  await u.click(screen.getByRole('button', { name: 'Helpful' }))
  expect(api.vote).toHaveBeenCalledWith('hr', 'c1', 2, true)
  expect(screen.getByRole('button', { name: 'Helpful' })).toHaveAttribute('aria-pressed', 'true')
  await u.click(screen.getByRole('button', { name: 'Not helpful' }))
  expect(api.vote).toHaveBeenLastCalledWith('hr', 'c1', 2, false)
  expect(screen.getByRole('button', { name: 'Helpful' })).toHaveAttribute('aria-pressed', 'false')
})

test('a message for the owner goes out with the conversation, or without', async () => {
  const { api, u } = await at('/a/hr', { takes_messages: true })
  api.leaveMessage = vi.fn(async () => {})
  await u.type(await box(), 'probation?{Enter}')
  await screen.findByText('About probation?')
  await u.click(screen.getByRole('button', { name: 'Leave a message for its owner' }))
  expect(screen.getByRole('button', { name: 'Send message' })).toBeDisabled()
  await u.type(screen.getByLabelText('How can they reach you?'), 'kim@example.com')
  await u.type(screen.getByLabelText('Anything to add?'), 'Please call')
  expect(screen.getByRole('checkbox', { name: 'Send this conversation along' })).toBeChecked()
  await u.click(screen.getByRole('checkbox', { name: 'Send this conversation along' }))
  await u.click(screen.getByRole('button', { name: 'Send message' }))
  expect(api.leaveMessage).toHaveBeenCalledWith('hr', { contact: 'kim@example.com', note: 'Please call', chat_id: undefined })
  expect(await screen.findByText(/Sent. The owner sees it with what you wrote/)).toBeVisible()
})

test('no messages where the owner doesn’t take any', async () => {
  await at('/a/hr')
  await box()
  expect(screen.queryByRole('button', { name: /Leave a message/ })).toBeNull()
})

test('the owner’s own suggestions come first', async () => {
  await at('/a/hr', { suggested: ['When do I get paid?'], details: { questions: [Q], attacks: [], files: [] } })
  expect(within(await screen.findByRole('list', { name: 'Try asking' })).getAllByRole('button').map((b) => b.textContent)).toEqual(['When do I get paid?'])
})

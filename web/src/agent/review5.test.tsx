import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError, type Follower, type Insights, type Proof, type Trials } from '../api/types'
import { captionFor, scanCaption } from '../build/captions'
import { emptyBuild } from '../build/buildState'
import { open } from '../test-app'
import { anAgent, LONG, pretend } from './testing'

const said = (id: number, text: string) => ({ chat_id: 'c1', message: { id, role: 'assistant' as const, text, declined: false, citations: [] } })
const visitor = async () => {
  const api = await DemoApi.load('showcase', 200), real = api.proof
  api.proof = async (s) => ({ ...(await real(s)), takes_messages: true, questions_seen_by_owner: true }) as Proof
  let n = 10
  api.askPublic = vi.fn(async (_s, text) => said(n += 2, `About ${text}`))
  api.leaveMessage = vi.fn(async () => {})
  open('/a/demo-show', api)
  return { api, u: userEvent.setup(), box: await screen.findByLabelText('Your question') }
}

test('what a visitor asks after passing the conversation on is a conversation of its own', async () => {
  const { api, u, box } = await visitor()
  await u.type(box, 'first{Enter}')
  await screen.findByText('About first')
  await u.click(screen.getByRole('button', { name: /Leave a message/ }))
  await u.type(screen.getByLabelText('How can they reach you?'), 'kim@example.com')
  await u.click(screen.getByRole('button', { name: 'Send message' }))
  expect(await screen.findByText(/What you ask from now on isn’t part of it/)).toBeVisible()
  expect(screen.getByText(/not who asked, apart from the conversation you sent along/)).toBeVisible()
  await u.type(screen.getByLabelText('Your question'), 'second{Enter}')
  await screen.findByText('About second')
  expect(vi.mocked(api.askPublic).mock.lastCall![2]).toBeUndefined()
  // marks still belong to the conversation the answer came from
  const vote = vi.spyOn(api, 'vote')
  await u.click(screen.getAllByRole('button', { name: 'Helpful' })[0]!)
  expect(vote).toHaveBeenCalledWith('demo-show', 'c1', 12, true)
})

test('a message without the conversation leaves it as it is', async () => {
  const { api, u, box } = await visitor()
  await u.type(box, 'first{Enter}')
  await screen.findByText('About first')
  await u.click(screen.getByRole('button', { name: /Leave a message/ }))
  await u.type(screen.getByLabelText('How can they reach you?'), 'kim@example.com')
  await u.click(screen.getByRole('checkbox'))
  await u.click(screen.getByRole('button', { name: 'Send message' }))
  await screen.findByText(/^Sent\./)
  await u.type(screen.getByLabelText('Your question'), 'second{Enter}')
  await screen.findByText('About second')
  expect(vi.mocked(api.askPublic).mock.lastCall![2]).toBe('c1')
})

test('a mark given while the next answer is on its way stays', async () => {
  const { api, u, box } = await visitor()
  await u.type(box, 'first{Enter}')
  await screen.findByText('About first')
  let arrive = () => {}
  api.askPublic = async () => { await new Promise<void>((r) => { arrive = r }); return said(20, 'About second') }
  await u.type(box, 'second{Enter}')
  await u.click(screen.getByRole('button', { name: 'Helpful' }))
  act(() => arrive())
  await screen.findByText('About second')
  expect(screen.getAllByRole('button', { name: 'Helpful' })[0]).toHaveAttribute('aria-pressed', 'true')
})

test('a message that can’t be sent says the right thing, and closing it leads back', async () => {
  const { api, u } = await visitor()
  await u.click(screen.getByRole('button', { name: /Leave a message/ }))
  await u.type(screen.getByLabelText('How can they reach you?'), 'kim@example.com')
  api.leaveMessage = async () => { throw new ApiError('too_fast') }
  await u.click(screen.getByRole('button', { name: 'Send message' }))
  expect(await screen.findByText(/Try again in an hour/)).toBeVisible()
  api.leaveMessage = async () => { throw new ApiError('link_off') }
  await u.click(screen.getByRole('button', { name: 'Send message' }))
  expect(await screen.findByText(/switched off/)).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Never mind' }))
  await waitFor(() => expect(screen.getByRole('button', { name: /Leave a message/ })).toHaveFocus())
})

const HELD = { reason: { code: 'new_version_held_back' as const, version: 2 }, needs_retest: true }
test('using a held-back version says what is dropped with it', async () => {
  const { api, show, u } = await anAgent()
  pretend(api, HELD)
  show('files')
  await u.click(await screen.findByRole('button', { name: 'Use version 2 anyway' }))
  expect(within(screen.getByRole('alertdialog')).getByText(/Files and pages you’ve added, replaced or removed since that test are dropped/)).toBeVisible()
  expect(screen.getByText(/includes everything you’ve changed since/)).toBeVisible()
})

test('a held-back version can be tested again once there is a key', async () => {
  const { api, show, u } = await anAgent()
  pretend(api, HELD)
  api.resume = async () => { throw new ApiError('key_needed') }
  show('chat')
  await u.click(await screen.findByRole('button', { name: 'Test again' }))
  expect(await screen.findByText('A retest runs on your own AI key.')).toBeVisible()
})

test('changes aren’t tested while another model is being tried, and it says so', async () => {
  const { api, id, show, u } = await anAgent()
  pretend(api, { needs_retest: true })
  api.resume = () => api.agent(id)
  const app = show('chat')
  await u.click(await screen.findByRole('button', { name: 'Test the changes' }))
  expect(await screen.findByText(/trying another AI model/)).toBeVisible()
  expect(app.address()).toMatch(/chat$/)
})

test('a page that changed is named, and nobody is blamed for it', async () => {
  const { api, show } = await anAgent()
  let on!: Follower
  api.follow = (_i, _a, f) => { on = f; return () => {} }
  pretend(api, { needs_retest: true, watch: 'notify' })
  const page = { name: 'r.html', size: 1, status: 'ok' as const, characters: 9, kept: true, url: 'https://shop.example/returns' }
  api.files = async () => [page]
  show('files')
  expect(await screen.findByText(/Its web pages or something you changed/)).toBeVisible()
  await waitFor(() => expect(on).toBeDefined())
  api.files = async () => [{ ...page, gone: true }]
  act(() => on.event({ id: 999, type: 'pages_changed', changed: ['r.html'], gone: [], unreadable: [] }))
  expect(await screen.findByText('shop.example/returns has changed on the web.')).toBeVisible()
  expect(await screen.findByText(/It’s gone from the web/)).toBeVisible()
})

const NOW: Trials = { current: { model: 'big-model', score: 0.8, pass_rate: 0.8, by_type: { answers: { total: 10, passed: 8 } }, tokens_per_answer: 1, seconds_per_answer: 1 }, trials: [] }
const trial = { id: 1, release: 1, model: 'small-model', status: 'waiting' as const, created_at: 1, result: null, current_version: false }
const models = async (t: object, change = {}, current: string | null = 'big-model') => {
  const made = await anAgent()
  pretend(made.api, change)
  made.api.trials = async () => ({ current: { ...NOW.current!, model: current }, trials: [{ ...trial, ...t }] })
  made.api.models = async () => ['big-model', 'small-model']
  made.show('models')
  return made
}
test('a try left waiting by a new version doesn’t block the next one', async () => {
  await models({})
  expect(await screen.findByLabelText('AI model', {}, LONG)).toBeVisible()
  expect(screen.getByText('Stopped before it was finished.')).toBeVisible()
})
test('one still running for an earlier version can be stopped', async () => {
  const { api, u } = await models({ status: 'running' }), stop = vi.spyOn(api, 'stop').mockResolvedValue({} as never)
  expect(await screen.findByText(/Still running, for an earlier version/, {}, LONG)).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Stop it' }))
  expect(stop).toHaveBeenCalled()
})
test('a switch can be taken back before it’s tested', async () => {
  const { api, id, u } = await models({ status: 'done', result: { ...NOW.current, tokens_used: 1, better: [], worse: [] }, current_version: true }, { model: 'small-model' }), use = vi.spyOn(api, 'switchModel').mockResolvedValue({} as never)
  await u.click(await screen.findByRole('button', { name: 'Stay with big-model' }, LONG))
  expect(use).toHaveBeenCalledWith(id, 'big-model')
})

const SEEN: Insights = { days: 30, questions: 2, conversations: 1, answered: 0, helpful: 0, not_helpful: 0, complete: true, gaps: [{ question: 'Gym?', times: 2, last_asked_at: 1, reasons: ['declined'], also: [] }, { question: 'Is there a canteen?', times: 1, last_asked_at: 1, reasons: ['declined'], also: [] }] }
test('questions that can’t be put right here, or already are, say so', async () => {
  const { api, show, u } = await anAgent()
  api.insights = async () => SEEN
  api.inbox = async () => []
  api.corrections = async () => [{ id: 'c', question: 'Is there a canteen?', kind: 'decline', expected: '', source: '', quote: '', status: 'waiting_for_retest' }]
  show('visitors')
  const card = within(await screen.findByRole('region', { name: 'The question' }, LONG))
  expect(card.queryByText(/put it right here/)).toBeNull()
  await u.click(screen.getByRole('button', { name: /^Is there a canteen/ }))
  expect(card.getByText(/You’ve put this right/)).toBeVisible()
  expect(card.queryByRole('button', { name: 'Put this right' })).toBeNull()
})

test('an own question to offer isn’t lost when saving fails', async () => {
  const api = await DemoApi.load('showcase', 200), u = userEvent.setup()
  api.saveShare = async () => { throw new ApiError('offline') }
  open('/agents/show-hr/share', api)
  await u.type(await screen.findByLabelText('Or write one'), 'Where do I park?{Enter}')
  await screen.findByText(/can’t reach Anchorty/)
  expect(screen.getByLabelText('Or write one')).toHaveValue('Where do I park?')
})

test('scanned pages are counted over all files', () => {
  expect(scanCaption({ file: 'b.png', done: 4, total: 6 }).body).toContain('Page 4 of 6, now b.png.')
})
test('a finished test whose version isn’t used says so', () => {
  expect(captionFor({ ...emptyBuild, stage: 'ready', verdict: 'not_ready', reason: { code: 'new_version_held_back', version: 2 } }).title).toBe('The new version isn’t used')
})
test('without a chosen model, staying goes back to the usual one', async () => {
  const { api, id, u } = await models({ status: 'done', result: { ...NOW.current, tokens_used: 1, better: [], worse: [] }, current_version: true }, { model: 'small-model' }, null), use = vi.spyOn(api, 'switchModel').mockResolvedValue({} as never)
  await u.click(await screen.findByRole('button', { name: 'Stay with the current model' }, LONG))
  expect(use).toHaveBeenCalledWith(id, '')
})

test('a retest refused because of a trial says why', async () => {
  const { api, show, u } = await anAgent()
  pretend(api, { needs_retest: true })
  api.resume = async () => { throw new ApiError('busy') }
  show('chat')
  await u.click(await screen.findByRole('button', { name: 'Test the changes' }))
  expect(await screen.findByText(/trying another AI model/)).toBeVisible()
})

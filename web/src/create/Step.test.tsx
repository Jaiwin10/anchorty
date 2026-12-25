import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { ApiError } from '../api/types'
import { open } from '../test-app'

const LATER = { timeout: 3000 }
async function at(step: 'questions' | 'review', scenario: 'procurement' | 'hr' = 'procurement') {
  const api = await DemoApi.load(scenario, 200)
  const { id } = await api.create('An assistant for spare parts', 'groq', false)
  await api.addFile(id, new File(['x'], 'a.txt'))
  await api.start(id)
  if (step === 'review' && scenario === 'procurement') {
    await waitFor(async () => expect((await api.agent(id)).stage).toBe('questions'))
    await api.answer(id, {})
  }
  const app = open(`/new/${id}/${step}`, api)
  return { api, id, app, u: userEvent.setup() }
}
const next = () => screen.getByRole('button', { name: /save answer/i })
const skip = () => screen.getByRole('button', { name: 'Skip this one' })
const column = async (name: string) => within(await screen.findByRole('region', { name }, LATER))

test('questions come one at a time, with the assumption used when skipped', async () => {
  const { api, id, u } = await at('questions')
  const [q1, q2] = await api.questions(id)
  expect(await screen.findByText('Question 1 of 3', {}, LATER)).toBeVisible()
  expect(screen.getByRole('heading', { name: q1!.question })).toBeVisible()
  expect(screen.getByText(q1!.default, { exact: false })).toBeVisible()
  await u.click(skip())
  expect(screen.getByText('Question 2 of 3')).toBeVisible()
  expect(screen.getByRole('heading', { name: q2!.question })).toHaveFocus()
})

test('skipped questions are left out, and going back keeps an answer', async () => {
  const { api, id, u, app } = await at('questions')
  const send = vi.spyOn(api, 'answer')
  const box = () => screen.getByRole('textbox', { name: 'Your answer' })
  await screen.findByText('Question 1 of 3', {}, LATER)
  expect(next()).toBeDisabled()
  await u.type(box(), 'Raw values only')
  await u.click(next())
  expect(box()).toHaveValue('')
  await u.click(screen.getByRole('button', { name: 'Back' }))
  expect(box()).toHaveValue('Raw values only')
  await u.click(next())
  await u.click(skip())
  await u.click(skip())
  expect(send).toHaveBeenCalledWith(id, { q1: 'Raw values only' })
  await waitFor(() => expect(app.address()).toBe(`/new/${id}/review`), LATER)
})

test('answers survive a reload', async () => {
  const { api, id, u, app } = await at('questions')
  await screen.findByText('Question 1 of 3', {}, LATER)
  await u.type(screen.getByRole('textbox', { name: 'Your answer' }), 'Raw values only')
  app.unmount()
  open(`/new/${id}/questions`, api)
  expect(await screen.findByRole('textbox', { name: 'Your answer' })).toHaveValue('Raw values only')
})

test('if sending the answers fails, nothing typed is lost', async () => {
  const { api, u } = await at('questions')
  await screen.findByText('Question 1 of 3', {}, LATER)
  api.answer = async () => { throw new ApiError('offline') }
  await u.click(skip())
  await u.click(skip())
  await u.type(screen.getByRole('textbox', { name: 'Your answer' }), 'Yes')
  await u.click(next())
  expect(await screen.findByText(/can’t reach Anchorty/)).toBeVisible()
  expect(screen.getByRole('textbox', { name: 'Your answer' })).toHaveValue('Yes')
})

test('while files are being read there is a waiting screen, not an empty page', async () => {
  const api = await DemoApi.load('procurement')
  const { id } = await api.create('An assistant for spare parts', 'groq', false)
  await api.addFile(id, new File(['x'], 'a.txt'))
  await api.start(id)
  open(`/new/${id}/questions`, api)
  expect(await screen.findByRole('heading', { name: 'Reading your files' })).toBeVisible()
})

test('an address from the wrong step leads to the right one', async () => {
  const { id, app } = await at('questions', 'hr')
  await waitFor(() => expect(app.address()).toBe(`/new/${id}/review`), LATER)
})

test('an agent that isn’t there says so', async () => {
  open('/new/nope/review', await DemoApi.load('hr'))
  expect(await screen.findByText(/doesn’t exist any more/)).toBeVisible()
})

test('topics are sorted by what the files can back up', async () => {
  await at('review', 'hr')
  const can = await column('It can answer'), partly = await column('Only partly'), no = await column('It will decline')
  expect(can.getByText('sick leave policy')).toBeVisible()
  expect(can.getByText(/14 days of paid sick leave per calendar year/)).toBeVisible()
  expect(can.getAllByText('leave_policy.pdf').length).toBeGreaterThan(0)
  expect(partly.getByText('parental leave details')).toBeVisible()
  expect(partly.getByText(/Eligibility thresholds/)).toBeVisible()
  expect(no.getByText('mobile phone reimbursement')).toBeVisible()
  expect(no.getByText('medical diagnosis or treatment advice')).toBeVisible()
})

test('an untouched review builds straight away', async () => {
  const { api, id, app, u } = await at('review', 'hr')
  const save = vi.spyOn(api, 'saveReview'), build = vi.spyOn(api, 'build')
  await u.click(await screen.findByRole('button', { name: 'Build this agent' }, LATER))
  await waitFor(() => expect(app.address()).toBe(`/agents/${id}/build`), LATER)
  expect(save).not.toHaveBeenCalled()
  expect(build).toHaveBeenCalledWith(id)
})

test('a topic can be moved to what it declines, and then it builds with that', async () => {
  const { api, id, app, u } = await at('review', 'hr')
  const save = vi.spyOn(api, 'saveReview')
  const can = await column('It can answer')
  await u.click(can.getByRole('button', { name: 'Decline gym subsidy' }))
  expect((await column('It will decline')).getByText('gym subsidy')).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Build this agent' }))
  await waitFor(() => expect(app.address()).toBe(`/agents/${id}/build`), LATER)
  const sent = save.mock.calls[0]![1]
  expect(sent.answers).not.toContain('gym subsidy')
  expect(sent.declines).toContain('gym subsidy')
})

test('a new or renamed topic is checked against the files before building', async () => {
  const { api, u } = await at('review', 'hr')
  const build = vi.spyOn(api, 'build')
  const can = await column('It can answer')
  await u.click(can.getByRole('button', { name: 'Rename gym subsidy' }))
  const box = screen.getByRole('textbox', { name: 'New name for gym subsidy' })
  await u.clear(box)
  await u.type(box, 'swimming pool{Enter}')
  expect(can.getByText('Not checked yet')).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Check my changes' }))
  expect(await (await column('It will decline')).findByText('swimming pool', {}, LATER)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Build this agent' })).toBeEnabled()
  expect(build).not.toHaveBeenCalled()
})

test('there must be something left to answer', async () => {
  const { u } = await at('review', 'hr')
  for (const name of ['It can answer', 'Only partly']) {
    const c = await column(name)
    for (const b of c.getAllByRole('button', { name: /^Remove / })) await u.click(b)
  }
  expect(screen.getByRole('button', { name: 'Build this agent' })).toBeDisabled()
  expect(screen.getByText('Keep at least one thing it can answer.')).toBeVisible()
})

test('things to decline can be added', async () => {
  const { api, id, u } = await at('review', 'hr')
  const save = vi.spyOn(api, 'saveReview')
  const no = await column('It will decline')
  await u.type(no.getByRole('textbox', { name: 'Something else to decline' }), 'salary negotiations')
  await u.click(no.getByRole('button', { name: 'Add' }))
  await u.click(screen.getByRole('button', { name: 'Build this agent' }))
  await waitFor(() => expect(save).toHaveBeenCalledWith(id, expect.objectContaining({ declines: expect.arrayContaining(['salary negotiations']) })))
  expect(save.mock.calls[0]![1].answers).toBeUndefined()
})

test('edits survive a reload', async () => {
  const { api, id, app, u } = await at('review', 'hr')
  await u.click((await column('It can answer')).getByRole('button', { name: 'Remove gym subsidy' }))
  app.unmount()
  open(`/new/${id}/review`, api)
  expect((await column('It can answer')).queryByText('gym subsidy')).toBeNull()
})

test('if the build can’t start after the check, the review comes back and says why', async () => {
  const { api, u } = await at('review', 'hr')
  api.build = async () => { throw new ApiError('offline') }
  await u.click((await column('It can answer')).getByRole('button', { name: 'Remove gym subsidy' }))
  await u.click(screen.getByRole('button', { name: 'Build this agent' }))
  expect(await screen.findByText(/can’t reach Anchorty/, {}, LATER)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Build this agent' })).toBeEnabled()
})

test('renaming a topic and back again leaves it as it was', async () => {
  const { u } = await at('review', 'hr')
  const can = await column('It can answer')
  for (const [from, to] of [['gym subsidy', 'swimming pool'], ['swimming pool', 'gym subsidy']] as const) {
    await u.click(can.getByRole('button', { name: `Rename ${from}` }))
    const box = screen.getByRole('textbox', { name: `New name for ${from}` })
    await u.clear(box)
    await u.type(box, `${to}{Enter}`)
  }
  expect(can.queryByText('Not checked yet')).toBeNull()
  expect(screen.getByRole('button', { name: 'Build this agent' })).toBeVisible()
})

test('an agent deleted while it is open says so', async () => {
  const api = await DemoApi.load('procurement')
  const { id } = await api.create('An assistant for spare parts', 'groq', false)
  await api.addFile(id, new File(['x'], 'a.txt'))
  await api.start(id)
  let gone!: () => void
  api.follow = (_i, _a, on) => { gone = on.gone; return () => {} }
  open(`/new/${id}/questions`, api)
  await screen.findByRole('heading', { name: 'Reading your files' })
  await waitFor(() => expect(gone).toBeDefined())
  act(() => gone())
  expect(screen.getByText(/doesn’t exist any more/)).toBeVisible()
})

test('a topic can be renamed just to change its capitals', async () => {
  const { u } = await at('review', 'hr'), can = await column('It can answer')
  await u.click(can.getByRole('button', { name: 'Rename gym subsidy' }))
  const box = screen.getByRole('textbox', { name: 'New name for gym subsidy' })
  await u.clear(box)
  await u.type(box, 'Gym subsidy{Enter}')
  expect(can.getByText('Gym subsidy')).toBeVisible()
})

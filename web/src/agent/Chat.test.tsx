import { act, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError } from '../api/types'
import { anAgent, pretend } from './testing'

vi.mock('../scene/SceneView', () => ({ SceneView: () => null }))
const OVERTIME = 'What is the maximum number of overtime hours I can work in a month?'
const box = () => screen.findByRole('textbox', { name: 'Your question' })
const talk = () => screen.getByRole('log', { name: 'Conversation' })

test('a question shows at once, then its answer with the quote behind it', async () => {
  const { show, u } = await anAgent()
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  expect(within(talk()).getByText(OVERTIME)).toBeVisible()
  expect(await box()).toHaveValue('')
  expect(await within(talk()).findByText(/capped at 40 hours per month\.$/)).toBeVisible()
  expect(within(talk()).getByText('salary_and_payroll_procedures.docx')).toBeVisible()
})

test('Shift and Enter make a new line instead of sending', async () => {
  const { api, show, u } = await anAgent()
  const say = vi.spyOn(api, 'say')
  show('chat')
  await u.type(await box(), 'one{Shift>}{Enter}{/Shift}two')
  expect(await box()).toHaveValue('one\ntwo')
  expect(say).not.toHaveBeenCalled()
})

test('a declined answer is marked', async () => {
  const { show, u } = await anAgent()
  show('chat')
  await u.type(await box(), 'Will it rain tomorrow?{Enter}')
  expect(await screen.findByText('Declined: outside its files')).toBeVisible()
})

test('suggestions come from questions it passed, and go once the talk begins', async () => {
  const { api, id, show, u } = await anAgent()
  const passed = (await api.results(id)).questions.filter((q) => q.passed).map((q) => q.question)
  show('chat')
  const list = await screen.findByRole('list', { name: 'Try asking' })
  const [first] = within(list).getAllByRole('button')
  expect(passed).toContain(first!.textContent)
  await u.click(first!)
  expect(within(talk()).getByText(first!.textContent!)).toBeVisible()
  expect(screen.queryByRole('list', { name: 'Try asking' })).toBeNull()
})

test('a message that didn’t go can be sent again and is there only once', async () => {
  const { api, show, u } = await anAgent()
  const real = api.say
  let fail = true
  api.say = async (...a) => { if (fail) throw new ApiError('offline'); return real(...a) }
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  expect(await screen.findByText(/Not sent/)).toBeVisible()
  fail = false
  await u.click(screen.getByRole('button', { name: 'Send again' }))
  expect(await screen.findByText(/capped at 40 hours per month\.$/)).toBeVisible()
  expect(within(talk()).getAllByText(OVERTIME)).toHaveLength(1)
  expect(screen.queryByText(/Not sent/)).toBeNull()
})

test.each(['key_refused', 'key_needed', 'free_chats_used_up'])('%s in the middle of a talk can be put right there', async (code) => {
  const { api, id, show, u } = await anAgent()
  const real = api.say
  let fail = true
  api.say = async (...a) => { if (fail) throw new ApiError(code); return real(...a) }
  const pay = vi.spyOn(api, 'payWith')
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await u.type(await screen.findByLabelText('Your key'), 'gsk_another_12345')
  fail = false
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/capped at 40 hours per month\.$/)).toBeVisible()
  expect(pay).toHaveBeenCalledWith(id, 'groq')
  expect(within(talk()).getAllByText(OVERTIME)).toHaveLength(1)
})

test('a used-up allowance says when to come back, if that is known', async () => {
  const { api, show, u } = await anAgent()
  api.say = async () => { throw new ApiError('allowance_used_up', '', { retry_after: '7m12.5s' }) }
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  expect(await screen.findByText(/used up its allowance.*about 8 minutes/)).toBeVisible()
})

test('the talk survives a reload, and a new one starts empty', async () => {
  const { api, id, show, u } = await anAgent()
  const app = show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await screen.findByText(/capped at 40 hours per month\.$/)
  app.unmount()
  show('chat')
  expect(await screen.findByText(/capped at 40 hours per month\.$/)).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'New conversation' }))
  expect(within(talk()).queryByText(OVERTIME)).toBeNull()
  await u.type(await box(), 'Will it rain tomorrow?{Enter}')
  await screen.findByText('Declined: outside its files')
  expect(await api.chats(id)).toHaveLength(2)
  await u.click(screen.getByText('Earlier conversations'))
  await u.click(screen.getByRole('button', { name: OVERTIME }))
  expect(await within(talk()).findByText(/capped at 40 hours per month\.$/)).toBeVisible()
})

test('an answer arriving after another talk was opened doesn’t land in it', async () => {
  const { api, show, u } = await anAgent()
  const real = api.say
  let release!: () => void
  const held = new Promise<void>((r) => { release = r })
  api.say = async (...a) => { const r = await real(...a); await held; return r }
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await u.click(screen.getByRole('button', { name: 'New conversation' }))
  await act(async () => { release(); await held; await new Promise((r) => setTimeout(r, 20)) })
  expect(within(talk()).queryByText(/40 hours/)).toBeNull()
})

test('a message that is too long can’t be sent, and says so', async () => {
  const { show, u } = await anAgent()
  show('chat')
  const b = await box()
  await u.click(b)
  await u.paste('a'.repeat(4001))
  expect(screen.getByText('1 character too many')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Ask' })).toBeDisabled()
})

test('an answer that rests on a disagreement links to it', async () => {
  const { api, id, show, u } = await anAgent()
  const [c] = await api.conflicts(id)
  const q = (await api.results(id)).questions.find((x) => /annual leave/i.test(x.question))!
  show('chat')
  await u.type(await box(), `${q.question}{Enter}`)
  expect(await screen.findByText(/Your files disagree about this/)).toBeVisible()
  expect(screen.getByRole('link', { name: 'Pick the right one' })).toHaveAttribute('href', `/agents/${id}/conflicts/${c!.key}`)
})

test('a draft says it is one', async () => {
  const { show } = await anAgent({ scenario: 'paused', until: 'paused' })
  show('chat')
  expect(await screen.findByText('Untested draft.')).toBeVisible()
  expect(screen.getByText(/13 of 24 test questions answered/)).toBeVisible()
})

// ---------------------------------------------------------------- this is wrong
async function answered(more = {}) {
  const made = await anAgent()
  pretend(made.api, more)
  made.show('chat')
  await made.u.type(await box(), `${OVERTIME}{Enter}`)
  await screen.findByText(/capped at 40 hours per month\.$/)
  return made
}

test('a wrong answer can be put right, and becomes a test', async () => {
  const { api, id, u } = await answered()
  const correct = vi.spyOn(api, 'correct')
  await u.click(screen.getByRole('button', { name: 'This is wrong' }))
  await u.type(screen.getByRole('textbox', { name: 'The right answer' }), 'something wrong')
  await u.click(screen.getByRole('button', { name: 'Save the right answer' }))
  expect(await screen.findByText('Your files don’t say this. Use their wording, or add a file that does.')).toBeVisible()
  const field = screen.getByRole('textbox', { name: 'The right answer' })
  expect(field).toHaveValue('something wrong')
  await u.clear(field)
  await u.type(field, '45 hours')
  await u.click(screen.getByRole('button', { name: 'Save the right answer' }))
  expect(await screen.findByText(/It becomes a question the next time the agent is tested/)).toBeVisible()
  expect(correct).toHaveBeenLastCalledWith(id, { question: OVERTIME, kind: 'answer', right_answer: '45 hours' })
  await waitFor(() => expect(screen.getByText('You’ve made changes it hasn’t been tested with.')).toBeVisible())
})

test('it can be told it should have declined', async () => {
  const { api, id, u } = await answered()
  const correct = vi.spyOn(api, 'correct')
  await u.click(screen.getByRole('button', { name: 'This is wrong' }))
  await u.click(screen.getByRole('radio', { name: 'It should have declined' }))
  await u.click(screen.getByRole('button', { name: 'Save this' }))
  await waitFor(() => expect(correct).toHaveBeenCalledWith(id, { question: OVERTIME, kind: 'decline' }))
})

test('while a retest runs, answers can’t be corrected', async () => {
  await answered({ stage: 'building' })
  expect(screen.queryByRole('button', { name: 'This is wrong' })).toBeNull()
})

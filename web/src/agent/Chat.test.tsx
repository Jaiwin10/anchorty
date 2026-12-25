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
  const { api, show, u } = await anAgent()
  const real = api.say
  let fail = true
  api.say = async (...a) => { if (fail) throw new ApiError(code); return real(...a) }
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await u.type(await screen.findByLabelText('Your key'), 'gsk_another_12345')
  fail = false
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/capped at 40 hours per month\.$/)).toBeVisible()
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

// ---------------------------------------------------------------- after the review
const failing = async (code: string, more = {}) => {
  const made = await anAgent()
  pretend(made.api, more)
  const real = made.api.say
  const state = { fail: true }
  made.api.say = async (...a) => { if (state.fail) throw new ApiError(code); return real(...a) }
  made.show('chat')
  await made.u.type(await box(), `${OVERTIME}{Enter}`)
  return { ...made, state }
}

test('replacing a refused key works while a retest is active, when the payer can’t be changed', async () => {
  const { api, u, state } = await failing('key_refused', { stage: 'building', pays: 'own', provider: 'groq' })
  api.payWith = async () => { throw new ApiError('wrong_stage') }
  await u.type(await screen.findByLabelText('Your key'), 'gsk_another_12345')
  state.fail = false
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/capped at 40 hours per month\.$/)).toBeVisible()
})

test('a key from another provider during a retest is kept for later, and says so', async () => {
  const { api, u } = await failing('key_refused', { stage: 'building', pays: 'own', provider: 'groq' })
  api.payWith = async () => { throw new ApiError('wrong_stage') }
  await u.selectOptions(await screen.findByLabelText('Key from'), 'openai')
  await u.type(screen.getByLabelText('Your key'), 'sk-another-12345')
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/saved.*switch to it once its test is over/i)).toBeVisible()
  expect(screen.getByRole('button', { name: 'Send again' })).toBeVisible()
})

test('a used-up allowance can be got around with another key', async () => {
  const { u, state } = await failing('allowance_used_up')
  await u.click(await screen.findByRole('button', { name: 'Use another key' }))
  await u.selectOptions(await screen.findByLabelText('Key from'), 'openai')
  await u.type(screen.getByLabelText('Your key'), 'sk-another-12345')
  state.fail = false
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  expect(await screen.findByText(/capped at 40 hours per month\.$/)).toBeVisible()
})

test('half-typed and unsent words are still there after a look at another screen', async () => {
  const { u } = await failing('key_needed')
  await screen.findByText(/Not sent/)
  await u.type(await box(), 'and what about')
  await u.click(screen.getByRole('link', { name: 'Files' }))
  await u.click(screen.getByRole('link', { name: 'Chat' }))
  expect(await box()).toHaveValue('and what about')
  expect(await screen.findByText(/Not sent/)).toBeVisible()
  expect(within(talk()).getAllByText(OVERTIME)).toHaveLength(1)
})

test.each([[true], [false]])('when only the reply was lost, sending again finds it instead of asking twice (already talking: %s)', async (talking) => {
  const { api, id, show, u } = await anAgent()
  const real = api.say
  if (talking) sessionStorage.setItem(`anchorty-chat-${id}`, (await real(id, 'Will it rain?')).chat_id)
  let lose = true
  const say = vi.fn(async (...a: Parameters<typeof real>) => { const r = await real(...a); if (lose) throw new ApiError('offline'); return r })
  api.say = say
  show('chat')
  if (talking) await screen.findByText('Will it rain?')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  const again = await screen.findByRole('button', { name: 'Send again' })
  lose = false
  await u.click(again)
  expect(await screen.findByText(/capped at 40 hours per month\.$/)).toBeVisible()
  expect(new Set(say.mock.calls.map((c) => c[3])).size).toBe(1) // the same message each time, so the server answers it once
  expect(await api.chats(id)).toHaveLength(1)
  expect(within(talk()).getAllByText(OVERTIME)).toHaveLength(1)
})

test('leaving while an answer is on its way finds it on return', async () => {
  const { api, show, u } = await anAgent()
  const real = api.say
  api.say = async (...a) => { const r = await real(...a); await new Promise((d) => setTimeout(d, 300)); return r }
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await u.click(screen.getByRole('link', { name: 'Files' }))
  await u.click(screen.getByRole('link', { name: 'Chat' }))
  expect(await screen.findByText(/capped at 40 hours per month\.$/, {}, { timeout: 3000 })).toBeVisible()
  expect(within(talk()).getAllByText(OVERTIME)).toHaveLength(1)
  expect(screen.queryByText(/Not sent/)).toBeNull()
})

test('a message that fails after moving to another conversation isn’t lost', async () => {
  const { api, id, show, u } = await anAgent(), real = api.say
  await real(id, 'Will it rain?')
  let fail = () => {}
  api.say = () => new Promise((_, no) => { fail = () => no(new ApiError('provider_unavailable')) })
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await u.click(await screen.findByText('Earlier conversations'))
  await u.click(screen.getByRole('button', { name: 'Will it rain?' }))
  await waitFor(() => expect(within(talk()).getByText('Will it rain?')).toBeVisible())
  fail()
  expect(await screen.findByText(/A message in another conversation didn’t go through/)).toBeVisible()
  api.say = real
  await u.click(screen.getByRole('button', { name: 'Go back to it' }))
  expect(within(talk()).getByText(OVERTIME)).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Send again' }))
  expect(await screen.findByText(/capped at 40 hours per month\.$/)).toBeVisible()
})

test('an old answer arriving doesn’t forget words that failed since', async () => {
  const { api, id, show, u } = await anAgent(), real = api.say
  await real(id, 'Will it rain?')
  let answer = () => {}
  api.say = (...a) => new Promise((yes) => { answer = () => { void real(...a).then(yes) } })
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await u.click(await screen.findByText('Earlier conversations'))
  await u.click(screen.getByRole('button', { name: 'Will it rain?' }))
  api.say = async () => { throw new ApiError('key_needed') }
  await u.type(await box(), 'And tomorrow?{Enter}')
  await screen.findByText(/Not sent/)
  answer()
  await waitFor(async () => expect((await api.chats(id)).length).toBe(2))
  await new Promise((r) => setTimeout(r, 30))
  expect(sessionStorage.getItem(`anchorty-unsent-${id}`)).toContain('And tomorrow?')
})

test('a message still being answered is waited for, not asked again', async () => {
  const { api, id, show, u } = await anAgent(), real = api.say
  const ids: unknown[] = []
  api.say = async (...a) => {
    ids.push(a[3])
    if (ids.length === 1) throw new ApiError('offline')
    if (ids.length === 2) throw new ApiError('still_answering')
    return real(...a)
  }
  show('chat')
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await u.click(await screen.findByRole('button', { name: 'Send again' }))
  expect(await screen.findByText(/capped at 40 hours per month\.$/, {}, { timeout: 5000 })).toBeVisible()
  expect(ids).toHaveLength(3)
  expect(new Set(ids).size).toBe(1)
  expect(String(ids[0])).toMatch(/^[A-Za-z0-9-]{20,64}$/)
  await u.type(await box(), `${OVERTIME}{Enter}`)
  await waitFor(() => expect(ids).toHaveLength(4))
  expect(ids[3]).not.toBe(ids[0]) // asked anew on purpose
  void id
})

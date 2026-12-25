import { screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError, type Gap, type Insights, type Letter } from '../api/types'
import { anAgent, pretend } from './testing'
import { bubbleSize } from './Bubbles'

const SEEN: Insights = {
  days: 30, questions: 12, conversations: 7, answered: 9, helpful: 4, not_helpful: 1, complete: true,
  gaps: [{ question: 'Is there a gym nearby?', times: 3, last_asked_at: 1_780_000_000, reasons: ['declined'], also: ['Do you have a gym?'] }, { question: 'How do I claim travel costs?', times: 1, last_asked_at: 1_780_000_000, reasons: ['not_helpful'], also: [] }],
}
const LETTERS: Letter[] = [
  { id: 5, contact: 'kim@example.com', note: 'Please call me', created_at: 1_780_000_000, conversation: [{ role: 'user', text: 'Is there a gym nearby?' }, { role: 'assistant', text: 'I can’t help with that.' }] },
  { id: 4, contact: '+49 30 1234567', note: 'Any time after five', created_at: 1_770_000_000, conversation: [] },
]
const at = async (seen = SEEN, letters = LETTERS, change = {}) => {
  const made = await anAgent()
  pretend(made.api, change)
  let now = letters
  made.api.insights = async () => seen
  made.api.inbox = async () => now
  made.api.removeLetter = vi.fn(async (_i: string, x: number) => { now = now.filter((l) => l.id !== x) })
  made.show('visitors')
  return made
}
const gaps = async () => within(await screen.findByRole('list', { name: 'What it couldn’t answer' }))
const question = () => within(screen.getByRole('region', { name: 'The question' }))
const inbox = async () => within(await screen.findByRole('list', { name: 'Messages for you' }))

test('questions are bubbles, bigger the more often they were asked, and the first one is open', async () => {
  await at()
  expect((await gaps()).getByRole('button', { name: 'Is there a gym nearby? Asked 3 times' })).toHaveAttribute('aria-pressed', 'true')
  expect(question().getByRole('heading', { name: 'Is there a gym nearby?' })).toBeVisible()
  expect(question().getByText(/Asked 3 times.*It declined/)).toBeVisible()
  expect(question().getByText(/Also as: “Do you have a gym\?”/)).toBeVisible()
  expect(screen.getByText(/12 questions in the last 30 days/)).toBeVisible()
  expect(bubbleSize(3, 3)).toBeGreaterThan(bubbleSize(2, 3))
  expect(bubbleSize(2, 3)).toBeGreaterThan(bubbleSize(1, 3))
  expect(bubbleSize(1, 1)).toBe(bubbleSize(1, 1))
  expect(Number.isFinite(bubbleSize(1, 1))).toBe(true)
})

test('a question can be put right on the spot', async () => {
  const { api, id, u } = await at(), correct = vi.spyOn(api, 'correct').mockResolvedValue({} as never)
  await u.click((await gaps()).getByRole('button', { name: /^How do I claim travel costs/ }))
  expect(question().getByText(/Asked once.*marked as not helpful/)).toBeVisible()
  await u.click(question().getByRole('button', { name: 'Put this right' }))
  await u.type(screen.getByLabelText('The right answer'), 'Within 30 days')
  await u.click(screen.getByRole('button', { name: 'Save the right answer' }))
  expect(correct).toHaveBeenCalledWith(id, { question: 'How do I claim travel costs?', kind: 'answer', right_answer: 'Within 30 days' })
})

test('with many questions the most asked are bubbles and the rest a list', async () => {
  const many: Gap[] = Array.from({ length: 15 }, (_, i) => ({ question: `Question number ${i}?`, times: 20 - i, last_asked_at: 1_780_000_000, reasons: ['declined'], also: [] }))
  const { u } = await at({ ...SEEN, gaps: many })
  expect((await gaps()).getAllByRole('button')).toHaveLength(12)
  await u.click(screen.getByText('3 more questions'))
  await u.click(within(screen.getByRole('list', { name: 'More questions' })).getByRole('button', { name: /^Question number 14/ }))
  expect(question().getByRole('heading', { name: 'Question number 14?' })).toBeVisible()
})

test('messages are bottles, and the newest one is open', async () => {
  const { u } = await at()
  expect((await inbox()).getAllByRole('button')).toHaveLength(2)
  const letter = within(screen.getByRole('region', { name: 'Message from kim@example.com' }))
  expect(letter.getByRole('link', { name: 'kim@example.com' })).toHaveAttribute('href', 'mailto:kim@example.com')
  expect(letter.getByText('Please call me')).toBeVisible()
  expect(letter.getByText('Their conversation')).toBeVisible()
  await u.click((await inbox()).getByRole('button', { name: /\+49 30 1234567/ }))
  const other = within(screen.getByRole('region', { name: 'Message from +49 30 1234567' }))
  expect(other.getByText('Any time after five')).toBeVisible()
  expect(other.getByRole('link', { name: '+49 30 1234567' })).toHaveAttribute('href', 'tel:+49301234567')
  expect(other.queryByText('Their conversation')).toBeNull()
  expect(screen.queryByText('Please call me')).toBeNull()
})

test('a full inbox becomes a list', async () => {
  await at(SEEN, Array.from({ length: 9 }, (_, i) => ({ id: i, contact: `person${i}@example.com`, note: `Note ${i}`, created_at: 1_780_000_000, conversation: [] })))
  expect((await inbox()).getAllByRole('listitem')).toHaveLength(9)
  expect((await inbox()).getByText('Note 8')).toBeVisible()
})

test('a message that’s dealt with is deleted, after asking, and the next one opens', async () => {
  const { api, id, u } = await at()
  await u.click(await screen.findByRole('button', { name: 'Delete the message from kim@example.com' }))
  expect(api.removeLetter).not.toHaveBeenCalled()
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Delete it' }))
  expect(api.removeLetter).toHaveBeenCalledWith(id, 5)
  await waitFor(() => expect(screen.queryByText('Please call me')).toBeNull())
  expect(screen.getByText('Any time after five')).toBeVisible()
})

test('nobody has asked anything yet', async () => {
  const { id } = await at({ ...SEEN, questions: 0, answered: 0, helpful: 0, gaps: [] }, [])
  expect(await screen.findByRole('heading', { name: 'No visitors yet' })).toBeVisible()
  expect(screen.getByRole('link', { name: 'Share it' })).toHaveAttribute('href', `/agents/${id}/share`)
})

test('everything answered is said too', async () => {
  await at({ ...SEEN, gaps: [] }, [])
  expect(await screen.findByText(/It had an answer to everything/)).toBeVisible()
})

test('a problem can be tried again', async () => {
  const { api, show, u } = await anAgent()
  api.insights = async () => { throw new ApiError('offline') }
  show('visitors')
  await screen.findByText(/can’t reach Anchorty/)
  api.insights = async () => SEEN
  await u.click(screen.getByRole('button', { name: 'Try again' }))
  expect((await screen.findAllByText('Is there a gym nearby?'))[0]).toBeVisible()
})

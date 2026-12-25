import { screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError, type Changes } from '../api/types'
import { anAgent, LONG, pretend, reaches } from './testing'

vi.mock('../scene/SceneView', () => ({ SceneView: () => null }))
const files = async () => within(await screen.findByRole('list', { name: 'Files' }))

test('a file can be added, and the agent then has something to test', async () => {
  const { show, u } = await anAgent()
  show('files')
  await files()
  await u.upload(await screen.findByLabelText(/choose files/i), new File(['x'], 'phones.txt'))
  expect(await (await files()).findByText('phones.txt')).toBeVisible()
  expect(await screen.findByText('You’ve made changes it hasn’t been tested with.')).toBeVisible()
})

test('a file can be swapped for a newer one, but not for one that can’t be read', async () => {
  const { api, id, show, u } = await anAgent()
  const add = vi.spyOn(api, 'addFile')
  show('files')
  await u.upload(await screen.findByLabelText('Replace leave_policy.pdf'), new File(['x'], 'scan.pdf'))
  expect(await screen.findByText(/scan\.pdf.*only pictures.*still using leave_policy\.pdf/i)).toBeVisible()
  await u.upload(screen.getByLabelText('Replace leave_policy.pdf'), new File(['x'], 'leave_2027.txt'))
  expect(await (await files()).findByText('leave_2027.txt')).toBeVisible()
  expect((await files()).queryByText('leave_policy.pdf')).toBeNull()
  expect(add).toHaveBeenLastCalledWith(id, expect.any(File), 'leave_policy.pdf')
})

test('removing asks once, and the last file stays', async () => {
  const { api, id, show, u } = await anAgent()
  show('files')
  await u.click(await (await files()).findByRole('button', { name: 'Remove leave_policy.pdf' }))
  expect((await api.files(id)).length).toBe(2)
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove it' }))
  await waitFor(async () => expect((await api.files(id)).length).toBe(1))
  expect((await files()).queryByRole('button', { name: /^Remove / })).toBeNull()
  expect(screen.getByText('An agent needs at least one file, so this one can only be replaced.')).toBeVisible()
})

test('while a build runs the files are only shown', async () => {
  const { api, show } = await anAgent()
  pretend(api, { stage: 'building' })
  show('files')
  expect(await (await files()).findByText('leave_policy.pdf')).toBeVisible()
  expect(screen.getByText('Files can be changed again once the test is over.')).toBeVisible()
  expect(screen.queryByLabelText(/choose files/i)).toBeNull()
  expect(screen.queryByRole('button', { name: /^Remove / })).toBeNull()
})

test('what the files don’t cover is listed as something to add', async () => {
  const { show } = await anAgent()
  show('files')
  const gaps = await screen.findByRole('list', { name: 'Worth adding' })
  expect(within(gaps).getByText(/mobile phone reimbursement/i)).toBeVisible()
  expect(within(gaps).getByText(/Eligibility thresholds/)).toBeVisible()
})

test('corrections are listed with where they stand, and can be taken back', async () => {
  const { api, id, show, u } = await anAgent()
  await api.correct(id, { question: 'How long is annual leave?', kind: 'answer', right_answer: '24 days' })
  show('files')
  const list = await screen.findByRole('list', { name: 'Your corrections' })
  expect(within(list).getByText('How long is annual leave?')).toBeVisible()
  expect(within(list).getByText('Waiting for a test')).toBeVisible()
  await u.click(within(list).getByRole('button', { name: 'Remove the correction: How long is annual leave?' }))
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove it' }))
  await waitFor(() => expect(screen.queryByRole('list', { name: 'Your corrections' })).toBeNull())
})

const CHANGES: Changes = {
  version: 2, since: 1, better: [{ question: 'Better one?', before: 'Old answer', after: 'New answer' }], worse: [{ question: 'Worse one?', before: 'Was right', after: null }],
  unchanged: { passed: 17, failed: 2 }, out_of_date: ['Old one?'], new: [{ question: 'New one?', passed: true }], same_test_set: false,
}
async function retested(changes?: Changes) {
  const made = await anAgent()
  await made.api.removeFile(made.id, 'leave_policy.pdf')
  await made.api.resume(made.id)
  await reaches(made.api, made.id, 'ready')
  if (changes) made.api.changes = async () => changes
  made.show('files')
  return made
}

test('after a retest it shows what the change did, bad news first', async () => {
  const { u } = await retested(CHANGES)
  const what = within(await screen.findByRole('region', { name: 'What the last change did' }, LONG))
  expect(what.getAllByRole('heading', { level: 3 }).map((h) => h.textContent)).toEqual(['Now fails (1)', 'Now passes (1)', 'New questions (1)', 'Out of date (1)'])
  expect(what.getByText('17 still pass and 2 still fail.')).toBeVisible()
  await u.click(what.getByText('Worse one?'))
  expect(what.getByText('“Was right”')).toBeVisible()
  expect(what.getByText('No answer')).toBeVisible()
  expect(what.getByText(/tested on different questions/)).toBeVisible()
})

test('when nothing changed it says so', async () => {
  await retested({ ...CHANGES, better: [], worse: [], new: [], out_of_date: [], same_test_set: true })
  expect(await screen.findByText('Nothing changed: every question went the same way.', {}, LONG)).toBeVisible()
})

test('a first version has nothing to compare', async () => {
  const { show } = await anAgent()
  show('files')
  await files()
  expect(screen.queryByRole('region', { name: 'What the last change did' })).toBeNull()
})

test('a file replaced by one of the same name shows the new one', async () => {
  const { api, show, u } = await anAgent()
  const list = [{ name: 'leave_policy.pdf', size: 9, status: 'ok' as const, characters: 3167, kept: true }]
  api.files = async () => list.map((f) => ({ ...f }))
  api.addFile = async () => { list[0]!.characters = 99; return { ...list[0]! } }
  show('files')
  await screen.findByText('3,167 characters')
  await u.upload(await screen.findByLabelText('Replace leave_policy.pdf'), new File(['x'], 'leave_policy.pdf'))
  expect(await screen.findByText('99 characters')).toBeVisible()
})

test('file changes can be undone without a test', async () => {
  const { api, id, show, u } = await anAgent()
  await api.removeFile(id, 'leave_policy.pdf')
  const restore = vi.spyOn(api, 'restore')
  show('files')
  await u.click(await screen.findByRole('button', { name: 'Undo file changes' }))
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Undo them' }))
  await waitFor(() => expect(restore).toHaveBeenCalledWith(id, 1))
})

test('after a file is removed, focus is somewhere sensible', async () => {
  const { show, u } = await anAgent()
  show('files')
  await u.click(await (await files()).findByRole('button', { name: 'Remove leave_policy.pdf' }))
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove it' }))
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
  await waitFor(() => expect(screen.getByRole('heading', { name: 'What it knows' })).toHaveFocus())
})

test('removing a file that is already gone just refreshes the list', async () => {
  const { api, id, show, u } = await anAgent()
  show('files')
  const button = await (await files()).findByRole('button', { name: 'Remove leave_policy.pdf' })
  await api.removeFile(id, 'leave_policy.pdf')
  api.removeFile = async () => { throw new ApiError('not_found') }
  await u.click(button)
  await u.click(within(screen.getByRole('alertdialog')).getByRole('button', { name: 'Remove it' }))
  await waitFor(() => expect(screen.queryByRole('alertdialog')).toBeNull())
  expect((await files()).queryByText('leave_policy.pdf')).toBeNull()
})

test('a file list that didn’t load can be tried again', async () => {
  const { api, show, u } = await anAgent(), real = api.files
  api.files = async () => { throw new ApiError('offline') }
  show('files')
  await screen.findByText(/can’t reach Anchorty/)
  api.files = real
  await u.click(await screen.findByRole('button', { name: 'Try again' }))
  expect(await (await files()).findByText('leave_policy.pdf')).toBeVisible()
  expect(screen.queryByText(/can’t reach Anchorty/)).toBeNull()
})

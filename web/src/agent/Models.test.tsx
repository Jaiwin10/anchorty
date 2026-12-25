import { act, screen, waitFor, within } from '@testing-library/react'
import { expect, test, vi } from 'vitest'
import { ApiError, type Follower, type Trials } from '../api/types'
import { anAgent, LONG, pretend } from './testing'

const types = (a: number, t: number, d: number) => ({ answers: { total: 10, passed: a }, tricky: { total: 8, passed: t }, declines: { total: 6, passed: d } })
const RESULT = { score: 0.9, pass_rate: 0.9, by_type: types(10, 7, 5), tokens_per_answer: 900, seconds_per_answer: 1.4, tokens_used: 40_000, better: ['Is it raining?'], worse: ['How long is probation?'] }
const NOW: Trials = { current: { model: 'big-model', score: 0.8, pass_rate: 0.8, by_type: types(10, 5, 4), tokens_per_answer: 1200, seconds_per_answer: null }, trials: [] }
const trial = (change = {}) => ({ id: 1, release: 1, model: 'small-model', status: 'done' as const, created_at: 1_780_000_000, result: RESULT, current_version: true, ...change })
const at = async (trials: Trials = NOW, change = {}, models = ['big-model', 'small-model']) => {
  const made = await anAgent()
  pretend(made.api, change)
  let now = trials
  made.api.trials = vi.fn(async () => now)
  made.api.models = async () => models
  made.show('models')
  return { ...made, set: (t: Trials) => { now = t } }
}
const diver = async (name: string) => within(await screen.findByRole('listitem', { name }, LONG))
const compared = (name: string) => within(screen.getByRole('region', { name: `${name} next to big-model` }))

test('the cost is said before a model is tried', async () => {
  const { api, id, u, set } = await at()
  expect(await screen.findByText(/about as much as one round of its test/)).toBeVisible()
  api.startTrial = vi.fn(async () => { set({ ...NOW, trials: [trial({ status: 'waiting', result: null })] }); return trial({ status: 'waiting', result: null }) })
  await u.selectOptions(await screen.findByLabelText('AI model'), 'small-model')
  await u.click(screen.getByRole('button', { name: 'Try it' }))
  expect(api.startTrial).toHaveBeenCalledWith(id, 'small-model')
  expect((await diver('small-model')).getByText(/Waiting to start/)).toBeVisible()
  expect(screen.queryByRole('button', { name: 'Try it' })).toBeNull()
})

test('each hangs as deep as it did well, on the same questions', async () => {
  await at({ ...NOW, trials: [trial()] })
  const small = await screen.findByRole('listitem', { name: 'small-model' }, LONG), big = screen.getByRole('listitem', { name: 'big-model' })
  expect(within(small).getByText('22 of 24')).toBeVisible()
  expect(within(small).getByText('3 more than now')).toBeVisible()
  expect(within(big).getByText('19 of 24')).toBeVisible()
  expect(within(big).getByText('In use')).toBeVisible()
  const deep = (el: HTMLElement) => Number(el.style.getPropertyValue('--hang'))
  expect(deep(small)).toBeCloseTo(22 / 24)
  expect(deep(big)).toBeCloseTo(19 / 24)
})

test('the last one tried is compared side by side', async () => {
  const { u } = await at({ ...NOW, trials: [trial({ id: 2, model: 'tiny-model', result: { ...RESULT, by_type: types(8, 5, 4) } }), trial()] }, {}, ['big-model', 'small-model', 'tiny-model'])
  await diver('tiny-model')
  const row = (region: ReturnType<typeof compared>, name: RegExp) => region.getByRole('row', { name }).textContent
  expect(row(compared('tiny-model'), /Answers found in the files/)).toMatch(/10 of 10.*8 of 10/)
  await u.click((await diver('small-model')).getByRole('button', { name: 'small-model' }))
  expect(row(compared('small-model'), /Tricky/)).toMatch(/5 of 8.*7 of 8/)
  expect(row(compared('small-model'), /Seconds an answer/)).toMatch(/Not measured.*1\.4/)
  expect(row(compared('small-model'), /Tokens an answer/)).toMatch(/1,200.*900/)
  expect(compared('small-model').getByText('Is it raining?')).toBeVisible()
  expect(compared('small-model').getByText('How long is probation?')).toBeVisible()
})

test('one from an earlier version isn’t compared, and can’t be picked by its score', async () => {
  await at({ ...NOW, trials: [trial({ current_version: false })] })
  const other = within(await screen.findByRole('list', { name: 'Other tries' }, LONG))
  expect(other.getByText(/22 of 24 on an earlier version, with other questions/)).toBeVisible()
  expect(screen.queryByText(/than now/)).toBeNull()
  expect(screen.queryByRole('button', { name: /Switch/ })).toBeNull()
})

test('switching asks first and says nothing changes yet', async () => {
  const { api, id, u } = await at({ ...NOW, trials: [trial()] }), use = vi.spyOn(api, 'switchModel').mockResolvedValue({} as never)
  await diver('small-model')
  await u.click(screen.getByRole('button', { name: 'Switch to small-model' }))
  const ask = within(screen.getByRole('alertdialog'))
  expect(ask.getByText(/People keep talking to the current version until/)).toBeVisible()
  await u.click(ask.getByRole('button', { name: 'Switch' }))
  expect(use).toHaveBeenCalledWith(id, 'small-model')
})

test('a model that’s chosen but not tested yet says so', async () => {
  await at({ ...NOW, trials: [trial()] }, { model: 'small-model' })
  expect((await diver('small-model')).getByText('Chosen for the next test')).toBeVisible()
  expect(screen.queryByRole('button', { name: /Switch to/ })).toBeNull()
})

test('one under way is followed, and can be stopped', async () => {
  const { api, id, u, set } = await at({ ...NOW, trials: [trial({ status: 'running', result: null })] })
  let on!: Follower
  api.follow = (_i, _a, f) => { on = f; return () => {} }
  const stop = vi.spyOn(api, 'stop').mockResolvedValue({} as never)
  const c = await diver('small-model')
  await waitFor(() => expect(on).toBeDefined())
  act(() => on.event({ id: 999, type: 'trial', trial_id: 1, model: 'small-model', status: 'running', done: 7, total: 24 }))
  expect(await screen.findByText('7 of 24 questions answered')).toBeVisible()
  await u.click(c.getByRole('button', { name: 'Stop it' }))
  expect(stop).toHaveBeenCalledWith(id)
  set({ ...NOW, trials: [trial()] })
  act(() => on.event({ id: 1000, type: 'trial', trial_id: 1, model: 'small-model', status: 'done', done: 24, total: 24 }))
  expect(await screen.findByText('22 of 24')).toBeVisible()
})

test('one that failed says why', async () => {
  await at({ ...NOW, trials: [trial({ status: 'failed', result: { code: 'allowance_used_up' } }), trial({ id: 2, model: 'other', status: 'stopped', result: null })] })
  const others = within(await screen.findByRole('list', { name: 'Other tries' }, LONG))
  expect(others.getByText(/used up its allowance/)).toBeVisible()
  expect(others.getByText(/Stopped before it was finished/)).toBeVisible()
})

test('only so many hang side by side, and the same model only once', async () => {
  await at({ ...NOW, trials: Array.from({ length: 9 }, (_, i) => trial({ id: 20 - i, model: i === 3 ? 'model-0' : `model-${i}` })) })
  await diver('model-0')
  expect(within(screen.getByRole('list', { name: 'AI models tried' })).getAllByRole('listitem')).toHaveLength(6)
  expect(within(screen.getByRole('list', { name: 'Other tries' })).getAllByRole('listitem')).toHaveLength(4)
})

test('hundreds of models are searched, not listed', async () => {
  const { u } = await at(NOW, {}, Array.from({ length: 300 }, (_, i) => `maker/model-${i}`))
  const box = await screen.findByLabelText('AI model')
  expect(box.tagName).toBe('INPUT')
  await u.type(box, 'maker/nothing')
  expect(screen.getByRole('button', { name: 'Try it' })).toBeDisabled()
  await u.clear(box)
  await u.type(box, 'maker/model-7')
  expect(screen.getByRole('button', { name: 'Try it' })).toBeEnabled()
})

test('an agent built for free needs an own key first', async () => {
  await at(NOW, { pays: 'pool' })
  expect(await screen.findByText(/Trying a model runs on your own AI key/)).toBeVisible()
  expect(screen.queryByLabelText('AI model')).toBeNull()
})

test('it’s reached from the results', async () => {
  const { id, show } = await anAgent()
  show('results')
  expect(await screen.findByRole('link', { name: 'Try another AI model' })).toHaveAttribute('href', `/agents/${id}/models`)
})

test('a busy agent says so', async () => {
  const { api, u } = await at()
  api.startTrial = async () => { throw new ApiError('busy') }
  await u.selectOptions(await screen.findByLabelText('AI model'), 'small-model')
  await u.click(screen.getByRole('button', { name: 'Try it' }))
  expect(await screen.findByText(/busy with something else/)).toBeVisible()
})

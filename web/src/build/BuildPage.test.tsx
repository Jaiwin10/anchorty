import { act, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { DemoApi, type Scenario } from '../api/demo/DemoApi'
import { ApiError, type Agent, type Follower, type TestedQuestion } from '../api/types'
import { open } from '../test-app'

const scene = vi.hoisted(() => ({ jump: vi.fn(), fishAt: vi.fn(), startAt: '' }))
vi.mock('../scene/SceneView', async () => {
  const { useImperativeHandle } = await import('react')
  return { SceneView: ({ ref, startAt }: { ref: React.Ref<unknown>; startAt: string }) => { scene.startAt = startAt; useImperativeHandle(ref, () => scene); return <div data-testid="scene" /> } }
})
beforeEach(() => { scene.jump.mockClear(); scene.fishAt.mockReset() })

const LONG = { timeout: 4000 }
async function make(scenario: Scenario, speed = 400) {
  const api = await DemoApi.load(scenario, speed)
  const { id } = await api.create('An assistant for HR', 'groq', true)
  await api.addFile(id, new File(['x'], 'leave.txt'))
  await api.start(id)
  return { api, id, u: userEvent.setup(), show: () => open(`/agents/${id}/build`, api) }
}
const reaches = (api: DemoApi, id: string, stage: Agent['stage']) => waitFor(async () => expect((await api.agent(id)).stage).toBe(stage), LONG)

test('it plays to the result, with totals from the data', async () => {
  const { show } = await make('hr')
  show()
  expect(await screen.findByRole('heading', { name: 'Not ready yet' }, LONG)).toBeVisible()
  expect(screen.getByText(/19 of 24 questions/)).toBeVisible()
  expect(screen.getByText('4 of 6')).toBeVisible()
})

test('opening a build halfway through shows where it is, without replaying it', async () => {
  const { api, id, show } = await make('hr', 1)
  const snapshot = await api.agent(id)
  api.agent = async () => ({ ...snapshot, stage: 'building', can_chat: true, progress: { phase: 'testing', draft_ready: true, scores: [], last_event_id: 30, questions: { done: 2, total: 80, results: [{ case_id: 'a', question: 'A?', passed: true }, { case_id: 'b', question: 'B?', passed: false }] } } })
  api.follow = () => () => {}
  show()
  expect(await screen.findByText('1 of 2 passed so far, out of 80')).toBeVisible()
  expect(scene.startAt).toBe('now')
  expect(Number(screen.getByRole('progressbar').getAttribute('aria-valuenow'))).toBeGreaterThan(44)
})

test('once every question has been asked the total is said once', async () => {
  const { api, show } = await make('hr', 1)
  let on!: Follower
  api.follow = (_i, _a, f) => { on = f; return () => {} }
  show()
  await waitFor(() => expect(on).toBeDefined())
  act(() => { on.event({ id: 900, type: 'phase', phase: 'testing' }); on.event({ id: 901, type: 'question', done: 1, total: 1, case_id: 'a', question: 'A?', passed: true }) })
  expect(screen.getByText('1 of 1 passed')).toBeVisible()
})

test('waiting in line says how many are ahead', async () => {
  const { api, id, show } = await make('hr', 1)
  const snapshot = await api.agent(id)
  api.agent = async () => ({ ...snapshot, stage: 'building', waiting_behind: 2, progress: { ...snapshot.progress, phase: null } })
  api.follow = () => () => {}
  show()
  expect(await screen.findByText(/2 builds are ahead of yours/)).toBeVisible()
})

test('a pause keeps the answers, says so, and can be tried again', async () => {
  const { api, id, u, show } = await make('paused')
  await reaches(api, id, 'paused')
  show()
  expect(await screen.findByText(/13 answers so far are saved/)).toBeVisible()
  await u.click(screen.getByRole('button', { name: 'Try again now' }))
  expect(await screen.findByRole('heading', { name: 'Not ready yet' }, LONG)).toBeVisible()
})

test('trying again too early says why it can’t', async () => {
  const { api, id, u, show } = await make('paused')
  await reaches(api, id, 'paused')
  api.resume = async () => { throw new ApiError('key_refused') }
  show()
  await u.click(await screen.findByRole('button', { name: 'Try again now' }))
  expect(await screen.findByText(/didn’t accept this key/)).toBeVisible()
})

test('a failed build offers to build it again', async () => {
  const { api, id, show } = await make('failed')
  await reaches(api, id, 'failed')
  show()
  expect(await screen.findByRole('button', { name: 'Build it again' })).toBeVisible()
})

test('a refused key can be replaced right there', async () => {
  const { api, id, u, show } = await make('failed')
  await reaches(api, id, 'failed')
  const real = api.agent
  api.agent = async (x) => ({ ...(await real(x)), stage: 'paused', reason: { code: 'key_refused' } })
  const save = vi.spyOn(api, 'saveKey'), pay = vi.spyOn(api, 'payWith'), resume = vi.spyOn(api, 'resume')
  show()
  await u.type(await screen.findByLabelText('Your key'), 'gsk_new_key_123456')
  await u.click(screen.getByRole('button', { name: 'Save key' }))
  await waitFor(() => expect(resume).toHaveBeenCalledWith(id))
  expect(save).toHaveBeenCalledWith('groq', 'gsk_new_key_123456')
  expect(pay).toHaveBeenCalledWith(id, 'groq')
})

test('a lost connection says so and keeps what was there', async () => {
  const { api, show } = await make('hr', 1)
  let on!: Follower
  api.follow = (_i, _a, f) => { on = f; return () => {} }
  show()
  await waitFor(() => expect(on).toBeDefined())
  act(() => { on.event({ id: 900, type: 'phase', phase: 'testing' }); on.event({ id: 901, type: 'question', done: 1, total: 24, case_id: 'a', question: 'A?', passed: true }) })
  act(() => on.online(false))
  expect(screen.getByRole('alert')).toHaveTextContent('Connection lost. Your build is still running.')
  expect(screen.getByText('1 of 1 passed so far, out of 24')).toBeVisible()
  act(() => on.online(true))
  expect(screen.queryByRole('alert')).toBeNull()
})

test('a paused build never claims to be running, whatever the connection', async () => {
  const { api, id, show } = await make('paused')
  await reaches(api, id, 'paused')
  let on!: Follower
  api.follow = (_i, _a, f) => { on = f; return () => {} }
  show()
  await waitFor(() => expect(on).toBeDefined())
  act(() => on.online(false))
  expect(screen.queryByText(/still running/)).toBeNull()
})

test('skipping the animation moves the picture, not the progress', async () => {
  const { api, show, u } = await make('hr', 1)
  api.follow = () => () => {}
  show()
  const before = (await screen.findByRole('progressbar')).getAttribute('aria-valuenow')
  await u.click(screen.getByRole('button', { name: 'Skip the animation' }))
  expect(scene.jump).toHaveBeenCalled()
  expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', before)
})

test('every question can be reached and read by keyboard, and closing goes back to it', async () => {
  const { show, u } = await make('hr')
  show()
  await screen.findByRole('heading', { name: 'Not ready yet' }, LONG)
  const list = screen.getByRole('list', { name: 'Test questions' })
  const items = await within(list).findAllByRole('button')
  expect(items).toHaveLength(24)
  const item = within(list).getByRole('button', { name: /^Failed: Does the company reimburse mobile phone bills/ })
  item.focus()
  await u.keyboard('{Enter}')
  const card = screen.getByRole('dialog')
  expect(within(card).getByText(/The Employee Benefits Handbook lists/)).toBeVisible()
  expect(within(card).getByText(/It should have declined/)).toBeVisible()
  await u.keyboard('{Escape}')
  expect(screen.queryByRole('dialog')).toBeNull()
  expect(item).toHaveFocus()
})

test('a fish opens the same card', async () => {
  const { show, api, id } = await make('hr')
  show()
  await screen.findByRole('heading', { name: 'Not ready yet' }, LONG)
  const q = (await api.results(id)).questions.find((x: TestedQuestion) => x.passed)!
  scene.fishAt.mockReturnValue(q.case_id)
  await act(async () => { screen.getByTestId('sea').dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: 5, clientY: 5 })) })
  expect(within(screen.getByRole('dialog')).getByRole('heading')).toHaveTextContent(q.question)
})

test('during a build a card shows only what is known so far', async () => {
  const { api, show, u } = await make('hr', 1)
  let on!: Follower
  api.follow = (_i, _a, f) => { on = f; return () => {} }
  show()
  await waitFor(() => expect(on).toBeDefined())
  act(() => { on.event({ id: 900, type: 'phase', phase: 'testing' }); on.event({ id: 901, type: 'question', done: 1, total: 24, case_id: 'a', question: 'How long is leave?', passed: false }) })
  await u.click(screen.getByText('Questions so far'))
  await u.click(screen.getByRole('button', { name: 'Failed: How long is leave?' }))
  expect(screen.getByRole('dialog')).toHaveTextContent('The full answer shows here once testing is finished.')
})

test('an agent still being set up goes back to its step', async () => {
  const api = await DemoApi.load('procurement', 400)
  const { id } = await api.create('An assistant for spares', 'groq', false)
  await api.addFile(id, new File(['x'], 'a.txt'))
  await api.start(id)
  await reaches(api, id, 'questions')
  const app = open(`/agents/${id}/build`, api)
  await waitFor(() => expect(app.address()).toBe(`/new/${id}/questions`))
})

test('an agent that is gone says so', async () => {
  open('/agents/nope/build', await DemoApi.load('hr'))
  expect(await screen.findByText(/doesn’t exist any more/)).toBeVisible()
})

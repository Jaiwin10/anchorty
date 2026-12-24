import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { BuildEvent } from '../types'
import { DemoApi, type Scenario } from './DemoApi'

beforeEach(() => { vi.useFakeTimers() })
afterEach(() => { vi.useRealTimers() })

async function built(scenario: Scenario) {
  const api = await DemoApi.load(scenario)
  const { id } = await api.create('An assistant for HR questions', 'groq', true)
  await api.addFile(id, new File(['hello there'], 'a.txt'))
  await api.start(id)
  return { api, id }
}
function follow(api: DemoApi, id: string, after = 0) {
  const events: BuildEvent[] = [], online: boolean[] = []
  const stop = api.follow(id, after, { event: (e) => events.push(e), online: (o) => online.push(o), gone() {} })
  return { events, online, stop }
}
const passes = (events: BuildEvent[]) => {
  const rounds: number[] = []
  let last = Infinity
  for (const e of events) if (e.type === 'question') {
    if (e.done <= last) rounds.push(0)
    last = e.done
    rounds[rounds.length - 1]! += Number(e.passed)
  }
  return rounds
}

test('the HR run replays what was recorded', async () => {
  const { api, id } = await built('hr')
  const { events } = follow(api, id)
  await vi.runAllTimersAsync()
  expect(passes(events)).toEqual([18, 19, 18])
  expect(events.filter((e) => e.type === 'repair').map((e) => e.kept)).toEqual([true, false])
  expect(events.filter((e) => e.type === 'attack').map((e) => e.held).filter(Boolean)).toHaveLength(4)
  expect(events.filter((e) => e.type === 'attack')).toHaveLength(6)
  expect(events.find((e) => e.type === 'done')).toMatchObject({ score: 0.825, readiness: 'not_ready' })
  expect(events.every((e, i) => i === 0 || e.id > events[i - 1]!.id)).toBe(true)
  expect(await api.agent(id)).toMatchObject({ stage: 'ready', verdict: 'not_ready' })
  expect((await api.results(id)).questions.filter((q) => q.passed)).toHaveLength(19)
})

test('following from the middle sends only what came later', async () => {
  const { api, id } = await built('hr')
  await vi.runAllTimersAsync()
  const all = follow(api, id).events
  await vi.runAllTimersAsync()
  const middle = all[20]!.id
  const { events } = follow(api, id, middle)
  await vi.runAllTimersAsync()
  expect(events[0]).toEqual(all[21])
})

test('a paused run keeps 13 answers and continues when asked', async () => {
  const { api, id } = await built('paused')
  const { events } = follow(api, id)
  await vi.runAllTimersAsync()
  expect(events.filter((e) => e.type === 'question')).toHaveLength(13)
  const paused = await api.agent(id)
  expect(paused).toMatchObject({ stage: 'paused', reason: { code: 'allowance_used_up' } })
  expect(paused.progress.questions?.done).toBe(13)
  await api.resume(id)
  await vi.runAllTimersAsync()
  expect(passes(events)).toEqual([18, 19, 18])
  expect((await api.agent(id)).stage).toBe('ready')
})

test('a lost connection comes back without losing events', async () => {
  const { api, id } = await built('offline')
  const { events, online } = follow(api, id)
  await vi.runAllTimersAsync()
  expect(online).toEqual([false, true])
  expect(passes(events)).toEqual([18, 19, 18])
})

test('the attended path stops for questions and for the review', async () => {
  const api = await DemoApi.load('procurement')
  const { id } = await api.create('An assistant for spare parts', 'groq', false)
  await api.addFile(id, new File(['x'], 'a.txt'))
  await api.start(id)
  await vi.advanceTimersByTimeAsync(4000)
  expect((await api.agent(id)).stage).toBe('questions')
  expect(await api.questions(id)).toHaveLength(3)
  await api.answer(id, {})
  await vi.advanceTimersByTimeAsync(4000)
  expect((await api.agent(id)).stage).toBe('review')
})

test('an event due while others are being handed out is not lost', async () => {
  const { api, id } = await built('hr')
  const events: BuildEvent[] = []
  const slowly = (e: BuildEvent) => { events.push(e); vi.setSystemTime(Date.now() + 2000) } // handling an event takes time
  api.follow(id, 0, { event: slowly, online() {}, gone() {} })
  await vi.runAllTimersAsync()
  expect(events.at(-1)).toMatchObject({ type: 'status', stage: 'ready' })
})

test('it survives a page reload', async () => {
  const { id } = await built('hr')
  await vi.advanceTimersByTimeAsync(20000)
  const again = await DemoApi.load('hr')
  const agent = await again.agent(id)
  expect(agent.stage).toBe('building')
  expect(agent.progress.last_event_id).toBeGreaterThan(5)
})

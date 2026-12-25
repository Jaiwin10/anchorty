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

async function finishedAgent() {
  const { api, id } = await built('hr')
  await vi.advanceTimersByTimeAsync(90_000)
  expect((await api.agent(id)).version).toBe(1)
  return { api, id }
}
const wait = async <T>(p: Promise<T>) => { await vi.advanceTimersByTimeAsync(2000); return p }

test('chat gives the recorded answer to a recorded question and declines anything else', async () => {
  const { api, id } = await finishedAgent()
  const first = await wait(api.say(id, 'What is the maximum number of overtime hours I can work in a month?'))
  expect(first.message).toMatchObject({ role: 'assistant', declined: false, tested: true })
  expect(first.message.text).toContain('40 hours')
  expect(first.message.citations[0]?.quote).toContain('40 hours')
  const second = await wait(api.say(id, 'Will it rain?', first.chat_id))
  expect(second.message.declined).toBe(true)
  expect(second.chat_id).toBe(first.chat_id)
  expect((await api.chat(id, first.chat_id)).messages.map((m) => m.role)).toEqual(['user', 'assistant', 'user', 'assistant'])
  expect(await api.chats(id)).toHaveLength(1)
})

test('settling a conflict calls for a retest, which makes a second version that follows it', async () => {
  const { api, id } = await finishedAgent()
  const [c] = await api.conflicts(id)
  await expect(api.resume(id)).rejects.toMatchObject({ code: 'nothing_changed' })
  await api.rule(id, c!.key, { choice: 'source', claim_id: c!.statements[1]!.claim_id })
  expect(await api.agent(id)).toMatchObject({ needs_retest: true, stage: 'ready' })
  await api.resume(id)
  expect(await api.agent(id)).toMatchObject({ stage: 'building', version: 1, verdict: 'not_ready' })
  await vi.advanceTimersByTimeAsync(90_000)
  expect(await api.agent(id)).toMatchObject({ stage: 'ready', version: 2, needs_retest: false, verdict: 'ready' })
  expect((await api.conflicts(id))[0]).toMatchObject({ applied: true, ruling: { choice: 'source' } })
  expect((await api.changes(id, 2)).better.length).toBeGreaterThan(2)
  expect((await api.versions(id)).map((v) => [v.version, v.current])).toEqual([[2, true], [1, false]])
  await api.restore(id, 1)
  expect(await api.agent(id)).toMatchObject({ version: 1, verdict: 'not_ready' })
})

test('a correction the files don’t back is refused, any other waits for a retest', async () => {
  const { api, id } = await finishedAgent()
  await expect(api.correct(id, { question: 'How long is leave?', kind: 'answer', right_answer: 'something wrong' })).rejects.toMatchObject({ code: 'not_in_files' })
  const made = await api.correct(id, { question: 'How long is leave?', kind: 'answer', right_answer: '24 days' })
  expect(made).toMatchObject({ status: 'waiting_for_retest', expected: '24 days' })
  expect((await api.agent(id)).needs_retest).toBe(true)
  await api.removeCorrection(id, made.id)
  expect(await api.corrections(id)).toEqual([])
})

test('replacing a file keeps the old one when the new one can’t be read', async () => {
  const { api, id } = await finishedAgent()
  const before = (await api.files(id)).map((f) => f.name)
  await api.addFile(id, new File(['x'], 'scan.pdf'), before[0])
  expect((await api.files(id)).map((f) => f.name)).toEqual(before)
  await api.addFile(id, new File(['x'], 'newer.txt'), before[0])
  expect((await api.files(id)).map((f) => f.name)).toContain('newer.txt')
  expect((await api.files(id)).map((f) => f.name)).not.toContain(before[0])
})

test('a change made while the connection is down doesn’t keep it down', async () => {
  const { api, id } = await built('offline'), { online } = follow(api, id)
  for (let i = 0; i < 600 && !online.includes(false); i++) await vi.advanceTimersByTimeAsync(100)
  expect(online).toEqual([false])
  await api.payWith(id, 'groq') // writes
  await vi.advanceTimersByTimeAsync(6000)
  expect(online).toEqual([false, true])
})

test('a file can be replaced when there’s no room for another', async () => {
  const api = await DemoApi.load('hr'), { id } = await api.create('An assistant', 'groq', true)
  for (let i = 0; i < 20; i++) await api.addFile(id, new File(['x'], `f${i}.txt`))
  await expect(api.addFile(id, new File(['x'], 'one more.txt'))).rejects.toMatchObject({ code: 'too_many_files' })
  await api.addFile(id, new File(['x'], 'new.txt'), 'f3.txt')
  const names = (await api.files(id)).map((f) => f.name)
  expect(names).toHaveLength(20)
  expect(names).toContain('new.txt')
})

test('continuing one failed build doesn’t change how the next one goes', async () => {
  const { api, id } = await built('failed')
  await vi.advanceTimersByTimeAsync(20_000)
  expect((await api.agent(id)).stage).toBe('failed')
  await api.resume(id)
  await vi.advanceTimersByTimeAsync(120_000)
  expect((await api.agent(id)).stage).toBe('ready')
  const other = await api.create('Another', 'groq', true)
  await api.addFile(other.id, new File(['x'], 'a.txt'))
  await api.start(other.id)
  await vi.advanceTimersByTimeAsync(20_000)
  expect((await api.agent(other.id)).stage).toBe('failed')
})

test('the showcase opens with finished agents that have had visitors', async () => {
  const api = await DemoApi.load('showcase'), agents = await api.agents()
  expect(agents.map((a) => [a.name, a.stage, a.verdict]).sort()).toEqual([['HR Policy Assistant', 'ready', 'not_ready'], ['Onboarding buddy', 'ready', 'ready'], ['Travel desk', 'review', 'untested']])
  const id = agents.find((a) => a.name === 'HR Policy Assistant')!.id, seen = await api.insights(id)
  expect(seen.gaps[0]).toMatchObject({ times: 5 })
  expect(await api.inbox(id)).toHaveLength(3)
  expect((await api.trials(id)).trials.map((t) => t.status)).toEqual(['done', 'done'])
  expect((await api.agent(id)).needs_retest).toBe(false)
  await api.removeLetter(id, 3)
  expect(await (await DemoApi.load('showcase')).inbox(id)).toHaveLength(2) // a reload doesn't start over
})

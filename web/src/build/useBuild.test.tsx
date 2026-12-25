import { act, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { expect, test, vi } from 'vitest'
import { ApiProvider } from '../api/context'
import { DemoApi, type Scenario } from '../api/demo/DemoApi'
import { ApiError, type Follower } from '../api/types'
import { fish, passed } from './buildState'
import { useBuild } from './useBuild'

async function run(scenario: Scenario, speed = 400) {
  const api = await DemoApi.load(scenario, speed)
  const { id } = await api.create('An assistant for HR', 'groq', true)
  await api.addFile(id, new File(['x'], 'a.txt'))
  await api.start(id)
  const wrapper = ({ children }: { children: ReactNode }) => <ApiProvider api={api}>{children}</ApiProvider>
  return { api, id, watch: () => renderHook(() => useBuild(id), { wrapper }) }
}

test('it follows a build to its result', async () => {
  const { watch } = await run('hr')
  const { result } = watch()
  await waitFor(() => expect(result.current.results).toBeDefined(), { timeout: 4000 })
  expect(result.current.state.verdict).toBe('not_ready')
  expect(passed(result.current.state)).toBe(19)
  expect(result.current.name).toBe('HR Policy Assistant')
})

test('it starts from the snapshot and follows from there', async () => {
  const { api, watch, id } = await run('paused')
  await waitFor(async () => expect((await api.agent(id)).stage).toBe('paused'), { timeout: 3000 })
  const last = (await api.agent(id)).progress.last_event_id
  const follow = vi.spyOn(api, 'follow')
  const { result } = watch()
  await waitFor(() => expect(result.current.loaded).toBe(true))
  expect(fish(result.current.state).filter((f) => f.state !== 'waiting')).toHaveLength(13)
  expect(result.current.arrived).toBe('finished')
  await waitFor(() => expect(follow).toHaveBeenCalledWith(id, last, expect.anything()))
})
test('a finished build shows the answers of the version that was kept, even when a later try was thrown away', async () => {
  const { api, watch, id } = await run('hr', 2000)
  await waitFor(async () => expect((await api.agent(id)).stage).toBe('ready'), { timeout: 3000 })
  const { result } = watch() // opened afterwards, so only the snapshot is known, and that ends with the discarded round
  await waitFor(() => expect(result.current.results).toBeDefined())
  expect(passed(result.current.state)).toBe(19)
  expect(fish(result.current.state)).toHaveLength(24)
})

test('it says when the connection drops and comes back, and stops following when left', async () => {
  const { api, watch } = await run('hr', 1)
  let on: Follower | undefined
  const stop = vi.fn()
  api.follow = (_id, _after, f) => { on = f; return stop }
  const { result, unmount } = watch()
  await waitFor(() => expect(on).toBeDefined())
  act(() => on!.online(false))
  expect(result.current.online).toBe(false)
  act(() => on!.online(true))
  expect(result.current.online).toBe(true)
  act(() => on!.gone())
  expect(result.current.gone).toBe(true)
  unmount()
  expect(stop).toHaveBeenCalled()
})

test('an agent that can’t be loaded gives the error', async () => {
  const { api, watch } = await run('hr')
  api.agent = async () => { throw new ApiError('not_found') }
  const { result } = watch()
  await waitFor(() => expect(result.current.error).toMatchObject({ code: 'not_found' }))
})

test('a retest opened after it began shows its own progress, not the finished build before it', async () => {
  const { api, id, watch } = await run('hr', 800)
  await waitFor(async () => expect((await api.agent(id)).stage).toBe('ready'), { timeout: 3000 })
  await api.removeFile(id, 'a.txt')
  await api.resume(id)
  Object.assign(api, { speed: 1 }) // hold it at its beginning
  const real = api.agent, now = await real(id)
  expect(now.progress.questions?.done).toBeGreaterThan(0) // the server's snapshot still carries the old answers
  api.agent = async () => ({ ...now, stage: 'building' })
  const follow = api.follow.bind(api)
  let stopEarly = false
  api.follow = (i, after, on) => follow(i, after, { ...on, event: (e) => {
    if (e.type === 'question' && seenReady) stopEarly = true
    if (e.type === 'status' && e.stage === 'ready') seenReady = true
    if (!stopEarly) on.event(e)
  } })
  let seenReady = false
  const { result } = watch()
  await waitFor(() => expect(result.current.loaded).toBe(true))
  expect(fish(result.current.state).filter((f) => f.state !== 'waiting')).toHaveLength(0)
  await new Promise((r) => setTimeout(r, 1500))
  expect(fish(result.current.state).filter((f) => f.state !== 'waiting')).toHaveLength(0)
  expect(result.current.state.progress).toBeLessThan(0.5)
  expect(result.current.state.verdict).toBe('testing')
})

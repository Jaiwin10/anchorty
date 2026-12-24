import { expect, test } from 'vitest'
import type { Verdict } from '../api/types'
import { emptyBuild, reduceBuild } from '../build/buildState'
import { cameraFor, depthFor, failedSpot, fishSize } from './layout'

test.each<[Verdict, boolean]>([['ready', true], ['ready_with_caveats', true], ['not_ready', false], ['not_built', false], ['testing', false], ['untested', false]])('%s touches the seabed: %s', (verdict, touches) => {
  const depth = depthFor({ ...emptyBuild, stage: 'ready', verdict, progress: 1 })
  if (touches) expect(depth).toBe(1)
  else expect(depth).toBeLessThanOrEqual(0.9)
})

test('it sinks as the build goes on and never rises', () => {
  let s = emptyBuild, last = 0
  for (const phase of ['reading', 'checking', 'drafting', 'testing', 'attacking', 'testing'] as const) {
    s = reduceBuild(s, { id: s.lastId + 1, type: 'phase', phase })
    expect(depthFor(s)).toBeGreaterThanOrEqual(last)
    last = depthFor(s)
  }
})

test('the camera follows the depth all the way down', () => {
  expect(cameraFor(0)).toBe(0)
  expect(cameraFor(1)).toBe(1)
  expect(cameraFor(0.9)).toBeLessThan(1)
  expect(cameraFor(0.5)).toBeLessThan(cameraFor(0.6))
})

test('more fish are smaller fish, but never specks', () => {
  expect(fishSize(24, 1280)).toBeGreaterThan(fishSize(80, 1280))
  expect(fishSize(24, 1280)).toBeGreaterThan(fishSize(24, 390))
  expect(fishSize(400, 390)).toBeGreaterThanOrEqual(0.4)
  expect(fishSize(6, 1280)).toBeLessThanOrEqual(1)
})

test.each([1, 5, 24, 80])('%i failed fish all lie inside the screen without covering each other', (n) => {
  const half = 1.2, size = fishSize(n, 390), spots = Array.from({ length: n }, (_, i) => failedSpot(i, n, half, size))
  for (const s of spots) expect(Math.abs(s.x)).toBeLessThanOrEqual(half)
  const keys = new Set(spots.map((s) => `${s.x.toFixed(3)}/${s.y.toFixed(3)}`))
  expect(keys.size).toBe(n)
})

test.each(['paused', 'stopped', 'building', 'failed'] as const)('a build that is %s stays above the seabed, whatever verdict is on record', (stage) => {
  expect(depthFor({ ...emptyBuild, stage, verdict: 'ready', progress: 0.99 })).toBeLessThanOrEqual(0.9)
})

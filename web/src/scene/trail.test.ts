import { expect, test } from 'vitest'
import { leads, left, radius, SEEN } from './trail'

test('a trail is gone within four seconds, but not at once', () => {
  expect(left(4)).toBeLessThan(SEEN)
  expect(left(0.3)).toBeGreaterThan(SEEN)
  expect(left(1) * left(1)).toBeCloseTo(left(2)) // the same whatever the frame rate
})
test('it widens with speed, up to a limit', () => {
  expect(radius(5)).toBeGreaterThan(radius(0))
  expect(radius(500)).toBe(radius(5000))
  expect(radius(0)).toBeGreaterThan(0)
})
test('a finger that scrolls doesn’t take the reveal over', () => {
  expect(leads('mouse')).toBe(true)
  expect(leads('pen')).toBe(true)
  expect(leads('touch')).toBe(false)
})

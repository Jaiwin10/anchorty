import { BufferGeometry, Float32BufferAttribute } from 'three'
import { expect, test } from 'vitest'
import { pointsOn } from './felt3d'

test('points spread evenly over a triangle', () => {
  const shape = new BufferGeometry().setAttribute('position', new Float32BufferAttribute([0, 0, 0, 1, 0, 0, 0, 1, 0], 3))
  const p = pointsOn(shape, 60_000), n = p.length / 3
  // Evenly spread points centre on the middle, and each corner's quarter of the triangle gets a quarter of them.
  let x = 0, first = 0, second = 0
  for (let i = 0; i < n; i++) {
    const a = p[i * 3]!, b = p[i * 3 + 1]!
    x += a
    if (a + b < 0.5) first++
    if (a > 0.5) second++
  }
  expect(x / n).toBeCloseTo(1 / 3, 1.7)
  expect(first / n).toBeCloseTo(0.25, 1.7)
  expect(second / n).toBeCloseTo(0.25, 1.7)
})

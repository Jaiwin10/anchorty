import { afterEach, expect, test, vi } from 'vitest'
import { linesOf } from './words'

afterEach(() => vi.restoreAllMocks())

test('each wrapped line comes once, with its place', () => {
  const el = document.createElement('h1')
  el.textContent = 'Build an agent that holds.'
  // a browser that wraps after "agent "
  vi.spyOn(document, 'createRange').mockImplementation(() => {
    let at = 0
    return { setStart: (_n: Node, i: number) => { at = i }, setEnd() {}, getClientRects: () => [at < 15 ? { left: 10 + at * 5, top: 100, height: 40 } : { left: 10 + (at - 15) * 5, top: 140, height: 40 }] } as unknown as Range
  })
  expect(linesOf(el)).toEqual([{ text: 'Build an agent ', x: 10, y: 100, height: 40 }, { text: 'that holds.', x: 10, y: 140, height: 40 }])
})
test('an element without text has no lines', () => {
  expect(linesOf(document.createElement('p'))).toEqual([])
})

import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { Loader, shouldGreet } from './Loader'

beforeEach(() => { vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'requestAnimationFrame', 'cancelAnimationFrame', 'performance', 'Date'] }) })
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals() })
const run = (ms: number) => act(() => vi.advanceTimersByTime(ms))
const shown = () => Number(screen.getByRole('progressbar', { name: 'Loading' }).getAttribute('aria-valuenow'))

test('it greets once per tab, and not at all when less motion is asked for', () => {
  expect(shouldGreet()).toBe(true)
  render(<Loader progress={1} onDone={() => {}} />)
  run(4000)
  expect(shouldGreet()).toBe(false)
  sessionStorage.clear()
  vi.stubGlobal('matchMedia', () => ({ matches: true }))
  expect(shouldGreet()).toBe(false)
})

test('it shows real progress that only rises', () => {
  const { rerender } = render(<Loader progress={0.3} onDone={() => {}} />)
  run(1500)
  const first = shown()
  expect(first).toBeGreaterThan(0)
  expect(first).toBeLessThanOrEqual(30)
  rerender(<Loader progress={0.1} onDone={() => {}} />)
  run(500)
  expect(shown()).toBeGreaterThanOrEqual(first)
  rerender(<Loader progress={0.7} onDone={() => {}} />)
  run(1000)
  expect(shown()).toBeGreaterThan(first)
  expect(shown()).toBeLessThanOrEqual(70)
})

test('it ends when everything is there', () => {
  const done = vi.fn()
  render(<Loader progress={1} onDone={done} />)
  run(200)
  expect(done).not.toHaveBeenCalled() // long enough to see the anchor being stitched
  run(2500)
  expect(done).toHaveBeenCalledOnce()
})

test('it never holds anyone up for more than four seconds', () => {
  const done = vi.fn()
  render(<Loader progress={0.2} onDone={done} />)
  run(4000)
  expect(done).toHaveBeenCalledOnce()
})

test.each([['a key', () => fireEvent.keyDown(window, { key: 'a' })], ['a click', () => fireEvent.click(window)], ['a scroll', () => fireEvent.wheel(window)]])('%s ends it at once', (_name, act_) => {
  const done = vi.fn()
  render(<Loader progress={0.2} onDone={done} />)
  act_()
  expect(done).toHaveBeenCalledOnce()
})

test('the press that ends it doesn’t go on to press what lies beneath', () => {
  const done = vi.fn()
  render(<Loader progress={0.2} onDone={done} />)
  fireEvent.pointerDown(window)
  fireEvent.pointerUp(window)
  expect(done).not.toHaveBeenCalled() // still there to catch the click that follows
  fireEvent.click(window)
  expect(done).toHaveBeenCalledOnce()
})

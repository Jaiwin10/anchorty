import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import hr from '../api/demo/hr.json'
import procurement from '../api/demo/procurement.json'
import { Carousel } from './Carousel'

afterEach(() => vi.unstubAllGlobals())
const list = () => screen.getByRole('list', { name: 'Tested questions' })
const cards = () => within(list()).getAllByRole('listitem')
const inFront = () => cards().findIndex((c) => c.dataset.front)

test('twelve recorded answers, word for word, failures included', () => {
  render(<Carousel />)
  expect(cards()).toHaveLength(12)
  const recorded = [...hr.results.questions, ...procurement.results.questions]
  let failed = 0
  for (const c of cards()) {
    const q = recorded.find((x) => x.question === within(c).getByRole('heading').textContent)!
    expect(c.textContent).toContain(q.answer)
    expect(within(c).getByText(q.passed ? 'Passed' : /^Failed: /)).toBeVisible()
    expect(within(c).getByText(/^(Passed|Failed: .*)$/)).toHaveClass(q.passed ? 'good' : 'bad')
    if (!q.passed) failed++
  }
  expect(failed).toBeGreaterThanOrEqual(3)
})

test('the buttons and arrow keys move by one and stop at the ends', async () => {
  const u = userEvent.setup()
  render(<Carousel />)
  expect(inFront()).toBe(2)
  await u.click(screen.getByRole('button', { name: 'Next' }))
  expect(inFront()).toBe(3)
  list().focus()
  await u.keyboard('{ArrowRight}{ArrowLeft}{ArrowLeft}{ArrowLeft}{ArrowLeft}{ArrowLeft}')
  expect(inFront()).toBe(0)
  expect(screen.getByRole('button', { name: 'Previous' })).toHaveAttribute('aria-disabled', 'true')
})

test('swiping it is noticed, and the cards lie flat when less motion is asked for', () => {
  const place = (el: HTMLElement) => cards().indexOf(el) * 300
  vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function (this: HTMLElement) { return this.tagName === 'LI' ? place(this) : 0 })
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(300)
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(300)
  const { unmount } = render(<Carousel />)
  list().scrollLeft = 1200
  fireEvent.scroll(list())
  expect(inFront()).toBe(4)
  expect((cards()[0]!.firstElementChild as HTMLElement).style.transform).toContain('rotateY')
  unmount()
  vi.stubGlobal('matchMedia', () => ({ matches: true, addEventListener() {}, removeEventListener() {} }))
  render(<Carousel />)
  expect((cards()[1]!.firstElementChild as HTMLElement).style.transform).toBe('')
  vi.restoreAllMocks()
})

test('quick presses add up, even while the first move is still under way', async () => {
  vi.spyOn(HTMLElement.prototype, 'offsetLeft', 'get').mockImplementation(function (this: HTMLElement) { return this.tagName === 'LI' ? cards().indexOf(this) * 300 : 0 })
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(300)
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(300)
  render(<Carousel />)
  const next = screen.getByRole('button', { name: 'Next' })
  fireEvent.click(next)
  list().scrollLeft = 610 // it has hardly moved
  fireEvent.scroll(list())
  fireEvent.click(next)
  expect(inFront()).toBe(4)
  fireEvent.pointerDown(list()) // a hand takes over
  list().scrollLeft = 300
  fireEvent.scroll(list())
  expect(inFront()).toBe(1)
  vi.restoreAllMocks()
})

test('no card talks about the machinery', () => {
  render(<Carousel />)
  expect(list().textContent).not.toMatch(/chunk|#c\d|, c\d/)
})

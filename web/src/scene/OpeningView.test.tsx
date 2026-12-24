import { act, render } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { OpeningView } from './OpeningView'

const made = vi.hoisted(() => ({ sets: [] as { begun: boolean }[], rests: [] as boolean[] }))
vi.mock('./Scene', () => ({
  Scene: class {
    showsWords = true
    set(input: { begun: boolean }) { made.sets.push(input) }
    rest(r: boolean) { made.rests.push(r) }
    dispose() {}
  },
}))
let seen!: (entries: { isIntersecting: boolean }[]) => void
beforeEach(() => { vi.stubGlobal('IntersectionObserver', class { constructor(cb: typeof seen) { seen = cb } observe() {} disconnect() {} }) })
afterEach(() => vi.unstubAllGlobals())

const show = async () => {
  const heard: string[] = [], words = [{ current: document.createElement('h1') }]
  render(<OpeningView words={words} begun still={false} onStep={(s) => heard.push(s)} onWords={(d) => heard.push(`words ${d}`)} />)
  await vi.waitFor(() => expect(heard).toContain('drawn'))
  return heard
}

test('the page keeps its own headline until the scene has faded in over it', async () => {
  const heard = await show()
  expect(heard).toEqual(['code', 'drawn'])
  await act(() => new Promise((r) => setTimeout(r, 700)))
  expect(heard).toEqual(['code', 'drawn', 'words true'])
})

test('when several changes of view arrive at once, the last one counts', async () => {
  await show()
  made.rests.length = 0
  seen([{ isIntersecting: false }, { isIntersecting: true }])
  expect(made.rests).toEqual([false])
})

import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => {
  cleanup()
  sessionStorage.clear()
})

// jsdom has no canvas. Drawings are checked in the browser tests.
HTMLCanvasElement.prototype.getContext = () => null
// jsdom can't scroll.
window.scrollTo = () => {}

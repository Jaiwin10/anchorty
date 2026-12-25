import { act, render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { SpeedCheck } from './SpeedCheck'

test('it shows frames per second, the scene’s detail and the graphics card', async () => {
  render(<SpeedCheck />)
  expect(screen.getByText(/No 3D on this page/)).toBeVisible()
  act(() => { dispatchEvent(new CustomEvent('anchorty-scene', { detail: { detail: 0.75, card: 'Test Card 9' } })) })
  expect(screen.getByText(/Detail 75%/)).toBeVisible()
  expect(screen.getByText(/Test Card 9/)).toBeVisible()
  expect(await screen.findByText(/\d+ frames a second/, {}, { timeout: 2500 })).toBeVisible()
})

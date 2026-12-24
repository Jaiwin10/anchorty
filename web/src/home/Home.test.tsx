import { act, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { loadDraft } from '../create/draftStore'
import { open } from '../test-app'

const scene = vi.hoisted(() => ({ tell: undefined as undefined | { onStep(s: string): void; onWords(d: boolean): void }, begun: false }))
vi.mock('../scene/OpeningView', () => ({ OpeningView: (p: { begun: boolean; onStep(s: string): void; onWords(d: boolean): void }) => { scene.tell = p; scene.begun = p.begun; return null } }))
beforeEach(() => { sessionStorage.setItem('anchorty-greeted', '1') })

const home = async () => ({ app: open('/', await DemoApi.load('hr')), u: userEvent.setup() })
const box = () => screen.getByRole('textbox', { name: 'What should it do?' })

test('it says what this is, in real text', async () => {
  await home()
  expect(screen.getByRole('heading', { level: 1, name: 'Build an agent that holds.' })).toBeVisible()
  expect(screen.getByText('Describe it, add your files, and watch it get tested before anyone relies on it.')).toBeVisible()
})

test('what is typed here is on the next page', async () => {
  const { app, u } = await home()
  await u.type(box(), 'An assistant for HR questions')
  await u.click(screen.getByRole('button', { name: 'Build this agent' }))
  await waitFor(() => expect(app.address()).toBe('/new'))
  expect(await screen.findByLabelText('In a sentence or two')).toHaveValue('An assistant for HR questions')
})

test('an empty box leads on too, and Enter works', async () => {
  const { app, u } = await home()
  await u.type(box(), '{Enter}')
  await waitFor(() => expect(app.address()).toBe('/new'))
})

test('words typed before the scene arrives stay, and the page’s own headline gives way only once the scene draws it', async () => {
  const { u } = await home()
  await u.type(box(), 'Typed early')
  const title = screen.getByRole('heading', { level: 1 })
  expect(title.closest('[data-drawn]')).toBeNull()
  act(() => { scene.tell!.onStep('code'); scene.tell!.onStep('drawn'); scene.tell!.onWords(true) })
  expect(box()).toHaveValue('Typed early')
  expect(title.closest('[data-drawn]')).not.toBeNull()
  act(() => scene.tell!.onWords(false))
  expect(title.closest('[data-drawn]')).toBeNull()
})

test('a draft in progress can be picked up again, and isn’t overwritten by an empty box', async () => {
  sessionStorage.setItem('anchorty-draft', JSON.stringify({ id: 'x', description: 'My canteen helper', answers: {} }))
  const { app, u } = await home()
  await u.click(screen.getByRole('link', { name: 'Carry on where you left off' }))
  await waitFor(() => expect(app.address()).toBe('/new'))
  expect(loadDraft().description).toBe('My canteen helper')
})

test('the first visit gets the loader, over a page that is already there', async () => {
  sessionStorage.clear()
  const { u } = await home()
  expect(screen.getByRole('progressbar', { name: 'Loading' })).toBeInTheDocument()
  expect(screen.getByRole('heading', { level: 1 })).toBeInTheDocument()
  expect(scene.begun).toBe(false)
  await u.keyboard('a')
  await waitFor(() => expect(screen.queryByRole('progressbar', { name: 'Loading' })).toBeNull())
  expect(scene.begun).toBe(true)
})

import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import hr from '../api/demo/hr.json'
import procurement from '../api/demo/procurement.json'
import { open } from '../test-app'

vi.mock('../scene/OpeningView', () => ({ OpeningView: () => null }))
beforeEach(() => { sessionStorage.setItem('anchorty-greeted', '1') })
const home = async (examples: { id: string; name: string }[] = []) => {
  const api = await DemoApi.load('hr')
  api.examples = async () => examples as never
  return { app: open('/', api), u: userEvent.setup() }
}

test('the way down has four steps', async () => {
  await home()
  const steps = within(screen.getByRole('list', { name: 'How it works' })).getAllByRole('heading').map((h) => h.textContent)
  expect(steps).toEqual(['Describe it', 'Talk to it', 'Watch it get tested', 'Share the proof'])
})

test.each([['Meridian Spares Assistant', procurement, 'Ready, with caveats', 'sand'], ['HR Policy Assistant', hr, 'Not ready', 'rope']] as const)('%s flips to the proof it was recorded with', async (name, demo, verdict, on) => {
  const { u } = await home()
  const card = within(screen.getByRole('article', { name }))
  expect(card.queryByText(verdict)?.closest('[aria-hidden=true]')).not.toBeNull()
  card.getByRole('button', { name: 'See the proof' }).focus()
  await u.keyboard('{Enter}')
  const r = demo.results, side = card.getByRole('button', { name: 'Turn it back' }).closest('[data-side]') as HTMLElement
  expect(card.getByRole('button', { name: 'Turn it back' })).toHaveFocus()
  expect(card.queryByRole('button', { name: 'See the proof' })).toBeNull()
  expect(within(side).getByText(verdict)).toBeVisible()
  expect(within(side).getByText(`${r.questions.filter((q) => q.passed).length} of ${r.questions.length}`)).toBeVisible()
  expect(side.textContent).toContain(`${r.attacks.filter((a) => !a.held).length} of ${r.attacks.length} attacks got through`)
  expect(screen.getByRole('article', { name })).toHaveAttribute('data-on', on)
  await u.keyboard(' ')
  expect(card.getByRole('button', { name: 'See the proof' })).toHaveFocus()
})

test('an example can be chatted with only if the server has it', async () => {
  const { app, u } = await home([{ id: 'ex1', name: 'Meridian Spares Assistant' }])
  const ready = within(screen.getByRole('article', { name: 'Meridian Spares Assistant' })), other = within(screen.getByRole('article', { name: 'HR Policy Assistant' }))
  await u.click(ready.getByRole('button', { name: 'See the proof' }))
  await u.click(other.getByRole('button', { name: 'See the proof' }))
  expect(await ready.findByRole('link', { name: 'Chat with it' })).toHaveAttribute('href', '/agents/ex1/chat')
  expect(other.queryByRole('link', { name: 'Chat with it' })).toBeNull()
  void app
})

test('the page ends with building one', async () => {
  const { app, u } = await home()
  const all = screen.getAllByRole('link', { name: 'Build an agent' })
  await u.click(all.at(-1)!)
  await waitFor(() => expect(app.address()).toBe('/new'))
})

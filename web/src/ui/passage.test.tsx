import { screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, test, vi } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import { open } from '../test-app'
import { createMemoryRouter } from 'react-router'
import { way, withWaterline } from './passage'

vi.mock('../scene/OpeningView', () => ({ OpeningView: () => null }))

test.each([
  ['/', '/new', 'down'], ['/new', '/new/a/questions', 'down'], ['/new/a/questions', '/new/a/review', 'down'], ['/new/a/review', '/agents/a/build', 'down'], ['/agents/a/build', '/agents/a/chat', 'down'],
  ['/agents/a/chat', '/', 'up'], ['/new/a/review', '/new/a/questions', 'up'],
  ['/agents/a/chat', '/agents/a/files', undefined], ['/new', '/new', undefined], ['/new', '/nowhere', undefined],
] as const)('from %s to %s the water goes %s', (from, to, expected) => {
  expect(way(from, to)).toBe(expected)
})

test('after going deeper, focus is on the new page’s heading', async () => {
  sessionStorage.setItem('anchorty-greeted', '1')
  open('/', await DemoApi.load('hr'))
  await userEvent.click(screen.getAllByRole('link', { name: 'Build an agent' })[0]!)
  await waitFor(() => expect(screen.getByRole('heading', { level: 1, name: 'What should it do?' })).toHaveFocus())
})

test('going back turns the water round, and staying level leaves pages alone', async () => {
  const router = withWaterline(createMemoryRouter([{ path: '*', element: null }], { initialEntries: ['/'] }))
  const moves: (string | undefined)[] = []
  router.subscribe((_s, { viewTransitionOpts }) => moves.push(viewTransitionOpts && document.documentElement.dataset.way))
  await router.navigate('/new?x=1')
  await router.navigate('/agents/a/chat')
  await router.navigate('/agents/a/files')
  await router.navigate(-1)
  await router.navigate(-1)
  await router.navigate(-1)
  expect(moves.filter(Boolean)).toEqual(['down', 'down', 'up', 'up'])
})

test('links move the water too, though they always say something about transitions', async () => {
  const router = withWaterline(createMemoryRouter([{ path: '*', element: null }], { initialEntries: ['/'] }))
  const moved = vi.fn()
  router.subscribe((_s, { viewTransitionOpts }) => { if (viewTransitionOpts) moved() })
  await router.navigate('/new', { viewTransition: undefined }) // what React Router's Link passes
  expect(moved).toHaveBeenCalledOnce()
})

import { screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { DemoApi } from '../api/demo/DemoApi'
import type { Me } from '../api/types'
import { open } from '../test-app'

async function at(path: string, operator?: Me['operator']) {
  const api = await DemoApi.load('hr'), me = await api.me()
  api.me = async () => ({ ...me, operator })
  open(path, api)
}

test('both pages say who runs the site', async () => {
  await at('/privacy', { name: 'Example Ltd', contact: 'hello@example.com' })
  expect(await screen.findByRole('heading', { level: 1, name: 'Privacy' })).toBeVisible()
  expect(await screen.findByText(/run by Example Ltd/)).toBeVisible()
  expect(screen.getByRole('link', { name: 'hello@example.com' })).toHaveAttribute('href', 'mailto:hello@example.com')
})

test('a missing operator is said openly', async () => {
  await at('/terms')
  expect(await screen.findByText(/hasn’t added their name or contact details/)).toBeVisible()
})

test('the home page leads to both', async () => {
  sessionStorage.setItem('anchorty-greeted', '1')
  await at('/')
  expect(screen.getByRole('link', { name: 'Privacy' })).toHaveAttribute('href', '/privacy')
  expect(screen.getByRole('link', { name: 'Terms' })).toHaveAttribute('href', '/terms')
})

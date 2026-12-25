import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import type { Verdict } from '../api/types'
import { Button, ButtonLink } from './Button'
import { Cursor } from './Cursor'
import { Field } from './Field'
import { Notice } from './Notice'
import { Page } from './Page'
import { Rope } from './Rope'
import { VerdictTag } from './VerdictTag'

afterEach(() => vi.unstubAllGlobals())

test('a field ties its label, hint and error to the input', () => {
  render(<Field label="Your key" hint="Starts with gsk_" error="That key was refused" />)
  const input = screen.getByRole('textbox', { name: 'Your key' })
  expect(input).toBeInvalid()
  expect(input).toHaveAccessibleDescription('Starts with gsk_ That key was refused')
})

test('a field without an error is not marked invalid, and can be many lines', () => {
  render(<Field label="Description" multiline />)
  const input = screen.getByRole('textbox', { name: 'Description' })
  expect(input.tagName).toBe('TEXTAREA')
  expect(input).not.toBeInvalid()
})

test('the rope says where it is in words and numbers', () => {
  render(<Rope label="Build progress" progress={0.624} current={1} stops={[{ label: 'Read', from: 0 }, { label: 'Test', from: 0.45 }]} />)
  const bar = screen.getByRole('progressbar', { name: 'Build progress' })
  expect(bar).toHaveAttribute('aria-valuenow', '62')
  expect(bar).toHaveAttribute('aria-valuetext', 'Test, 62%')
  expect(screen.getByText('Read')).toBeVisible()
})

test.each<[Verdict, string]>([
  ['untested', 'Untested'], ['testing', 'Testing'], ['ready', 'Ready'], ['ready_with_caveats', 'Ready, with caveats'], ['not_ready', 'Not ready'], ['not_built', 'Not built'],
])('the verdict %s reads "%s"', (verdict, words) => {
  render(<VerdictTag verdict={verdict} />)
  expect(screen.getByText(words, { exact: true })).toBeVisible()
})

test('a busy button cannot be pressed twice and says so', async () => {
  const press = vi.fn()
  render(<Button busy onClick={press}>Save key</Button>)
  const button = screen.getByRole('button', { name: 'Save key' })
  expect(button).toHaveAttribute('aria-busy', 'true')
  await userEvent.click(button)
  expect(press).not.toHaveBeenCalled()
})

test('a link that looks like a button is still a link', () => {
  render(<MemoryRouter><ButtonLink to="/new">Build an agent</ButtonLink></MemoryRouter>)
  expect(screen.getByRole('link', { name: 'Build an agent' })).toHaveAttribute('href', '/new')
})

test('a warning is announced, information is not an interruption', () => {
  const { rerender } = render(<Notice tone="warn">Connection lost</Notice>)
  expect(screen.getByRole('alert')).toHaveTextContent('Connection lost')
  rerender(<Notice tone="info">Saved</Notice>)
  expect(screen.getByRole('status')).toHaveTextContent('Saved')
})

test('a page has one main area and sets the tab title', () => {
  render(<MemoryRouter><Page water="low" title="New agent" aside={null}><h1>What should it do?</h1></Page></MemoryRouter>)
  expect(screen.getByRole('main')).toContainElement(screen.getByRole('heading', { level: 1 }))
  expect(document.title).toBe('New agent · Anchorty')
})

test('the drawn cursor needs a mouse', () => {
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {}, removeEventListener() {} }))
  const { container } = render(<Cursor />)
  expect(container).toBeEmptyDOMElement()
})

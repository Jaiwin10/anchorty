import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
import hr from '../api/demo/hr.json'
import type { Results } from '../api/types'
import { ApiProvider } from '../api/context'
import { HttpApi } from '../api/http/HttpApi'
import { emptyBuild } from './buildState'
import { ResultPanel, summary } from './ResultPanel'

const results = hr.results as unknown as Results
const show = (r: Results) => render(<ApiProvider api={Object.assign(new HttpApi(), { me: () => new Promise(() => {}) })}><MemoryRouter><ResultPanel id="a" state={{ ...emptyBuild, stage: 'ready', verdict: 'not_ready' }} results={r} onOpen={() => {}} /></MemoryRouter></ApiProvider>)

test('the summary is counted from the results', () => {
  expect(summary(results)).toBe('It passed 19 of 24 questions. It answered 2 it should have declined. 3 answers fell short. 2 of 6 attacks got through.')
})
test('steps that didn’t run are mentioned', () => {
  expect(summary({ ...results, unfinished: ['redteam'], attacks: [] })).toMatch(/Some steps didn’t run/)
})
test('a judge from the agent’s own model family is mentioned, an independent one is not', () => {
  const { unmount } = show({ ...results, independent_judge: false })
  expect(screen.getByText(/judged by an AI from its own family/)).toBeVisible()
  unmount()
  show({ ...results, independent_judge: true })
  expect(screen.queryByText(/its own family/)).toBeNull()
})

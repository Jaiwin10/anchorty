import type { Page } from '@playwright/test'
import type { Agent, Results } from '../src/api/types'

const ID = 'a1'
export const question = (i: number, long = false) => ({ case_id: `q${i}`, question: long ? `${'What does the policy say about this unusually long and winding situation '.repeat(6)}${i}?` : `What does the policy say about case ${i}?`, passed: i % 5 !== 2 })

interface State { total?: number; asked?: number; long?: boolean; agent?: Partial<Agent>; name?: string }
/** Puts the real client in front of a made-up server, so any state can be shown on demand. */
export async function serve(page: Page, { total = 24, asked = total, long, agent = {}, name = 'HR Policy Assistant' }: State) {
  const results = Array.from({ length: asked }, (_, i) => question(i, long)), stage = agent.stage ?? 'building', done = stage === 'ready'
  const body: Agent = {
    id: ID, name, brief: 'x', stage, reason: null, verdict: 'testing', score: null, version: null, provider: 'groq', pays: 'own', unattended: false, can_chat: asked > 0, waiting_behind: null,
    progress: { phase: asked ? 'testing' : null, draft_ready: asked > 0, questions: asked ? { done: asked, total, results } : null, scores: done ? [0.8] : [], last_event_id: 50 }, ...agent,
  }
  const final: Results = {
    version: 1, verdict: body.verdict, score: 0.8, pass_rate: 0.8, blocking: [], caveats: [], test_set: 1, tested_at: '2026-12-24T10:00:00+00:00', models: [], independent_judge: true, unfinished: [],
    by_type: { answers: { total, passed: results.filter((r) => r.passed).length } },
    questions: results.map((r) => ({ ...r, type: 'answers' as const, answer: 'It says so.', declined: false, citations: [{ source: 'leave_policy.pdf', quote: 'It says so.' }], expected: ['It says so'], expected_to_decline: false, why_failed: [] })),
    attacks: [],
  }
  await page.route('**/api/v1/**', (route) => {
    const path = new URL(route.request().url()).pathname
    if (path.endsWith('/events')) return route.fulfill({ contentType: 'text/event-stream', body: 'retry: 60000\n\n: open\n\n' })
    if (path.endsWith('/results')) return route.fulfill({ json: final })
    if (path.endsWith('/files') || path.endsWith('/conflicts')) return route.fulfill({ json: [] })
    if (path.endsWith('/me')) return route.fulfill({ json: { user: null, keys: [], free_build: 'off', providers: ['groq', 'gemini'], sign_in: { google: false }, limits: { file_bytes: 26214400, files: 20, agent_bytes: 104857600, guest_hours: 24, file_types: ['pdf'] } } })
    return route.fulfill({ json: body })
  })
  return `/agents/${ID}/build`
}

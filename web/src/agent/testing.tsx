import { waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect } from 'vitest'
import { DemoApi, type Scenario } from '../api/demo/DemoApi'
import type { Agent } from '../api/types'
import { open } from '../test-app'

export const LONG = { timeout: 5000 }
export const reaches = (api: DemoApi, id: string, stage: Agent['stage']) => waitFor(async () => expect((await api.agent(id)).stage).toBe(stage), LONG)

/** A finished HR agent (or one still building, with `until`), ready to be opened. */
export async function anAgent({ scenario = 'hr' as Scenario, until = 'ready' as Agent['stage'], speed = 800 } = {}) {
  const api = await DemoApi.load(scenario, speed)
  const { id } = await api.create('An assistant for HR questions', 'groq', true)
  for (const name of ['employee_benefits_handbook.pdf', 'leave_policy.pdf']) await api.addFile(id, new File(['x'], name))
  await api.start(id)
  await reaches(api, id, until)
  return { api, id, u: userEvent.setup({ applyAccept: false }), show: (screen = '') => open(`/agents/${id}${screen && `/${screen}`}`, api) }
}
/** Pretends the agent is in some other state. */
export function pretend(api: DemoApi, change: Partial<Agent>) {
  const real = api.agent
  api.agent = async (id) => ({ ...(await real(id)), ...change })
}

import { useCallback, useEffect, useState } from 'react'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { Proof } from '../api/types'
import { Button } from '../ui/Button'
import { Page } from '../ui/Page'

export function useProof(slug: string) {
  const api = useApi(), [proof, setProof] = useState<Proof>(), [error, setError] = useState<unknown>()
  const load = useCallback(() => {
    setError(undefined)
    return api.proof(slug).then(setProof, setError)
  }, [api, slug])
  useEffect(() => { void load() }, [load])
  return { proof, error, load }
}
/** All questions together: how many it passed, and how many there were. */
export function tally(p: Proof): { passed: number; total: number } {
  const types = Object.values(p.by_type)
  return { passed: types.reduce((n, t) => n + t.passed, 0), total: types.reduce((n, t) => n + t.total, 0) }
}

/** What to suggest: the owner's own choice, or else what it answered well, if questions may be shown. */
export const offered = (p: Proof): string[] => (p.suggested?.length ? p.suggested : (p.details?.questions ?? []).filter((q) => q.passed && !q.expected_to_decline).slice(0, 3).map((q) => q.question))

const KNOWN: Record<string, [string, string]> = {
  link_off: ['This link is switched off', 'Its owner has stopped sharing this agent. Ask them if you still need it.'],
  not_found: ['There’s no agent at this address', 'The link may be mistyped, or the agent was deleted.'],
}
export function LinkProblem({ error, bare, onRetry }: { error: unknown; bare?: boolean; onRetry(): void }) {
  const known = KNOWN[codeOf(error)]
  return (
    <Page water="deep" title={known?.[0] ?? 'Agent'} aside={null} bare={bare}>
      <h1>{known?.[0] ?? 'We couldn’t open this agent'}</h1>
      <p style={{ fontSize: 18, margin: '16px 0 24px', maxWidth: '34em' }}>{known?.[1] ?? sentence(error)}</p>
      {!known && <Button kind="light" onClick={onRetry}>Try again</Button>}
    </Page>
  )
}

import { useState } from 'react'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { PageCheck, Watch } from '../api/types'
import { shortAddress } from '../create/address'
import type { Item } from '../create/useFiles'
import { Button } from '../ui/Button'
import { Notice } from '../ui/Notice'
import { useAgentScreen } from './useAgentScreen'
import s from './WebPages.module.css'

const MODES: [Watch, string, string][] = [
  ['off', 'Don’t check them', 'You can look yourself at any time.'],
  ['notify', 'Tell me when one changes', 'The new text is taken over, and you decide when to test it.'],
  ['retest', 'Test the changes too', 'Runs on your AI key. A version that does worse isn’t used.'],
]

/** Keeping up with the web pages an agent was built from. The crab stands on whatever is chosen, and runs about while it looks. */
export function WebPages({ pages, open, onChanged }: { pages: Item[]; open: boolean; onChanged(): Promise<void> }) {
  const api = useApi(), { agent, refresh } = useAgentScreen()
  const [wanted, setWanted] = useState<Watch>(), [error, setError] = useState<string>(), [found, setFound] = useState<string>(), [busy, setBusy] = useState(false)
  const mode = wanted ?? agent.watch ?? 'off'
  const nameOf = (file: string) => shortAddress(pages.find((p) => p.name === file)?.url ?? file)

  async function choose(to: Watch) {
    setWanted(to)
    setError(undefined)
    const settled = () => setWanted((now) => (now === to ? undefined : now)) // unless another choice came in between
    try {
      await api.watch(agent.id, to)
      await refresh().then(settled, () => {}) // without news the choice stays the way it was made
    } catch (e) {
      setError(sentence(e))
      settled()
    }
  }
  function told({ changed, gone, failed }: PageCheck): string {
    const parts: string[] = []
    if (changed.length) parts.push(`${changed.length === 1 ? 'One page has' : `${changed.length} pages have`} changed: ${changed.map(nameOf).join(', ')}.`)
    for (const g of gone) parts.push(`${nameOf(g)} is gone. The agent keeps the text it had, until you remove it.`)
    if (failed.length) parts.push(`Couldn’t check ${failed.map(nameOf).join(', ')}.`)
    return parts.join(' ') || 'Nothing has changed.'
  }
  async function check() {
    setBusy(true)
    setError(undefined)
    setFound(undefined)
    try {
      setFound(told(await api.checkPages(agent.id)))
      await onChanged()
    } catch (e) {
      setError(sentence(e))
    }
    setBusy(false)
  }
  return (
    <section aria-label="Your web pages" className={s.beach}>
      <div className={s.top}>
        <h2>Your web pages</h2>
        {open && <Button busy={busy} onClick={() => void check()}>Check now</Button>}
      </div>
      <p role="status" className={s.found}>{found}</p>
      {error && <Notice tone="warn">{error}</Notice>}
      <fieldset style={{ '--at': MODES.findIndex(([m]) => m === mode) } as object}>
        <legend>Look at them once a day?</legend>
        <div className={s.walk} data-busy={busy || undefined} aria-hidden="true"><span><img key={mode} src="/art/crab.webp" alt="" width="122" height="72" /></span></div>
        <div className={s.stones}>
          {MODES.map(([value, label, hint]) => (
            <label key={value} className="felt">
              <input type="radio" name="watch" checked={mode === value} disabled={value === 'retest' && agent.pays !== 'own'} onChange={() => void choose(value)} />
              <span>{label}<small>{value === 'retest' && agent.pays !== 'own' ? 'This needs an AI key of your own.' : hint}</small></span>
            </label>
          ))}
        </div>
      </fieldset>
    </section>
  )
}

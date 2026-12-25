import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { useApi } from '../api/context'
import { codeOf, sentence } from '../api/errors'
import type { ProgramKey, Share, ShareChange } from '../api/types'
import { useMe } from '../api/useMe'
import { OwnKey } from '../create/OwnKey'
import { PROVIDERS } from '../create/PayWith'
import { Copy } from '../public/Copy'
import { Button, ButtonLink } from '../ui/Button'
import { Confirm } from '../ui/Confirm'
import { CopyField } from '../ui/CopyField'
import { day } from '../ui/day'
import { Field } from '../ui/Field'
import { Notice } from '../ui/Notice'
import { Sheet } from '../ui/Sheet'
import { GoogleButton } from '../ui/SignIn'
import { Switch } from '../ui/Switch'
import { Tabs } from '../ui/Tabs'
import { Wave } from '../ui/Wave'
import s from './Share.module.css'
import { Suggested } from './Suggested'
import { useAgentScreen } from './useAgentScreen'

const MOST_A_DAY = 10_000
const whole = (text: string, most: number) => (/^\d+$/.test(text.trim()) && +text >= 1 && +text <= most ? +text : undefined)

export function SharePage() {
  const api = useApi(), { agent, refresh } = useAgentScreen(), id = agent.id, { me, error: meError, reload } = useMe()
  const [share, setShare] = useState<Share>(), [error, setError] = useState<string>()
  const load = useCallback(() => {
    setError(undefined)
    return api.share(id).then(setShare, (e) => setError(sentence(e)))
  }, [api, id])
  useEffect(() => { if (agent.version) void load() }, [load, agent.version])

  if (agent.example) return <div className={s.page}><h1>This one is an example</h1><p className={s.lead}>You can share the agents you build yourself.</p><div><ButtonLink kind="light" to="/new">Build an agent</ButtonLink></div></div>
  if (!agent.version) return <div className={s.page}><h1>Not tested yet</h1><p className={s.lead}>You can share it once its first test is finished, so people can see how it did.</p><div><ButtonLink kind="light" to={`/agents/${id}/build`}>{agent.stage === 'building' ? 'Watch the test' : 'See why it stopped'}</ButtonLink></div></div>
  if (me && !me.user && me.sign_in.google) return <div className={s.page}><h1>You’re signed out</h1><p className={s.lead}>Sign in again to share this agent.</p><Sheet className={s.google}><GoogleButton /></Sheet></div>
  const problem = error ?? (meError ? sentence(meError) : undefined)
  if (problem) return <Notice tone="warn" action={<Button kind="quiet" onClick={() => { void load(); void reload() }}>Try again</Button>}>{problem}</Notice>
  if (!me || !share) return null
  if (me.user?.kind !== 'google')
    return (
      <div className={s.page}>
        <h1>Sign in to share it</h1>
        <p className={s.lead}>{me.sign_in.google ? `A guest’s work is deleted after ${me.limits.guest_hours} hours, and a link would stop working with it. Sign in and this agent comes along.` : 'Sharing needs an account, and signing in isn’t set up on this site yet.'}</p>
        {me.sign_in.google && <Sheet className={s.google}><GoogleButton /></Sheet>}
      </div>
    )
  if (agent.pays !== 'own')
    return (
      <div className={s.page}>
        <h1>Share it</h1>
        <Sheet className={s.part}><p>A shared agent runs on your own AI key, because everyone with the link uses it.</p><OwnKey agent={agent} me={me} onDone={refresh} /></Sheet>
      </div>
    )
  const key = me.keys.find((k) => k.provider === agent.provider), provider = agent.provider && PROVIDERS[agent.provider]
  return (
    <div className={s.page}>
      <h1>Share it</h1>
      {(!key || key.status === 'refused') && <Notice tone="warn" action={<ButtonLink kind="quiet" to="/account">Go to your keys</ButtonLink>}>Visitors get no answers right now, because {key ? `${provider} didn’t accept your key.` : `your ${provider} key is missing.`}</Notice>}
      <Settings id={id} share={share} notReady={agent.verdict === 'not_ready'} onShare={setShare} onLost={reload} />
      <Programs id={id} name={agent.name ?? 'agent'} />
    </div>
  )
}

function Settings({ id, share, notReady, onShare, onLost }: { id: string; share: Share; notReady: boolean; onShare(share: Share): void; /** The server no longer knows whose this is. */ onLost(): Promise<void> }) {
  const api = useApi()
  const [asking, setAsking] = useState(false), [busy, setBusy] = useState<string[]>([]), [justOn, setJustOn] = useState(false), queue = useRef<Promise<unknown>>(Promise.resolve()), [error, setError] = useState<{ at: string; text: string }>()
  const [limit, setLimit] = useState(String(share.daily_messages)), [sites, setSites] = useState(share.embed_sites.join('\n'))
  const most = whole(limit, MOST_A_DAY), wanted = sites.split(/[\s,]+/).filter(Boolean)

  async function change(at: string, to: Partial<ShareChange>) {
    let worked = false
    setBusy((now) => [...now, at])
    setError(undefined)
    try {
      // One after another, each on top of what the server has by then. A change never carries along an old answer to
      // another question, and least of all switches the link on again.
      const turn = queue.current.then(async () => {
        const { slug: _slug, url: _url, proof_url: _proof, embed_code: _code, ...now } = await api.share(id)
        return api.saveShare(id, { ...now, ...to }, to.enabled ?? now.enabled)
      })
      queue.current = turn.catch(() => {})
      const saved = await turn
      onShare(saved)
      worked = true
      if (to.embed_sites) setSites(saved.embed_sites.join('\n'))
      if (to.enabled !== undefined) {
        setAsking(false)
        setJustOn(to.enabled)
      }
    } catch (e) {
      if (['not_found', 'no_session', 'sign_in_needed'].includes(codeOf(e))) await onLost()
      setError({ at, text: at === 'sites' && codeOf(e) === 'invalid_input' ? 'Write each one like https://shop.example, without anything after it.' : sentence(e) })
    }
    setBusy((now) => now.filter((x) => x !== at))
    return worked
  }
  const wrong = (at: string) => error?.at === at && <Notice tone="warn">{error.text}</Notice>
  return (
    <>
      <section aria-label="Public link" className={s.coast} data-on={share.enabled || undefined}>
        <div className={s.scene} aria-hidden="true"><i className={s.beam} /><img src="/art/lighthouse.webp" alt="" width="190" height="327" /><i className={s.lamp} /></div>
        <Wave kind="mid" className={s.mid} />
        <Wave kind="near" className={s.near} />
        <Sheet stitched className={s.card}>
          <Switch big label="Public link" on={share.enabled} busy={busy.includes('link')} onChange={(on) => (on ? setAsking(!asking) : void change('link', { enabled: false }))} />
          {!share.enabled && !asking && <p>Nobody can reach it by link.{share.slug && ' Anyone with the old link reads that it’s switched off.'}</p>}
          {asking && !share.enabled && (
            <div className={s.warning}>
              <p><b>Its answers quote your files.</b> Anyone with the link could read parts of them this way, and your AI key pays for the answers.</p>
              <div className={s.row}><Button busy={busy.includes('link')} onClick={() => void change('link', { enabled: true })}>Turn on the link</Button><Button kind="quiet" onClick={() => setAsking(false)}>Keep it private</Button></div>
            </div>
          )}
          {wrong('link')}
          {notReady && <p>It isn’t ready. You can share it all the same, but its proof page will say so.</p>}
          {share.enabled && share.url && share.proof_url && (
            <>
              <CopyField label="Link to chat with it" value={share.url} button="Copy link" focus={justOn} />
              <div className={s.row}><a href={share.url} target="_blank" rel="noreferrer">Open the chat</a><a href={share.proof_url} target="_blank" rel="noreferrer">Open its proof page</a></div>
            </>
          )}
        </Sheet>
      </section>
      {share.enabled && (
        <>
          <div className={s.seen}>
            <Sheet as="section" className={s.part} aria-label="What people see">
              <h2>What people see</h2>
              <Switch label="Show the questions and file names" hint="The proof page then lists every test question with its answer." on={share.show_details} busy={busy.includes('details')} onChange={(on) => void change('details', { show_details: on })} />
              {wrong('details')}
              <Switch label="Let people leave you a message" hint="For when it can’t help. You find them under Visitors." on={!!share.contact} busy={busy.includes('contact')} onChange={(on) => void change('contact', { contact: on })} />
              {wrong('contact')}
              <Suggested id={id} chosen={share.suggested ?? []} busy={busy.includes('suggested')} onChange={(suggested) => change('suggested', { suggested })} />
              {wrong('suggested')}
            </Sheet>
            <Copy share={share} />
          </div>
          <div className={s.two}>
            <Sheet as="section" className={s.part} aria-label="On your website">
              <Switch big label="On your website" hint="People chat with it without leaving your page." on={share.embed} busy={busy.includes('embed')} onChange={(on) => void change('embed', { embed: on })} />
              {wrong('embed')}
              {share.embed && share.embed_code && (
                <>
                  <CopyField multiline label="Code for your website" value={share.embed_code} button="Copy code" />
                  <form className={s.save} onSubmit={(e) => { e.preventDefault(); void change('sites', { embed_sites: wanted }) }}>
                    <Field multiline rows={2} className={s.sites} label="Only on these websites" placeholder="https://shop.example" hint="One per line. Leave it empty for any website." value={sites} onChange={(e) => setSites(e.target.value)} />
                    <Button type="submit" busy={busy.includes('sites')} disabled={wanted.join() === share.embed_sites.join()}>Save websites</Button>
                  </form>
                  {wrong('sites')}
                </>
              )}
            </Sheet>
            <Sheet as="section" className={s.part} aria-label="Daily limit">
              <h2>Daily limit</h2>
              <form className={s.save} onSubmit={(e) => { e.preventDefault(); if (most) void change('limit', { daily_messages: most }) }}>
                <Field label="Messages a day, from everyone together" inputMode="numeric" value={limit} onChange={(e) => setLimit(e.target.value)} hint={most ? 'After that, people are asked to come back tomorrow.' : `A whole number from 1 to ${MOST_A_DAY.toLocaleString('en')}.`} />
                <Button type="submit" busy={busy.includes('limit')} disabled={!most || most === share.daily_messages}>Save limit</Button>
              </form>
              {wrong('limit')}
            </Sheet>
          </div>
        </>
      )}
    </>
  )
}

/** A name other apps accept: small letters, digits and dashes. */
const nick = (name: string) => name.toLowerCase().normalize('NFKD').replace(/[^a-z0-9]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40) || 'agent'

/** Ready to paste, one way at a time. */
function HowTo({ secret, name }: { secret: string; name: string }) {
  const mcp = `${location.origin}/api/v1/mcp`, called = nick(name)
  return (
    <Tabs label="Where to use it" tabs={[
      { name: 'Claude Code', content: <CopyField code multiline label="Paste this into a terminal" button="Copy command" value={`claude mcp add --transport http ${called} ${mcp} --header "Authorization: Bearer ${secret}"`} /> },
      { name: 'Other AI apps', content: <><CopyField code multiline label="Settings for the app" button="Copy settings" value={JSON.stringify({ mcpServers: { [called]: { type: 'http', url: mcp, headers: { Authorization: `Bearer ${secret}` } } } }, null, 2)} /><p>Apps name these settings differently. They need the address and the Authorization header.</p></> },
      { name: 'Your own programs', content: <CopyField code multiline label="An example to start from" button="Copy example" value={`curl ${location.origin}/api/v1/ask \\\n  -H "Authorization: Bearer ${secret}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"text": "Your question"}'`} /> },
    ]} />
  )
}

function Programs({ id, name: agentName }: { id: string; name: string }) {
  const api = useApi()
  const [keys, setKeys] = useState<ProgramKey[]>(), [name, setName] = useState(''), [limit, setLimit] = useState('200'), [busy, setBusy] = useState(false), [error, setError] = useState<string>()
  const [fresh, setFresh] = useState<string>(), [removing, setRemoving] = useState<ProgramKey>(), most = whole(limit, 100_000), heading = useRef<HTMLHeadingElement>(null)
  const load = useCallback(() => {
    setError(undefined)
    return api.programKeys(id).then(setKeys, (e) => setError(sentence(e)))
  }, [api, id])
  useEffect(() => { void load() }, [load])
  async function make(e: FormEvent) {
    e.preventDefault()
    if (busy || !keys || !name.trim() || !most) return // a list that isn't there yet would lose the older keys
    setBusy(true)
    setError(undefined)
    try {
      const { key, ...saved } = await api.addProgramKey(id, name.trim(), most)
      setKeys((now) => [...(now ?? []), saved])
      setFresh(key)
      setName('')
    } catch (err) {
      setError(sentence(err))
    }
    setBusy(false)
  }
  const plugged = !!keys?.length || !!fresh
  return (
    <section aria-label="In AI apps and your own programs" className={`${s.apps} felt`} data-plugged={plugged || undefined}>
      <div className={s.intro}>
        <div>
          <h2 ref={heading} tabIndex={-1}>In AI apps and your own programs</h2>
          <p>Claude Code, other AI apps that connect to tools (MCP) and your own programs can ask it questions with a key, also while the link is off. The answers quote your files and use your AI key. Never put a key in a web page.</p>
        </div>
        <div className={s.cable} aria-hidden="true"><i /><img src="/art/eel.webp" alt="" width="330" height="130" /></div>
      </div>
      {!!keys?.length && (
        <ul aria-label="Keys for programs" className={s.keys}>
          {keys.map((k) => (
            <li key={k.id}>
              <span><b>{k.name}</b><small>Ending {k.last4}, up to {k.daily_messages.toLocaleString('en')} messages a day. {k.last_used_at ? `Last used ${day(k.last_used_at)}.` : 'Not used yet.'}</small></span>
              <Button kind="quiet" aria-label={`Remove the key ${k.name}`} onClick={() => setRemoving(k)}>Remove</Button>
            </li>
          ))}
        </ul>
      )}
      {error && <Notice tone="warn" action={!keys && <Button kind="quiet" onClick={() => void load()}>Try again</Button>}>{error}</Notice>}
      {fresh ? (
        <div className={s.fresh}>
          <CopyField code label="Your new key" value={fresh} button="Copy key" focus />
          <p>Save it somewhere safe now. It won’t be shown again.</p>
          <HowTo secret={fresh} name={agentName} />
          <div><Button kind="light" onClick={() => { heading.current?.focus(); setFresh(undefined) }}>I’ve saved it</Button></div>
        </div>
      ) : (
        <form className={s.make} onSubmit={make}>
          <Field label="What is it for?" maxLength={60} value={name} onChange={(e) => setName(e.target.value)} />
          <Field label="Messages a day" hint={most ? undefined : 'From 1 to 100,000.'} inputMode="numeric" value={limit} onChange={(e) => setLimit(e.target.value)} />
          <Button type="submit" kind="light" busy={busy} disabled={!keys || !name.trim() || !most}>Make a key</Button>
        </form>
      )}
      {!fresh && !!keys?.length && (
        <details className={s.again}>
          <summary>How to use a key</summary>
          <HowTo secret="YOUR_KEY" name={agentName} />
        </details>
      )}
      {removing && (
        <Confirm title={`Remove the key ${removing.name}?`} yes="Remove key" no="Keep it" onClose={() => setRemoving(undefined)} onYes={async () => { await api.removeProgramKey(id, removing.id); setKeys((now) => now?.filter((k) => k.id !== removing.id)) }}>
          Programs that use it stop getting answers at once.
        </Confirm>
      )}
    </section>
  )
}

import { useState } from 'react'
import { useNavigate } from 'react-router'
import { useApi } from '../api/context'
import { sentence } from '../api/errors'
import type { Me, Provider } from '../api/types'
import { useMe } from '../api/useMe'
import { KeyForm, PROVIDERS } from '../create/PayWith'
import { LegalLinks } from '../legal/Legal'
import { Button } from '../ui/Button'
import { Confirm } from '../ui/Confirm'
import { until } from '../ui/GuestNote'
import { Notice } from '../ui/Notice'
import { Page } from '../ui/Page'
import { Sheet } from '../ui/Sheet'
import { GoogleButton } from '../ui/SignIn'
import s from './Account.module.css'
import { endVisit, forgetTab } from './visit'

const FREE: Partial<Record<Me['free_build'], string>> = {
  sign_in_first: 'Sign in to get one free build, without a key of your own.',
  available: 'You have one free build. It needs no key of your own.',
  used: 'You’ve used your free build. Your own key takes it from here.',
  all_taken: 'Today’s free builds are all taken. Try again tomorrow, or use your own key now.',
}

export function Account() {
  const api = useApi(), navigate = useNavigate(), { me, error, reload } = useMe()
  const [removing, setRemoving] = useState<Provider>(), [deleting, setDeleting] = useState(false), [busy, setBusy] = useState(false), [failed, setFailed] = useState<string>()
  const user = me?.user, free = me && FREE[me.free_build]

  function leave() {
    forgetTab()
    navigate('/')
  }
  async function signOut() {
    setBusy(true)
    setFailed(undefined)
    endVisit()
    try {
      await api.signOut()
      leave()
    } catch (e) {
      setFailed(sentence(e))
      setBusy(false)
    }
  }
  return (
    <Page water="deep" title="Account">
      <h1 className={s.title}>Account</h1>
      {!me && !!error && <Notice tone="warn" action={<Button kind="quiet" onClick={() => void reload()}>Try again</Button>}>{sentence(error)}</Notice>}
      {me && (
        <div className={s.two}>
          <Sheet as="section" stitched className={s.part}>
            <h2>AI keys</h2>
            {me.keys.length > 0 && (
              <ul aria-label="Your AI keys" className={s.keys}>
                {me.keys.map((k) => (
                  <li key={k.provider}>
                    <span><b>{PROVIDERS[k.provider]}</b><small className={k.status === 'refused' ? s.bad : ''}>{`Ending ${k.last4}${k.status === 'refused' ? `. ${PROVIDERS[k.provider]} didn’t accept it, so save a new one.` : ''}`}</small></span>
                    <Button kind="danger" aria-label={`Remove your ${PROVIDERS[k.provider]} key`} onClick={() => setRemoving(k.provider)}>Remove</Button>
                  </li>
                ))}
              </ul>
            )}
            <KeyForm me={me} onSaved={reload} plain />
          </Sheet>
          <div className={s.side}>
            {user?.kind === 'google' ? (
              <Sheet as="section">
                <h2>Signed in with Google</h2>
                <p className={s.email}>{user.email || user.name}</p>
                {failed && <Notice tone="warn">{failed}</Notice>}
                <Button kind="quiet" busy={busy} onClick={() => void signOut()}>Sign out</Button>
              </Sheet>
            ) : (
              <Sheet as="section" className={s.part}>
                <h2>You’re a guest</h2>
                <p>{user?.work_deleted_at ? `Your agents, files and keys are deleted ${until(user.work_deleted_at)}.` : `What you make here is deleted after ${me.limits.guest_hours} hours.`}{me.sign_in.google && ' Sign in to keep everything and to share your agents.'}</p>
                {me.sign_in.google && <GoogleButton />}
              </Sheet>
            )}
            {free && <Sheet as="section"><h2>Free build</h2><p>{free}</p></Sheet>}
          </div>
        </div>
      )}
      {user && <p className={s.end}><Button kind="danger" onClick={() => setDeleting(true)}>{user.kind === 'google' ? 'Delete my account and everything in it' : 'Delete everything I’ve made'}</Button></p>}
      <p><LegalLinks /></p>
      {removing && (
        <Confirm title={`Remove your ${PROVIDERS[removing]} key?`} yes="Remove key" no="Keep it" onClose={() => setRemoving(undefined)} onYes={async () => { await api.removeKey(removing); await reload() }}>
          Agents that use it stop answering, also for people you shared them with, until you save another one.
        </Confirm>
      )}
      {deleting && (
        <Confirm title="Delete everything?" yes="Delete everything" no="Keep it" onClose={() => setDeleting(false)} onYes={async () => { endVisit(); await api.deleteAccount(); leave() }}>
          Your agents, their files and chats, your keys and every link you shared are gone for good. This can’t be undone.
        </Confirm>
      )}
    </Page>
  )
}

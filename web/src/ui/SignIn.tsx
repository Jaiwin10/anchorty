import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useApi } from '../api/context'
import type { Me } from '../api/types'
import { filesHeld, uploading, uploadsDone } from '../create/uploads'
import { LegalLinks } from '../legal/Legal'
import { Button, type Kind } from './Button'
import { Dialog } from './Dialog'
import { GoogleMark } from './Google'
import { until } from './GuestNote'
import { Notice } from './Notice'
import s from './SignIn.module.css'

/** Where to be after signing in: here, or among your helpers if this is the home page. */
function useReturn(): string {
  const { pathname, search } = useLocation(), asked = new URLSearchParams(search)
  asked.delete('sign_in')
  const rest = asked.toString()
  return pathname === '/' ? '/agents' : pathname + (rest && `?${rest}`)
}

export function SignInButton({ me, kind = 'quiet', children = 'Sign in' }: { me: Me; kind?: Kind; children?: ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <>
      <Button kind={kind} onClick={() => setOpen(true)}>{children}</Button>
      {open && <Ask me={me} onClose={() => setOpen(false)} />}
    </>
  )
}

function Ask({ me, onClose }: { me: Me; onClose(): void }) {
  const id = useId(), first = useRef<HTMLButtonElement>(null), ends = me.user?.work_deleted_at
  return (
    <Dialog labelledBy={`${id}-title`} describedBy={`${id}-text`} first={first} onClose={onClose} className={s.sheet}>
      <img src="/art/octo-cream.webp" alt="" width="170" />
      <h2 id={`${id}-title`}>Keep your work</h2>
      <p id={`${id}-text`}>
        {ends ? `You’re working as a guest, so everything here is deleted ${until(ends)}.` : `Without an account, what you make is deleted after ${me.limits.guest_hours} hours.`} Sign in to keep it and to share your agents. What you’ve made so far comes along.
      </p>
      {filesHeld() > 0 && <Notice tone="warn">The files you’ve added aren’t saved until you describe your agent. Do that first, or add them again afterwards.</Notice>}
      <GoogleButton ref={first} />
      <Button kind="quiet" onClick={onClose}>Carry on as a guest</Button>
      <LegalLinks newTab />
    </Dialog>
  )
}

export function GoogleButton({ ref }: { ref?: React.Ref<HTMLButtonElement> }) {
  const api = useApi(), next = useReturn(), [going, setGoing] = useState<'waiting' | 'leaving'>(), here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => { here.current = false }
  }, [])
  // Coming back from Google with the browser's Back button can show this page as it was left.
  useEffect(() => {
    const back = () => setGoing(undefined)
    addEventListener('pageshow', back)
    return () => removeEventListener('pageshow', back)
  }, [])
  // Leaving cuts off uploads, and those files would be missing afterwards.
  async function go() {
    if (uploading()) {
      setGoing('waiting')
      await uploadsDone()
      if (!here.current) return
    }
    setGoing('leaving')
    api.signIn(next)
  }
  return <Button ref={ref} busy={!!going} className={s.google} onClick={() => void go()}><GoogleMark />{going === 'waiting' ? 'Finishing your uploads…' : 'Sign in with Google'}</Button>
}

const PROBLEMS: Record<string, string> = {
  cancelled: 'You didn’t sign in, so nothing has changed.',
  failed: 'Google couldn’t confirm it was you. Nothing is lost.',
  expired: 'Signing in took too long. Nothing is lost.',
}
/** Says what went wrong if the way back from Google brought a problem along. */
export function SignInResult() {
  const api = useApi(), next = useReturn(), { search, pathname, hash } = useLocation(), navigate = useNavigate()
  const asked = new URLSearchParams(search).get('sign_in'), [problem, setProblem] = useState<string>()
  useEffect(() => {
    if (!asked) return
    // Anyone can write this into a link, so it's only believed where signing in is possible, and never in front of visitors.
    if (!/^\/[ap]\//.test(pathname)) api.me().then((me) => { if (me.sign_in.google) setProblem(PROBLEMS[asked] ?? PROBLEMS.failed) }, () => {})
    const rest = new URLSearchParams(search)
    rest.delete('sign_in')
    navigate({ pathname, search: rest.toString(), hash }, { replace: true })
  }, [api, asked, search, pathname, hash, navigate])
  if (!problem) return null
  return (
    <div className={s.result}>
      <Notice tone="warn" action={<span className={s.row}><Button kind="quiet" onClick={() => api.signIn(next)}>Sign in again</Button><Button kind="quiet" onClick={() => setProblem(undefined)}>Close this message</Button></span>}>{problem}</Notice>
    </div>
  )
}

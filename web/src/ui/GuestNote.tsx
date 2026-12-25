import { useEffect, useState } from 'react'
import { useApi } from '../api/context'
import type { Me } from '../api/types'
import { SignInButton } from './SignIn'

export function until(seconds: number): string {
  const at = new Date(seconds * 1000), days = Math.round((new Date(at).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 86_400_000)
  const time = at.toLocaleTimeString('en', { hour: 'numeric', minute: '2-digit' })
  return days <= 0 ? `today at ${time}` : days === 1 ? `tomorrow at ${time}` : `on ${at.toLocaleDateString('en', { weekday: 'long' })} at ${time}`
}

/** Guests' work doesn't last. Said wherever they might be counting on it. */
export function GuestNote({ me: given, className }: { me?: Me; className?: string }) {
  const api = useApi()
  const [found, setFound] = useState<Me>(), me = given ?? found
  useEffect(() => { if (!given) api.me().then(setFound, () => {}) }, [api, given])
  if (!me || me.user?.kind === 'google') return null
  return (
    <p className={className}>
      {me.user?.work_deleted_at ? `You’re not signed in, so your work is deleted ${until(me.user.work_deleted_at)}.` : `You’re not signed in, so your work is deleted after ${me.limits.guest_hours} hours.`}
      {me.sign_in.google && <>{' '}<SignInButton me={me}>Sign in to keep it</SignInButton></>}
    </p>
  )
}

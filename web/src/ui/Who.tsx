import { useMe } from '../api/useMe'
import { ButtonLink } from './Button'
import { SignInButton } from './SignIn'
import s from './Who.module.css'

/** The way to everything that is yours. */
export function Who() {
  const { me } = useMe(), guest = me?.user?.kind !== 'google'
  return (
    <nav aria-label="Yours" className={s.who}>
      <ButtonLink kind="quiet" to="/agents">Your helpers</ButtonLink>
      <span className={guest && me?.sign_in.google ? s.wide : ''}><ButtonLink kind="quiet" to="/account">Account</ButtonLink></span>
      {me && guest && me.sign_in.google && <SignInButton me={me} />}
    </nav>
  )
}

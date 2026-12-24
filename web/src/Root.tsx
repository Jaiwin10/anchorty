import { Outlet } from 'react-router'
import { ButtonLink } from './ui/Button'
import { Cursor } from './ui/Cursor'
import { Page } from './ui/Page'

export function Root() {
  return (
    <>
      <Outlet />
      <Cursor />
    </>
  )
}

export function Missing() {
  return (
    <Page water="low" title="Page not found">
      <h1>Nothing at this address</h1>
      <p style={{ margin: '16px 0 24px' }}>The link may be old or mistyped.</p>
      <ButtonLink to="/new">Build an agent</ButtonLink>
    </Page>
  )
}

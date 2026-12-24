import { Outlet, useParams } from 'react-router'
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

/** Until the agent's own screens are built. */
export function ComingNext() {
  const { id } = useParams()
  return (
    <Page water="deep" title="Chat">
      <h1>Chat is being built next</h1>
      <p style={{ margin: '16px 0 24px' }}>Your agent and its test results are safe.</p>
      <ButtonLink kind="light" to={`/agents/${id}/build`}>Go back to the build</ButtonLink>
    </Page>
  )
}

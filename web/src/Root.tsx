import { useEffect, useRef } from 'react'
import { Outlet, ScrollRestoration, useLocation } from 'react-router'
import { ButtonLink } from './ui/Button'
import { Cursor } from './ui/Cursor'
import { Page } from './ui/Page'
import { way } from './ui/passage'
import { SignInResult } from './ui/SignIn'
import { SpeedCheck } from './ui/SpeedCheck'

/** Shown inside another website, where drawing our own cursor would be odd. */
const framed = window.self !== window.top
const checkSpeed = new URLSearchParams(location.search).has('fps')

/** Moves focus to the new page's heading, which may take a moment to appear. */
function useHeadingFocus() {
  const { pathname } = useLocation(), last = useRef(pathname)
  useEffect(() => {
    const moved = way(last.current, pathname)
    last.current = pathname
    if (!moved) return
    let limit: ReturnType<typeof setTimeout> | undefined
    const find = () => {
      const h1 = document.querySelector('h1'), at = document.activeElement
      if (at && at !== document.body) return stop() // the page, or the person, has already chosen
      if (!h1) return
      if (!h1.hasAttribute('tabindex')) h1.tabIndex = -1
      h1.focus({ preventScroll: true })
      stop()
    }
    const watch = new MutationObserver(find)
    const stop = () => {
      watch.disconnect()
      clearTimeout(limit)
    }
    watch.observe(document.body, { childList: true, subtree: true })
    limit = setTimeout(stop, 3000)
    find()
    return stop
  }, [pathname])
}

export function Root() {
  useHeadingFocus()
  return (
    <>
      <Outlet />
      <SignInResult />
      {!framed && <Cursor />}
      <ScrollRestoration />
      {checkSpeed && <SpeedCheck />}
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

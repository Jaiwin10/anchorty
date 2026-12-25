import type { createBrowserRouter, To } from 'react-router'

type Router = ReturnType<typeof createBrowserRouter>
/** How deep each address lies. Everything about a built agent is on the same level. */
const DEPTHS: [RegExp, number][] = [[/^\/$/, 0], [/^\/(agents|account)\/?$/, 0.5], [/^\/new\/?$/, 1], [/^\/new\/[^/]+\/questions/, 2], [/^\/new\/[^/]+\/review/, 3], [/^\/agents\/[^/]+\/build/, 4], [/^\/agents\//, 5], [/^\/p\//, 6], [/^\/a\//, 7]]
const depth = (path: string) => DEPTHS.find(([shape]) => shape.test(path))?.[1]

export function way(from: string, to: string): 'down' | 'up' | undefined {
  const a = depth(from), b = depth(to)
  return a === undefined || b === undefined || a === b ? undefined : b > a ? 'down' : 'up'
}

/** Going deeper, the next page rises over the last one behind a waterline. Going back, it sinks again. */
export function withWaterline(router: Router): Router {
  const go = router.navigate.bind(router) as (to: To | number | null, opts?: object) => Promise<void>
  router.navigate = ((to: To | number | null, opts?: object) => {
    if (typeof to === 'number') return go(to)
    const path = typeof to === 'string' ? to.split(/[?#]/)[0]! : (to?.pathname ?? '')
    return go(to, way(router.state.location.pathname, path) ? { ...opts, viewTransition: true } : opts) // a Link always passes its own, unset
  }) as Router['navigate']
  let last = router.state.location.pathname
  router.subscribe(({ location: { pathname } }) => {
    // Not from the router's own transition details: on the way back it gives the two addresses the wrong way round.
    const now = way(last, pathname)
    last = pathname
    if (now) document.documentElement.dataset.way = now // transitions.css reads it
  })
  return router
}

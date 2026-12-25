import { render } from '@testing-library/react'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { ApiProvider } from './api/context'
import type { Api } from './api/types'
import { routes } from './routes'

/** The real app at an address, with a given server. */
export function open(path: string, api: Api) {
  const router = createMemoryRouter(routes, { initialEntries: [path] })
  const view = render(<ApiProvider api={api}><RouterProvider router={router} /></ApiProvider>)
  return { ...view, address: () => router.state.location.pathname, search: () => router.state.location.search }
}

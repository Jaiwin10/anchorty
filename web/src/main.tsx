import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter } from 'react-router'
import { RouterProvider } from 'react-router/dom'
import { ApiProvider, chooseApi } from './api/context'
import { installFelt } from './look/felt'
import './look/index.css'
import { routes } from './routes'
import { withWaterline } from './ui/passage'

installFelt()
const router = withWaterline(createBrowserRouter(routes))
const api = await chooseApi()
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ApiProvider api={api}>
      <RouterProvider router={router} />
    </ApiProvider>
  </StrictMode>,
)

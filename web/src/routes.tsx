import { Navigate, type RouteObject } from 'react-router'
import { BuildPage } from './build/BuildPage'
import { Describe } from './create/Describe'
import { Step } from './create/Step'
import { ComingNext, Missing, Root } from './Root'

export const routes: RouteObject[] = [
  {
    element: <Root />,
    children: [
      { path: '/', element: <Navigate to="/new" replace /> },
      { path: '/new', element: <Describe /> },
      { path: '/new/:id/questions', element: <Step /> },
      { path: '/new/:id/review', element: <Step /> },
      { path: '/agents/:id/build', element: <BuildPage /> },
      { path: '/agents/:id/chat', element: <ComingNext /> },
      { path: '*', element: <Missing /> },
    ],
  },
]

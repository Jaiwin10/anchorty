import { Navigate, type RouteObject } from 'react-router'
import { Describe } from './create/Describe'
import { Step } from './create/Step'
import { Missing, Root } from './Root'

export const routes: RouteObject[] = [
  {
    element: <Root />,
    children: [
      { path: '/', element: <Navigate to="/new" replace /> },
      { path: '/new', element: <Describe /> },
      { path: '/new/:id/questions', element: <Step /> },
      { path: '/new/:id/review', element: <Step /> },
      { path: '*', element: <Missing /> },
    ],
  },
]

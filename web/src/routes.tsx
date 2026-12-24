import { Navigate, type RouteObject } from 'react-router'
import { Describe } from './create/Describe'
import { Missing, Root } from './Root'

export const routes: RouteObject[] = [
  {
    element: <Root />,
    children: [
      { path: '/', element: <Navigate to="/new" replace /> },
      { path: '/new', element: <Describe /> },
      { path: '*', element: <Missing /> },
    ],
  },
]

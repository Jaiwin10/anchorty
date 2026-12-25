import { Navigate, type RouteObject } from 'react-router'
import { BuildPage } from './build/BuildPage'
import { Describe } from './create/Describe'
import { Step } from './create/Step'
import { AgentFrame } from './agent/AgentFrame'
import { Chat } from './agent/Chat'
import { Conflicts } from './agent/Conflicts'
import { FilesPage } from './agent/FilesPage'
import { Models } from './agent/Models'
import { Visitors } from './agent/Visitors'
import { ResultsPage } from './agent/ResultsPage'
import { SharePage } from './agent/Share'
import { Versions } from './agent/Versions'
import { Account } from './account/Account'
import { Helpers } from './helpers/Helpers'
import { Home } from './home/Home'
import { Privacy, Terms } from './legal/Legal'
import { ProofPage } from './public/ProofPage'
import { PublicChat } from './public/PublicChat'
import { Missing, Root } from './Root'

export const routes: RouteObject[] = [
  {
    element: <Root />,
    children: [
      { path: '/', element: <Home /> },
      { path: '/agents', element: <Helpers /> },
      { path: '/account', element: <Account /> },
      { path: '/new', element: <Describe /> },
      { path: '/new/:id/questions', element: <Step /> },
      { path: '/new/:id/review', element: <Step /> },
      { path: '/agents/:id/build', element: <BuildPage /> },
      {
        path: '/agents/:id',
        element: <AgentFrame />,
        children: [
          { index: true, element: <Navigate to="chat" replace /> },
          { path: 'chat', element: <Chat /> },
          { path: 'results', element: <ResultsPage /> },
          { path: 'files', element: <FilesPage /> },
          { path: 'versions', element: <Versions /> },
          { path: 'share', element: <SharePage /> },
          { path: 'visitors', element: <Visitors /> },
          { path: 'models', element: <Models /> },
          { path: 'conflicts/:key', element: <Conflicts /> },
        ],
      },
      { path: '/p/:slug', element: <ProofPage /> },
      { path: '/a/:slug', element: <PublicChat /> },
      { path: '/privacy', element: <Privacy /> },
      { path: '/terms', element: <Terms /> },
      { path: '*', element: <Missing /> },
    ],
  },
]

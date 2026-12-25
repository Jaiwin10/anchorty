import { useOutletContext } from 'react-router'
import type { Agent, PageNews } from '../api/types'

export interface AgentScreen { agent: Agent; refresh(): Promise<void>; /** What has just happened to its web pages. */ news?: PageNews }
/** The agent a screen belongs to, from the frame around it. */
export const useAgentScreen = () => useOutletContext<AgentScreen>()

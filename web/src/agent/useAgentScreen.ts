import { useOutletContext } from 'react-router'
import type { Agent } from '../api/types'

export interface AgentScreen { agent: Agent; refresh(): Promise<void> }
/** The agent a screen belongs to, from the frame around it. */
export const useAgentScreen = () => useOutletContext<AgentScreen>()

import { createContext, useContext, type ReactNode } from 'react'
import { HttpApi } from './http/HttpApi'
import type { Api } from './types'

const Context = createContext<Api | null>(null)

export function ApiProvider({ api, children }: { api: Api; children: ReactNode }) {
  return <Context value={api}>{children}</Context>
}

export function useApi(): Api {
  const api = useContext(Context)
  if (!api) throw new Error('useApi needs an ApiProvider above it')
  return api
}

/** The real server. In development `?scenario=hr` (and `&speed=4`) switches to a recorded build, until the tab closes or `?scenario=off`. */
export async function chooseApi(): Promise<Api> {
  if (import.meta.env.DEV) {
    const asked = new URLSearchParams(location.search)
    for (const name of ['scenario', 'speed']) {
      const value = asked.get(name)
      if (value) sessionStorage.setItem(`demo-${name}`, value)
    }
    const { DemoApi, SCENARIOS } = await import('./demo/DemoApi')
    const scenario = SCENARIOS.find((s) => s === sessionStorage.getItem('demo-scenario'))
    if (scenario) return DemoApi.load(scenario, Number(sessionStorage.getItem('demo-speed')) || 1)
  }
  return new HttpApi()
}

// Who is signed in, and the API client for this browser. VITE_API_URL picks the
// row 6 server; without it the app runs in demo mode on the committed model
// outputs (see api/mock.ts).
import { createContext, useContext, useMemo, useState, type ReactNode } from 'react'
import type { Api } from './api/client'
import { httpApi } from './api/http'
import { mockApi } from './api/mock'
import type { Role, Session } from './api/types'

interface SessionCtx {
  session: Session | null
  role: Role
  login: (username: string, password: string) => Promise<Session>
  logout: () => void
  api: Api
}
const Ctx = createContext<SessionCtx>(null!)
const KEY = 'galai.session'

function load(): Session | null {
  try {
    const s = JSON.parse(localStorage.getItem(KEY) ?? 'null')
    return s && s.token && s.user ? s : null
  } catch { return null }
}

export function makeApi(token: () => string | null, onExpired?: () => void,
  base = import.meta.env.VITE_API_URL as string | undefined): Api {
  return base ? httpApi(base, token, onExpired) : mockApi()
}

/** The bearer token, outside React so API calls made right after sign-in carry it. */
const holder: { token: string | null } = { token: null }

export function SessionProvider({ children, api: given }: { children: ReactNode; api?: Api }) {
  const [session, setSession] = useState<Session | null>(() => {
    const s = load()
    holder.token = s?.token ?? null
    return s
  })
  // a token the server no longer accepts: forget it and go to sign-in, then back here
  const api = useMemo(() => given ?? makeApi(() => holder.token, () => {
    holder.token = null
    setSession(null)
    try { localStorage.removeItem(KEY) } catch { /* ignore */ }
    const here = location.hash.replace(/^#/, '').split('?')[0] || '/'
    location.hash = `/login?next=${encodeURIComponent(here)}&expired=1`
  }), [given])
  const value = useMemo<SessionCtx>(() => ({
    session,
    role: (session?.user.role as Role) ?? 'public',
    api,
    login: async (username, password) => {
      const s = await api.auth.login(username, password)
      holder.token = s.token
      setSession(s)
      try { localStorage.setItem(KEY, JSON.stringify(s)) } catch { /* ignore */ }
      return s
    },
    logout: () => {
      void api.auth.logout()
      holder.token = null
      setSession(null)
      try { localStorage.removeItem(KEY) } catch { /* ignore */ }
    },
  }), [session, api])
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>
}

export const useSession = () => useContext(Ctx)
export const useApi = () => useContext(Ctx).api

// Hash routing, so the build runs from any static host and a shared link opens
// the same screen. Each screen area declares its routes in
// web/src/views/<area>/routes.tsx (`export const routes: RouteDef[]`); they are
// found with import.meta.glob, so no area edits this file or App.tsx.
import { useEffect, useState, type ComponentType } from 'react'

export type Role = 'owner' | 'auditor' | 'supervisor' | 'public'

export interface ViewProps {
  /** path parameters, e.g. { unit: 'kolhapur_medium' } for '/u/:unit/today' */
  params: Record<string, string>
  /** the query part of the hash ('#/u/x/today?lang=mr' -> lang=mr) */
  query: URLSearchParams
  navigate: (path: string) => void
}

export interface RouteDef {
  /** hash path without '#', ':name' for parameters */
  path: string
  view: ComponentType<ViewProps>
  /** who may open it; 'public' needs no login (supervisor share links) */
  roles: Role[]
  /** a link in the navigation: 'top' = main menu, 'unit' = the unit's tabs */
  nav?: { key: string; place: 'top' | 'unit'; order?: number }
  /** 'full' = header and nav, 'bare' = slim header (share links), 'print' = no chrome */
  chrome?: 'full' | 'bare' | 'print'
}

const modules = import.meta.glob<{ routes: RouteDef[] }>('../views/*/routes.tsx', { eager: true })
export const ROUTES: RouteDef[] = Object.values(modules).flatMap((m) => m.routes ?? [])

export interface Match { route: RouteDef; params: Record<string, string> }

export function match(path: string, routes: RouteDef[] = ROUTES): Match | null {
  const parts = path.split('/').filter(Boolean)
  // literal segments beat parameters: '/units/new' wins over '/units/:id'
  const scored = routes
    .map((r) => {
      const segs = r.path.split('/').filter(Boolean)
      if (segs.length !== parts.length) return null
      const params: Record<string, string> = {}
      let score = 0
      for (let i = 0; i < segs.length; i++) {
        if (segs[i].startsWith(':')) params[segs[i].slice(1)] = decodeURIComponent(parts[i])
        else if (segs[i] === parts[i]) score++
        else return null
      }
      return { route: r, params, score }
    })
    .filter((x): x is Match & { score: number } => x !== null)
    .sort((a, b) => b.score - a.score)
  return scored[0] ?? null
}

export function parseHash(hash = location.hash): { path: string; query: URLSearchParams } {
  const h = hash.replace(/^#/, '')
  const [p, q] = h.split('?')
  return { path: p.startsWith('/') ? p : `/${p}`, query: new URLSearchParams(q ?? '') }
}

export function navigate(path: string) {
  location.hash = path
}

/** Fill a route path with parameters: fill('/u/:unit/today', { unit: 'x' }) */
export function fill(path: string, params: Record<string, string>): string {
  return path.replace(/:(\w+)/g, (_m, k: string) => encodeURIComponent(params[k] ?? ''))
}

export function useHash() {
  const [state, setState] = useState(() => parseHash())
  useEffect(() => {
    const on = () => setState(parseHash())
    window.addEventListener('hashchange', on)
    return () => window.removeEventListener('hashchange', on)
  }, [])
  return state
}

/** The first dashboard's screens, now served by the units' own screens (the demo's Kolhapur medium unit). */
const LEGACY: Record<string, string> = {
  plan: '/s/demo-kolhapur_medium',
  owner: '/u/kolhapur_medium/card?as=owner',
  auditor: '/u/kolhapur_medium/workbench?as=auditor',
  whatif: '/u/kolhapur_medium/whatif?as=auditor',
}

/** Links to the first dashboard ('#plan', '#owner?tnerc', '#/demo/whatif?tariff=tnerc') open the screen that replaced it. */
export function legacyRedirect(hash: string): string | null {
  const m = hash.match(/^#\/?(?:demo\/)?(plan|owner|auditor|whatif)(?:\?.*)?$/)
  return m ? LEGACY[m[1]] : null
}

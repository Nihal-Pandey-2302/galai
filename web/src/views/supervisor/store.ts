import { useEffect, useState, useSyncExternalStore } from 'react'
import { api, mockToken, type Share } from './api'
import type { DayPlan } from './types'

// The share (unit + today's and tomorrow's plans) per token, shared by every
// supervisor screen, so a re-plan made on "Something changed" is what "Today"
// shows next. A session copy of a re-planned day survives a page refresh.
const shares = new Map<string, Share>()
const subs = new Set<() => void>()
const emit = () => subs.forEach((f) => f())
const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f) } }
const sessionKey = (token: string) => `galai.sv.today.${token}`

/** Route params -> share token. /s/:token as given; /u/:unit uses the mock token until the shell maps units to tokens. */
export const tokenOf = (params: Record<string, string>) => params.token ?? mockToken(params.unit ?? 'kolhapur_medium')

export function useShare(token: string): { share: Share | null; error: string | null } {
  const share = useSyncExternalStore(subscribe, () => shares.get(token) ?? null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (shares.has(token)) return
    let gone = false
    api.share(token).then((s) => {
      if (gone) return
      try {
        const saved = sessionStorage.getItem(sessionKey(token))
        const day = saved ? (JSON.parse(saved) as DayPlan) : null
        if (day && s.today && day.plan.date === s.today.plan.date) s.today = day
      } catch { /* storage blocked */ }
      shares.set(token, s)
      emit()
    }, (e: Error) => { if (!gone) setError(e.message) })
    return () => { gone = true }
  }, [token])
  return { share, error }
}

/** A re-planned day replaces today's plan everywhere. */
export function setToday(token: string, day: DayPlan) {
  const s = shares.get(token)
  if (!s) return
  shares.set(token, { ...s, today: day })
  try { sessionStorage.setItem(sessionKey(token), JSON.stringify(day)) } catch { /* ignore */ }
  emit()
}

/** "Now" on the plan's timeline: the plan's own clock if it has one (a re-plan, a fixture), else the device clock on the plan's date. */
export function nowSlot(day: DayPlan): number | null {
  const p = day.plan
  if (p.now_slot != null) return p.now_slot
  const d = new Date()
  const iso = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`
  if (p.date !== iso && day.day !== 'today') return null
  let s = d.getHours() * 4 + d.getMinutes() / 15
  const [a, b] = [p.window[0][0], p.window[p.window.length - 1][1]]
  if (s < a && s + 96 <= b) s += 96
  return s
}

export const clockNow = () => {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

export const slotClock = (s: number) => `${String(Math.floor((s % 96) / 4)).padStart(2, '0')}:${String(Math.round((s % 4) * 15)).padStart(2, '0')}`

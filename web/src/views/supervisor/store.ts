import { useEffect, useState, useSyncExternalStore } from 'react'
import { useUnit } from '../../shell'
import { api, isMock, type Share } from './api'
import type { DayPlan } from './types'

// The share (unit + today's and tomorrow's plans) per token, shared by every
// supervisor screen, so a re-plan made on "Something changed" is what "Today"
// shows next. A session copy of a re-planned day survives a page refresh.
const shares = new Map<string, Share>()
const subs = new Set<() => void>()
const emit = () => subs.forEach((f) => f())
const subscribe = (f: () => void) => { subs.add(f); return () => { subs.delete(f) } }
const sessionKey = (token: string) => `galai.sv.today.${token}`

/** Route params -> share token: /s/:token as given; /u/:unit asks the shell for the unit's share token
 * (mock: "demo-<fleet key>", the same tokens this folder's fixtures answer to). */
export function useToken(params: Record<string, string>): { token: string | null; error: string | null } {
  const unit = useUnit(params.token ? undefined : params.unit)
  if (params.token) return { token: params.token, error: null }
  return { token: unit.data?.share_token ?? null, error: unit.error?.message ?? null }
}

export function useShare(token: string | null): { share: Share | null; error: string | null } {
  const share = useSyncExternalStore(subscribe, () => (token ? shares.get(token) ?? null : null))
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    if (!token || shares.has(token)) return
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

/** A new plan for tomorrow (or today, if none was made) replaces the empty slot everywhere. */
export function setDay(token: string, day: DayPlan) {
  if (day.day === 'today') return setToday(token, day)
  const s = shares.get(token)
  if (!s) return
  shares.set(token, { ...s, unit: day.unit, tomorrow: day })
  emit()
}

/** A re-planned day replaces today's plan everywhere. */
export function setToday(token: string, day: DayPlan) {
  const s = shares.get(token)
  if (!s) return
  shares.set(token, { ...s, unit: day.unit, today: day })
  try { sessionStorage.setItem(sessionKey(token), JSON.stringify(day)) } catch { /* ignore */ }
  emit()
}

/** "Now" on the plan's timeline. Live: the device clock, on today's plan only (a
 * re-plan's own `now` is when it was made, stale a minute later). Fixtures (mock
 * mode): the plan's own clock, so a sample day reads as of its "now". */
export function nowSlot(day: DayPlan): number | null {
  const p = day.plan
  if (isMock && p.now_slot != null) return p.now_slot
  if (day.day !== 'today') return null
  const d = new Date()
  let s = d.getHours() * 4 + d.getMinutes() / 15
  const [a, b] = [p.window[0][0], p.window[p.window.length - 1][1]]
  if (s < a && s + 96 <= b) s += 96
  return s
}

export const clockNow = () => {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

/** "Now" as HH:MM for a tap or a re-plan: the device clock, or the fixture day's own clock in mock mode. */
export const nowClock = (day: DayPlan) => {
  const s = isMock ? day.plan.now_slot : null
  return s != null ? slotClock(s) : clockNow()
}

export const slotClock = (s: number) => `${String(Math.floor((s % 96) / 4)).padStart(2, '0')}:${String(Math.round((s % 4) * 15)).padStart(2, '0')}`

// The hosted live solver (row X1): the static demo asks it to plan tomorrow, or re-plan today after a
// change, in the request. It runs the same planner as the local system (galai.live, deploy/modal_app.py
// on Modal), for the demo's five units, from the demo's own files.
//
// A first request may wake a stopped container: after WAKING_MS without an answer the screen says so,
// and after FALLBACK_MS (or at once if the solver cannot be reached) the caller shows the precomputed
// plan with its label instead. Build with VITE_LIVE_URL='' to turn the live solver off.
import type { LiveSolve } from './types'

const DEFAULT_URL = 'https://pandeynihal232--galai-live.us-east.modal.run'
const env = import.meta.env.VITE_LIVE_URL as string | undefined
export const LIVE_URL = (env ?? DEFAULT_URL).replace(/\/$/, '')
export const WAKING_MS = 3500
export const FALLBACK_MS = 20000

/** The solver did not answer in time, could not be reached, or was busy: show the precomputed plan. */
export class LiveUnavailable extends Error {}
/** The solver answered that this request cannot be planned (400, 409): say so, as the live system would. */
export class LiveRefused extends Error {}

export type LiveOptions = { onWaking?: () => void; signal?: AbortSignal; fallbackMs?: number; wakingMs?: number }

export async function solveLive<T>(
  path: '/plan' | '/replan', body: unknown, opts: LiveOptions = {},
): Promise<{ out: T; live: LiveSolve }> {
  if (!LIVE_URL) throw new LiveUnavailable('off')
  const t0 = performance.now()
  const waking = setTimeout(() => opts.onWaking?.(), opts.wakingMs ?? WAKING_MS)
  const timeout = AbortSignal.timeout(opts.fallbackMs ?? FALLBACK_MS)
  const signal = opts.signal ? AbortSignal.any([opts.signal, timeout]) : timeout
  try {
    let r: Response
    try {
      r = await fetch(`${LIVE_URL}${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' },
                                              body: JSON.stringify(body), signal })
    } catch (e) {
      throw new LiveUnavailable(timeout.aborted ? 'timeout' : (e as Error).message)
    }
    if (r.status === 400 || r.status === 409) {
      const d = await r.json().catch(() => ({})) as { detail?: string }
      throw new LiveRefused(d.detail ?? String(r.status))
    }
    if (!r.ok) throw new LiveUnavailable(String(r.status))
    const out = await (r.json() as Promise<T & { live?: Omit<LiveSolve, 'round_trip_ms'> }>)
      .catch(() => { throw new LiveUnavailable('timeout') })
    if (!out.live) throw new LiveUnavailable('no live block')
    return { out, live: { wall_ms: out.live.wall_ms, round_trip_ms: Math.round(performance.now() - t0),
                          proven_optimal: out.live.proven_optimal, mip_gap: out.live.mip_gap } }
  } finally {
    clearTimeout(waking)
  }
}

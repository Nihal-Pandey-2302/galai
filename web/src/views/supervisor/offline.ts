// Offline state for the supervisor screens (row P15): is the phone online, and was the plan on
// screen served from the copy the service worker saved (public/sw.js says so, with its save time)?
import { useSyncExternalStore } from 'react'

/** savedAt: when the copy on screen was saved (ms), null if the plan came from the network; label: "07:42",
 *  or "11/11 07:42" when it is not from today */
type State = { online: boolean; savedAt: number | null; label: string }
let state: State = { online: typeof navigator === 'undefined' ? true : navigator.onLine, savedAt: null, label: '' }

const two = (n: number) => String(n).padStart(2, '0')
function label(ms: number): string {
  if (!ms) return ''
  const d = new Date(ms)
  const hm = `${two(d.getHours())}:${two(d.getMinutes())}`
  return new Date().toDateString() === d.toDateString() ? hm : `${d.getDate()}/${d.getMonth() + 1} ${hm}`
}
const subs = new Set<() => void>()
const set = (s: Partial<State>) => { state = { ...state, ...s }; subs.forEach((f) => f()) }

/** Offline: when was the plan this phone holds saved? The newest copy in the service worker's
 *  data cache (public/sw.js keeps the name DATA = 'galai-data-v1'; change both together). */
async function fromCache() {
  try {
    const cache = await caches.open('galai-data-v1')
    let best = 0
    for (const req of await cache.keys()) best = Math.max(best, Number((await cache.match(req))?.headers.get('x-galai-saved')) || 0)
    if (best && !state.online) set({ savedAt: best, label: label(best) })
  } catch { /* no Cache Storage (old browser, private window): the banner says "offline" without a time */ }
}

if (typeof window !== 'undefined') {
  addEventListener('online', () => set({ online: true, savedAt: null, label: '' }))
  addEventListener('offline', () => { set({ online: false }); void fromCache() })
  if (!state.online) void fromCache()
  // weak signal: the service worker says when it answered from the saved copy
  navigator.serviceWorker?.addEventListener('message', (e: MessageEvent) => {
    const m = e.data as { type?: string; savedAt?: number | null }
    if (m?.type === 'galai-saved-copy') { const at = m.savedAt ?? state.savedAt ?? 0; set({ savedAt: at, label: label(at) }) }
  })
  navigator.serviceWorker?.startMessages?.()
}

export function useOffline(): State {
  return useSyncExternalStore((f) => { subs.add(f); return () => { subs.delete(f) } }, () => state, () => state)
}

// Paths and links of the supervisor screens (plain helpers, no components).
export type Tab = 'today' | 'tomorrow' | 'changed' | 'taps' | 'live'
export const TABS: Tab[] = ['today', 'tomorrow', 'changed', 'taps', 'live']

/** Base path of the supervisor screens: the share link, or a unit for owners and auditors. */
export const baseOf = (params: Record<string, string>) => (params.token ? `/s/${params.token}` : `/u/${params.unit}`)
export const pathOf = (base: string, tab: Tab) => (tab === 'today' ? (base.startsWith('/s/') ? base : `${base}/today`) : `${base}/${tab}`)

/** The link a supervisor opens: the share route, today or tomorrow. */
export function shareUrl(token: string, day: 'today' | 'tomorrow') {
  const base = `${location.origin}${location.pathname}`
  return `${base}#/s/${token}${day === 'tomorrow' ? '/tomorrow' : ''}`
}

/** wa.me carries the plan's link and its first switch-on; no WhatsApp Business API (spec 3.2). */
export function waLink(text: string) {
  return `https://wa.me/?text=${encodeURIComponent(text)}`
}

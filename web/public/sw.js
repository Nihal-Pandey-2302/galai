// Galai service worker (row P15): the supervisor still sees the plan on a weak or lost signal.
// Hand-written, no library. Scope: the folder the app is served from (/galai/ on GitHub Pages).
//
//   app shell (the page, hashed assets, icons)  cache first for hashed files, network first for the page
//   plan data (static demo files, the API's share-link GETs)  network first, saved copy after 4 s or offline
//   everything else (sign-in, every write, the live rig state)  network only, never cached
//
// A response served from the saved copy carries its save time; the page is told, so a screen can
// say "Offline: plan from 07:42". Bump VERSION to drop old caches.
const VERSION = 'v1'
const SHELL = `galai-shell-${VERSION}`
const DATA = `galai-data-${VERSION}`
const NETWORK_WAIT_MS = 4000
const SCOPE = new URL(self.registration.scope)

self.addEventListener('install', (event) => {
  event.waitUntil(caches.open(SHELL).then((c) => c.addAll(['./', 'manifest.webmanifest', 'icon-192.png', 'icon-512.png'])).then(() => self.skipWaiting()))
})

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys()
      .then((keys) => Promise.all(keys.filter((k) => k.startsWith('galai-') && k !== SHELL && k !== DATA).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  )
})

const inScope = (url) => url.origin === SCOPE.origin && url.pathname.startsWith(SCOPE.pathname)
const isAsset = (url) => inScope(url) && /\/assets\/[^/]+\.(js|css|woff2?|png|svg)$/.test(url.pathname)
const isIcon = (url) => inScope(url) && /\/(icon-[\w-]+\.png|apple-touch-icon\.png|manifest\.webmanifest)$/.test(url.pathname)
// the plan a supervisor opens: the static demo's files, or the API's share-link reads (any origin:
// the API may live elsewhere). Never the rig's live state, never sign-in, never a write.
const isPlanData = (url) =>
  (inScope(url) && /\/demo\/(index|units\/[\w-]+)\.json$/.test(url.pathname))
  || /\/share\/[^/]+(\/plans)?$/.test(url.pathname)

self.addEventListener('fetch', (event) => {
  const req = event.request
  if (req.method !== 'GET') return                       // writes go to the network, untouched
  const url = new URL(req.url)
  if (req.mode === 'navigate' && inScope(url)) return event.respondWith(page(req))
  if (isAsset(url) || isIcon(url)) return event.respondWith(cacheFirst(req))
  if (isPlanData(url)) return event.respondWith(networkFirst(req, event.clientId))
})

/** The page: the network, else the saved app shell (one copy, whatever the hash says). */
async function page(req) {
  const cache = await caches.open(SHELL)
  try {
    const res = await fetch(req)
    if (res.ok) cache.put('./', res.clone())
    return res
  } catch {
    return (await cache.match('./')) ?? Response.error()
  }
}

async function cacheFirst(req) {
  const cache = await caches.open(SHELL)
  const hit = await cache.match(req)
  if (hit) return hit
  const res = await fetch(req)
  if (res.ok) cache.put(req, res.clone())
  return res
}

/** The network if it answers within NETWORK_WAIT_MS, else the saved copy (and the page is told). */
async function networkFirst(req, clientId) {
  const cache = await caches.open(DATA)
  const net = fetch(req).then(async (res) => {
    if (res.ok) {
      const headers = new Headers(res.headers)
      headers.set('x-galai-saved', String(Date.now()))
      await cache.put(req, new Response(await res.clone().blob(), { status: res.status, statusText: res.statusText, headers }))
    }
    return res
  })
  const saved = () => cache.match(req)
  const winner = await Promise.race([
    net.then((res) => ({ res }), () => ({ res: null })),
    new Promise((r) => setTimeout(() => r({ res: null, slow: true }), NETWORK_WAIT_MS)),
  ])
  if (winner.res) return winner.res
  const copy = await saved()
  if (copy) {
    tell(clientId, { type: 'galai-saved-copy', url: req.url, savedAt: Number(copy.headers.get('x-galai-saved')) || null })
    return copy
  }
  return net                                             // nothing saved: wait for the network after all
}

async function tell(clientId, msg) {
  const all = clientId ? [await self.clients.get(clientId)] : await self.clients.matchAll({ type: 'window' })
  for (const c of all) c?.postMessage(msg)
}

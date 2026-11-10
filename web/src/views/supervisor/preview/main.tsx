/* oxlint-disable react/only-export-components -- dev-only preview entry */
// Dev-only preview of the supervisor routes until the row 7 shell mounts them:
// open /src/views/supervisor/preview/index.html#/s/demo-kolhapur_medium on `npm run dev`.
// Not part of the build (vite builds web/index.html only).
import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import '../../../index.css'
import { I18nProvider, LANGS, useI18n, type Lang } from '../../../i18n'
import { routes } from '../routes'

function match(path: string) {
  for (const r of routes) {
    const a = r.path.split('/'), b = path.split('/')
    if (a.length !== b.length) continue
    const params: Record<string, string> = {}
    if (a.every((s, i) => (s.startsWith(':') ? ((params[s.slice(1)] = decodeURIComponent(b[i])), true) : s === b[i]))) return { r, params }
  }
  return null
}

function Preview() {
  const [hash, setHash] = useState(location.hash.slice(1) || '/s/demo-kolhapur_medium')
  const { lang, setLang } = useI18n()
  useEffect(() => {
    const on = () => setHash(location.hash.slice(1))
    addEventListener('hashchange', on)
    return () => removeEventListener('hashchange', on)
  }, [])
  const [path, qs] = hash.split('?')
  const m = match(path)
  const navigate = (p: string) => { location.hash = p }
  return (
    <main style={{ paddingTop: 8 }}>
      <div className="seg no-print" style={{ marginBottom: 6 }}>
        {(Object.keys(LANGS) as Lang[]).map((l) => (
          <button key={l} aria-pressed={lang === l} onClick={() => setLang(l)}>{LANGS[l]}</button>
        ))}
      </div>
      {m ? <m.r.view params={m.params} query={new URLSearchParams(qs ?? '')} navigate={navigate} /> : <p>No route for {path}</p>}
    </main>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode><I18nProvider><Preview /></I18nProvider></StrictMode>,
)

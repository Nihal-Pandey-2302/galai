// Strings live in web/src/locales/<lang>/<area>.ts, one file per screen area,
// each `export default { key: 'text', nested: { key: 'text' } }`. A key is
// '<area>.<key>' ('supervisor.title', 'wizard.furnaces.count'). The files are
// found with import.meta.glob, so a new area needs no edit here. English is the
// source of truth; a test checks hi and mr carry every English key.
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'
import { makeFmt, type Fmt } from './fmt'

export const LANGS = { en: 'English', hi: 'हिन्दी', mr: 'मराठी' } as const
export type Lang = keyof typeof LANGS

type Tree = { [k: string]: string | Tree }
// English is in the first download (it is the fallback for every key); Hindi and
// Marathi load when chosen (row P15: 67 KiB less for a phone that reads English).
// Areas only some visitors open (s18: the proof pages, the demo tour) load their English with their
// screen instead (loadArea / useArea); Hindi and Marathi load with the language as usual.
const enFiles = import.meta.glob<{ default: Tree }>(['../locales/en/*.ts', '!../locales/en/proof.ts', '!../locales/en/tour.ts'], { eager: true })
const enLazy = import.meta.glob<{ default: Tree }>(['../locales/en/proof.ts', '../locales/en/tour.ts'])
const otherFiles = import.meta.glob<{ default: Tree }>(['../locales/hi/*.ts', '../locales/mr/*.ts'])

/** Flattened dictionaries: DICTS.en['wizard.title'] = '...' (hi and mr once loadLang has run) */
export const DICTS: Record<Lang, Record<string, string>> = { en: {}, hi: {}, mr: {} }

function flatten(tree: Tree, prefix: string, out: Record<string, string>) {
  for (const [k, v] of Object.entries(tree)) {
    if (typeof v === 'string') out[`${prefix}${k}`] = v
    else flatten(v, `${prefix}${k}.`, out)
  }
}
function add(path: string, tree: Tree) {
  const m = path.match(/locales\/(\w+)\/(\w+)\.ts$/)
  if (m && m[1] in DICTS) flatten(tree, `${m[2]}.`, DICTS[m[1] as Lang])
}
for (const [path, mod] of Object.entries(enFiles)) add(path, mod.default)

const loading: Partial<Record<Lang, Promise<void>>> = { en: Promise.resolve() }
/** Load a language's strings (once). The app waits for it before showing that language. */
export function loadLang(l: Lang): Promise<void> {
  loading[l] ??= Promise.all(Object.entries(otherFiles)
    .filter(([path]) => path.includes(`/locales/${l}/`))
    .map(([path, load]) => load().then((mod) => add(path, mod.default)))).then(() => undefined)
  return loading[l]!
}
const areas: Record<string, Promise<void>> = {}
/** Load an on-demand area's English strings (once). */
export function loadArea(area: string): Promise<void> {
  const path = `../locales/en/${area}.ts`
  areas[area] ??= enLazy[path] ? enLazy[path]().then((mod) => add(path, mod.default)) : Promise.resolve()
  return areas[area]
}
const areaReady = (area: string) => Object.keys(DICTS.en).some((k) => k.startsWith(`${area}.`))
/** True once the area's English strings are in; the screen shows nothing until then. */
export function useArea(area: string): boolean {
  const [ready, setReady] = useState(() => areaReady(area))
  useEffect(() => {
    if (ready) return
    let live = true
    void loadArea(area).then(() => { if (live) setReady(true) })
    return () => { live = false }
  }, [area, ready])
  return ready
}
// tests read DICTS directly; in the build this branch is dropped
if (import.meta.env.MODE === 'test') await Promise.all([loadLang('hi'), loadLang('mr'), ...Object.keys(enLazy).map((p) => loadArea(p.match(/(\w+)\.ts$/)![1]))])

export type T = (key: string, vars?: Record<string, string | number>) => string

export function translate(lang: Lang, key: string, vars?: Record<string, string | number>): string {
  let s = DICTS[lang][key] ?? DICTS.en[key]
  if (s === undefined) {
    if (import.meta.env.DEV) console.warn(`missing string ${key}`)
    return key
  }
  for (const [k, v] of Object.entries(vars ?? {})) s = s.replaceAll(`{${k}}`, String(v))
  return s
}

interface Ctx { lang: Lang; setLang: (l: Lang) => void; t: T; fmt: Fmt }
const I18nCtx = createContext<Ctx>(null!)

export const initialLang = (): Lang => {
  const q = new URLSearchParams(location.search).get('lang') ?? new URLSearchParams(location.hash.split('?')[1]).get('lang')
  if (q && q in LANGS) return q as Lang
  try {
    const v = localStorage.getItem('galai.lang')
    if (v && v in LANGS) return v as Lang
  } catch { /* storage blocked: English */ }
  return 'en'
}

export function I18nProvider({ children, lang: fixed }: { children: ReactNode; lang?: Lang }) {
  const [lang, setLangState] = useState<Lang>(fixed ?? initialLang)
  useEffect(() => { document.documentElement.lang = lang }, [lang])
  const value = useMemo<Ctx>(() => ({
    lang,
    setLang: (l: Lang) => {
      try { localStorage.setItem('galai.lang', l) } catch { /* ignore */ }
      loadLang(l).then(() => setLangState(l), () => setLangState(l))   // offline and not cached: English fallback
    },
    t: (key, vars) => translate(lang, key, vars),
    fmt: makeFmt(lang, translate(lang, 'common.range')),
  }), [lang])
  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>
}

export const useI18n = () => useContext(I18nCtx)

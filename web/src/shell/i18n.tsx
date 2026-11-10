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
const files = import.meta.glob<{ default: Tree }>('../locales/*/*.ts', { eager: true })

/** Flattened dictionaries: DICTS.en['wizard.title'] = '...' */
export const DICTS: Record<Lang, Record<string, string>> = { en: {}, hi: {}, mr: {} }

function flatten(tree: Tree, prefix: string, out: Record<string, string>) {
  for (const [k, v] of Object.entries(tree)) {
    if (typeof v === 'string') out[`${prefix}${k}`] = v
    else flatten(v, `${prefix}${k}.`, out)
  }
}
for (const [path, mod] of Object.entries(files)) {
  const m = path.match(/locales\/(\w+)\/(\w+)\.ts$/)
  if (!m || !(m[1] in DICTS)) continue
  flatten(mod.default, `${m[2]}.`, DICTS[m[1] as Lang])
}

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

const initial = (): Lang => {
  const q = new URLSearchParams(location.search).get('lang') ?? new URLSearchParams(location.hash.split('?')[1]).get('lang')
  if (q && q in LANGS) return q as Lang
  try {
    const v = localStorage.getItem('galai.lang')
    if (v && v in LANGS) return v as Lang
  } catch { /* storage blocked: English */ }
  return 'en'
}

export function I18nProvider({ children, lang: fixed }: { children: ReactNode; lang?: Lang }) {
  const [lang, setLangState] = useState<Lang>(fixed ?? initial)
  useEffect(() => { document.documentElement.lang = lang }, [lang])
  const value = useMemo<Ctx>(() => ({
    lang,
    setLang: (l: Lang) => {
      setLangState(l)
      try { localStorage.setItem('galai.lang', l) } catch { /* ignore */ }
    },
    t: (key, vars) => translate(lang, key, vars),
    fmt: makeFmt(lang, translate(lang, 'common.range')),
  }), [lang])
  return <I18nCtx.Provider value={value}>{children}</I18nCtx.Provider>
}

export const useI18n = () => useContext(I18nCtx)

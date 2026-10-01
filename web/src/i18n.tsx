import { createContext, useContext, useEffect, useState, type ReactNode } from 'react'
import en, { type Dict } from './locales/en'
import hi from './locales/hi'
import mr from './locales/mr'

export const LANGS = { en: 'English', hi: 'हिन्दी', mr: 'मराठी' } as const
export type Lang = keyof typeof LANGS
const DICTS: Record<Lang, Dict> = { en, hi, mr }

type Section = keyof Dict
type T = <S extends Section>(section: S, key: keyof Dict[S], vars?: Record<string, string | number>) => string

const Ctx = createContext<{ lang: Lang; setLang: (l: Lang) => void; t: T }>(null!)

const load = (): Lang => {
  const q = new URLSearchParams(location.search).get('lang')   // ?lang=mr for shared links
  if (q && q in LANGS) return q as Lang
  try {
    const v = localStorage.getItem('galai.lang')
    if (v && v in LANGS) return v as Lang
  } catch { /* storage blocked: fall back to English */ }
  return 'en'
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(load)
  useEffect(() => {
    document.documentElement.lang = lang
  }, [lang])
  const setLang = (l: Lang) => {
    setLangState(l)
    try { localStorage.setItem('galai.lang', l) } catch { /* ignore */ }
  }
  const t: T = (section, key, vars) => {
    let s = String((DICTS[lang][section] as Record<string, string>)[key as string] ?? (en[section] as Record<string, string>)[key as string])
    for (const [k, v] of Object.entries(vars ?? {})) s = s.replaceAll(`{${k}}`, String(v))
    return s
  }
  return <Ctx.Provider value={{ lang, setLang, t }}>{children}</Ctx.Provider>
}

export const useI18n = () => useContext(Ctx)

// TEMPORARY stand-in for the row 7 shell ('../../shell'): the same names
// (useI18n with t('supervisor.x') and fmt, Page, Card, Button, Marker) so the
// switch is one import line. Delete when the shell commit lands.
import { useI18n as useOld } from '../../i18n'
import en from '../../locales/en/supervisor'
import hi from '../../locales/hi/supervisor'
import mr from '../../locales/mr/supervisor'

const DICTS: Record<string, unknown> = { supervisor: { en, hi, mr } }

function lookup(lang: string, key: string): string | undefined {
  const [ns, ...path] = key.split('.')
  const byLang = DICTS[ns] as Record<string, unknown> | undefined
  for (const l of [lang, 'en']) {
    let v: unknown = byLang?.[l]
    for (const p of path) v = (v as Record<string, unknown> | undefined)?.[p]
    if (typeof v === 'string') return v
  }
  return undefined
}

const nf = (d = 0) => new Intl.NumberFormat('en-IN', { maximumFractionDigits: d, minimumFractionDigits: d })

export const fmt = {
  rs: (v: number) => `Rs ${nf(0).format(Math.round(v))}`,
  rsT: (v: number) => `Rs ${nf(0).format(Math.round(v))}/t`,
  num: (v: number, d = 0) => nf(d).format(v),
  pct: (v: number, d = 1) => `${nf(d).format(v * 100)}%`,
  kwh: (v: number) => `${nf(0).format(v)} kWh`,
  kva: (v: number) => `${nf(0).format(v)} kVA`,
  time: (v: string | number) => (typeof v === 'string' ? v : `${String(Math.floor((v % 96) / 4)).padStart(2, '0')}:${String((v % 4) * 15).padStart(2, '0')}`),
}

export function useI18n() {
  const { lang } = useOld()
  const t = (key: string, vars?: Record<string, string | number>) => {
    let s = lookup(lang, key) ?? key
    for (const [k, v] of Object.entries(vars ?? {})) s = s.replaceAll(`{${k}}`, String(v))
    return s
  }
  return { t, lang, fmt }
}

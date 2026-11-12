// Number formatting only: every number shown comes from the model's outputs
// (results.json, fleet.json, the API), never recomputed here.
import type { Lang } from './i18n'

// Latin digits with Indian grouping in every language: bills, meters and input
// boxes print Latin digits, and mr-IN would switch to Devanagari ones.
const LOCALE: Record<Lang, string> = { en: 'en-IN', hi: 'en-IN', mr: 'en-IN' }

export type Fmt = ReturnType<typeof makeFmt>

/** `span` is the locale's 'common.range' template, e.g. '{lo} to {hi}' (hi: '{lo} से {hi}', mr: '{lo} ते {hi}'). */
export function makeFmt(lang: Lang, span = '{lo} to {hi}') {
  const loc = LOCALE[lang]
  const abs = (v: number, d: number) => Math.abs(v).toLocaleString(loc, { minimumFractionDigits: d, maximumFractionDigits: d })
  /** a true minus (U+2212) when the rounded figure is below zero; never "-0" or "−0" */
  const sign = (v: number, d: number) => (v < 0 && /[1-9]/.test(abs(v, d)) ? '−' : '')
  const n = (v: number, d = 0) => (Number.isFinite(v) ? `${sign(v, d)}${abs(v, d)}` : '-')
  /** money: the minus goes before "Rs" ("−Rs 12.97 L", never "Rs -12.97 L") */
  const money = (v: number, d: number, unit = '') => (Number.isFinite(v) ? `${sign(v, d)}Rs ${abs(v, d)}${unit}` : `Rs -${unit}`)
  const f = {
    num: n,
    /** Rs 12,345; −Rs 12,345 */
    rs: (v: number, d = 0) => money(v, d),
    /** Rs 12,345/t */
    rsT: (v: number) => money(v, 0, '/t'),
    /** Rs 14.6 L (lakh) */
    lakh: (v: number, d = 1) => money(v, d, ' L'),
    /** Rs 42.3 cr (crore) */
    crore: (v: number, d = 1) => money(v, d, ' cr'),
    /** 4.0% */
    pct: (v: number, d = 1) => `${n(v, d)}%`,
    kwh: (v: number, d = 0) => `${n(v, d)} kWh`,
    kwhT: (v: number) => `${n(v)} kWh/t`,
    kva: (v: number) => `${n(v)} kVA`,
    kw: (v: number) => `${n(v)} kW`,
    mw: (v: number, d = 1) => `${n(v, d)} MW`,
    /** tCO2, 2 decimals */
    tco2: (v: number, d = 2) => `${n(v, d)} tCO2`,
    t: (v: number, d = 1) => `${n(v, d)} t`,
    /** a 15-minute slot (0-191, past 96 = next day) or an "HH:MM" string -> "HH:MM" */
    time: (v: number | string) => {
      if (typeof v === 'string') return /^\d{1,2}:\d{2}$/.test(v) ? v.padStart(5, '0') : v
      const s = ((v % 96) + 96) % 96
      return `${String(Math.floor(s / 4)).padStart(2, '0')}:${String((s % 4) * 15).padStart(2, '0')}`
    },
    /** two already formatted ends, joined the locale's way ("07:00 to 23:00"; no dashes) */
    span: (lo: string, hi: string) => span.replace('{lo}', lo).replace('{hi}', hi),
    /** a range of numbers with one formatter: "Rs 6.0 cr to Rs 29.8 cr" */
    range: (lo: number, hi: number, fn: (v: number) => string = (v) => n(v)) => span.replace('{lo}', fn(lo)).replace('{hi}', fn(hi)),
  }
  return f
}

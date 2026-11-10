// Number formatting only: every number shown comes from the model's outputs
// (results.json, fleet.json, the API), never recomputed here.
import type { Lang } from './i18n'

const LOCALE: Record<Lang, string> = { en: 'en-IN', hi: 'hi-IN', mr: 'mr-IN' }

export type Fmt = ReturnType<typeof makeFmt>

export function makeFmt(lang: Lang) {
  const loc = LOCALE[lang]
  const n = (v: number, d = 0) =>
    Number.isFinite(v) ? v.toLocaleString(loc, { minimumFractionDigits: d, maximumFractionDigits: d }) : '-'
  const f = {
    num: n,
    /** Rs 12,345 */
    rs: (v: number, d = 0) => `Rs ${n(v, d)}`,
    /** Rs 12,345/t */
    rsT: (v: number) => `Rs ${n(v)}/t`,
    /** Rs 14.6 L (lakh) */
    lakh: (v: number, d = 1) => `Rs ${n(v, d)} L`,
    /** Rs 42.3 cr (crore) */
    crore: (v: number, d = 1) => `Rs ${n(v, d)} cr`,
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
    /** "a to b" with the same formatter (no dashes) */
    range: (lo: number, hi: number, fn: (v: number) => string = (v) => n(v)) => `${fn(lo)} to ${fn(hi)}`,
  }
  return f
}

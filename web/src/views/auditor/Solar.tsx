// On-site solar (P7, docs/PRODUCT.md): rooftop PV sizes for the model foundry on the
// unit's tariff, with the bill without PV, with PV run the usual way, and with PV and
// Galai's plan. Numbers: results.json `solar` (galai simulate, solar.py); msedcl at
// the top level, the other tariffs under other_tariffs. The view picks rows and
// formats them; it adds nothing up.
import { Fragment } from 'react'
import { Marker, tOr, useApi, useI18n, useLoad, type Fmt, type T } from '../../shell'
import { Box, type FoldAt } from './Fold'
import { tariffKey } from './lib'

type Arrangement = 'btm_zero_export' | 'net_metering'
interface Run { annual_rs: number; grid_kwh_t?: number; kwh_t?: number; tco2_t?: number; pv_mwh: number; self_mwh: number; export_mwh: number; curtailed_mwh: number }
export interface SolarRow {
  kwp: number
  arrangement: Arrangement
  proven: boolean
  fits_roof: boolean
  pv_usual: Run
  pv_blind: Run
  pv_aware: Run
  attribution_lakh: { rooftop_pv: number; galai_increment: number; galai_scheduling: number; galai_melts_into_sun: number; galai_without_pv: number }
  invest: { capex_lakh: number; om_lakh_yr: number; payback_yr: number | null; npv_lakh: number }
}
export interface SolarBlock {
  tariff: string
  site: string
  base: { usual: Run; galai: Run }
  rows: SolarRow[]
  roof: { kwp: number; m2: number }
  recommended_kwp: Partial<Record<Arrangement, number>>
  open_access?: string
}
interface Site { kwh_per_kwp_year: number; share_09_17_pct: number; source: string; database: string }
interface Solar {
  msedcl: SolarBlock
  other_tariffs: Record<string, SolarBlock>
  sites: Record<string, Site>
  assumptions: Record<string, string | [number, string]>
  scope: string
}
interface Results { tariffs: Record<string, { id: string }>; solar?: Solar }

/** The solar block for a unit's tariff, its site and the shared assumptions; null when results.json has none. */
export function useSolar(tariffId?: string | null) {
  const api = useApi()
  const r = useLoad(() => api.results() as Promise<unknown> as Promise<Results>, [api])
  const s = r.data?.solar
  const key = r.data && tariffId ? tariffKey(r.data, tariffId) : undefined
  const block = s && key ? (key === 'msedcl' ? s.msedcl : s.other_tariffs[key]) : undefined
  return { loading: r.loading, error: r.error, block, site: block ? s!.sites[block.site] : undefined, solar: s }
}

/** The row the model recommends for an arrangement: the best ECM net value among the sizes that fit the roof (solar.py). */
export function recommended(b: SolarBlock, arr: Arrangement): SolarRow | undefined {
  const kwp = b.recommended_kwp[arr]
  return b.rows.find((r) => r.arrangement === arr && r.kwp === kwp)
}

/** the plan made with the panels gives the same year as Galai's plan made without them (results.json pv_aware vs pv_blind) */
const samePlan = (r: SolarRow) => Math.abs(r.pv_aware.annual_rs - r.pv_blind.annual_rs) < 1
const lakh = (fmt: Fmt, v: number) => (v < 0 ? `−${fmt.lakh(-v)}` : fmt.lakh(v))
const opt = (v: number | undefined, f: (x: number) => string) => (v == null ? '-' : f(v))

export function SolarCard({ tariffId, fold }: { tariffId: string; fold?: FoldAt }) {
  const { t, fmt } = useI18n()
  const { block: b, site, solar } = useSolar(tariffId)
  if (!b || !solar) return null
  const arrs = [...new Set(b.rows.map((r) => r.arrangement))]
  const rec = recommended(b, 'btm_zero_export')
  const recText = rec && t(samePlan(rec) ? 'auditor.solar.recSame' : 'auditor.solar.rec', {
    kwp: fmt.num(rec.kwp), pv: lakh(fmt, rec.attribution_lakh.rooftop_pv), galai: lakh(fmt, rec.attribution_lakh.galai_increment), sun: lakh(fmt, rec.attribution_lakh.galai_melts_into_sun),
    payback: rec.invest.payback_yr == null ? t('auditor.solar.noPayback') : t('auditor.solar.years', { v: fmt.num(rec.invest.payback_yr, 1) }),
  })
  return (
    <Box fold={fold} title={t('auditor.solar.title')} prov="model" line={recText}>
      <p className="r9-sub">{t('auditor.archetypeNote')}</p>
      {site && <p>{t('auditor.solar.site', { site: b.site.charAt(0).toUpperCase() + b.site.slice(1), y: fmt.num(site.kwh_per_kwp_year), share: fmt.pct(site.share_09_17_pct, 0) })}</p>}
      <p>{t('auditor.solar.roof', { kwp: fmt.num(b.roof.kwp), m2: fmt.num(b.roof.m2) })}</p>
      {recText && !fold && <p className="r9-action">{recText}</p>}
      {arrs.map((arr) => (
        <Fragment key={arr}>
          <h3 className="g-h3 r9-subhead">{t(`auditor.solar.arr.${arr}`)}</h3>
          <div className="r9-scroll" tabIndex={0}>
            <table>
              <thead>
                <tr>
                  <th className="r">kWp</th>
                  <th className="r">{t('auditor.solar.colPv')}</th>
                  <th className="r">{t('auditor.solar.colGalai')}</th>
                  <th className="r">{t('auditor.solar.colCapex')}</th>
                  <th className="r">{t('auditor.solar.colPayback')}</th>
                  <th className="r">{t('auditor.solar.colNpv')}</th>
                  <th className="r">{t('auditor.solar.colGridKwhT')}</th>
                  <th className="r">{t('auditor.solar.colTco2T')}</th>
                </tr>
              </thead>
              <tbody>
                {b.rows.filter((r) => r.arrangement === arr).map((r) => (
                  <tr key={r.kwp} className={r.kwp === b.recommended_kwp[arr] ? 'r9-rec' : undefined}>
                    <td className="r">{fmt.num(r.kwp)}{!r.fits_roof && <><br /><span className="r9-tag warn">{t('auditor.solar.noFit')}</span></>}</td>
                    <td className="r">{lakh(fmt, r.attribution_lakh.rooftop_pv)}</td>
                    <td className="r">{lakh(fmt, r.attribution_lakh.galai_increment)}</td>
                    <td className="r">{fmt.lakh(r.invest.capex_lakh)}</td>
                    <td className="r">{r.invest.payback_yr == null ? '-' : fmt.num(r.invest.payback_yr, 1)}</td>
                    <td className="r">{lakh(fmt, r.invest.npv_lakh)}</td>
                    <td className="r">{opt(r.pv_aware.grid_kwh_t, (v) => fmt.num(v))}</td>
                    <td className="r">{opt(r.pv_aware.tco2_t, (v) => fmt.num(v, 3))}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Fragment>
      ))}
      <p className="r9-muted">{t('auditor.solar.tableNote')}</p>
      {rec && (
        <p className="r9-muted">{t('auditor.solar.split', {
          kwp: fmt.num(rec.kwp), sched: lakh(fmt, rec.attribution_lakh.galai_scheduling), sun: lakh(fmt, rec.attribution_lakh.galai_melts_into_sun),
          without: lakh(fmt, rec.attribution_lakh.galai_without_pv),
        })}</p>
      )}
      <details className="g-details">
        <summary>{t('auditor.solar.sources')}</summary>
        {site && <p className="r9-src">{t('auditor.solar.pvgis', { db: site.database })} <span className="r9-break">{site.source}</span></p>}
        {b.open_access && <p className="r9-src">{t('auditor.solar.openAccess', { text: b.open_access })}</p>}
        <dl className="r9-kv">
          {Object.entries(solar.assumptions).map(([k, v]) => (
            <Fragment key={k}><dt title={k}>{tOr(t, `auditor.solar.assume.${k}`, k)}</dt><dd className="r9-src">{Array.isArray(v) ? `${fmt.num(v[0], v[0] < 1 ? 2 : 0)}: ${v[1]}` : v}</dd></Fragment>
          ))}
        </dl>
        <p className="r9-src">{solar.scope}</p>
      </details>
    </Box>
  )
}

/** The owner's card: one line on the roof system that fits, for the model foundry on this tariff. */
export function OwnerSolarLine({ tariffId }: { tariffId?: string | null }) {
  const { t, fmt } = useI18n()
  const { block: b } = useSolar(tariffId)
  const rec = b ? recommended(b, 'btm_zero_export') : undefined
  if (!b || !rec) return null
  return <p className="r9-owner-heats">{ownerSolarText(t, fmt, b, rec)} <Marker kind="model" /></p>
}

function ownerSolarText(t: T, fmt: Fmt, b: SolarBlock, r: SolarRow): string {
  const before = b.base.galai.grid_kwh_t, after = r.pv_aware.grid_kwh_t
  return [
    t(samePlan(r) ? 'owner.solar.lineSame' : 'owner.solar.line', {
      kwp: fmt.num(r.kwp), pv: lakh(fmt, r.attribution_lakh.rooftop_pv), galai: lakh(fmt, r.attribution_lakh.galai_increment), sun: lakh(fmt, r.attribution_lakh.galai_melts_into_sun),
      payback: r.invest.payback_yr == null ? t('auditor.solar.noPayback') : t('auditor.solar.years', { v: fmt.num(r.invest.payback_yr, 1) }),
    }),
    before != null && after != null ? t('owner.solar.grid', { before: fmt.num(before), after: fmt.num(after) }) : '',
  ].filter(Boolean).join(' ')
}

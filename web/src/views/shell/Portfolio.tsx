// The list of units: Rs/t from the latest bill, melt capacity used, calibration, the synthetic
// flag, and for a fleet unit the whole bill Galai saves (the owner card's own figure and reading).
// A table on a desktop, cards on a phone; the low-confidence note is said once, above the list.
import type { UnitSummary } from '../../shell/api/types'
import { useLoad } from '../../shell/data'
import { useI18n, type T } from '../../shell/i18n'
import { shortName, tOr, unitName } from '../../shell/names'
import { ROUTES, type ViewProps } from '../../shell/router'
import { useApi, useSession } from '../../shell/session'
import { Empty, ErrorBox, LinkButton, Loading, Marker, Page } from '../../shell/ui'
import type { Fmt } from '../../shell/fmt'
import type { Fleet } from '../auditor/lib'
import { StartHere } from '../tour/StartHere'
import './portfolio.css'

/** Where a unit opens: the role's own screen if that area is built, else the unit page. */
export function unitHref(id: number | string, role: string): string {
  const want = role === 'owner' ? '/u/:unit/card' : '/u/:unit/workbench'
  return ROUTES.some((r) => r.path === want) ? want.replace(':unit', String(id)) : `/u/${id}`
}

export function Portfolio(_p: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const { session, role } = useSession()
  const units = useLoad<UnitSummary[]>(() => api.units.list(), [api])
  // the fleet's benefit per unit: the figure the owner card leads with (fleet units only)
  const fleet = useLoad(() => api.fleet() as Promise<unknown> as Promise<Fleet>, [api])
  const mine = (units.data ?? []).filter((u) => role !== 'owner' || u.owner_id === session?.user.id || !u.synthetic)
  const benefitOf = (u: UnitSummary) => (u.fleet_key ? fleet.data?.units?.[u.fleet_key]?.benefit : undefined)
  const anyLow = mine.some((u) => u.calibration_confidence === 'low')
  const anySaved = mine.some((u) => benefitOf(u))
  // the reading the saved figure is (rule 7): the fleet's own, from its `savings` reason
  const reading = mine.map((u) => benefitOf(u)?.reasons.find((r) => r.code === 'savings')).find(Boolean)
  const saved = (u: UnitSummary) => {
    const b = benefitOf(u)
    return b ? spct(b.bill_saving_pct, fmt) : '-'
  }
  // "synthetic" said once, beside the count, when every listed unit is; per unit when the list is mixed
  const allSynthetic = mine.length > 0 && mine.every((u) => u.synthetic)
  const chip = (u: UnitSummary) => !allSynthetic && u.synthetic
  // the saved figures side by side: a bar scaled to the largest in the list (a position only, no figure worked out)
  const top = Math.max(0, ...mine.map((u) => benefitOf(u)?.bill_saving_pct ?? 0))
  const bar = (u: UnitSummary) => {
    const v = benefitOf(u)?.bill_saving_pct ?? 0
    return top > 0 && v > 0 ? <span className="pf-bar" aria-hidden="true"><span style={{ width: `${(v / top) * 100}%` }} /></span> : null
  }

  return (
    <Page title={t('portfolio.title')} sub={<>{t('portfolio.sub', { n: mine.length })}{allSynthetic && <> <Marker kind="synthetic" /></>}</>}
      actions={<LinkButton href="/units/new">{t('portfolio.onboard')}</LinkButton>}>
      <StartHere />
      {units.loading && <Loading />}
      {units.error && <ErrorBox error={units.error} onRetry={units.reload} />}
      {units.data && mine.length === 0 && <Empty>{t('portfolio.empty')}</Empty>}
      {anyLow && <p className="g-tiny g-low-why">{t('portfolio.lowWhy')}</p>}

      {mine.length > 0 && (
        <div className="pf-table-wrap">
          <table className="pf-table">
            <thead>
              <tr>
                <th scope="col">{t('portfolio.colUnit')}</th>
                {anySaved && <th scope="col" className="r">{t('auditor.benefit.headline')}</th>}
                <th scope="col" className="r">{t('portfolio.rsT')}</th>
                <th scope="col" className="r">{t('portfolio.util')}</th>
                <th scope="col">{t('portfolio.status')}</th>
              </tr>
            </thead>
            <tbody>
              {mine.map((u) => (
                <tr key={u.id} className="pf-row">
                  <th scope="row">
                    <a href={`#${unitHref(u.id, role)}`}>{shortName(unitName(t, u.fleet_key, u.name))}</a>
                    {chip(u) && <> <Marker kind="synthetic" /></>}
                    <div className="g-tiny">{tOr(t, `wizard.cluster.${u.cluster}`, u.cluster ?? '')} · {u.furnaces} · {fmt.num(u.good_t_month)} {t('wizard.output.tPerMonth')}</div>
                  </th>
                  {anySaved && <td className="r pf-saved">{bar(u)}{saved(u)}</td>}
                  <td className="r">{u.rs_t != null ? fmt.rsT(u.rs_t) : '-'}</td>
                  <td className="r">{u.melt_utilisation_pct != null ? fmt.pct(u.melt_utilisation_pct, 0) : '-'}</td>
                  <td><Status u={u} t={t} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      <ul className="g-units pf-cards">
        {mine.map((u) => (
          <li key={u.id}>
            <a className="g-unit-card" href={`#${unitHref(u.id, role)}`}>
              <div className="g-unit-head">
                <b>{shortName(unitName(t, u.fleet_key, u.name))}</b>
                {chip(u) && <Marker kind="synthetic" />}
              </div>
              <div className="g-tiny">{tOr(t, `wizard.cluster.${u.cluster}`, u.cluster ?? '')} · {u.furnaces} · {fmt.num(u.good_t_month)} {t('wizard.output.tPerMonth')}</div>
              <dl className="g-unit-nums">
                {benefitOf(u) && <div><dt>{t('auditor.benefit.headline')}</dt><dd className="pf-saved">{saved(u)}</dd></div>}
                <div><dt>{t('portfolio.rsT')}</dt><dd>{u.rs_t != null ? fmt.rsT(u.rs_t) : '-'}</dd></div>
                <div><dt>{t('portfolio.util')}</dt><dd>{u.melt_utilisation_pct != null ? fmt.pct(u.melt_utilisation_pct, 0) : '-'}</dd></div>
                <div><dt>{t('portfolio.status')}</dt><dd><Status u={u} t={t} /></dd></div>
              </dl>
            </a>
          </li>
        ))}
      </ul>

      {anySaved && reading && fleet.data?.n_days && (
        <p className="g-help">{t('portfolio.savedNote', { when: t(`auditor.benefit.when.${reading.params.reading}`), n: fmt.num(fleet.data?.n_days ?? 0) })}</p>
      )}
      <p className="g-help">{t('portfolio.note')}</p>
    </Page>
  )
}

function Status({ u, t }: { u: UnitSummary; t: T }) {
  return (
    <>
      {t(`portfolio.st.${u.status.replace(/\s+/g, '_')}`)}
      {u.calibration_confidence && <> · <span className={`g-conf pf-conf-${u.calibration_confidence}`}>{t(`unit.conf.${u.calibration_confidence}`)}</span></>}
    </>
  )
}

/** A saving that can be negative: "−0.7%", never "-0.7%". */
const spct = (v: number, fmt: Fmt) => (v < 0 ? `−${fmt.pct(-v)}` : fmt.pct(v))

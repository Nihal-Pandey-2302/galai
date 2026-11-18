// The auditor's (or owner's) list of units: Rs/t from the latest bill, melt
// capacity used, calibration, and the synthetic flag. Cards at phone width.
import type { UnitSummary } from '../../shell/api/types'
import { useLoad } from '../../shell/data'
import { useI18n } from '../../shell/i18n'
import { unitName } from '../../shell/names'
import { ROUTES, type ViewProps } from '../../shell/router'
import { useApi, useSession } from '../../shell/session'
import { Empty, ErrorBox, LinkButton, Loading, Marker, Page } from '../../shell/ui'
import { StartHere } from '../tour/StartHere'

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
  const mine = (units.data ?? []).filter((u) => role !== 'owner' || u.owner_id === session?.user.id || !u.synthetic)

  return (
    <Page title={t('portfolio.title')} sub={t('portfolio.sub', { n: mine.length })}
      actions={<LinkButton href="/units/new">{t('portfolio.onboard')}</LinkButton>}>
      <StartHere />
      {units.loading && <Loading />}
      {units.error && <ErrorBox error={units.error} onRetry={units.reload} />}
      {units.data && mine.length === 0 && <Empty>{t('portfolio.empty')}</Empty>}
      <ul className="g-units">
        {mine.map((u) => (
          <li key={u.id}>
            <a className="g-unit-card" href={`#${unitHref(u.id, role)}`}>
              <div className="g-unit-head">
                <b>{unitName(t, u.fleet_key, u.name)}</b>
                {u.synthetic && <Marker kind="synthetic" />}
              </div>
              <div className="g-tiny">{u.cluster} · {u.furnaces} · {fmt.num(u.good_t_month)} {t('wizard.output.tPerMonth')}</div>
              <dl className="g-unit-nums">
                <div><dt>{t('portfolio.rsT')}</dt><dd>{u.rs_t != null ? fmt.rsT(u.rs_t) : '-'}</dd></div>
                <div><dt>{t('portfolio.util')}</dt><dd>{u.melt_utilisation_pct != null ? fmt.pct(u.melt_utilisation_pct, 0) : '-'}</dd></div>
                <div><dt>{t('portfolio.status')}</dt><dd>
                  {t(`portfolio.st.${u.status.replace(/\s+/g, '_')}`)}
                  {u.calibration_confidence && <> · <span className={`g-conf g-conf-${u.calibration_confidence}`}>{t(`unit.conf.${u.calibration_confidence}`)}</span></>}
                </dd></div>
              </dl>
              {u.calibration_confidence === 'low' && <p className="g-tiny g-low-why">{t('portfolio.lowWhy')}</p>}
            </a>
          </li>
        ))}
      </ul>
      <p className="g-help">{t('portfolio.note')}</p>
    </Page>
  )
}

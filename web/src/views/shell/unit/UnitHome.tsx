// A unit's page: what the model knows (and where from), its bills, and the
// calibration. Rows 8 and 9 add their screens as the unit's tabs.
import { useState } from 'react'
import type { BillOut, Calibration } from '../../../shell/api/types'
import { useLoad, useUnit } from '../../../shell/data'
import { useI18n } from '../../../shell/i18n'
import { clusterName, shortName, unitName } from '../../../shell/names'
import type { ViewProps } from '../../../shell/router'
import { useApi } from '../../../shell/session'
import { Button, Empty, ErrorBox, KCard, LinkButton, Loading, Page, ProvChip, StatTile, Tiles } from '../../../shell/ui'
import './setup.css'
import { CalibrationCard, ProvenanceList } from './parts'
import { asReconcile, ReconcileCheck } from '../bills/Reconcile'

export function UnitHome({ params }: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const unit = useUnit(params.unit)
  const bills = useLoad<BillOut[]>(() => api.units.bills.list(params.unit), [api, params.unit])
  const saved = useLoad<Calibration | null>(() => api.units.calibration(params.unit).catch(() => null), [api, params.unit])
  const [cal, setCal] = useState<Calibration | null>(null)
  const [calErr, setCalErr] = useState<unknown>(null)
  const [busy, setBusy] = useState(false)

  if (unit.loading) return <Loading />
  if (unit.error || !unit.data) return <ErrorBox error={unit.error} onRetry={unit.reload} />
  const u = unit.data
  const shown = cal ?? saved.data
  const calibrate = async () => {
    setBusy(true)
    setCalErr(null)
    try { setCal(await api.units.calibrate(u.id)) } catch (e) { setCalErr(e) } finally { setBusy(false) }
  }
  const share = u.share_token ? `${location.origin}${location.pathname}#/s/${u.share_token}` : null

  const list = bills.data ?? []
  // "synthetic" once, in the title, when every bill is; per row only in a mixed list
  const allSynthetic = list.length > 0 && list.every((b) => b.synthetic)
  const last = [...list].reverse().find((b) => asReconcile(b.reconcile))
  const rec = last && asReconcile(last.reconcile)
  const calibrateButton = list.length > 0
    ? <div className="g-wizard-nav"><Button onClick={calibrate} disabled={busy}>{busy ? t('unit.calibrating') : t('unit.calibrate')}</Button></div>
    : null

  return (
    <Page
      title={shortName(unitName(t, u.fleet_key, u.name))}
      sub={<>{`${clusterName(t, u.cluster)} · ${u.furnaces} · ${u.tariff_id} · ${fmt.num(u.good_t_month)} ${t('wizard.output.tPerMonth')}`} {u.synthetic && <ProvChip kind="synthetic" />}</>}
      actions={<LinkButton href={`/u/${u.id}/bills/new`} variant="quiet">{t('unit.addBill')}</LinkButton>}
    >
      <Tiles>
        <StatTile label={t('unit.tonnage')} value={`${fmt.num(u.good_t_month)} ${t('wizard.output.tPerMonth')}`} />
        {u.rs_t != null && <StatTile label={t('unit.rsT')} value={fmt.rsT(u.rs_t)} note={t('unit.rsTNote')} chip={u.synthetic ? undefined : <ProvChip kind="measured" />} />}
        {u.kwh_t != null && <StatTile label={t('unit.kwhT')} value={fmt.kwhT(u.kwh_t)} chip={u.synthetic ? undefined : <ProvChip kind="measured" />} />}
        {u.melt_utilisation_pct != null && <StatTile label={t('unit.util')} value={fmt.pct(u.melt_utilisation_pct, 0)} note={t('unit.utilNote')} chip={<ProvChip kind="model" />} />}
      </Tiles>

      {share && (
        <KCard title={t('unit.share')}>
          <p className="g-help">{t('unit.shareHelp')}</p>
          <p className="st-actions">
            <LinkButton href={`/s/${u.share_token}`}>{t('unit.shareOpen')}</LinkButton>
            <a className="g-btn g-btn-quiet" href={`https://wa.me/?text=${encodeURIComponent(`${t('unit.shareText', { name: unitName(t, u.fleet_key, u.name) })} ${share}`)}`} target="_blank" rel="noreferrer">
              {t('unit.shareWhatsapp')}
            </a>
          </p>
          <p className="g-share"><a href={share}>{share}</a></p>
        </KCard>
      )}

      {shown ? <CalibrationCard cal={shown} folded actions={calibrateButton} /> : (
        <KCard title={t('unit.calibration')}>
          <p>{list.length === 1 ? t('unit.calibrateReady1') : list.length ? t('unit.calibrateReady', { n: list.length }) : t('unit.calibrateNeedsBill')}</p>
          {calibrateButton}
        </KCard>
      )}
      {calErr !== null && <ErrorBox error={calErr} />}

      <KCard title={t('unit.bills')} chips={allSynthetic ? <ProvChip kind="synthetic" /> : undefined}>
        {bills.loading && <Loading />}
        {bills.error && <ErrorBox error={bills.error} />}
        {bills.data && list.length === 0 && <Empty>{t('unit.noBills')}</Empty>}
        {rec ? <><p className="g-help">{t('bill.rec.latest', { month: last!.month })}</p><ReconcileCheck reconcile={rec} /></> : null}
        {list.length > 0 && (
          <div className="g-scroll" tabIndex={0}>
            <table className="g-table">
              <thead><tr><th>{t('bill.month')}</th><th className="r">kWh</th><th className="r">{t('unit.billTotal')}</th><th className="r">{t('unit.rsT')}</th><th><span className="g-sr">{t('unit.billCheck')}</span></th></tr></thead>
              <tbody>
                {[...list].reverse().map((b) => {
                  const r = b.record
                  const total = r.charges?.total
                  return (
                    <tr key={b.id}>
                      <th scope="row">{b.month}</th>
                      <td className="r">{fmt.num(r.kwh)}</td>
                      <td className="r">{total != null ? fmt.rs(total) : '-'}</td>
                      <td className="r">{total != null && r.tonnage ? fmt.num(total / r.tonnage) : '-'}</td>
                      <td>{b.synthetic ? (allSynthetic ? null : <ProvChip kind="synthetic" />) : <span className="g-tiny">{t(`unit.source.${b.source}`)}</span>}
                        {asReconcile(b.reconcile) && <> <ReconcileCheck reconcile={asReconcile(b.reconcile)!} compact /></>}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </KCard>

      <KCard title={t('unit.whereFrom')}><ProvenanceList provenance={u.provenance as Record<string, string>} synthetic={u.synthetic} /></KCard>
    </Page>
  )
}

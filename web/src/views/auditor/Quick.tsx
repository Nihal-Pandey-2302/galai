// The audit while the full one is still being worked out (GET /units/{id}/audit with
// status 'computing'), or where the server has no full audit ('quick'): the
// evaluator's figures for the unit's usual day, said to be just that.
import { Card, Marker, type Fmt, type T } from '../../shell'
import type { Audit } from './lib'

interface QuickBench { kwh_t?: number; rs_t?: number; melt_utilisation_pct?: number; sec_range_kwh_t?: [number, number]; sec_source?: string }

export function QuickAudit({ a, t, fmt }: { a: Audit; t: T; fmt: Fmt }) {
  const b = (a.benchmark ?? {}) as unknown as QuickBench
  return (
    <Card title={a.status === 'computing' ? t('auditor.computingTitle') : t('auditor.quickTitle')}>
      <p role="status">{a.status === 'computing' ? t('auditor.computingLead') : t('auditor.quickLead')}</p>
      <div className="r9-tiles">
        {b.kwh_t != null && (
          <div className="r9-tile"><div className="k">{t('auditor.kwhT')} <Marker kind="model" /></div><div className="v">{fmt.num(b.kwh_t)}</div>
            {b.sec_range_kwh_t && <div className="s">{t('auditor.norm', { lo: fmt.num(b.sec_range_kwh_t[0]), hi: fmt.num(b.sec_range_kwh_t[1]) })}</div>}</div>
        )}
        {b.rs_t != null && (
          <div className="r9-tile"><div className="k">{t('auditor.quickRsT')} <Marker kind="model" /></div><div className="v">{fmt.rsT(b.rs_t)}</div></div>
        )}
        {b.melt_utilisation_pct != null && (
          <div className="r9-tile"><div className="k">{t('auditor.util')} <Marker kind="model" /></div><div className="v">{fmt.pct(b.melt_utilisation_pct, 0)}</div></div>
        )}
      </div>
      {b.sec_source && <p className="r9-src">{b.sec_source}</p>}
    </Card>
  )
}

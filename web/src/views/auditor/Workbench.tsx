import { Fragment, type MouseEvent } from 'react'
import { Drawer, ErrorBox, Loading, Marker, Page, PageHeader, ProvChip, SectionIndex, StateChip, tOr, unitName, useI18n, type Fmt, type T, type ViewProps } from '../../shell'
import { RangeRows, TableView } from './charts'
import { BenefitCard } from './Benefit'
import { ecmKey, useAuditData } from './data'
import { signed, yrs, type Audit, type FleetUnit } from './lib'
import { lidsOf, MeasuredHeats } from './Heats'
import { QuickAudit } from './Quick'
import { SolarCard } from './Solar'
import { ContractDemandCard } from './ContractDemand'
import { ApfcCard } from './Apfc'
import { Box, type FoldAt } from './Fold'
import { Found } from './Found'
import './row9.css'

export function WorkbenchView({ params, navigate }: ViewProps) {
  const { t, fmt } = useI18n()
  const d = useAuditData(params.unit)
  if (d.error) return <ErrorBox error={d.error} onRetry={d.audit.reload} />
  if (d.loading) return <Loading />
  const a = d.audit.data!
  const u = d.unit.data
  const go = (p: string) => (e: MouseEvent) => { e.preventDefault(); navigate(p) }
  if (a.status === 'computing' || a.status === 'quick') {     // views.json audits carry no status: they are full
    return <Page title={t('auditor.title')} sub={<>{u?.name} {a.synthetic && <Marker kind="synthetic" />}</>}><QuickAudit a={a} t={t} fmt={fmt} /></Page>
  }
  // Cards fold to the conclusion each one already writes; "What we found" is the summary, and the benchmark and
  // the bill flags start open.
  const items = [
    { id: 'found', label: t('auditor.found.index') },
    ...(d.f?.benefit ? [{ id: 'benefit', label: t('auditor.benefit.title') }] : []),
    { id: 'bench', label: t('auditor.benchTitle') },
    { id: 'flags', label: t('auditor.flagsTitle'), note: fmt.num(a.flags.filter((x) => x.applies).length) },
    ...(a.contract_demand ? [{ id: 'cd', label: t('auditor.cdCard.title') }] : []),
    { id: 'heats', label: t('auditor.heats.title') },
    { id: 'ecm', label: t('auditor.ecmTitle') },
    ...(a.apfc ? [{ id: 'apfc', label: t('auditor.apfcCard.title') }] : []),
    { id: 'solar', label: t('auditor.solar.title') },
    ...(d.f ? [{ id: 'dist', label: t('auditor.distTitle') }, { id: 'cal', label: t('auditor.calTitle') }] : []),
    { id: 'sources', label: t('auditor.sourcesTitle') },
  ]
  return (
    <section className="g-page r9 r9-wide">
      <PageHeader title={t('auditor.title')}
        sub={<>{u ? unitName(t, u.fleet_key, u.name) : a.unit} · {u?.cluster ?? d.f?.cluster} · {a.tariff_id}</>}
        chips={a.synthetic && <ProvChip kind="synthetic" />}
        actions={<nav className="r9-links">
          <a href={`#/u/${params.unit}/whatif`} onClick={go(`/u/${params.unit}/whatif`)}>{t('auditor.toWhatif')}</a>
          <a href={`#/u/${params.unit}/dpr`} onClick={go(`/u/${params.unit}/dpr`)}>{t('auditor.toDpr')}</a>
          <a href={`#/u/${params.unit}/card`} onClick={go(`/u/${params.unit}/card`)}>{t('auditor.toCard')}</a>
          <a href={`#/u/${params.unit}/mv`} onClick={go(`/u/${params.unit}/mv`)}>{t('app.nav.mv')}</a>
        </nav>} />
      <SectionIndex items={items}>
        <Found a={a} t={t} fmt={fmt} id="found" />
        {d.f?.benefit && <BenefitCard b={d.f.benefit} t={t} fmt={fmt} nodeLimit={d.fleet.data?.replan_node_limit} fold={{ id: 'benefit' }} />}
        <Benchmark a={a} t={t} fmt={fmt} fold={{ id: 'bench', open: true }} />
        <Flags a={a} t={t} fmt={fmt} fold={{ id: 'flags', open: true }} />
        {a.contract_demand && <ContractDemandCard cd={a.contract_demand} synthetic={a.synthetic} t={t} fmt={fmt} fold={{ id: 'cd' }} />}
        <MeasuredHeats unit={params.unit} lids={lidsOf(u?.profile)} fold={{ id: 'heats' }} />
        <Retrofits a={a} t={t} fmt={fmt} fold={{ id: 'ecm' }} />
        {a.apfc && <ApfcCard p={a.apfc} synthetic={a.synthetic} adeetiePct={a.package.adeetie_energy_pct} t={t} fmt={fmt} fold={{ id: 'apfc' }} />}
        <SolarCard tariffId={a.tariff_id} fold={{ id: 'solar' }} />
        {d.f && <Disturbed f={d.f} t={t} fmt={fmt} nodeLimit={d.fleet.data?.replan_node_limit} fold={{ id: 'dist' }} />}
        {d.f && <Calibration f={d.f} t={t} fmt={fmt} fold={{ id: 'cal' }} />}
        <div id="sources" className="r9-sources">
          <Drawer title={t('auditor.sourcesTitle')}>
            <dl className="r9-kv">{Object.entries(a.sources).map(([k, s]) => <Fragment key={k}><dt title={k}>{tOr(t, `auditor.srcName.${k}`, k)}</dt><dd className="r9-src">{s}</dd></Fragment>)}</dl>
          </Drawer>
        </div>
      </SectionIndex>
    </section>
  )
}

type P = { a: Audit; t: T; fmt: Fmt; fold?: FoldAt }

export function Benchmark({ a, t, fmt, fold }: P) {
  const b = a.benchmark
  const m = b.melt_kwh_per_t_liquid
  return (
    <Box fold={fold} title={t('auditor.benchTitle')} prov={a.synthetic ? 'synthetic' : 'measured'}
      line={<>{t('auditor.kwhT')} <b>{fmt.num(b.kwh_per_good_t.unit)}</b>, {t('auditor.norm', { lo: fmt.num(b.kwh_per_good_t.low), hi: fmt.num(b.kwh_per_good_t.high) })}</>}>
      <div className="r9-tiles">
        <div className="r9-tile"><div className="k">{t('auditor.kwhT')}</div><div className="v">{fmt.num(b.kwh_per_good_t.unit)}</div>
          <div className="s">{t('auditor.norm', { lo: fmt.num(b.kwh_per_good_t.low), hi: fmt.num(b.kwh_per_good_t.high) })}</div></div>
        <div className="r9-tile"><div className="k">{t('auditor.meltT')}</div><div className="v">{m.unit == null ? '·' : fmt.num(m.unit)}</div>
          <div className="s">{m.unit_range[0] != null && m.unit_range[1] != null && t('auditor.fitRange', { lo: fmt.num(m.unit_range[0]), hi: fmt.num(m.unit_range[1]) })}{' '}
            {t('auditor.norm', { lo: fmt.num(m.low), hi: fmt.num(m.high) })}</div></div>
        <div className="r9-tile"><div className="k">{t('auditor.rsT')}</div><div className="v">{fmt.rs(b.rs_per_good_t.unit)}</div>
          <div className="s">{t('auditor.fromBills', { n: b.months })}</div></div>
        <div className="r9-tile"><div className="k">{t('auditor.util')} <Marker kind="model" /></div><div className="v">{fmt.pct(a.utilisation.melt_utilisation_pct, 0)}</div>
          <div className="s">{t('auditor.utilDef')}</div></div>
      </div>
      <p className="r9-src">{b.kwh_per_good_t.source}; {m.source}</p>
    </Box>
  )
}

export function Flags({ a, t, fmt, fold }: P) {
  const on = a.flags.filter((x) => x.applies).length
  return (
    <Box fold={fold} title={t('auditor.flagsTitle')}
      line={t('auditor.flagsLine', { on: fmt.num(on), off: fmt.num(a.flags.length - on) })}
      state={on > 0 && <StateChip tone="warn">{t('auditor.applies')}</StateChip>}>
      {a.flags.map((fl) => {
        const ev: Record<string, string | number> = Object.fromEntries(Object.entries(fl.evidence).map(([k, v]) =>
          [k, typeof v === 'number' ? (k.startsWith('rs_') ? fmt.rs(v) : fmt.num(v, k.startsWith('pf') || k === 'target' ? 3 : k === 'headroom_pct' || k === 'payback_yr' ? 1 : 0)) : Array.isArray(v) ? v.join(', ') : String(v ?? '')]))
        // a tariff with no zone exclusion or no LF incentive gets its own wording
        const none = (fl.code === 'zone_a_demand' && !(fl.evidence.excluded_zones as string[]).length)
          || (fl.code === 'load_factor' && fl.evidence.incentive_from_pct == null)
          || (fl.code === 'contract_demand_revision' && !Object.keys(fl.evidence).length)
        // a flag with several wordings names its variant (contract demand: lower, raise_saves, raise_free, raise_costs,
        // lowest, no_gain)
        const variant = typeof fl.evidence.variant === 'string' ? `_${fl.evidence.variant}` : ''
        const which = fl.applies ? `on${variant}` : none ? 'none' : `off${variant}`
        // on the workbench a flag is a plain row: its state, its title, its one line
        if (fold) return (
          <div key={fl.code} className="r9-frow">
            <StateChip tone={fl.applies ? 'warn' : 'ok'}>{t(fl.applies ? 'auditor.applies' : 'auditor.clear')}</StateChip>
            <b>{t(`auditor.flag.${fl.code}.title`)}</b>
            <span>{t(`auditor.flag.${fl.code}.${which}`, ev)}</span>
          </div>
        )
        return (
          <div key={fl.code} className={`r9-flag ${fl.applies ? 'on' : 'off'}`}>
            <span className="ic" aria-hidden>{fl.applies ? '!' : '✓'}</span>
            <div>
              <b>{t(`auditor.flag.${fl.code}.title`)}</b>{' '}
              <span className={`r9-tag ${fl.applies ? 'warn' : ''}`}>{t(fl.applies ? 'auditor.applies' : 'auditor.clear')}</span>
              <div className="r9-sub">{t(`auditor.flag.${fl.code}.${which}`, ev)}</div>
            </div>
          </div>
        )
      })}
    </Box>
  )
}

export function Retrofits({ a, t, fmt, print, fold }: P & { print?: boolean }) {
  const r = (x: [number, number] | null | undefined, d = 1) => (x ? fmt.range(x[0], x[1], (v) => fmt.num(v, d)) : '·')
  const p = a.package
  return (
    <Box fold={fold} title={t('auditor.ecmTitle')} prov="model"
      line={t(p.passes_adeetie_energy_test ? 'auditor.adeetiePass' : 'auditor.adeetieFail', { cut: fmt.pct(p.kwh_t_cut_pct), need: fmt.num(p.adeetie_energy_pct) })}>
      <p className="r9-sub">{t('auditor.ecmSub')}</p>
      {a.ecm_basis && (
        <p className="r9-sub">{t(`auditor.ecmBasis.${a.ecm_basis.code}`, {
          gap: fmt.num(Math.abs(a.ecm_basis.measured_above_nominal_pct ?? 0), 1) })}</p>
      )}
      <div className="r9-scroll" tabIndex={0}>
        <table>
          <thead><tr>
            <th>{t('auditor.colMeasure')}</th><th className="r">{t('auditor.colCapex')}</th><th className="r">{t('auditor.colSaving')}</th>
            <th className="r">{t('auditor.colPayback')}</th><th className="r">{t('auditor.colKwh')}</th>
          </tr></thead>
          <tbody>
            <tr>
              <td>{t('auditor.schedRow')}{!a.scheduler.proven_optimal && <> <span className="r9-tag warn">{t('auditor.unproven')}</span></>}</td>
              <td className="r">{fmt.lakh(0, 0)}</td>
              <td className="r">{fmt.lakh(a.scheduler.saving_lakh_yr)}</td>
              <td className="r">{t('auditor.now')}</td>
              <td className="r">·</td>
            </tr>
            {a.ecm.map((e) => (
              <Fragment key={e.name}>
              <tr>
                <td>{t(`auditor.ecm.${ecmKey(e.name)}`)}{!e.proven_optimal && <> <span className="r9-tag warn">{t('auditor.unproven')}</span></>}</td>
                <td className="r">{fmt.lakh(e.capex_lakh)}<div className="r9-muted">{r(e.capex_lakh_range)}</div></td>
                <td className="r">{fmt.lakh(e.saving_lakh_yr)}<div className="r9-muted">{r(e.saving_lakh_yr_range)}</div></td>
                <td className="r">{t('auditor.yrs', { v: yrs(fmt.num, e.payback_yr) })}<div className="r9-muted">{r(e.payback_yr_range)}</div></td>
                <td className="r">{fmt.pct(e.kwh_t_cut_pct)}<div className="r9-muted">{r(e.kwh_t_cut_pct_range)}</div></td>
              </tr>
              {print && <tr className="r9-srcrow"><td colSpan={5} className="r9-src">{e.sources.capex}. {e.sources.effect}.</td></tr>}
              </Fragment>
            ))}
            <tr>
              <td><b>{t('auditor.package')}</b></td>
              <td className="r"><b>{fmt.lakh(p.capex_lakh)}</b></td>
              <td className="r"><b>{fmt.lakh(p.saving_lakh_yr)}</b></td>
              <td className="r"><b>{t('auditor.yrs', { v: yrs(fmt.num, p.payback_yr) })}</b></td>
              <td className="r"><b>{fmt.pct(p.kwh_t_cut_pct)}</b></td>
            </tr>
          </tbody>
        </table>
      </div>
      {!fold && <p className="r9-sub">
        {t(p.passes_adeetie_energy_test ? 'auditor.adeetiePass' : 'auditor.adeetieFail', { cut: fmt.pct(p.kwh_t_cut_pct), need: fmt.num(p.adeetie_energy_pct) })}
      </p>}
      {!print && (
        <Drawer title={t('auditor.ecmSources')}>
          {a.ecm.map((e) => <p key={e.name} className="r9-src"><b>{t(`auditor.ecm.${ecmKey(e.name)}`)}</b>: {e.sources.capex}. {e.sources.effect}.</p>)}
        </Drawer>
      )}
    </Box>
  )
}

type F = { f: FleetUnit; t: T; fmt: Fmt; fold?: FoldAt }

export function Disturbed({ f, t, fmt, nodeLimit, fold }: F & { nodeLimit?: number | null }) {
  const d = f.disturbed_days[f.headline_guard]
  const pol = d.policies
  const keys = ['plan', 'replan'] as const
  return (
    <Box fold={fold} title={t('auditor.distTitle')} prov="synthetic"
      line={t('auditor.billLine', { mean: signed(pol.replan.bill_rs_t_saving_pct.mean, fmt.pct), months: fmt.num(d.months) })}>
      <p className="r9-sub">{t('auditor.distSub', { days: fmt.num(d.days), guard: t(`auditor.guard.${f.headline_guard}`) })}</p>
      <RangeRows rows={keys.map((k) => ({ label: t(`auditor.policy.${k}`), dist: pol[k].energy_rs_t_saving_pct }))} fmt={(v) => signed(v, fmt.pct)} zeroLabel={t('auditor.zero')} />
      <TableView label={t('auditor.table')}
        head={[t('auditor.colPolicy'), 'p5', t('auditor.median'), 'p95', t('auditor.colKwhDays'), t('auditor.colShort'), t('auditor.colReplans')]}
        rows={keys.map((k) => [t(`auditor.policy.${k}`), signed(pol[k].energy_rs_t_saving_pct.p5, fmt.pct),
          signed(pol[k].energy_rs_t_saving_pct.p50, fmt.pct), signed(pol[k].energy_rs_t_saving_pct.p95, fmt.pct), signed(pol[k].kwh_t_saving_pct.mean, (x) => fmt.pct(x, 2)),
          fmt.pct(pol[k].days_short_pct), fmt.num(pol[k].replans_per_day, 2)])} />
      {!fold && <p className="r9-muted">{t('auditor.billLine', { mean: signed(pol.replan.bill_rs_t_saving_pct.mean, fmt.pct), months: fmt.num(d.months) })}</p>}
      {nodeLimit ? <p className="r9-muted">{t('auditor.workLimit', { n: fmt.num(nodeLimit) })}</p> : null}
    </Box>
  )
}

export function Calibration({ f, t, fmt, fold }: F) {
  const c = f.calibration
  const keys = ['melt_kwh_per_good_t', 'base_kw', 'furnace_kwh_per_good_t', 'casting_yield'].filter((k) => c.fitted[k])
  return (
    <Box fold={fold} title={t('auditor.calTitle')}
      line={t('auditor.calSub', { conf: t(`owner.conf.${c.confidence}`), res: fmt.num(c.residual_pct, 2) })}>
      {!fold && <p className="r9-sub">{t('auditor.calSub', { conf: t(`owner.conf.${c.confidence}`), res: fmt.num(c.residual_pct, 2) })}</p>}
      <table>
        <thead><tr><th>{t('auditor.colParam')}</th><th className="r">{t('auditor.colFitted')}</th><th className="r">{t('auditor.colRange')}</th></tr></thead>
        <tbody>{keys.map((k) => {
          const x = c.fitted[k]
          const dp = k === 'casting_yield' ? 2 : 0
          return <tr key={k}><td>{t(`auditor.param.${k}`)}</td><td className="r">{fmt.num(x.value, dp)}</td>
            <td className="r">{x.low != null && x.high != null ? fmt.range(x.low, x.high, (v) => fmt.num(v, dp)) : '·'}</td></tr>
        })}</tbody>
      </table>
      <Drawer title={t('auditor.calWhy')}><ul>{c.reasons.map((r) => <li key={r} className="r9-src">{r}</li>)}</ul></Drawer>
    </Box>
  )
}

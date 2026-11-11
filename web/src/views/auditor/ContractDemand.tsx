// Contract demand (P11): the contract demand that would have cost least on the unit's own year of bills,
// each month re-billed with the bill engine at every candidate (contract.recommend). The card says what
// to ask for, what the year costs at each candidate (the cost curve), whether the tariff's revision rule
// is already triggered, and what asking for the change involves, with sources. Nothing is computed here:
// every number is a field of audit.contract_demand; the view only picks and formats them.
import { Fragment } from 'react'
import { Card, Marker, type Fmt, type T } from '../../shell'
import { CostCurve, TableView } from './charts'
import { signed, type ContractDemand as CD } from './lib'

const LINES = ['demand_rs', 'excess_rs', 'lf_incentive_rs', 'duty_rs'] as const

/** Why a candidate is not allowed, from its own fields: a month's peak with the margin passes it, or the tariff's floor. */
function whyNot(c: CD['curve'][number], cd: CD): 'margin' | 'floor' | null {
  if (c.allowed) return null
  if (c.months_over_with_margin > 0) return 'margin'
  return cd.change.lowest_allowed_kva != null && c.cd_kva < cd.change.lowest_allowed_kva ? 'floor' : 'margin'
}

export function ContractDemandCard({ cd, synthetic, t, fmt }: { cd: CD; synthetic: boolean; t: T; fmt: Fmt }) {
  const kva = (v: number) => fmt.num(v)
  const lakh = (v: number) => fmt.lakh(v / 1e5, 2)
  const rev = cd.current.revision
  const sweep = [...cd.sweep].sort((a, b) => a.headroom_pct - b.headroom_pct)
  const lo = sweep[0]?.headroom_pct, hi = sweep[sweep.length - 1]?.headroom_pct
  return (
    <Card title={<>{t('auditor.cdCard.title')} <Marker kind={synthetic ? 'synthetic' : 'measured'} /></>}>
      <p className="r9-action">{t(`auditor.cdCard.lead.${cd.direction}`, { cur: kva(cd.current_kva), rec: kva(cd.recommended_kva) })}</p>
      <p>
        {t('auditor.cdCard.year', {
          n: fmt.num(cd.months), from: cd.first_month, to: cd.last_month,
          yearCur: lakh(cd.year_rs.current), cur: kva(cd.current_kva), yearRec: lakh(cd.year_rs.recommended), rec: kva(cd.recommended_kva),
        })}{' '}
        {cd.direction !== 'keep' && (Math.round(cd.saving_rs_year) === 0
          ? t('auditor.cdCard.costsNothing')   // a raise that never changes a bill (raise_free)
          : cd.saving_rs_year > 0
            ? t('auditor.cdCard.saves', { v: fmt.rs(cd.saving_rs_year) })
            : t('auditor.cdCard.costsMore', { v: fmt.rs(-cd.saving_rs_year) }))}
        {cd.direction !== 'keep' && cd.current.months_over > 0 && cd.recommended.months_over === 0 && <> {t('auditor.cdCard.recNoOver', { rec: kva(cd.recommended_kva) })}</>}
      </p>
      <p>
        {cd.current.months_over > 0
          ? t('auditor.cdCard.over', { cur: kva(cd.current_kva), n: fmt.num(cd.current.months_over), months: fmt.num(cd.months), excess: fmt.rs(cd.current.excess_rs_year) })
          : t('auditor.cdCard.noOver', { cur: kva(cd.current_kva) })}{' '}
        {t('auditor.cdCard.withMargin', { h: fmt.num(cd.headroom_pct, 1), n: fmt.num(cd.current.months_over_with_margin), months: fmt.num(cd.months) })}{' '}
        {t('auditor.cdCard.peak', { md: kva(cd.max_md_kva), month: cd.max_md_month })}
      </p>
      {rev && (rev.triggered || rev.one_more_triggers || cd.current.revision_triggered_with_margin) && (
        <p className="r9-warnline">
          {rev.triggered
            ? <>
              {t('auditor.cdCard.revTriggered', { n: fmt.num(rev.worst_overruns), year: rev.worst_year ?? '', k: fmt.num(rev.trigger_overruns), kind: t(`auditor.cdCard.yearKind.${rev.year}`) })}{' '}
              {/* the regulation's own verb: "shall", after a notice the unit can answer (MSEDCL, GERC) or automatic (UPPCL) */}
              {rev.revised_kva != null && rev.revised_to
                ? t(`auditor.cdCard.revThen.${rev.revised_to}`, { kva: kva(rev.revised_kva) })
                : t('auditor.cdCard.revThen.other')}
            </>
            : rev.one_more_triggers
              ? t('auditor.cdCard.revNear', { year: rev.worst_year ?? '', kind: t(`auditor.cdCard.yearKind.${rev.year}`) })
              : t('auditor.cdCard.revWithMargin')}
          {' '}<span className="r9-src">{rev.source}</span>
        </p>
      )}

      <h3 className="g-h3 r9-subhead">{t('auditor.cdCard.curveTitle')}</h3>
      <CostCurve label={t('auditor.cdCard.curveTitle')} xLabel={t('auditor.cdCard.xLabel')} yLabel={t('auditor.cdCard.yLabel')}
        fmtX={kva} fmtY={(v) => fmt.num(v / 1e5, 2)} marker={cd.recommended_kva}
        points={cd.curve.map((c) => {
          const why = whyNot(c, cd)
          return {
            x: c.cd_kva, y: c.year_rs, ok: c.allowed,
            tip: `${kva(c.cd_kva)} kVA · ${lakh(c.year_rs)}${why ? ` · ${t(`auditor.cdCard.why.${why}`)}` : ''}`,
          }
        })} />
      <p className="r9-muted">{t('auditor.cdCard.curveNote', { rec: kva(cd.recommended_kva) })}</p>
      <TableView label={t('auditor.cdCard.table')}
        head={[t('auditor.cdCard.colCd'), t('auditor.cdCard.colYear'), t('auditor.cdCard.colOver'), t('auditor.cdCard.colOverMargin'), t('auditor.cdCard.colAllowed')]}
        rows={cd.curve.map((c) => {
          const why = whyNot(c, cd)
          return [`${kva(c.cd_kva)}${c.cd_kva === cd.current_kva ? ` (${t('auditor.cdCard.now')})` : ''}`, lakh(c.year_rs),
            fmt.num(c.months_over), fmt.num(c.months_over_with_margin), why ? t(`auditor.cdCard.why.${why}`) : t('auditor.cdCard.allowed')]
        })} />

      <h3 className="g-h3 r9-subhead">{t('auditor.cdCard.linesTitle')}</h3>
      <div className="r9-scroll">
        <table>
          <thead><tr><th>{t('auditor.cdCard.colLine')}</th><th className="r">{t('auditor.cdCard.colAt', { kva: kva(cd.current_kva) })}</th><th className="r">{t('auditor.cdCard.colAt', { kva: kva(cd.recommended_kva) })}</th></tr></thead>
          <tbody>
            {LINES.map((k) => (
              <tr key={k}><td>{t(`auditor.cdCard.line.${k}`)}</td><td className="r">{fmt.rs(cd.lines_rs_year[k].current)}</td><td className="r">{fmt.rs(cd.lines_rs_year[k].recommended)}</td></tr>
            ))}
            <tr className="r9-total"><td>{t('auditor.cdCard.line.year_rs')}</td><td className="r">{fmt.rs(cd.year_rs.current)}</td><td className="r">{fmt.rs(cd.year_rs.recommended)}</td></tr>
          </tbody>
        </table>
      </div>

      <h3 className="g-h3 r9-subhead">{t('auditor.cdCard.marginTitle')}</h3>
      <p>{t('auditor.cdCard.margin', { h: fmt.num(cd.headroom_pct, 1), lo: fmt.num(lo ?? cd.headroom_pct, 1), hi: fmt.num(hi ?? cd.headroom_pct, 1) })} <Marker kind="assumption" /></p>
      <div className="r9-scroll">
        <table>
          <thead><tr><th>{t('auditor.cdCard.colMargin')}</th><th className="r">{t('auditor.cdCard.colRec')}</th><th className="r">{t('auditor.cdCard.colSaving')}</th></tr></thead>
          <tbody>
            {sweep.map((x) => (
              <tr key={x.headroom_pct}><td>{fmt.pct(x.headroom_pct, 1)}</td><td className="r">{kva(x.recommended_kva)} kVA</td><td className="r">{signed(x.saving_rs_year, (v) => fmt.rs(v))}</td></tr>
            ))}
          </tbody>
        </table>
      </div>

      {cd.direction !== 'keep' && <ChangeTerms cd={cd} t={t} fmt={fmt} />}
      <details className="g-details">
        <summary>{t('auditor.cdCard.sources')}</summary>
        <p className="r9-src">{cd.rule}</p>
        <p className="r9-src">{t('auditor.cdCard.changeSource', { src: cd.change.source })}</p>
        <dl className="r9-kv">{Object.entries(cd.sources).filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt>{k}</dt><dd className="r9-src">{v}</dd></Fragment>)}</dl>
        {cd.not_modelled.length > 0 && <p className="r9-src">{t('auditor.cdCard.notModelled', { list: cd.not_modelled.join('; ') })}</p>}
      </details>
    </Card>
  )
}

/** What asking for the change involves (the tariff's contract_demand_change rules): only when there is a change to ask for. */
function ChangeTerms({ cd, t, fmt }: { cd: CD; t: T; fmt: Fmt }) {
  const kva = (v: number) => fmt.num(v)
  return (
    <>
      <h3 className="g-h3 r9-subhead">{t('auditor.cdCard.changeTitle')}</h3>
      <dl className="r9-kv">
        <dt>{t('auditor.cdCard.fee')}</dt><dd>{cd.change.fee_rs != null ? fmt.rs(cd.change.fee_rs) : t('auditor.cdCard.notFound')}{cd.change.fee_note ? <span className="r9-src"> ({cd.change.fee_note})</span> : null}</dd>
        <dt>{t('auditor.cdCard.lockIn')}</dt><dd>{cd.change.lock_in_months ? t('auditor.cdCard.lockInMonths', { n: fmt.num(cd.change.lock_in_months) }) : t('auditor.cdCard.lockInNone')}</dd>
        {cd.change.effect && <><dt>{t('auditor.cdCard.effect')}</dt><dd className="r9-src">{cd.change.effect}</dd></>}
        {cd.change.lowest_allowed_kva != null && (
          <><dt>{t('auditor.cdCard.lowest')}</dt><dd>{kva(cd.change.lowest_allowed_kva)} kVA{cd.change.lowest_allowed_why ? <span className="r9-src"> ({cd.change.lowest_allowed_why})</span> : null}</dd></>
        )}
      </dl>
    </>
  )
}

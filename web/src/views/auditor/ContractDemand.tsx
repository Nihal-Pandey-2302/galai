// Contract demand (P11): the contract demand that would have cost least on the unit's own year of bills,
// each month re-billed with the bill engine at every candidate (contract.recommend). The card says what
// to ask for, what the year costs at each candidate (the cost curve), whether the tariff's revision rule
// is already triggered, and what asking for the change involves, with sources. Nothing is computed here:
// every number is a field of audit.contract_demand; the view only picks and formats them.
import { Fragment } from 'react'
import { Marker, type Fmt, type T } from '../../shell'
import { Box, type FoldAt } from './Fold'
import { CostCurve, TableView } from './charts'
import { signed, type ContractDemand as CD } from './lib'

const LINES = ['demand_rs', 'excess_rs', 'lf_incentive_rs', 'duty_rs'] as const

/** Why a candidate is not allowed, from its own fields: a month's peak with the margin passes it, or the tariff's floor. */
function whyNot(c: CD['curve'][number], cd: CD): 'margin' | 'floor' | null {
  if (c.allowed) return null
  if (c.months_over_with_margin > 0) return 'margin'
  return cd.change.lowest_allowed_kva != null && c.cd_kva < cd.change.lowest_allowed_kva ? 'floor' : 'margin'
}

/** The sentence codes this card words itself; any other code falls back to the data's English line. */
const EFFECT_CODES = new Set(['on_application_works_if_any', 'development_charges_and_works', 'demand_note_then_works',
  'sanction_after_security', 'as_new_installation', 'by_second_billing_cycle', 'next_meter_reading', 'inspection_date',
  'month_after_sanction', 'meter_reading_after_months'])
const LOWEST_CODES = new Set(['tariff_min_ht', 'above_lt_limit', 'furnace_rating'])
/** cd.sources keys with a label in auditor.cdCard.srcKey; any other key reads "Source", never the raw key */
const SRC_KEYS = new Set(['billing_demand', 'excess_demand', 'revision'])
const RULE_CODES = new Set(['lowest_safe_step'])
const NOT_MODELLED_CODES = new Set(['more_room_plans', 'security_deposit'])
const FEE_CODES = new Set(['registration_processing_gst', 'registration_processing_fy23', 'registration_per_kva',
  'processing_by_final_load', 'registration_processing'])

/** A sentence's numbers, formatted: whole numbers plain, others to 2 decimals; a list's items as name_0, name_1, ... */
function vars(params: Record<string, number | number[]> | undefined, fmt: Fmt): Record<string, string> {
  const one = (v: number) => fmt.num(v, Number.isInteger(v) ? 0 : 2)
  return Object.fromEntries(Object.entries(params ?? {}).flatMap(([k, v]) =>
    Array.isArray(v) ? v.map((x, i) => [`${k}_${i}`, one(x)]) : [[k, one(v)]]))
}

export function ContractDemandCard({ cd, synthetic, t, fmt, fold }: { cd: CD; synthetic: boolean; t: T; fmt: Fmt; fold?: FoldAt }) {
  const kva = (v: number) => fmt.num(v)
  const lakh = (v: number) => fmt.lakh(v / 1e5, 2)
  const rev = cd.current.revision
  const sweep = [...cd.sweep].sort((a, b) => a.headroom_pct - b.headroom_pct)
  const lo = sweep[0]?.headroom_pct, hi = sweep[sweep.length - 1]?.headroom_pct
  // the rule's own year (GERC: the last financial year) and its size test (GERC: 5% or more over)
  const kind = rev ? t(`auditor.cdCard.yearKind.${rev.period ?? rev.year}`) : ''
  const pct = rev?.min_over_pct ? fmt.num(rev.min_over_pct) : ''
  const hb = cd.headroom_basis
  return (
    <Box fold={fold} title={t('auditor.cdCard.title')} prov={synthetic ? 'synthetic' : 'measured'}
      line={t(`auditor.cdCard.lead.${cd.direction}`, { cur: kva(cd.current_kva), rec: kva(cd.recommended_kva) })}>
      {!fold && <p className="r9-action">{t(`auditor.cdCard.lead.${cd.direction}`, { cur: kva(cd.current_kva), rec: kva(cd.recommended_kva) })}</p>}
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
              {t(`auditor.cdCard.${pct ? 'revTriggeredPct' : 'revTriggered'}`, { n: fmt.num(rev.worst_overruns), year: rev.worst_year ?? '', k: fmt.num(rev.trigger_overruns), kind, p: pct })}{' '}
              {/* the regulation's own verb: "shall", after a notice the unit can answer (MSEDCL, GERC) or automatic (UPPCL) */}
              {rev.revised_kva == null || !rev.revised_to
                ? t('auditor.cdCard.revThen.other')
                : rev.revised_to === 'mean_of_overruns' && rev.mean_of
                  ? <>{t('auditor.cdCard.revThen.mean_of_n', { n: fmt.num(rev.mean_of.n), pick: t(`auditor.cdCard.meanPick.${rev.mean_of.pick}`, { n: fmt.num(rev.mean_of.n) }), kva: kva(rev.revised_kva) })} <Marker kind="assumption" /></>
                  : t(`auditor.cdCard.revThen.${rev.revised_to}`, { kva: kva(rev.revised_kva) })}
            </>
            : rev.one_more_triggers
              ? t(`auditor.cdCard.${pct ? 'revNearPct' : 'revNear'}`, { year: rev.worst_year ?? '', k: fmt.num(rev.trigger_overruns), kind, p: pct })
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
      <p>{hb
        ? t('auditor.cdCard.margin', {
          h: fmt.num(cd.headroom_pct, 1), lo: fmt.num(lo ?? cd.headroom_pct, 1), hi: fmt.num(hi ?? cd.headroom_pct, 1),
          pf: fmt.num(hb.pf_planned, 2), pfLow: fmt.num(hb.pf_billed_low, 2), pfPart: fmt.num(hb.pf_part_pct, 1),
          cls: hb.meter_class, meterPart: fmt.num(hb.meter_part_pct, 1),
        })
        : t('auditor.cdCard.marginOwn', { h: fmt.num(cd.headroom_pct, 1), lo: fmt.num(lo ?? cd.headroom_pct, 1), hi: fmt.num(hi ?? cd.headroom_pct, 1) })} <Marker kind="assumption" /></p>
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
        <p className="r9-src">{ruleText(cd, t, fmt)}</p>
        <p className="r9-src">{t('auditor.cdCard.changeSource', { src: cd.change.source })}</p>
        {hb && <p className="r9-src">{t('auditor.cdCard.marginSource', { src: hb.source })}</p>}
        {cd.direction !== 'keep' && cd.change.effect && <p className="r9-src">{t('auditor.cdCard.effectSource', { src: [cd.change.effect, cd.change.effect_source].filter(Boolean).join('. ') })}</p>}
        {cd.direction === 'lower' && cd.change.reduce_lock_in && <p className="r9-src">{t('auditor.cdCard.lockInSource', { src: `${cd.change.reduce_lock_in.text}. ${cd.change.reduce_lock_in.source}` })}</p>}
        {cd.direction !== 'keep' && cd.change.lowest_allowed_why && <p className="r9-src">{t('auditor.cdCard.lowestSource', { src: cd.change.lowest_allowed_why })}</p>}
        <dl className="r9-kv">{Object.entries(cd.sources).filter(([, v]) => v).map(([k, v]) => <Fragment key={k}><dt>{t(`auditor.cdCard.srcKey.${SRC_KEYS.has(k) ? k : 'other'}`)}</dt><dd className="r9-src">{v}</dd></Fragment>)}</dl>
        {cd.not_modelled.length > 0 && <p className="r9-src">{t('auditor.cdCard.notModelled', { list: cd.not_modelled.map((text, i) => {
          const code = cd.not_modelled_codes?.[i]
          return code && NOT_MODELLED_CODES.has(code) ? t(`auditor.cdCard.notModelledItem.${code}`) : text
        }).join('; ') })}</p>}
      </details>
    </Box>
  )
}

/** The method sentence, from its code and numbers (headroom to 1 decimal and the sweep's ends whole, as the
 *  English source prints them); the English `rule` when the data carries no known code. */
function ruleText(cd: CD, t: T, fmt: Fmt): string {
  const p = cd.rule_params
  if (!cd.rule_code || !RULE_CODES.has(cd.rule_code) || !p) return cd.rule
  return t(`auditor.cdCard.ruleText.${cd.rule_code}`, {
    step_kva: fmt.num(p.step_kva), headroom_pct: fmt.num(p.headroom_pct, 1),
    sweep_low_pct: fmt.num(p.sweep_low_pct), sweep_high_pct: fmt.num(p.sweep_high_pct),
  })
}

/** What asking for the change involves (the tariff's contract_demand_change rules): only when there is a change
 *  to ask for. Each line is worded from its code and numbers; the data's English goes to the sources. */
function ChangeTerms({ cd, t, fmt }: { cd: CD; t: T; fmt: Fmt }) {
  const kva = (v: number) => fmt.num(v)
  const c = cd.change
  // a lock-in only ever limits a reduction (UPPCL ESC 4.41(f)(iii), GERC GSC 4.102): a raise has none
  const lock = cd.direction === 'lower' ? c.reduce_lock_in : null
  const feeNote = c.fee_note_code && FEE_CODES.has(c.fee_note_code) ? t(`auditor.cdCard.feeNote.${c.fee_note_code}`) : c.fee_note
  return (
    <>
      <h3 className="g-h3 r9-subhead">{t('auditor.cdCard.changeTitle')}</h3>
      <dl className="r9-kv">
        <dt>{t('auditor.cdCard.fee')}</dt><dd>{c.fee_rs != null ? fmt.rs(c.fee_rs) : t('auditor.cdCard.notFound')}{feeNote ? <span className="r9-src"> ({feeNote})</span> : null}</dd>
        <dt>{t('auditor.cdCard.lockIn')}</dt>
        <dd>{lock
          ? t(`auditor.cdCard.lockInReduce.${lock.buyout}`, {
            m: fmt.num(lock.months), bm: lock.buyout_months_max != null ? fmt.num(lock.buyout_months_max) : '-',
            fp: fmt.num(lock.free_pct), fa: lock.free_after_months != null ? fmt.num(lock.free_after_months) : '-',
          })
          : t('auditor.cdCard.lockInNone')}</dd>
        {(c.effect_code || c.effect) && <><dt>{t('auditor.cdCard.effect')}</dt>
          <dd>{c.effect_code && EFFECT_CODES.has(c.effect_code) ? t(`auditor.cdCard.effectText.${c.effect_code}`, vars(c.effect_params, fmt)) : <span className="r9-src">{c.effect}</span>}</dd></>}
        {c.lowest_allowed_kva != null && (
          <><dt>{t('auditor.cdCard.lowest')}</dt><dd>{kva(c.lowest_allowed_kva)} kVA{c.lowest_allowed_why_code && LOWEST_CODES.has(c.lowest_allowed_why_code)
            ? <> ({t(`auditor.cdCard.lowestWhy.${c.lowest_allowed_why_code}`, vars(c.lowest_allowed_params, fmt))})</>
            : c.lowest_allowed_why ? <span className="r9-src"> ({c.lowest_allowed_why})</span> : null}</dd></>
        )}
      </dl>
    </>
  )
}

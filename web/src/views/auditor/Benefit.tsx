import { Card, Marker, StateChip, type Fmt, type T } from '../../shell'
import { Box, type FoldAt } from './Fold'
import type { Benefit, BenefitReason } from './lib'
import './row9.css'

/** How much Galai helps this unit (fleet.json benefit, row 3c): the level and every
 *  reason, worded from its code and numbers so it reads in en/hi/mr. */
export function BenefitCard({ b, t, fmt, nodeLimit, fold }: { b: Benefit; t: T; fmt: Fmt; nodeLimit?: number | null; fold?: FoldAt }) {
  // On the workbench the card folds: the level and the headline figure move into its one line.
  if (fold) return (
    <Box fold={fold} title={t('auditor.benefit.title')} prov="synthetic"
      line={<>{t('auditor.benefit.headline')} <b className="r9-fold-fig">{spct(b.bill_saving_pct, fmt)}</b></>}
      state={<StateChip tone={b.level === 'good' ? 'ok' : b.level === 'low' ? 'warn' : 'neutral'}>{t(`auditor.benefit.level.${b.level}`)}</StateChip>}>
      <BenefitBody b={b} t={t} fmt={fmt} nodeLimit={nodeLimit} />
    </Box>
  )
  return (
    <Card tone="galai" title={<>{t('auditor.benefit.title')} <Marker kind="synthetic" /></>}>
      <p><span className={`r9-level ${b.level}`}>{t(`auditor.benefit.level.${b.level}`)}</span></p>
      <div className="r9-muted">{t('auditor.benefit.headline')}</div>
      <div className="r9-hero">{spct(b.bill_saving_pct, fmt)}</div>
      <BenefitBody b={b} t={t} fmt={fmt} nodeLimit={nodeLimit} />
    </Card>
  )
}

function BenefitBody({ b, t, fmt, nodeLimit }: { b: Benefit; t: T; fmt: Fmt; nodeLimit?: number | null }) {
  return (
    <>
      <p className="r9-sub">{t('auditor.benefit.energyLine', { v: spct(b.energy_saving_pct, fmt) })}{' '}
        <span className="r9-muted">{t('auditor.benefit.source')}</span></p>
      <ul className="r9-reasons">{b.reasons.map((r, i) => <li key={i}>{reasonText(r, t, fmt)}</li>)}</ul>
      <p className="r9-muted">
        {t('auditor.benefit.basis')}{' '}
        {nodeLimit ? t('auditor.workLimit', { n: fmt.num(nodeLimit) }) : null}
      </p>
    </>
  )
}

/** A saving that can be negative: "−0.7%", never "-0.7%". */
const spct = (v: number, fmt: Fmt) => (v < 0 ? `−${fmt.pct(-v)}` : fmt.pct(v))

export function reasonText(r: BenefitReason, t: T, fmt: Fmt): string {
  switch (r.code) {
    case 'savings':
      // Both readings compare like with like: the usual day runs under the same floor rule, so the
      // headline (the "guard" reading) counts only what the plan adds; say so beside the two figures.
      return t('auditor.benefit.reason.savings', {
        energy: spct(r.params.energy_pct, fmt), bill: spct(r.params.bill_pct, fmt), reading: t(`auditor.benefit.when.${r.params.reading}`),
        other: spct(r.params.other_bill_pct, fmt), otherReading: t(`auditor.benefit.when.${r.params.other_reading}`),
      }) + (r.params.reading === 'guard' ? ` ${t('auditor.benefit.whyHeadline')}` : '')
        // only where the no-guard reading is the larger: the floor's moulding line can itself hold late heats
        // back, and then the usual day without the rule lifts its demand less than the plan saves with it.
        // The M&V report's baseline is the pre-Galai bills (no alert), so it also credits the held late heats.
        + (r.params.reading === 'guard' && r.params.other_bill_pct > r.params.bill_pct
          ? ` ${t('auditor.benefit.whyLarger')} ${t('auditor.benefit.whyReport')}` : '')
    case 'md_rise':
      return t('auditor.benefit.reason.md_rise', { usual: fmt.num(r.params.usual_kva), galai: fmt.num(r.params.galai_kva) })
    case 'heats_lost':
      return t('auditor.benefit.reason.heats_lost', { n: fmt.num(r.params.extra_per_day, 2) })
    case 'one_crucible':
      return t('auditor.benefit.reason.one_crucible')
    case 'high_melt_use':
      return t('auditor.benefit.reason.high_melt_use', { pct: fmt.pct(r.params.melt_use_pct, 0) })
    default:
      return (r as { text: string }).text
  }
}

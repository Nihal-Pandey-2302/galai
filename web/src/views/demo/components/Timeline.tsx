import { R, bandKind, heats, slotTime, type Scenario, type TariffKey } from '../data'
import { useI18n } from '../i18n'
import { useTip } from './Tip'

const W = 960
const X0 = 118
const PW = W - X0 - 22
const x = (slot: number) => X0 + (slot / 96) * PW
const LANE = 30
const BAR = 20

/** 24 h strip: tariff bands, the moulding shift, Galai's heats per furnace and the usual day. */
export function Timeline({ tariff, plan, usual }: { tariff: TariffKey; plan: Scenario; usual?: Scenario }) {
  const { t } = useI18n()
  const tip = useTip()
  const bands = R.tariffs[tariff].bands
  const ps = R.shop.power_slots
  const cyc = R.shop.cycle_slots
  const hs = heats(tariff, plan)

  const rows = [
    { key: 'band', label: t('plan', 'colBand') },
    { key: 'shift', label: t('plan', 'shift') },
    { key: 'f0', label: t('plan', 'furnace', { f: 'A' }) },
    { key: 'f1', label: t('plan', 'furnace', { f: 'B' }) },
    ...(usual ? [{ key: 'usual', label: t('plan', 'usual') }] : []),
  ]
  const yOf = (key: string) => 4 + rows.findIndex((r) => r.key === key) * LANE
  const H = 4 + rows.length * LANE + 22

  const shiftSegs = (s: Scenario) => s.window.map(([a, b]) => [a, b] as const)

  return (
    <div className="chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${t('plan', 'title')}: ${hs.length} ${t('plan', 'heats')}`}>
        <defs>
          <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
            <rect width="6" height="6" fill="var(--band-peak)" />
            <line x1="0" y1="0" x2="0" y2="6" stroke="var(--ink-3)" strokeWidth="1" opacity=".45" />
          </pattern>
        </defs>

        {/* hour grid behind everything */}
        {Array.from({ length: 9 }, (_, i) => i * 3).map((h) => (
          <g key={h}>
            <line className="grid" x1={x(h * 4)} x2={x(h * 4)} y1={0} y2={H - 20} />
            <text x={x(h * 4)} y={H - 6} textAnchor="middle">{String(h % 24).padStart(2, '0')}:00</text>
          </g>
        ))}

        {rows.map((r) => (
          <text key={r.key} x={0} y={yOf(r.key) + BAR / 2 + 4} style={{ fontSize: 12, fill: 'var(--ink-2)' }}>{r.label}</text>
        ))}

        {/* tariff bands */}
        {bands.map((b) => {
          const kind = bandKind(b)
          const fill = kind === 'peak' ? 'url(#hatch)' : kind === 'rebate' ? 'var(--band-rebate)' : 'var(--band-normal)'
          const pct = `${b.frac > 0 ? '+' : ''}${Math.round(b.frac * 100)}%`
          const w = x(b.end_h * 4) - x(b.start_h * 4)
          return (
            <g key={b.start_h}>
              <rect x={x(b.start_h * 4)} y={yOf('band')} width={w} height={BAR} fill={fill} stroke="var(--line)" />
              {w > 40 && (
                <text x={x(b.start_h * 4) + w / 2} y={yOf('band') + 14} textAnchor="middle" style={{ fontSize: 11, fill: 'var(--ink)', fontWeight: 600 }}>
                  {t('band', kind)} {pct}
                </text>
              )}
            </g>
          )
        })}

        {/* moulding / pouring shift */}
        {shiftSegs(plan).map(([a, b]) => (
          <g key={a}>
            <line x1={x(a)} x2={x(Math.min(b, 96))} y1={yOf('shift') + BAR / 2} y2={yOf('shift') + BAR / 2} stroke="var(--ink-3)" strokeWidth={4} strokeLinecap="round" />
            {b > 96 && <line x1={x(0)} x2={x(b - 96)} y1={yOf('shift') + BAR / 2} y2={yOf('shift') + BAR / 2} stroke="var(--ink-3)" strokeWidth={4} strokeLinecap="round" />}
            <text x={x(a)} y={yOf('shift') + 4} textAnchor="start" style={{ fontSize: 10 }}>{slotTime(a)}–{slotTime(b)}</text>
          </g>
        ))}

        {/* Galai heats: power draw in solid orange, tap/recharge in the soft tint */}
        {hs.map((h) => {
          const y = yOf(h.furnace === 0 ? 'f0' : 'f1')
          const body = (
            <>
              <b>#{h.n} · {t('plan', 'furnace', { f: h.furnace === 0 ? 'A' : 'B' })}</b><br />
              {t('plan', 'colOn')} {slotTime(h.start)} · {t('plan', 'colTap')} {slotTime(h.tap)}<br />
              {t('band', h.band)}{h.cold ? ` · ${t('plan', 'cold')}` : ''}
            </>
          )
          return (
            <g key={h.n} tabIndex={0} onMouseMove={(e) => tip.show(e, body)} onMouseLeave={tip.hide} onFocus={(e) => tip.show(e, body)} onBlur={tip.hide} style={{ cursor: 'default', outline: 'none' }}>
              <rect x={x(h.start + ps) + 1} y={y + 3} width={x(cyc - ps) - X0 - 1} height={BAR - 6} rx={2} fill="var(--galai-soft)" />
              <rect x={x(h.start) + 1} y={y} width={x(ps) - X0 - 2} height={BAR} rx={4} fill="var(--galai)" />
              <text x={x(h.start) + (x(ps) - X0) / 2} y={y + 14} textAnchor="middle" style={{ fill: '#fff', fontSize: 11, fontWeight: 700 }}>{h.n}</text>
            </g>
          )
        })}

        {/* usual day: the same heats as the shop runs them today */}
        {usual && heats(tariff, usual).map((h) => {
          const body = <>{t('plan', 'usual')} · #{h.n}<br />{slotTime(h.start)}–{slotTime(h.tap)} · {t('band', h.band)}</>
          return (
            <rect key={h.n} x={x(h.start) + 1} y={yOf('usual')} width={x(ps) - X0 - 2} height={BAR} rx={4} fill="var(--base)"
              onMouseMove={(e) => tip.show(e, body)} onMouseLeave={tip.hide} />
          )
        })}
      </svg>
      <div className="legend">
        <span><i className="swatch" style={{ background: 'var(--galai)' }} />{t('plan', 'galai')}</span>
        {usual && <span><i className="swatch" style={{ background: 'var(--base)' }} />{t('plan', 'usual')}</span>}
        <span><i className="swatch" style={{ background: 'var(--band-rebate)', border: '1px solid var(--line)' }} />{t('band', 'rebate')}</span>
        <span><i className="swatch" style={{ background: 'var(--band-peak)' }} />{t('band', 'peak')}</span>
      </div>
      {tip.node}
    </div>
  )
}

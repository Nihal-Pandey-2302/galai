// The front door: what Galai is, four figures that each name their reading (the model foundry from
// results.json, the cluster from views.json, the simulated pilot from pilot.json), the three seats,
// and the ways to check the working. On the live system a signed-in user goes straight to Units.
// Nothing is computed here: figures are read and formatted; the pilot's count is of units the file
// marks as falling with an interval that clears zero.
import { lazy, Suspense, useEffect } from 'react'
import {
  clusterName, ErrorBox, KCard, LinkButton, Loading, PageHeader, ProvChip, shortName, StatTile, Tiles, unitName, useApi, useI18n, useLoad, useSession,
  type ViewProps,
} from '../../shell'
import { levelName, usePilot } from '../pilot/Pilot'
import { VIDEO } from '../../shell/demo'
import { StartHere } from '../tour/StartHere'
import { startTour } from '../tour/state'
import './home.css'

const HomePlan = lazy(() => import('./HomePlan'))

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = Record<string, any>
const UNIT = 'kolhapur_medium'                     // the demo unit every seat opens (fleet key)

export function Home({ navigate }: ViewProps) {
  const { t, fmt } = useI18n()
  const api = useApi()
  const { session } = useSession()
  const live = api.mode !== 'mock'
  useEffect(() => { if (live && session) navigate('/units') }, [live, session, navigate])
  const results = useLoad(() => api.results() as Promise<Json>, [api])
  const cluster = useLoad(() => api.cluster() as Promise<Json>, [api])
  const pilot = usePilot()
  if (live && session) return null
  if (results.error) return <ErrorBox error={results.error} onRetry={results.reload} />
  if (results.loading || cluster.loading || pilot.loading) return <Loading />

  const rows: Json[] = results.data?.msedcl ?? []
  const i1 = rows.find((r) => r.code === 'I1')
  const i3 = rows.find((r) => r.code === 'I3')
  const c = cluster.data?.rs_cr_yr ? cluster.data : null
  const p = pilot.data?.status === 'ok' ? pilot.data : null
  const pUnits = p ? Object.values(p.units) : []
  const falls = pUnits.filter((u) => u.headline.change_pct != null && u.headline.change_pct < 0 && u.headline.excludes_zero).length
  const unit = shortName(unitName(t, UNIT, UNIT))
  // a range from the locale's template ('{lo} to {hi}'), each end kept whole so it wraps only between them
  const range = (lo: string, hi: string) => t('common.range', { lo: '[[lo]]', hi: '[[hi]]' }).split(/(\[\[lo\]\]|\[\[hi\]\])/)
    .map((part, i) => (part === '[[lo]]' ? <span key={i} className="k-nb">{lo}</span> : part === '[[hi]]' ? <span key={i} className="k-nb">{hi}</span> : part))
  // the demo opens each seat on the demo unit; the live system's units are the signed-in user's own
  const seat = (demo: string) => (live ? '/units' : demo)

  return (
    <section className="hm">
      <div className="hm-hero">
        <div className="hm-intro">
          <PageHeader eyebrow={t('home.eyebrow')} title={t('home.title')} />
          {/* the demo leads with the guided tour, the live system with the signed-in user's plan */}
          <p className="hm-cta">
            {!live && <a className="g-btn g-btn-primary" href="#/" onClick={(e) => { e.preventDefault(); startTour() }}>{t('home.takeTour')}</a>}
            {live && <LinkButton href={seat(`/s/demo-${UNIT}`)}>{t('home.openToday')}</LinkButton>}
            {!live && <LinkButton href={`/s/demo-${UNIT}/tomorrow`} variant="quiet">{t('home.openTomorrow')}</LinkButton>}
          </p>
        </div>
        {/* the demo's picture: the demo unit's precomputed plan for tomorrow (its own chunk) */}
        {!live && <Suspense fallback={<div className="k-card hm-plan" />}><HomePlan unit={UNIT} name={unit} /></Suspense>}
        <div className="hm-more">
          <p className="k-sub">{t('home.lead')}</p>
          <p className="hm-video"><a href={VIDEO} target="_blank" rel="noopener noreferrer">{t('home.watchVideo')}</a></p>
          <p className="k-chips"><ProvChip kind="synthetic" /><ProvChip kind="model" /></p>
        </div>
      </div>

      <div className="hm-figs">
        <h2 className="k-h2">{t('home.figsTitle')}</h2>
        <Tiles>
          {i1 && <StatTile tone="galai" label={t('home.costLabel')} value={t('home.costValue', { pct: fmt.pct(i1.cost_t_vs_B2_pct) })}
            note={t('home.costNote', { lakh: fmt.lakh(i1.net_saving_lakh_vs_B2) })} />}
          {i3 && <StatTile label={t('home.energyLabel')} value={t('home.costValue', { pct: fmt.pct(i3.kwh_t_vs_B2_pct) })} note={t('home.energyNote')} />}
          {c && <StatTile label={t('home.clusterLabel', { cluster: clusterName(t, c.cluster) })} value={range(fmt.crore(c.rs_cr_yr.low), fmt.crore(c.rs_cr_yr.high))} note={t('home.clusterNote')} />}
          {p && pUnits.length > 0 && (
            <StatTile label={t('home.pilotLabel')} value={t('home.pilotValue', { n: fmt.num(falls), total: fmt.num(pUnits.length) })}
              note={pUnits[0].headline.level === '0' ? levelName(t, fmt, pUnits[0].headline.level)
                : t('home.pilotNote', { pct: fmt.num(100 * Number(pUnits[0].headline.level)) })} />
          )}
        </Tiles>
      </div>

      <h2 className="k-h2 hm-sec">{t('home.seatsTitle')}</h2>
      <p className="hm-sec-sub">{t('home.seatsSub', { unit })}</p>
      <div className="hm-seats">
        <KCard title={t('home.supervisor')}><p className="hm-text">{t('home.supervisorText')}</p><LinkButton href={seat(`/s/demo-${UNIT}`)} variant="quiet">{t('home.supervisorOpen')}</LinkButton></KCard>
        <KCard title={t('home.owner')}><p className="hm-text">{t('home.ownerText')}</p><LinkButton href={seat(`/u/${UNIT}/card?as=owner`)} variant="quiet">{t('home.ownerOpen')}</LinkButton></KCard>
        <KCard title={t('home.auditor')}><p className="hm-text">{t('home.auditorText')}</p><LinkButton href={seat(`/u/${UNIT}/workbench?as=auditor`)} variant="quiet">{t('home.auditorOpen')}</LinkButton></KCard>
      </div>

      <div id="hm-tour"><StartHere /></div>

      <h2 className="k-h2 hm-sec">{t('home.proofTitle')}</h2>
      <nav className="hm-proof" aria-label={t('home.proofTitle')}>
        <a href="#/demo/bill"><b>{t('app.nav.billCheck')}</b><span>{t('home.billText')}</span></a>
        <a href="#/pilot"><b>{t('pilot.nav')}</b><span>{t('home.pilotText')}</span></a>
        <a href={`#${seat(`/u/${UNIT}/mv?as=auditor`)}`}><b>{t('app.nav.mv')}</b><span>{t('home.mvText', { unit })}</span></a>
        <a href="#/cluster"><b>{t('cluster.nav')}</b><span>{t('home.clusterText')}</span></a>
      </nav>

    </section>
  )
}

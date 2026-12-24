// The static demo (GitHub Pages: the build with no server, under /galai/): the same
// story on the precomputed files in web/public/demo. Every screen says it is a
// precomputed demo and links to the live system's run instructions; steps that
// need the solver say they run locally. Fails on console errors, exceptions and
// pages wider than the window, like demo.spec.ts.
import { readFileSync } from 'node:fs'
import { expect, test as base, type Page, type Route } from '@playwright/test'
import { E2E } from './env'
import { strings, type Lang } from './i18n'

export const test = base.extend<{ lang: Lang }>({ lang: ['en', { option: true }] })

test.describe.configure({ mode: 'serial' })

let page: Page
let t: Awaited<ReturnType<typeof strings>>
let errors: string[] = []

// The hosted live solver (row X1), as the static build sees it at E2E.liveSolver: 'live' answers with the
// answers recorded from the deployed solver; 'late' never answers, so the page falls back after 20 s.
const recorded = (name: string) => readFileSync(new URL(`../src/fixtures/live/${name}`, import.meta.url), 'utf8')
const LIVE = { plan: recorded('kolhapur_medium.plan.json'), replan: recorded('kolhapur_medium.replan.json') }
// the static demo's clock (api.ts demoCue, pinDemoClock): one slot before Kolhapur medium's first demand alert
const ALERT = JSON.parse(readFileSync(new URL('../public/demo/units/kolhapur_medium.json', import.meta.url), 'utf8')).md_alerts[0]
const CLOCK_SLOT = Number(ALERT.planned_start.slice(0, 2)) * 4 + Number(ALERT.planned_start.slice(3)) / 15 - 1
const CLOCK = `${String(Math.floor(CLOCK_SLOT / 4)).padStart(2, '0')}:${String((CLOCK_SLOT % 4) * 15).padStart(2, '0')}`
let solver: 'live' | 'late' = 'live'
const asked: { path: string; body: Record<string, unknown> }[] = []
const CORS = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Allow-Methods': 'POST' }
async function answerSolver(route: Route) {
  const req = route.request()
  if (req.method() === 'OPTIONS') return route.fulfill({ status: 204, headers: CORS })
  const path = new URL(req.url()).pathname
  asked.push({ path, body: req.postDataJSON() })
  if (solver === 'late') return                       // never answered: the page gives up at 20 s
  await route.fulfill({ status: 200, headers: { ...CORS, 'Content-Type': 'application/json' },
                        body: path === '/plan' ? LIVE.plan : LIVE.replan })
}

test.beforeAll(async ({ browser, lang, viewport, isMobile, hasTouch }) => {
  t = await strings(lang)
  const ctx = await browser.newContext({ viewport, isMobile, hasTouch, baseURL: E2E.staticWeb })
  await ctx.addInitScript((l) => localStorage.setItem('galai.lang', l), lang)
  await ctx.route(`${E2E.liveSolver}/**`, answerSolver)
  page = await ctx.newPage()
  page.on('console', (m) => { if (m.type() === 'error') errors.push(`console: ${m.text()}`) })
  page.on('pageerror', (e) => errors.push(`exception: ${e.message}`))
})

test.afterAll(async () => { await page?.context().close() })

/** The precomputed-demo label and its link are on the screen; no errors; no sideways scroll. */
async function screenOk(name: string) {
  await page.waitForLoadState('networkidle')
  const note = page.getByRole('complementary', { name: t('app.demoLabel') })
  await expect(note, `${name}: precomputed label`).toContainText(t('app.demoMode').slice(0, 20))
  await expect(note).toContainText(t('app.demoLine'))                      // one line; the full note opens under "About this demo"
  await expect(note.locator('a', { hasText: t('common.runLocally') })).toHaveAttribute('href', /deploy\/README\.md/)
  // the window as set, not window.innerWidth: a phone zooms out to fit a page that is too wide, and innerWidth grows with it
  const w = { scroll: await page.evaluate(() => document.documentElement.scrollWidth), view: page.viewportSize()!.width }
  expect(w.scroll, `${name}: page is ${w.scroll} px wide in a ${w.view} px window`).toBeLessThanOrEqual(w.view)
  expect(errors, `${name}: errors in the browser: ${errors.join(' | ')}`).toEqual([])
  errors = []
  await test.info().attach(name, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' })
}

const go = (path: string) => page.goto(`${E2E.staticWeb}#${path}`)

/** A localised string with placeholders filled by HOLE, as a pattern where each hole is any text. */
const HOLE = '\u0000'
const pattern = (s: string) => new RegExp(`^${s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replaceAll(HOLE, '.+')}$`)

test('the demo opens as the auditor: five synthetic units', async () => {
  await go('/units?as=auditor')
  await expect(page.getByRole('heading', { level: 1, name: t('portfolio.title') })).toBeVisible()
  // all five are synthetic, so the chip stands once beside the count and on no card
  await expect(page.locator('.g-page-head').getByText(t('common.marker.synthetic'), { exact: true })).toBeVisible()
  await expect(page.locator('.g-unit-card')).toHaveCount(5)
  await expect(page.locator('.g-unit-card').filter({ hasText: t('common.marker.synthetic') })).toHaveCount(0)
  await screenOk('portfolio')
})

test('the published build has no design kit preview', async () => {
  await go('/kit')                                 // a dev-only page with placeholder values (views/kit)
  await expect(page.getByRole('heading', { level: 1, name: t('app.notFound') })).toBeVisible()
})

test('a unit: calibration from its synthetic bills', async () => {
  await go('/u/1')
  await expect(page.getByRole('heading', { level: 2, name: t('unit.calibration') })).toBeVisible()
  await screenOk('unit overview')
})

test('tomorrow\'s plan, precomputed', async () => {
  await go('/u/1/tomorrow')
  await expect(page.getByRole('heading', { level: 1 }).filter({ hasText: t('supervisor.day.tomorrow') })).toBeVisible()
  await expect(page.getByText(t('supervisor.solver.proven')).first()).toBeVisible()
  // the guarded plan uses what the usual day uses per tonne (vs_usual.usual_kwh_t in the demo file)
  await expect(page.getByText(t('supervisor.numbers.energySame'))).toBeVisible()
  await screenOk('plan tomorrow')
})

test('tomorrow: Plan it live shows the live answer with its measured time; a late solver gives the precomputed plan, labelled', async () => {
  solver = 'live'
  await go('/u/1/tomorrow')
  await page.getByRole('button', { name: t('supervisor.liveSolve.planIt') }).click()
  const rec = JSON.parse(LIVE.plan)
  await expect(page.locator('.sv-live-badge')).toHaveText(
    t('supervisor.liveSolve.badge', { ms: String(rec.live.wall_ms), quality: t('supervisor.solver.proven') }))
  expect(asked.at(-1)).toEqual({ path: '/plan', body: { unit: 'kolhapur_medium', day: 'tomorrow' } })
  await screenOk('plan tomorrow, live')
  solver = 'late'
  try {
    await page.getByRole('button', { name: t('supervisor.liveSolve.planIt') }).click()
    await expect(page.getByRole('status').filter({ hasText: t('supervisor.liveSolve.waking') })).toBeVisible()
    await expect(page.getByText(t('supervisor.liveSolve.fallback', { s: '20' }))).toBeVisible({ timeout: 30_000 })
    await expect(page.locator('.sv-live-badge')).toHaveCount(0)
    await screenOk('plan tomorrow, precomputed after a late solver')
  } finally {
    solver = 'live'
  }
})

test('today: the demand alert of the scripted day', async () => {
  await go('/u/1/today')
  await expect(page.getByText(t('supervisor.md.title')).first()).toBeVisible()
  await screenOk('today with the demand alert')
})

test('today: the demo clock\'s note opens inside the page on a phone, in a unit and on the supervisor link', async () => {
  const size = page.viewportSize()!
  try {
    for (const path of ['/u/1/today', '/s/demo-kolhapur_medium']) {
      for (const width of [360, 390]) {
        await page.setViewportSize({ width, height: 780 })
        await go(path)
        const about = page.locator('details.sv-about')
        // the same route again is no new page: the note can still be open from the last pass
        if (!(await about.evaluate((d) => (d as HTMLDetailsElement).open))) await about.locator('summary').click()
        await expect(about.locator('p')).toBeVisible()
        const scroll = await page.evaluate(() => document.documentElement.scrollWidth)
        expect(scroll, `${path}: the opened note makes the page ${scroll} px wide in a ${width} px window`).toBeLessThanOrEqual(width)
      }
    }
  } finally {
    await page.setViewportSize(size)
  }
})

// The result chart's Now line, as a day slot: read back through the chart's own hour labels (07, 08, ...)
async function nowLineSlot(): Promise<number> {
  return page.locator('.sv-result svg:has(.sv-now)').first().evaluate((svg) => {
    const ticks = [...svg.querySelectorAll('text.sv-axis')].map((e) => ({ slot: Number(e.textContent) * 4, x: Number(e.getAttribute('x')) }))
    const [p, q] = [ticks[0], ticks[ticks.length - 1]]
    const x = Number(svg.querySelector('.sv-now line')!.getAttribute('x1'))
    return p.slot + (x - p.x) * (q.slot - p.slot) / (q.x - p.x)
  })
}
// the badge's quality, from the recorded answer: a plan the planner kept says which one (planning.KEPT)
const KEPT: Record<string, string> = { kept_rule_plan: 'rules', kept_rule_plan_more_heats: 'rulesMoreHeats',
  kept_current_plan: 'current', kept_usual_day: 'usual' }
const quality = (rec: { live: { proven_optimal: boolean; mip_gap: number | null }; plan: { solver: { status?: string } } }) =>
  KEPT[rec.plan.solver.status ?? ''] ? t(`supervisor.solver.kept.${KEPT[rec.plan.solver.status!]}`)
  : rec.live.proven_optimal ? t('supervisor.solver.proven')
  : rec.live.mip_gap == null ? t('supervisor.solver.gapUnknown') : t('supervisor.solver.gap', { gap: HOLE })

test('something changed: a furnace trip later in the day is re-planned live from the screen\'s clock, Now where it was', async () => {
  solver = 'live'
  await go('/u/1/today')
  await go('/u/1/changed')
  const now = (await page.locator('.sv-form .sv-s b').first().textContent())!
  expect(now).toBe(CLOCK)
  await page.getByRole('radio', { name: t('supervisor.changed.kind.furnace_down') }).click()
  await page.getByRole('button', { name: 'B', exact: true }).click()
  await page.getByLabel(t('supervisor.changed.from')).fill('13:00')
  await page.getByLabel(t('supervisor.changed.until')).fill('14:00')
  await page.getByRole('button', { name: t('supervisor.changed.submit') }).click()
  const rec = JSON.parse(LIVE.replan)
  const badge = page.getByText(pattern(t('supervisor.liveSolve.badge', { ms: HOLE, quality: HOLE })))
  await expect(badge).toHaveText(pattern(t('supervisor.liveSolve.badge', { ms: String(rec.live.wall_ms), quality: quality(rec) })))
  expect(rec.plan.solver.status).toBe('Optimal')                   // the recording this test replays: see quality()
  expect(asked.at(-1)).toEqual({ path: '/replan', body: { unit: 'kolhapur_medium', now: CLOCK,
    changes: [{ kind: 'furnace_down', furnace: 'B', from: '13:00', until: '14:00' }] } })
  expect(rec.plan.now).toBe(CLOCK)
  expect(await nowLineSlot()).toBeCloseTo(CLOCK_SLOT, 1)         // the demo clock, not the trip's 13:00
  await expect(page.getByText(t('supervisor.changed.precomputed', { now: 'X' }).split('X')[0].trim())).toHaveCount(0)
  await screenOk('re-plan, live')
})

// Row X4: what the supervisor says goes through the same parser as what they type (e2e cannot speak). The sentence
// leaves out which furnace, so the form comes back filled except for that, and asks for it before it will plan.
const SAID = {
  en: 'furnace down from 1 pm to 2 pm',
  hi: 'फर्नेस दोपहर 1 से 2 बजे तक बंद',
  mr: 'फर्नेस दुपारी एक ते दोन वाजेपर्यंत बंद',
} as const
test('something changed: a typed sentence fills the form, asks for the furnace, then re-plans live', async ({ lang }) => {
  solver = 'live'
  await go('/u/1/today')
  await go('/u/1/changed')
  await expect(page.getByText(t('supervisor.voice.privacy'), { exact: true }).or(page.getByText(t('supervisor.voice.noMic'), { exact: true }))).toBeVisible()
  await page.getByLabel(t('supervisor.voice.typed')).fill(SAID[lang])
  await page.getByRole('button', { name: t('supervisor.voice.read'), exact: true }).click()
  await expect(page.getByRole('radio', { name: t('supervisor.changed.kind.furnace_down') })).toHaveAttribute('aria-checked', 'true')
  await expect(page.getByLabel(t('supervisor.changed.from'), { exact: true })).toHaveValue('13:00')
  await expect(page.getByLabel(t('supervisor.changed.until'), { exact: true })).toHaveValue('14:00')
  await expect(page.getByText(t('supervisor.voice.needs', { fields: t('supervisor.voice.need.furnace') }))).toBeVisible()
  const submit = page.getByRole('button', { name: t('supervisor.changed.submit') })
  await expect(submit).toBeDisabled()
  await page.getByRole('button', { name: 'B', exact: true }).click()
  await expect(submit).toBeEnabled()
  await submit.click()
  expect(asked.at(-1)).toEqual({ path: '/replan', body: { unit: 'kolhapur_medium', now: CLOCK,
    changes: [{ kind: 'furnace_down', furnace: 'B', from: '13:00', until: '14:00' }] } })
  await expect(page.getByText(pattern(t('supervisor.liveSolve.badge', { ms: HOLE, quality: HOLE })))).toBeVisible()
  expect(await nowLineSlot()).toBeCloseTo(CLOCK_SLOT, 1)
})

test('something changed: a late solver says it is waking, then gives the precomputed re-plan with its label', async () => {
  solver = 'late'
  try {
    await go('/u/1/today')                 // away first: the same address again would keep the last result on screen
    await go('/u/1/changed')
    await page.getByRole('radio', { name: t('supervisor.changed.kind.furnace_down') }).click()
    await page.getByRole('button', { name: t('supervisor.changed.submit') }).click()
    await expect(page.getByRole('status').filter({ hasText: t('supervisor.liveSolve.waking') })).toBeVisible()
    await expect(page.getByText(t('supervisor.changed.precomputed', { now: 'X' }).split('X')[0].trim()))
      .toBeVisible({ timeout: 30_000 })
    await expect(page.getByText(t('supervisor.liveSolve.fallback', { s: '20' }))).toBeVisible()
    await screenOk('re-plan, precomputed after a late solver')
    await page.getByRole('button', { name: t('supervisor.changed.again') }).click()
    await page.getByRole('radio', { name: t('supervisor.changed.kind.extra_heats') }).click()
    await page.getByRole('button', { name: t('supervisor.changed.submit') }).click()
    const status = page.getByRole('status').filter({ hasText: t('supervisor.changed.needsLocal') })
    await expect(status).toBeVisible({ timeout: 30_000 })
    await expect(status.getByRole('link', { name: t('common.runLocally') })).toBeVisible()
    await expect(page.getByText(t('supervisor.liveSolve.fallbackNone', { s: '20' }))).toBeVisible()
    await screenOk('a change that runs locally, after a late solver')
  } finally {
    solver = 'live'
  }
})

test('the meter: the scripted day plays back, with its demand alert', async () => {
  await go('/u/1/live')
  await expect(page.getByText(t('supervisor.live.precomputed'))).toBeVisible()
  await expect(page.getByText(t('supervisor.live.scenario'))).toBeVisible()
  await expect(page.getByText(t('supervisor.md.title')).first()).toBeVisible({ timeout: 20_000 })
  await expect(page.getByText(t('supervisor.live.faultsLocal'))).toBeVisible()
  await screenOk('meter playback')
})

test('owner card, workbench, pre-DPR, cluster and pilot', async () => {
  await go('/u/1/card')
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(new RegExp(`${t('owner.titleBenefit')}|${t('owner.title', { month: '.+' })}`))
  // P7: solar on the roof, as one row; its sentence opens under "How we know" in that row
  const solar = page.locator('section.ow-solar')
  await expect(solar.getByText(t('owner.solar.row', { pv: 'X' }).split('X')[0].trim())).toBeVisible()
  await solar.locator('summary', { hasText: t('common.howWeKnow') }).click()
  await expect(solar.getByText(t('owner.solar.line', { kwp: 'X' }).split('X')[0].trim())).toBeVisible()
  // the example month, folded, says the fleet figure is the one to expect
  await page.locator('summary', { hasText: t('owner.exampleTitle', { month: 'X' }).split('X')[0].trim() }).click()
  await expect(page.getByText(t('owner.exampleNote'))).toBeVisible()
  // P10: the demo's measured day exists once `galai demo-data` has written it (index.json units.<key>.heats)
  const heats = !!(await (await page.request.get(`${E2E.staticWeb}demo/index.json`)).json()).units?.kolhapur_medium?.heats
  if (heats) await expect(page.getByText(t('owner.heats.line', { v: 'X', e: 'Y' }).split('X')[0].trim())).toBeVisible()
  await expect(page.locator('main nav.r9-links a[href="#/u/1/mv"]')).toHaveText(t('app.nav.mv'))   // the savings check, one tap from the card
  await screenOk('owner card')
  await go('/u/1/workbench')
  await expect(page.getByRole('heading', { level: 1, name: t('auditor.title') })).toBeVisible()
  await expect(page.getByRole('heading', { name: t('auditor.ecmTitle') })).toBeVisible()
  // the unit's other screens are its tabs; the workbench header keeps one action, the pre-DPR
  // the pre-DPR one tap away: the header's print button on a desktop, the unit's tab bar on a phone (which carries it there)
  await expect(page.locator('main a[href="#/u/1/dpr"]').filter({ visible: true }).first()).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(t('auditor.apfcCard.title').replace(/[()]/g, '\\$&')) })).toBeVisible()   // P12
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(t('auditor.solar.title')) })).toBeVisible()   // P7
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(t('auditor.heats.title')) })).toBeVisible()   // P10
  // the cards fold to their one-line conclusion: open the one being checked, as a reader would
  await page.locator('main #heats > summary').click()
  await expect(heats
    ? page.getByText(pattern(t('auditor.heats.dayTitle', { date: HOLE, n: HOLE, flagged: HOLE })))
    : page.getByText(t('auditor.heats.noData'))).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(t('auditor.cdCard.title').replace(/[()]/g, '\\$&')) })).toBeVisible()   // P11
  await page.locator('main #cd > summary').click()
  await expect(page.getByText(t('auditor.cdCard.curveTitle'))).toBeVisible()
  // the contract demand's rule and sources (long labels, a long URL) open inside the window on a phone too
  await page.locator('main details > summary', { hasText: t('auditor.cdCard.sources') }).click()
  const cdSources = page.locator('main details[open] dl.r9-kv').first()
  await expect(cdSources).toBeVisible()
  await page.locator('main details').evaluateAll((ds) => ds.forEach((d) => { (d as HTMLDetailsElement).open = true }))   // and every other box
  const over = await page.evaluate((vw) => [...document.querySelectorAll('main dl.r9-kv dd')]
    .filter((d) => d.getBoundingClientRect().right > vw + 1).map((d) => d.textContent?.slice(0, 40)), page.viewportSize()!.width)
  expect(over, 'source lines past the edge of the window').toEqual([])
  // the Schneider product class beside the APFC and compressor findings, each with its public source
  for (const id of ['apfc', 'vfd_compressor']) {
    const line = page.locator(`main [data-class="${id}"]`)
    await expect(line).toContainText(t(`auditor.schneider.${id}`))
    await expect(line.getByRole('link', { name: t('auditor.schneider.source') })).toHaveAttribute('href', /^https?:\/\//)
  }
  await screenOk('workbench')
  await go('/u/1/dpr')
  await expect(page.getByRole('heading', { level: 1, name: t('auditor.dprTitle') })).toBeVisible()
  await screenOk('pre-DPR')
  await go('/cluster')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  // the reserve-window tile follows the sign of its low end in the data: more or less than the usual day, never a minus
  const rw = JSON.parse(readFileSync(new URL('../src/data/views.json', import.meta.url), 'utf8')).cluster.grid.reserve_window_mw
  const rwKey = rw.low < 0 ? 'cluster.grid.reserveMixed' : 'cluster.grid.reserve'
  const rwText = t(rwKey, { hours: 'X' }).split('X').map((x) => x.trim()).sort((a, b) => b.length - a.length)[0]
  await expect(page.locator('.cl-tile .k-tile-label').filter({ hasText: rwText }).first()).toBeVisible()
  await screenOk('cluster')
  await go('/pilot')
  await expect(page.getByRole('heading', { level: 1, name: t('pilot.title') })).toBeVisible()
  await expect(page.getByText(t('pilot.notComputed')).or(page.locator('summary', { hasText: t('pilot.howTitle') }))).toBeVisible()
  await screenOk('pilot')
})

test('every table fits its card on a desktop; on a phone a wider one scrolls inside its card, first column in view', async () => {
  const wide = page.viewportSize()!.width >= 1000
  for (const path of ['/u/1/workbench', '/u/1/whatif']) {
    await go(path)
    await page.waitForLoadState('networkidle')
    await expect(page.locator('main table').first()).toBeAttached()
    for (let k = 0; k < 4; k++) await page.evaluate(() => document.querySelectorAll('main details:not([open])').forEach((d) => { (d as HTMLDetailsElement).open = true }))
    const tables = await page.evaluate(() => [...document.querySelectorAll('main table')].flatMap((tb) => {
      const card = tb.closest('.k-card, .g-card')   // the workbench's folds and KCards, What if's Cards
      const r = tb.getBoundingClientRect()
      if (!card || r.width === 0) return []
      const c = card.getBoundingClientRect()
      let sc = tb.parentElement
      while (sc && sc !== card && !['auto', 'scroll'].includes(getComputedStyle(sc).overflowX)) sc = sc.parentElement
      const scroller = sc && sc !== card ? sc : null
      const first = tb.querySelector('tbody tr > :first-child')
      return [{ head: (tb.querySelector('th')?.textContent ?? '').trim(), over: Math.round(r.right - c.right),
        scrollerInside: scroller ? scroller.getBoundingClientRect().right <= c.right + 1 : false,
        sticky: first ? getComputedStyle(first).position === 'sticky' : false }]
    }))
    expect(tables.length, `${path}: tables found`).toBeGreaterThan(0)
    for (const x of tables) {
      if (wide) expect(x.over, `${path}: table "${x.head}" runs ${x.over} px past its card`).toBeLessThanOrEqual(1)
      else if (x.over > 1) {
        expect(x.scrollerInside, `${path}: table "${x.head}" is wider than its card and does not scroll inside it`).toBe(true)
        expect(x.sticky, `${path}: table "${x.head}" scrolls without keeping its first column in view`).toBe(true)
      }
    }
  }
})

test('the owner: no workbench link; the cluster opens a unit as the demo auditor', async () => {
  await go('/u/1/card?as=owner')                  // '?as' switches the demo session from the auditor to the owner
  await expect(page.locator('main nav.r9-links a[href="#/u/1/mv"]')).toHaveText(t('app.nav.mv'))
  await expect(page.locator('main nav.r9-links a[href$="/workbench"]')).toHaveCount(0)   // the workbench is the auditor's
  await screenOk('owner card as the owner')
  await go('/cluster')
  const toWorkbench = 'a[href$="/workbench?as=auditor"]'
  const unitLink = page.locator(`main ${toWorkbench}`).first()
  await page.locator('main details.r9-table', { has: page.locator(toWorkbench) }).locator('summary').click()   // the units table opens on a tap
  await expect(unitLink).toBeVisible()
  await unitLink.click()
  await expect(page.getByRole('heading', { level: 1, name: t('auditor.title') })).toBeVisible()
  await screenOk('workbench from the cluster')
})

test('on paper: no demo strip, menus or tour bar, and every folded box opens', async () => {
  for (const path of ['/u/1/dpr', '/u/1/today/print', '/u/1/workbench']) {
    await go(path)
    await page.waitForLoadState('networkidle')
    await page.emulateMedia({ media: 'print' })
    for (const sel of ['.k-demo', '.g-top', '.g-unitbar', '.g-unithead', '.g-tabbar', '.tb']) {
      expect(await page.locator(sel).filter({ visible: true }).count(), `${path}: ${sel} shows on paper`).toBe(0)
    }
    // the unit bar is off paper, so the page names the unit itself: the sheets always, a unit screen through its
    // header line (which the unit bar makes redundant on screen only)
    await expect(page.locator('main'), `${path}: the unit's name on paper`).toContainText(t('common.unitName.kolhapur_medium').split(',')[0])
    if (path === '/u/1/workbench') {
      expect(await page.locator('main .g-unit-line').filter({ visible: true }).count(), `${path}: the unit line prints`).toBeGreaterThan(0)
    }
    const closed = await page.locator('main details:not([open])').count()
    await page.evaluate(() => window.dispatchEvent(new Event('beforeprint')))   // a scripted print fires none of its own
    expect(await page.locator('main details:not([open])').count(), `${path}: a folded box stays closed on paper`).toBe(0)
    await page.evaluate(() => window.dispatchEvent(new Event('afterprint')))
    await expect.poll(() => page.locator('main details:not([open])').count(), { message: `${path}: the boxes close again after printing` }).toBe(closed)
    await page.emulateMedia({ media: 'screen' })
    if (path === '/u/1/workbench') {
      expect(await page.locator('main .g-unit-line').filter({ visible: true }).count(), `${path}: the unit bar names the unit on screen`).toBe(0)
    }
  }
})

// The day's lanes and kVA charts (A1-A5 of the floor polish): every heat's number, labels apart, "now" under the
// labels, the solver's chip on one line, and the print sheet's chips together. Each static project: en/hi, 360/1280.
test('the day\'s pictures: every heat numbered, no label on another or cut by a line', async () => {
  /** Labels in the kVA charts (drawn ones, not the hidden copies that are measured) that overlap. */
  const clashes = () => page.evaluate(() => {
    const out: string[] = []
    for (const svg of document.querySelectorAll('svg.sv-load')) {
      const boxes = [...svg.querySelectorAll('.sv-limit text, .sv-mark text, .sv-load-point text')]
        .filter((e) => !e.closest('[visibility="hidden"]')).map((e) => ({ s: e.textContent, r: e.getBoundingClientRect() }))
      boxes.forEach((p, i) => boxes.slice(i + 1).forEach((q) => {
        if (p.r.left < q.r.right && q.r.left < p.r.right && p.r.top < q.r.bottom && q.r.top < p.r.bottom) out.push(`${p.s} / ${q.s}`)
      }))
    }
    return out
  })
  for (const day of ['tomorrow', 'today']) {
    await go(`/u/1/${day}?as=auditor`)
    await expect(page.locator('.sv-day g.sv-heat').first()).toBeAttached()
    // the number of every heat is drawn, on its bar or above it, at any width
    const heats = await page.locator('.sv-day g.sv-heat').count()
    const ids = (await page.locator('.sv-day .sv-heat-id').allTextContents()).map((s) => s.replace(/^H/, ''))
    expect(new Set(ids).size, `${day}: ${heats} heats, numbers drawn: ${ids.join(' ')}`).toBe(heats)
    expect(await clashes(), `${day}: chart labels on each other`).toEqual([])
  }
  // today's "now" runs under the heats and never through a time, an hour or a band's label
  const cut = await page.evaluate(() => {
    const svg = document.querySelector('.sv-day svg:has(.sv-now)')!
    const lines = [...svg.querySelectorAll('.sv-now line')].map((l) => l.getBoundingClientRect())
    const labels = [...svg.querySelectorAll('.sv-time, .sv-zone, .sv-axis')].map((e) => ({ s: e.textContent, r: e.getBoundingClientRect() }))
    return labels.filter(({ r }) => lines.some((l) => l.left < r.right && r.left < l.right && l.top < r.bottom && r.top < l.bottom)).map((x) => x.s)
  })
  expect(cut, 'labels the now line runs through').toEqual([])
  // the solver's chip in the Heats tile is one line
  const chipLines = await page.evaluate(() => {
    const pill = document.querySelector('.sv-tiles .k-tile-note .pill')!
    const r = document.createRange(); r.selectNodeContents(pill)
    return new Set([...r.getClientRects()].map((b) => Math.round(b.top))).size
  })
  expect(chipLines, `"${t('supervisor.solver.proven')}" wraps`).toBe(1)
  // the meter's alert and trip labels, at the alert and at the trip
  await go('/u/1/live?as=auditor')
  for (const key of ['supervisor.live.toAlert', 'supervisor.live.toTrip']) {
    await page.getByRole('button', { name: t(key) }).click()
    await expect(page.locator('svg.sv-load .sv-mark').first()).toBeAttached()
    await page.waitForTimeout(300)          // the labels are placed again once their widths are measured
    expect(await clashes(), `meter after "${t(key)}": chart labels on each other`).toEqual([])
  }
  // on paper the day's state chips sit together
  await go('/u/1/tomorrow/print?as=auditor')
  await expect(page.locator('.sv-nums .sv-flags .pill').first()).toBeVisible()
  await page.emulateMedia({ media: 'print' })
  const gap = await page.evaluate(() => {
    const [p, q] = [...document.querySelectorAll('.sv-nums .sv-flags .pill')].map((e) => e.getBoundingClientRect())
    return q ? Math.max(0, q.top - p.bottom) : 0
  })
  await page.emulateMedia({ media: 'screen' })
  expect(gap, 'space between the print sheet\'s chips').toBeLessThanOrEqual(10)
  await go('/u/1/today?as=auditor')
  await screenOk('the day\'s pictures')
})

// A small phone (360x640): above the tab bar, the owner card shows its figure, its sentence and the heading and first
// line of the next thing to do; the workbench shows its first two findings. One project runs it, in en, hi and mr.
test('a small phone shows the answer first: the owner card and the workbench', async ({ browser }) => {
  test.skip(test.info().project.name !== 'static-en-360', 'checked once, in English, Hindi and Marathi')
  for (const lang of ['en', 'hi', 'mr'] as const) {
    const ctx = await browser.newContext({ viewport: { width: 360, height: 640 }, isMobile: true, hasTouch: true })
    await ctx.addInitScript((l) => { try { localStorage.setItem('galai.lang', l) } catch { /* about:blank */ } }, lang)
    const p = await ctx.newPage()
    await p.goto(`${E2E.staticWeb}#/u/1/card?as=owner`)
    await p.waitForLoadState('networkidle')
    await expect(p.locator('.ow-action')).toBeAttached()
    const card = await p.evaluate(() => {
      const bottom = (sel: string) => document.querySelector(sel)?.getBoundingClientRect().bottom ?? Infinity
      const action = document.querySelector('.ow-action')!
      const range = document.createRange(); range.selectNodeContents(action)
      const actionCard = action.closest('section')!.querySelector('.k-h2')!
      return { bar: document.querySelector('.g-tabbar')!.getBoundingClientRect().top, fig: bottom('.k-fig'), sentence: bottom('.k-lead-text'),
        heading: actionCard.getBoundingClientRect().bottom, line1: range.getClientRects()[0].bottom }
    })
    for (const k of ['fig', 'sentence', 'heading', 'line1'] as const) {
      expect(card[k], `${lang} owner card: ${k} above the tab bar (${Math.round(card[k])} > ${card.bar})`).toBeLessThanOrEqual(card.bar)
    }
    await p.goto(`${E2E.staticWeb}#/u/1/workbench?as=auditor`)
    await p.waitForLoadState('networkidle')
    await expect(p.locator('.k-ranked tbody tr').nth(1)).toBeAttached()
    const wb = await p.evaluate(() => ({ bar: document.querySelector('.g-tabbar')!.getBoundingClientRect().top,
      rows: [...document.querySelectorAll('.k-ranked tbody tr')].slice(0, 2).map((r) => r.getBoundingClientRect().bottom) }))
    for (const [i, b] of wb.rows.entries()) {
      expect(b, `${lang} workbench: finding ${i + 1} above the tab bar (${Math.round(b)} > ${wb.bar})`).toBeLessThanOrEqual(wb.bar)
    }
    await ctx.close()
  }
})

test('onboarding works in the browser; reading a bill PDF says it runs locally', async () => {
  const name = `Demo Castings ${test.info().project.name}`
  await go('/units/new')
  await page.getByLabel(t('wizard.unit.name')).fill(name)
  await page.getByRole('button', { name: t('wizard.next') }).click()
  await page.getByRole('radio', { name: t('wizard.bill.pdf') }).check()
  await page.getByLabel(t('wizard.bill.file')).setInputFiles(E2E.billPdf)
  await page.getByRole('button', { name: t('wizard.next') }).click()
  await page.getByLabel(t('wizard.furnaces.capacity')).fill('1')
  await page.getByRole('button', { name: t('wizard.next') }).click()
  await page.getByRole('button', { name: t('wizard.next') }).click()
  await page.getByLabel(t('wizard.output.tonnage')).fill('240')
  await page.getByRole('button', { name: t('wizard.next') }).click()
  await page.getByRole('button', { name: t('wizard.create') }).click()
  await expect(page.getByRole('heading', { level: 1, name: t('wizard.doneTitle', { name }) })).toBeVisible()
  const alert = page.getByRole('alert').filter({ hasText: t('common.error.needs_server') })
  await expect(alert).toBeVisible()
  await expect(alert.getByRole('link', { name: t('common.runLocally') })).toBeVisible()
  await screenOk('onboarded in the browser')
})

test('the bill check: recorded SIE reads, one photo accepted to the paisa and one mixed-pages bill rejected', async () => {
  await go('/demo/bill')
  const reader = page.getByRole('region', { name: t('proof.reader.title') })
  await expect(reader).toBeVisible()
  await expect(reader.getByText(t('proof.reader.recordedNote'))).toBeVisible()
  await expect(reader.getByRole('heading', { level: 3, name: t('proof.reader.beatAccepted') })).toBeVisible()
  await expect(reader.getByRole('heading', { level: 3, name: t('proof.reader.beatCompleted') })).toBeVisible()
  await expect(reader.getByRole('heading', { level: 3, name: t('proof.reader.beatRejected') })).toBeVisible()
  await expect(reader.getByText(`${t('proof.reader.afterTyped')} ✓`)).toBeVisible()
  await screenOk('bill reader beats')
})

test('the guided tour: Take the tour starts a bar that walks the eight steps, one screen each', async () => {
  await go('/')
  await page.getByRole('link', { name: t('home.takeTour') }).click()
  const bar = page.getByRole('complementary', { name: t('tour.bar.label') })
  // each step's screen; the documents step is on GitHub, so the bar stays where it is and shows the link
  const steps: Array<[string, RegExp]> = [
    ['bill', /#\/demo\/bill$/], ['plan', /#\/s\/demo-kolhapur_medium\/tomorrow$/], ['alert', /#\/s\/demo-kolhapur_medium\/live\?at=alert$/],
    ['heats', /#\/u\/kolhapur_medium\/workbench\?as=auditor$/], ['solar', /#\/s\/demo-kolhapur_medium$/], ['pilot', /#\/pilot$/],
    ['mv', /#\/u\/kolhapur_medium\/mv\?as=auditor$/], ['docs', /#\/u\/kolhapur_medium\/mv\?as=auditor$/],
  ]
  for (const [k, [key, url]] of steps.entries()) {
    const count = bar.getByText(t('tour.bar.count', { n: k + 1, total: steps.length }))
    await expect(count).toBeVisible()
    await expect(bar.getByText(t(`tour.step.${key}.title`)).first()).toBeVisible()
    await expect(page).toHaveURL(url)
    if (key === 'plan') { await page.reload(); await expect(count).toBeVisible() }   // the tour survives a reload
    if (key === 'heats') await expect(page.locator('main details#heats')).toHaveAttribute('open', '')   // the card the step is about, opened
    if (key === 'docs') await expect(bar.getByRole('link', { name: t('tour.step.docs.title') }).first()).toHaveAttribute('href', /docs\/METHODOLOGY\.md$/)
    await screenOk(`tour step ${k + 1}`)
    await bar.getByRole('button', { name: k === steps.length - 1 ? t('tour.bar.finish') : t('tour.bar.next') }).click()
  }
  await expect(page).toHaveURL(/#\/$/)   // Finish returns to Home and ends the tour
  await expect(bar).toHaveCount(0)
})

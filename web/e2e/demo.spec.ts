// The demo story, end to end (row 10b): sign in as the auditor, the portfolio,
// onboard a unit from the public MSEDCL bill PDF (the paisa line), plan
// tomorrow, the live meter in the scripted demo scenario (demand alert, a
// furnace trip re-planned live), the owner card, the workbench, the pre-DPR
// print page and the cluster view. Every screen fails the run on a console
// error, an uncaught exception or a page wider than the window.
import { expect, test as base, type Page } from '@playwright/test'
import { E2E } from './env'
import { strings, type Lang } from './i18n'
import { startRig } from './rig'

export const test = base.extend<{ lang: Lang }>({ lang: ['en', { option: true }] })

test.describe.configure({ mode: 'serial' })

let page: Page
let t: Awaited<ReturnType<typeof strings>>
let errors: string[] = []
let unitId = ''              // Kolhapur medium, the demo unit (found from the portfolio, not assumed)
let newUnitId = ''           // the unit onboarded from the bill PDF

test.beforeAll(async ({ browser, lang, viewport, isMobile, hasTouch }) => {
  t = await strings(lang)
  const ctx = await browser.newContext({ viewport, isMobile, hasTouch })
  await ctx.addInitScript((l) => localStorage.setItem('galai.lang', l), lang)
  page = await ctx.newPage()
  page.on('console', (m) => { if (m.type() === 'error') errors.push(`console: ${m.text()}`) })
  page.on('pageerror', (e) => errors.push(`exception: ${e.message}`))
})

test.afterAll(async () => { await page?.context().close() })

/** No error since the last check, no horizontal page scroll, and a screenshot for the report. */
async function screenOk(name: string) {
  await page.waitForLoadState('networkidle')
  // the window as set, not window.innerWidth: a phone zooms out to fit a page that is too wide, and innerWidth grows with it
  const w = { scroll: await page.evaluate(() => document.documentElement.scrollWidth), view: page.viewportSize()!.width }
  expect(w.scroll, `${name}: page is ${w.scroll} px wide in a ${w.view} px window`).toBeLessThanOrEqual(w.view)
  expect(errors, `${name}: errors in the browser: ${errors.join(' | ')}`).toEqual([])
  errors = []
  await test.info().attach(name, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' })
}

test('sign in as the auditor', async () => {
  await page.goto('/#/login')
  await page.getByLabel(t('auth.username')).fill('auditor@demo')
  await page.getByLabel(t('auth.password')).fill(E2E.password)
  await page.getByRole('button', { name: t('auth.signIn') }).click()
  await expect(page.getByRole('heading', { level: 1, name: t('portfolio.title') })).toBeVisible()
  await screenOk('portfolio')
})

test('the portfolio lists the five synthetic units', async () => {
  // the five seeded units; units the other projects onboarded share the database. The synthetic chip stands
  // once beside the count when every listed unit is synthetic, else on each synthetic unit's card
  const cards = page.locator('.g-unit-card')
  await expect(cards.first()).toBeAttached()
  if (await page.locator('.g-page-head').getByText(t('common.marker.synthetic'), { exact: true }).count()) await expect(cards).toHaveCount(5)
  else await expect(cards.filter({ hasText: t('common.marker.synthetic') })).toHaveCount(5)
  const kolhapur = cards.filter({ hasText: t('common.unitName.kolhapur_medium').split(',')[0] })   // the short name, as this language shows it
  const href = await kolhapur.getAttribute('href')
  unitId = href!.match(/#\/u\/(\d+)/)![1]
  await expect(kolhapur).toContainText(t('portfolio.rsT'))
})

test('onboard a unit from the public MSEDCL bill PDF: the bill matches to the paisa', async () => {
  const name = `E2E Castings ${test.info().project.name}`
  await page.goto('/#/units/new')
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
  await screenOk('wizard review')
  await page.getByRole('button', { name: t('wizard.create') }).click()
  await expect(page.getByRole('heading', { level: 1, name: t('wizard.doneTitle', { name }) })).toBeVisible()
  await expect(page.getByText(t('unit.calibration')).first()).toBeVisible()
  await screenOk('wizard result')
  await page.getByRole('button', { name: t('wizard.openUnit') }).click()
  await expect(page.getByRole('status').filter({ hasText: t('bill.rec.ok', { total: 'Rs 3,54,798.96' }) })).toBeVisible()
  newUnitId = page.url().match(/#\/u\/(\d+)/)![1]
  await page.getByText(t('bill.rec.show')).click()
  await expect(page.getByRole('row', { name: new RegExp(t('bill.line.duty')) })).toContainText('Rs 24,361.62')
  await screenOk('new unit with its bill')
})

test('an open-access bill: the supply part to the paisa, the open-access part line by line', async () => {
  await page.goto(`/#/u/${newUnitId}/bills/new`)
  await page.getByLabel(t('wizard.bill.file')).setInputFiles(E2E.oaBillPdf)
  await page.getByRole('button', { name: t('bill.save') }).click()
  await expect(page.getByRole('status').filter({ hasText: t('bill.rec.okSupply', { total: 'Rs 9,46,766.08' }) })).toBeVisible({ timeout: 30_000 })
  const part = page.getByRole('region', { name: t('bill.oa.title') })
  await expect(part.getByRole('row', { name: new RegExp(t('bill.oa.line.wheeling')) })).toContainText(t('bill.oa.status.reproduced'))
  await expect(part.getByRole('row', { name: new RegExp(t('bill.oa.line.duty')) })).toContainText(t('bill.oa.status.notReproduced'))
  await screenOk('open-access bill')
})

test('plan tomorrow for the demo unit', async () => {
  await page.goto(`/#/u/${unitId}/tomorrow`)
  const make = page.getByRole('button', { name: t('supervisor.makePlan.tomorrow') })
  const planned = page.getByRole('heading', { level: 1 }).filter({ hasText: t('supervisor.day.tomorrow') })
  await expect(make.or(planned)).toBeVisible()
  if (await make.isVisible()) await make.click()
  await expect(planned).toBeVisible({ timeout: 30_000 })
  // proven, within a gap, not yet checked, or a kept plan: whichever the solver reached, it is said
  const solver = [t('supervisor.solver.proven'), t('supervisor.solver.gapUnknown'), t('supervisor.solver.gap', { gap: '\u0000' }),
    ...['rules', 'rulesMoreHeats', 'current', 'usual'].map((k) => t(`supervisor.solver.kept.${k}`))]
    .map((x) => x.replace(/[.*+?^${}()|[\]\\]/g, '\\$&').replace('\u0000', '.+')).join('|')
  await expect(page.getByText(new RegExp(solver)).first()).toBeVisible()
  await screenOk('plan tomorrow')
})

test('live meter, scripted demo: the demand alert, then a furnace trip re-planned live', async () => {
  test.setTimeout(240_000)                               // two rig boots (one to read the cue), then the alert and a re-plan
  const rig = await startRig()
  try {
    await page.goto(`/#/u/${unitId}/live`)
    await expect(page.getByText(t('supervisor.live.label'))).toBeVisible()
    await expect(page.getByText(t('supervisor.live.scenario'))).toBeVisible()
    await expect(page.getByText(t('supervisor.md.title')).first()).toBeVisible()
    await screenOk('live meter with the demand alert')
    await page.getByRole('button', { name: t('supervisor.live.fault.furnace_trip', { f: 'A', min: 30 }) }).click()
    await expect(page.getByRole('heading', { name: t('supervisor.live.replans') })).toBeVisible({ timeout: 30_000 })
    await screenOk('live meter after the trip')
  } finally {
    await rig.stop()
  }
})

test('the owner card', async () => {
  await page.goto(`/#/u/${unitId}/card`)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(new RegExp(`${t('owner.titleBenefit')}|${t('owner.title', { month: '.+' })}`))
  // P7: solar on the roof, as one row; its sentence opens under "How we know" in that row
  const solar = page.locator('section.ow-solar')
  await expect(solar.getByText(t('owner.solar.row', { pv: 'X' }).split('X')[0].trim())).toBeVisible()
  await solar.locator('summary', { hasText: t('common.howWeKnow') }).click()
  await expect(solar.getByText(t('owner.solar.line', { kwp: 'X' }).split('X')[0].trim())).toBeVisible()
  await screenOk('owner card')
})

test('the auditor workbench', async () => {
  await page.goto(`/#/u/${unitId}/workbench`)
  await expect(page.getByRole('heading', { level: 1, name: t('auditor.title') })).toBeVisible()
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(t('auditor.solar.title')) })).toBeVisible()   // P7
  // P10: the demo unit's measured heats (the API stores them on the first request, about 5 s)
  await expect(page.getByRole('heading', { level: 2, name: new RegExp(t('auditor.heats.title')) })).toBeVisible({ timeout: 30_000 })
  await page.locator('main #heats > summary').click()   // the card folds to its one line; open it
  await expect(page.getByText(t('auditor.heats.kwhT')).first()).toBeVisible({ timeout: 30_000 })
  await screenOk('workbench')
})

test('the pre-DPR print page', async () => {
  await page.goto(`/#/u/${unitId}/dpr`)
  await expect(page.getByRole('heading', { level: 1, name: t('auditor.dprTitle') })).toBeVisible()
  await screenOk('pre-DPR')
})

test('the cluster view', async () => {
  await page.goto('/#/cluster')
  await expect(page.getByRole('heading', { level: 1 })).toContainText(t('cluster.title', { cluster: 'X' }).replace(/^X/, '').trim().slice(0, 12))
  await screenOk('cluster')
})

test('the simulated pilot (P17): results, or a plain note before it has run', async () => {
  await page.goto('/#/pilot')
  await expect(page.getByRole('heading', { level: 1, name: t('pilot.title') })).toBeVisible()
  await expect(page.getByText(t('pilot.notComputed')).or(page.locator('summary', { hasText: t('pilot.howTitle') }))).toBeVisible()
  await screenOk('pilot')
})

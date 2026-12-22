// The README's screenshots, from the static demo as GitHub Pages serves it: one command, the same picture each time.
//
//   cd web && npm run shots            # builds the static site, serves it, writes docs/screenshots/readme_*.png
//   npm run shots -- hero              # only the pictures whose name contains "hero"
//
// Fixed: the window sizes, the language, the shared demo unit, the browser clock and the hosted live solver's
// answers (the recorded fixtures in src/fixtures/live/; no request leaves the machine). Chrome, as in the e2e.
// Each picture is a row of panels on the page colour, composed in the browser, so nothing outside npm is needed.
import { execFileSync, spawn } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { chromium } from '@playwright/test'

const WEB = resolve(dirname(fileURLToPath(import.meta.url)), '..')
const OUT = process.env.SHOTS_OUT ?? resolve(WEB, '..', 'docs', 'screenshots')   // SHOTS_OUT: a trial run elsewhere
const PORT = 4371
const BASE = `http://127.0.0.1:${PORT}/galai/`
const UNIT = 'demo-kolhapur_medium'                       // the shared link's unit, as in the demo video
const CLOCK = new Date('2026-11-12T11:00:00+05:30')      // the scripted demo day
const BG = readFileSync(join(WEB, 'src', 'index.css'), 'utf8').match(/--bg:\s*(#[0-9a-fA-F]{3,8})/)[1]

const PHONE = { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }
const DESK = { viewport: { width: 1366, height: 768 }, deviceScaleFactor: 2 }

// name -> panels; a panel is [language, size, route, optional action, optional clip: a height in CSS px from the top,
// or a function of the page that returns the rectangle to keep]
const SHOTS = {
  // the 1366 layout keeps each heat's start time on the lanes; the shot keeps the tiles and the day's lanes down to the legend
  readme_hero: [
    ['en', { ...DESK, viewport: { width: 1366, height: 1400 } }, `/s/${UNIT}/tomorrow`, null, around('.sv-o-tiles', '.sv-o-day .sv-legend')],
  ],
  // the README shows this one below 700 px; the tall window keeps the phone's bottom bar below the legend
  'readme_hero.phone': [
    ['en', { ...PHONE, viewport: { width: 360, height: 1400 } }, `/s/${UNIT}/tomorrow`, null, around('.sv-o-tiles', '.sv-o-day .sv-legend', 12)],
  ],
  readme_languages: [
    ['en', PHONE, `/s/${UNIT}/tomorrow`],
    ['hi', PHONE, `/s/${UNIT}/tomorrow`],
    ['mr', PHONE, `/s/${UNIT}/tomorrow`],
  ],
  readme_bill_check: [
    ['en', { ...DESK, viewport: { width: 1200, height: 800 } }, '/demo/bill', null, 760],
  ],
}

// the rectangle from the top left of `from` to the bottom right of `to`, the width of `from`, with a margin
// (a small one below, so the next heading stays out)
function around(from, to, pad = 16, below = 4) {
  return async (page) => {
    const a = await page.locator(from).first().boundingBox()
    const b = await page.locator(to).first().boundingBox()
    if (!a || !b) throw new Error(`no ${a ? to : from} on the page`)
    const x = Math.max(0, a.x - pad), y = Math.max(0, a.y - pad)
    return { x, y, width: a.width + 2 * pad, height: b.y + b.height + below - y }
  }
}

const LIVE = {
  plan: readFileSync(join(WEB, 'src', 'fixtures', 'live', 'kolhapur_medium.plan.json'), 'utf8'),
  replan: readFileSync(join(WEB, 'src', 'fixtures', 'live', 'kolhapur_medium.replan.json'), 'utf8'),
}
const CORS = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Allow-Methods': 'POST' }

async function panel(browser, [lang, size, route, act, clip], tmp, i) {
  const ctx = await browser.newContext({ ...size, baseURL: BASE, locale: lang === 'en' ? 'en-IN' : `${lang}-IN`, timezoneId: 'Asia/Kolkata' })
  await ctx.addInitScript((l) => localStorage.setItem('galai.lang', l), lang)
  await ctx.clock.setFixedTime(CLOCK)
  await ctx.route('https://*.modal.run/**', async (r) => {
    if (r.request().method() === 'OPTIONS') return r.fulfill({ status: 204, headers: CORS })
    const body = new URL(r.request().url()).pathname === '/plan' ? LIVE.plan : LIVE.replan
    return r.fulfill({ status: 200, headers: { ...CORS, 'Content-Type': 'application/json' }, body })
  })
  const page = await ctx.newPage()
  const errors = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto(`${BASE}#${route}`)
  await page.waitForLoadState('networkidle')
  await page.evaluate(() => document.fonts.ready)
  await page.waitForTimeout(500)
  if (act) await act(page)
  const wide = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  if (wide > 0) throw new Error(`${route} (${lang}): the page is ${wide} px wider than the window`)
  if (errors.length) throw new Error(`${route} (${lang}): ${errors[0]}`)
  const file = join(tmp, `panel${i}.png`)
  const { width, height } = size.viewport
  const box = typeof clip === 'function' ? await clip(page) : { x: 0, y: 0, width, height: Math.min(clip ?? height, height) }
  await page.screenshot({ path: file, clip: box })
  await ctx.close()
  return { file, width: box.width, height: box.height }
}

async function compose(browser, panels, out) {
  // panels side by side at one height (the phone's), on the page colour, with a hairline frame each; one panel keeps its own size
  const h = panels.length === 1 ? panels[0].height : 560
  const imgs = panels.map((p) => `<img src="${pathToFileURL(p.file)}" style="height:${h}px;width:${Math.round(p.width * h / p.height)}px">`)
  const html = `<!doctype html><body style="margin:0"><div id="f" style="display:inline-flex;gap:20px;padding:20px;background:${BG}">
    ${imgs.map((i) => `<div style="border:1px solid #dcdad3;border-radius:10px;overflow:hidden;background:#fff;line-height:0">${i}</div>`).join('')}</div>`
  const page = await browser.newPage({ deviceScaleFactor: 2, viewport: { width: 2400, height: 900 } })
  const f = join(dirname(panels[0].file), 'compose.html')
  writeFileSync(f, html)
  await page.goto(pathToFileURL(f).href)
  await page.waitForLoadState('load')
  await page.locator('#f').screenshot({ path: out })
  await page.close()
}

const only = process.argv[2]
const tmp = mkdtempSync(join(tmpdir(), 'galai-shots-'))
const dist = join(tmp, 'dist')
execFileSync('npx', ['vite', 'build', '--outDir', dist, '--emptyOutDir', '--logLevel', 'warn'], { cwd: WEB, stdio: 'inherit' })
const server = spawn('npx', ['vite', 'preview', '--outDir', dist, '--port', String(PORT), '--strictPort', '--base', '/galai/'],
  { cwd: WEB, stdio: 'ignore', detached: true })
try {
  for (let i = 0; ; i++) {
    try { if ((await fetch(BASE)).ok) break } catch { /* not up yet */ }
    if (i > 100) throw new Error(`vite preview did not answer on ${BASE}`)
    await new Promise((r) => setTimeout(r, 200))
  }
  const browser = await chromium.launch({ channel: 'chrome' })
  for (const [name, spec] of Object.entries(SHOTS)) {
    if (only && !name.includes(only)) continue
    const panels = []
    for (const [i, p] of spec.entries()) panels.push(await panel(browser, p, tmp, `${name}-${i}`))
    await compose(browser, panels, join(OUT, `${name}.png`))
    console.log('wrote', `docs/screenshots/${name}.png`)
  }
  await browser.close()
} finally {
  process.kill(-server.pid)
  rmSync(tmp, { recursive: true, force: true })
}

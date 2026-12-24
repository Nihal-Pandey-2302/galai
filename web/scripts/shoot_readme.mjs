// The README's screenshots, from the static demo as GitHub Pages serves it: one command, the same picture each time.
//
//   cd web && npm run shots            # builds the static site, serves it, writes docs/screenshots/readme_*.png
//   npm run shots -- hero              # only the pictures whose name contains "hero"
//
// Fixed: the window sizes, the language, the shared demo unit, the browser clock and the hosted live solver's
// answers (the recorded fixtures in src/fixtures/live/; no request leaves the machine). Chrome, as in the e2e.
// Each picture is a row of panels on the page colour, composed in the browser, so nothing outside npm is needed.
// Each picture's source commit and the rupee figures on its tiles go to docs/screenshots/shots.json, so a docs test
// can tell when the data has moved on and the pictures have not (sim/tests/test_readme_numbers.py).
import { execFileSync, spawn } from 'node:child_process'
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs'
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
const CSS = readFileSync(join(WEB, 'src', 'index.css'), 'utf8')
const token = (name) => CSS.match(new RegExp(`--${name}:\\s*(#[0-9a-fA-F]{3,8})`))[1]
const [BG, INK, INK3] = [token('bg'), token('ink'), token('ink-3')]
const FONT = (w) => pathToFileURL(join(WEB, 'node_modules', '@fontsource', 'noto-sans', 'files', `noto-sans-latin-${w}-normal.woff2`))

const PHONE = { viewport: { width: 360, height: 780 }, isMobile: true, hasTouch: true, deviceScaleFactor: 2 }
const DESK = { viewport: { width: 1366, height: 768 }, deviceScaleFactor: 2 }
const TALL = { ...PHONE, viewport: { width: 360, height: 2400 } }   // a phone with room below, cropped to one screen

// name -> panels; a panel is [language, size, route, optional action, optional clip: a height in CSS px from the top,
// or a function of the page that returns the rectangle to keep, optional English label under it]
const SHOTS = {
  // the 1366 layout keeps each heat's start time on the lanes; the shot keeps the tiles and the day's lanes down to the legend
  readme_hero: [
    ['en', { ...DESK, viewport: { width: 1366, height: 1400 } }, `/s/${UNIT}/tomorrow`, null, around('.sv-o-tiles', '.sv-o-day .sv-legend')],
  ],
  // the README shows this one below 700 px; the tall window keeps the phone's bottom bar below the legend
  'readme_hero.phone': [
    ['en', { ...PHONE, viewport: { width: 360, height: 1400 } }, `/s/${UNIT}/tomorrow`, null, around('.sv-o-tiles', '.sv-o-day .sv-legend', 12)],
  ],
  // three phones, one feature each, each in another language
  readme_live_features: [
    ['en', TALL, `/s/${UNIT}/tomorrow`, planLive, from('.sv-dayline', 765),
      ['English', 'Plan it live: solved on the hosted server, proven best']],
    ['hi', TALL, `/s/${UNIT}/changed`, readIt('फर्नेस बी बंद है दो बजे तक'), from('.sv-voice', 765),
      ['Hindi', 'Said or typed: furnace B down until 14:00, read and filled in']],
    ['mr', TALL, '/demo/bill', null, from('.pf-beat', 765),
      ['Marathi', 'A bill photo read and accepted to the paisa (simulated photo, recorded read)']],
  ],
  readme_bill_check: [
    ['en', { ...DESK, viewport: { width: 900, height: 1600 } }, '/demo/bill', null, around('h1', '.pf-bill >> nth=0 >> tbody tr >> nth=3', 16, 4, '.pf-bill')],
  ],
}

// Tomorrow, then Plan it live, answered by the recorded hosted solve
async function planLive(page) {
  await page.getByRole('button', { name: /^Plan it live$/ }).click()
  await page.getByText(/^Solved live · /).waitFor()
}

// Something changed: the sentence typed in the box, then Read it
function readIt(said) {
  return async (page) => {
    await page.locator('.sv-voice input[type=text]').fill(said)
    await page.locator('.sv-voice button[type=submit]').click()
    await page.waitForTimeout(300)
  }
}

// a window `height` tall, the page's width, from just above `sel`
function from(sel, height, pad = 12) {
  return async (page) => {
    const a = await page.locator(sel).first().boundingBox()
    if (!a) throw new Error(`no ${sel} on the page`)
    return { x: 0, y: Math.max(0, a.y - pad), width: page.viewportSize().width, height }
  }
}

// the rectangle around `from` and `to` (and `wide`, if given, for the width), from the top of `from` to the bottom
// of `to`, with a margin (a small one below, so the next heading stays out)
function around(from, to, pad = 16, below = 4, wide = null) {
  return async (page) => {
    const boxes = await Promise.all([from, to, wide].filter(Boolean).map((sel) => page.locator(sel).first().boundingBox()))
    if (boxes.some((b) => !b)) throw new Error(`no ${from}, ${to} or ${wide} on the page`)
    const [a, b] = boxes
    const x = Math.max(0, Math.min(...boxes.map((r) => r.x)) - pad), y = Math.max(0, a.y - pad)
    return { x, y, width: Math.max(...boxes.map((r) => r.x + r.width)) + pad - x, height: b.y + b.height + below - y }
  }
}

const LIVE = {
  plan: readFileSync(join(WEB, 'src', 'fixtures', 'live', 'kolhapur_medium.plan.json'), 'utf8'),
  replan: readFileSync(join(WEB, 'src', 'fixtures', 'live', 'kolhapur_medium.replan.json'), 'utf8'),
}
const CORS = { 'Access-Control-Allow-Origin': '*', 'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Allow-Methods': 'POST' }

async function panel(browser, [lang, size, route, act, clip, label], tmp, i) {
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
  // the rupee figures on the plan's tiles, if the panel has them, for shots.json
  const figures = await page.locator('.sv-o-tiles').count()
    ? (await page.locator('.sv-o-tiles').first().innerText()).match(/Rs [0-9,]+/g) ?? [] : []
  const file = join(tmp, `panel${i}.png`)
  const { width, height } = size.viewport
  const box = typeof clip === 'function' ? await clip(page) : { x: 0, y: 0, width, height: Math.min(clip ?? height, height) }
  await page.screenshot({ path: file, clip: box })
  if (process.env.SHOTS_RAW) await page.screenshot({ path: join(OUT, `raw-${i}.png`), fullPage: true })   // a trial run: the whole page too
  await ctx.close()
  return { file, width: box.width, height: box.height, label, figures }
}

async function compose(browser, panels, out) {
  // panels side by side at one height (the phone's), on the page colour, with a hairline frame each; one panel keeps its own size
  const h = panels.length === 1 ? panels[0].height : 560
  // an English label under each panel, if it has one, in the app's type
  const fig = (p) => {
    const w = Math.round(p.width * h / p.height)
    const img = `<div style="border:1px solid #dcdad3;border-radius:10px;overflow:hidden;background:#fff;line-height:0">`
      + `<img src="${pathToFileURL(p.file)}" style="height:${h}px;width:${w}px"></div>`
    const cap = p.label ? `<div style="width:${w}px;padding:10px 2px 0"><div class="l">${p.label[0]}</div><div class="t">${p.label[1]}</div></div>` : ''
    return `<div>${img}${cap}</div>`
  }
  const style = `@font-face{font-family:G;font-weight:600;src:url(${FONT(600)})}@font-face{font-family:G;font-weight:700;src:url(${FONT(700)})}
    body{margin:0;font-family:G,sans-serif}.l{font:700 11px/1.3 G;letter-spacing:.08em;text-transform:uppercase;color:${INK3}}
    .t{font:600 14px/1.35 G;color:${INK};margin-top:2px}`
  const html = `<!doctype html><style>${style}</style><body><div id="f" style="display:inline-flex;align-items:flex-start;gap:20px;padding:20px;background:${BG}">
    ${panels.map(fig).join('')}</div>`
  const page = await browser.newPage({ deviceScaleFactor: 2, viewport: { width: 2400, height: 900 } })
  const f = join(dirname(panels[0].file), 'compose.html')
  writeFileSync(f, html)
  await page.goto(pathToFileURL(f).href)
  await page.waitForLoadState('load')
  await page.evaluate(() => document.fonts.ready)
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
  const MANIFEST = join(OUT, 'shots.json')
  const git = (...a) => execFileSync('git', a, { cwd: WEB, encoding: 'utf8' }).trim()
  const source = { commit: git('rev-parse', '--short', 'HEAD'), uncommitted: git('status', '--porcelain', '--', '.', '../data').length > 0 }
  const manifest = existsSync(MANIFEST) ? JSON.parse(readFileSync(MANIFEST, 'utf8')) : {}
  const browser = await chromium.launch({ channel: 'chrome' })
  for (const [name, spec] of Object.entries(SHOTS)) {
    if (only && !name.includes(only)) continue
    const panels = []
    for (const [i, p] of spec.entries()) panels.push(await panel(browser, p, tmp, `${name}-${i}`))
    await compose(browser, panels, join(OUT, `${name}.png`))
    manifest[name] = { ...source, figures: panels.flatMap((p) => p.figures) }
    console.log('wrote', `docs/screenshots/${name}.png`)
  }
  await browser.close()
  const sorted = Object.fromEntries(Object.keys(manifest).sort().map((k) => [k, manifest[k]]))
  writeFileSync(MANIFEST, JSON.stringify(sorted, null, 2) + '\n')
} finally {
  process.kill(-server.pid)
  rmSync(tmp, { recursive: true, force: true })
}

// Figure crawl: every visible text and number, per route, language and width, on a static build.
// Read-only: no clicks except opening <details>. Run from web/ (see README.md beside it).
//
// node scripts/figures/crawl.cjs <outdir> --port N [--base URL] [--routes FILE] [--langs en,hi,mr]
//                         [--views phone,desk] [--roles public,auditor,owner] [--only SUBSTR] [--jobs N] [--discover]
// --port: the port the static build is served on, under /galai/ (--base URL replaces it).
// Writes <outdir>/<lang>_<view>.json and <outdir>/meta.json. --discover also writes <outdir>/discovered.json
// (BFS over in-app links, en desk) so a new or removed route shows up.
const fs = require('fs')
const path = require('path')

const argv = process.argv.slice(2)
const opt = (k, d) => { const i = argv.indexOf('--' + k); return i >= 0 ? argv[i + 1] : d }
const flag = (k) => argv.includes('--' + k)
const OUT = argv[0]
if (!OUT || OUT.startsWith('--')) { console.error('usage: node crawl.cjs <outdir> [options]'); process.exit(2) }
const PORT = opt('port', '')
const BASE = opt('base', PORT ? `http://127.0.0.1:${PORT}/galai/` : '')
if (!BASE) { console.error('give --port N (the static build served under /galai/) or --base URL'); process.exit(2) }
const ROUTES = opt('routes', path.join(__dirname, 'routes.json'))
const LANGS = opt('langs', 'en,hi,mr').split(',')
const ROLES = opt('roles', 'public,auditor,owner').split(',')
const ONLY = opt('only', '')
const JOBS = +opt('jobs', '3')
// The clock is fixed so the meter's replay frame and every "today" date are the same on each run.
const CLOCK = opt('clock', '2026-11-18T10:30:00+05:30')
const ALL_VIEWS = { phone: { width: 390, height: 844, isMobile: true, hasTouch: true }, desk: { width: 1440, height: 900 } }
const VIEWS = Object.fromEntries(opt('views', 'phone,desk').split(',').map((v) => [v, ALL_VIEWS[v]]))
const { chromium } = require('@playwright/test')
fs.mkdirSync(OUT, { recursive: true })

function norm(h) { return h.replace(/^#/, '').replace(/[?&]as=[a-z]+/, '').replace(/\?$/, '') || '/' }

async function newCtx(browser, lang, vp) {
  const { width, height, ...rest } = vp
  const ctx = await browser.newContext({ viewport: { width, height }, ...rest })
  // Every route starts as a new visitor: no sign-in, no last share link (main.tsx redirects "/" to it), no taps
  // or tour state left by the route before. Only the language is kept.
  await ctx.addInitScript((l) => {
    try { localStorage.clear(); sessionStorage.clear(); localStorage.setItem('galai.lang', l) } catch {}
  }, lang)
  return ctx
}

// Runs in the page. vw is the configured viewport width, not window.innerWidth: with isMobile the
// layout viewport grows to the content, so innerWidth hides a page that is too wide.
async function probe(page, vw) {
  return page.evaluate((vw) => {
    const vis = (el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none' }
    const inScroller = (el) => { for (let a = el.parentElement; a; a = a.parentElement) { const ox = getComputedStyle(a).overflowX; if (ox === 'auto' || ox === 'scroll') return true } return false }
    const desc = (el) => { const c = (el.className && typeof el.className === 'string') ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.') : ''; return el.tagName.toLowerCase() + c }
    const ws = (s) => s.replace(/\s+/g, ' ').trim()
    // Text of an element with a space between its pieces, so a label and its value do not run together.
    const txt = (el) => { const tw = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); const p = []; for (let n = tw.nextNode(); n; n = tw.nextNode()) p.push(n.textContent); return ws(p.join(' ')) }
    const DEVA = '०१२३४५६७८९'
    const ascii = (s) => s.replace(/[०-९]/g, (c) => String(DEVA.indexOf(c)))
    // A number not glued to a letter or digit before it; "2025-12" gives 2025 and 12, "−292" keeps its sign.
    const NUM = /(?<![\p{L}\p{M}\p{N}_.])([+\-−]?)([0-9०-९]+(?:,[0-9०-९]+)*(?:\.[0-9०-९]+)?(?::[0-9०-९]{2})?)(%?)/gu
    const HASH = /^(?=[0-9a-f]*[a-f])(?=[0-9a-f]*[0-9])[0-9a-f]{7,40}$/
    const tmpl = (s) => ws(ascii(s).replace(/[+\-−]?\d+(?:,\d+)*(?:\.\d+)?(?::\d{2})?/g, '#'))
    const BLOCK = new Set(['P', 'LI', 'TD', 'TH', 'DT', 'DD', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'SUMMARY', 'BUTTON', 'A', 'LABEL', 'FIGCAPTION', 'CAPTION', 'LEGEND', 'text'])
    // Nearest label: the table row (column header + first cell), else the smallest block around the
    // number that has some words in it, else its parent's text.
    function labelOf(el) {
      const td = el.closest('td,th')
      if (td && td.closest('tr')) {
        const tr = td.closest('tr'), cells = [...tr.children]
        const ix = cells.indexOf(td)
        const table = tr.closest('table')
        let head = ''
        const hr = table && table.querySelector('thead tr')
        if (hr && hr !== tr && hr.children[ix]) head = txt(hr.children[ix])
        const first = ix > 0 ? txt(cells[0]) : ''
        return { label: [head, first].filter(Boolean).join(' | ').slice(0, 160), row: txt(tr).slice(0, 240), in: 'table' }
      }
      let a = el
      for (let k = 0; a && k < 6; k++, a = a.parentElement) {
        const t = txt(a)
        if (t.length > 260) break
        if (/\p{L}{2,}/u.test(tmpl(t).replace(/#/g, '')) && (BLOCK.has(a.tagName) || k >= 1)) return { label: t.slice(0, 240), in: a.tagName.toLowerCase() }
      }
      return { label: txt(el.parentElement || el).slice(0, 240), in: 'parent' }
    }
    function nums(s, kind, el, out) {
      for (const m of s.matchAll(NUM)) {
        const end = m.index + m[0].length
        const word = (s.slice(m.index).match(/^[+\-−]?[\p{L}\p{N}]+/u) || [''])[0]
        if (HASH.test(ascii(word).replace(/^[+\-−]/, ''))) continue
        const digits = ascii(m[2])
        const v = (m[1] && m[1] !== '+' ? '-' : '') + digits.replace(/,/g, '')
        const unit = (s.slice(end).match(/^\s?([\p{L}\p{M}/²³]{1,8}(?![\p{L}\p{M}])|%)/u) || ['', ''])[1]
        const pre = (s.slice(0, m.index).match(/(Rs\.?|₹|रु\.?)\s?$/u) || [''])[0].trim()
        const L = labelOf(el)
        out.push({ v, raw: m[0], pct: !!m[3] || unit === '%', unit: m[3] ? '%' : unit, cur: pre, kind, label: L.label, tmpl: tmpl(L.label), row: L.row, at: L.in, sel: desc(el) })
      }
    }
    const texts = [], figures = []
    const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT)
    for (let n = w.nextNode(); n; n = w.nextNode()) {
      const s = ws(n.textContent)
      const el = n.parentElement
      if (!s || !el || !vis(el)) continue
      if (['SCRIPT', 'STYLE', 'OPTION', 'NOSCRIPT'].includes(el.tagName)) continue
      texts.push(s)
      nums(s, el.closest('svg') ? 'svg' : 'text', el, figures)
    }
    for (const el of document.querySelectorAll('[aria-label],[title],[placeholder],img[alt]')) {
      if (!vis(el) && el.tagName !== 'title') continue
      for (const a of ['aria-label', 'title', 'placeholder', 'alt']) {
        const v = el.getAttribute(a)
        if (v && v.trim()) { texts.push('@' + a + ': ' + ws(v)); nums(ws(v), 'attr', el, figures) }
      }
    }
    const offscreen = []
    for (const el of document.querySelectorAll('body *')) {
      if (!vis(el) || !el.textContent.trim()) continue
      const hasOwnText = [...el.childNodes].some((c) => c.nodeType === 3 && c.textContent.trim())
      const r = el.getBoundingClientRect()
      if (hasOwnText && r.right > vw + 1 && !inScroller(el)) offscreen.push({ el: desc(el), text: ws(el.textContent).slice(0, 80), right: Math.round(r.right) })
    }
    const main = document.querySelector('main') || document.body
    return {
      title: document.title, h1: [...document.querySelectorAll('h1')].map((h) => ws(h.textContent)), lang: document.documentElement.lang,
      height: document.documentElement.scrollHeight, scrollW: document.documentElement.scrollWidth, vw, tooWide: document.documentElement.scrollWidth > vw + 1,
      mainLen: main.innerText.trim().length, errorBox: [...document.querySelectorAll('.g-error')].map((e) => ws(e.textContent).slice(0, 120)),
      closedButtons: document.querySelectorAll('[aria-expanded="false"]').length,
      links: [...document.querySelectorAll('a[href^="#/"]')].map((a) => a.getAttribute('href')),
      offscreen: offscreen.slice(0, 20), texts, figures,
    }
  }, vw)
}

// Open every <details>, repeatedly, since an opened box can hold another one.
async function openAll(page) {
  let total = 0
  for (let k = 0; k < 5; k++) {
    const n = await page.evaluate(() => { const ds = [...document.querySelectorAll('details:not([open])')]; ds.forEach((d) => { d.open = true }); return ds.length })
    if (!n) break
    total += n
    await page.waitForTimeout(150)
  }
  return total
}

async function visit(page, role, route, vw, log) {
  log.length = 0
  const q = role === 'public' ? '' : (route.includes('?') ? '&' : '?') + 'as=' + role
  // A fresh document per route: module state (the meter's replay start, caches) does not carry over.
  await page.goto('about:blank')
  await page.goto(BASE + '#' + route + q)
  try { await page.waitForLoadState('networkidle', { timeout: 15000 }) } catch {}
  await page.waitForTimeout(700)
  const opened = await openAll(page)
  await page.waitForTimeout(200)
  const r = await probe(page, vw)
  r.finalHash = norm(await page.evaluate(() => location.hash))
  r.detailsOpened = opened
  r.errors = [...log]
  return r
}

async function withPage(browser, lang, vp, fn) {
  const ctx = await newCtx(browser, lang, vp)
  const page = await ctx.newPage()
  await page.clock.setFixedTime(new Date(CLOCK))
  const log = []
  page.on('console', (m) => { if (m.type() === 'error') log.push('console: ' + m.text().slice(0, 300)) })
  page.on('pageerror', (e) => log.push('exception: ' + e.message.slice(0, 300)))
  page.on('response', (res) => { if (res.status() >= 400) log.push(`http ${res.status()}: ${res.url()}`) })
  page.on('requestfailed', (rq) => { if (!rq.url().startsWith('about:')) log.push(`failed: ${rq.url()} ${rq.failure()?.errorText}`) })
  try { return await fn(page, log) } finally { await ctx.close() }
}

async function discover(browser) {
  const found = {}
  for (const role of ROLES) {
    found[role] = await withPage(browser, 'en', ALL_VIEWS.desk, async (page, log) => {
      const seen = new Set(), queue = ['/', role === 'public' ? '/cluster' : '/units']
      if (role === 'public') queue.push('/pilot', '/demo/bill', '/login')
      while (queue.length && seen.size < 300) {
        const rt = queue.shift(); if (seen.has(rt)) continue; seen.add(rt)
        const r = await visit(page, role, rt, 1440, log)
        for (const l of r.links) { const n = norm(l); if (!seen.has(n) && !queue.includes(n)) queue.push(n) }
      }
      return [...seen]
    })
  }
  return found
}

;(async () => {
  const t0 = Date.now()
  const browser = await chromium.launch({ channel: process.env.E2E_CHANNEL ?? 'chrome' })
  if (flag('discover')) {
    const d = await discover(browser)
    fs.writeFileSync(path.join(OUT, 'discovered.json'), JSON.stringify(d, null, 1))
    const listed = JSON.parse(fs.readFileSync(ROUTES, 'utf8'))
    for (const role of ROLES) {
      const a = new Set(listed[role] || []), b = new Set(d[role])
      console.log(`discover ${role}: ${b.size} found; not in routes file: ${[...b].filter((x) => !a.has(x)).join(' ') || 'none'}; listed but not linked: ${[...a].filter((x) => !b.has(x)).join(' ') || 'none'}`)
    }
  }
  const routes = JSON.parse(fs.readFileSync(ROUTES, 'utf8'))
  const jobs = []
  for (const lang of LANGS) for (const [vn, vp] of Object.entries(VIEWS)) jobs.push({ lang, vn, vp })
  const run = async ({ lang, vn, vp }) => {
    const out = { lang, view: vn, viewport: { width: vp.width, height: vp.height }, routes: {} }
    await withPage(browser, lang, vp, async (page, log) => {
      for (const role of ROLES) for (const rt of routes[role] || []) {
        if (ONLY && !rt.includes(ONLY)) continue
        out.routes[`${role} ${rt}`] = { role, route: rt, ...(await visit(page, role, rt, vp.width, log)) }
      }
    })
    const n = Object.values(out.routes).reduce((a, r) => a + r.figures.length, 0)
    fs.writeFileSync(path.join(OUT, `${lang}_${vn}.json`), JSON.stringify(out))
    console.log(`done ${lang} ${vn}: ${Object.keys(out.routes).length} routes, ${n} figures, ${Math.round((Date.now() - t0) / 1000)} s`)
  }
  const queue = [...jobs]
  await Promise.all(Array.from({ length: Math.min(JOBS, jobs.length) }, async () => { while (queue.length) await run(queue.shift()) }))
  fs.writeFileSync(path.join(OUT, 'meta.json'), JSON.stringify({ base: BASE, routes: path.basename(ROUTES), langs: LANGS, views: Object.keys(VIEWS), roles: ROLES, clock: CLOCK, seconds: Math.round((Date.now() - t0) / 1000), when: new Date().toISOString() }, null, 1))
  await browser.close()
})().catch((e) => { console.error(e); process.exit(1) })

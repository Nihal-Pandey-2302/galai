// Figure diff between two crawl directories written by crawl.cjs.
// node scripts/figures/diff.cjs <baseDir> <newDir> [--lang en] [--view desk] [--svg] [--route SUBSTR] [--roles auditor,owner] [--max 40] [--json FILE]
// (--roles: compare only those roles' routes, for a crawl run with the same --roles)
//
// Per route ("role path"), a figure is its number with commas, currency and Devanagari digits
// normalised away; order and whitespace do not count. For each route it lists:
//   changed        a figure gone and another come with the same label (numbers in the label read as #)
//   moved to       gone here, and the same number came on another route that did not have it before
//   gone here      gone here; the number is still shown elsewhere in the app, but not newly
//   GONE FROM APP  the number is nowhere in the new crawl (same language and width)
//   moved from     come here from a route that lost it
//   new here       come here; the number is already shown elsewhere
//   NEW TO APP     the number was nowhere in the base crawl
// Chart text (svg ticks and labels) is left out unless --svg: tick values follow the chart's size.
// Exit code 1 when anything is listed as GONE FROM APP or changed, 0 otherwise.
const fs = require('fs')
const path = require('path')

const argv = process.argv.slice(2)
const opt = (k, d) => { const i = argv.indexOf('--' + k); return i >= 0 ? argv[i + 1] : d }
const flag = (k) => argv.includes('--' + k)
const [A, B] = argv
if (!A || !B) { console.error('usage: node diff.cjs <baseDir> <newDir> [options]'); process.exit(2) }
const MAX = +opt('max', '40')
const KINDS = new Set(flag('svg') ? ['text', 'attr', 'svg'] : ['text', 'attr'])

const files = fs.readdirSync(A).filter((f) => /^[a-z]+_[a-z]+\.json$/.test(f) && fs.existsSync(path.join(B, f)))
  .filter((f) => (!opt('lang') || f.startsWith(opt('lang') + '_')) && (!opt('view') || f.endsWith('_' + opt('view') + '.json')))
const missingFiles = fs.readdirSync(A).filter((f) => /^[a-z]+_[a-z]+\.json$/.test(f) && !fs.existsSync(path.join(B, f)))

const short = (s, n = 90) => (s && s.length > n ? s.slice(0, n - 1) + '…' : s || '')
const show = (f) => `${f.cur ? f.cur + ' ' : ''}${f.raw}${f.unit && f.unit !== '%' ? ' ' + f.unit : ''}`

function load(dir, f) {
  const d = JSON.parse(fs.readFileSync(path.join(dir, f), 'utf8'))
  const per = {}
  for (const [k, r] of Object.entries(d.routes)) {
    if (opt('route') && !k.includes(opt('route'))) continue
    if (opt('roles') && !opt('roles').split(',').includes(k.split(' ')[0])) continue
    per[k] = { finalHash: r.finalHash, figs: r.figures.filter((x) => KINDS.has(x.kind)) }
  }
  return per
}
const count = (figs) => { const m = new Map(); for (const x of figs) m.set(x.v, (m.get(x.v) || 0) + 1); return m }

// Multiset difference by value; keeps the first items of each value from `a` that `b` lacks.
function minus(a, b) {
  const left = new Map(count(b)), out = []
  for (const x of a) { const n = left.get(x.v) || 0; if (n > 0) left.set(x.v, n - 1); else out.push(x) }
  return out
}

let gone = 0, changedTotal = 0
const report = { files: {} }
for (const f of files) {
  const base = load(A, f), next = load(B, f)
  const keys = [...new Set([...Object.keys(base), ...Object.keys(next)])].sort()
  const res = {}
  const allBase = new Map(), allNext = new Map()
  for (const k of keys) {
    for (const x of base[k]?.figs || []) allBase.set(x.v, [...(allBase.get(x.v) || []), k])
    for (const x of next[k]?.figs || []) allNext.set(x.v, [...(allNext.get(x.v) || []), k])
  }
  // 1) per route: lost and gained, then pair lost with gained under the same label as "changed"
  for (const k of keys) {
    const b = base[k]?.figs || [], n = next[k]?.figs || []
    let lost = minus(b, n), got = minus(n, b)
    const changed = []
    for (const x of [...lost]) {
      const i = got.findIndex((y) => y.tmpl === x.tmpl)
      if (i >= 0) { changed.push([x, got[i]]); got.splice(i, 1); lost = lost.filter((z) => z !== x) }
    }
    res[k] = { routeGone: !next[k], routeNew: !base[k], hash: base[k] && next[k] && base[k].finalHash !== next[k].finalHash ? `${base[k].finalHash} -> ${next[k].finalHash}` : null,
      lost, got, changed, movedTo: [], movedFrom: [], goneHere: [], goneApp: [], newHere: [], newApp: [] }
  }
  // 2) across routes: a number lost on one route and gained on another moved
  for (const k of keys) {
    for (const x of res[k].lost) {
      let to = null
      for (const k2 of keys) {
        if (k2 === k) continue
        const i = res[k2].got.findIndex((y) => y.v === x.v)
        if (i >= 0) { to = k2; res[k2].movedFrom.push([x, res[k2].got[i], k]); res[k2].got.splice(i, 1); break }
      }
      if (to) res[k].movedTo.push([x, to])
      else if (allNext.has(x.v)) res[k].goneHere.push(x)
      else res[k].goneApp.push(x)
    }
    res[k].lost = []
  }
  for (const k of keys) {
    for (const y of res[k].got) (allBase.has(y.v) ? res[k].newHere : res[k].newApp).push(y)
    res[k].got = []
  }
  // print
  let tot = { routes: keys.length, changed: 0, movedTo: 0, goneHere: 0, goneApp: 0, newHere: 0, newApp: 0, routeGone: 0, routeNew: 0 }
  const lines = []
  for (const k of keys) {
    const r = res[k]
    for (const t of ['changed', 'movedTo', 'goneHere', 'goneApp', 'newHere', 'newApp']) tot[t] += r[t].length
    if (r.routeGone) tot.routeGone++
    if (r.routeNew) tot.routeNew++
    const any = r.routeGone || r.routeNew || r.hash || ['changed', 'movedTo', 'goneHere', 'goneApp', 'newHere', 'newApp', 'movedFrom'].some((t) => r[t].length)
    if (!any) continue
    lines.push(`\n  ${k}${r.routeGone ? '  [route not in the new crawl]' : ''}${r.routeNew ? '  [route not in the base crawl]' : ''}${r.hash ? '  [lands on ' + r.hash + ']' : ''}`)
    const sec = (name, xs, fmt) => { if (!xs.length) return; lines.push(`    ${name} (${xs.length})`); for (const x of xs.slice(0, MAX)) lines.push('      ' + fmt(x)); if (xs.length > MAX) lines.push(`      ... ${xs.length - MAX} more`) }
    sec('changed', r.changed, ([x, y]) => `${show(x)} -> ${show(y)}   | ${short(x.label)}`)
    sec('GONE FROM APP', r.goneApp, (x) => `${show(x)}   | ${short(x.label)}`)
    sec('moved to', r.movedTo, ([x, to]) => `${show(x)} -> ${to}   | ${short(x.label)}`)
    sec('gone here, still elsewhere', r.goneHere, (x) => `${show(x)}   | ${short(x.label)}`)
    sec('moved from', r.movedFrom, ([, y, from]) => `${show(y)} <- ${from}   | ${short(y.label)}`)
    sec('NEW TO APP', r.newApp, (y) => `${show(y)}   | ${short(y.label)}`)
    sec('new here, also elsewhere', r.newHere, (y) => `${show(y)}   | ${short(y.label)}`)
  }
  gone += tot.goneApp; changedTotal += tot.changed
  console.log(`== ${f.replace('.json', '')}: ${tot.routes} routes; changed ${tot.changed}, GONE FROM APP ${tot.goneApp}, moved ${tot.movedTo}, gone here ${tot.goneHere}, NEW TO APP ${tot.newApp}, new here ${tot.newHere}; routes gone ${tot.routeGone}, new ${tot.routeNew}`)
  for (const l of lines) console.log(l)
  report.files[f] = { totals: tot, routes: res }
}
if (missingFiles.length) console.log(`\nnot in ${B}: ${missingFiles.join(' ')}`)
if (opt('json')) fs.writeFileSync(opt('json'), JSON.stringify(report))
process.exit(gone || changedTotal ? 1 : 0)

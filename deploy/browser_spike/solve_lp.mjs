// The LP files from export_lp.py solved by highs-js (HiGHS compiled to WebAssembly), against native HiGHS.
// npm install && npm run solve: writes wasm.json, one row per model.
import highsLoader from 'highs'
import { readFileSync, writeFileSync } from 'node:fs'
const native = JSON.parse(readFileSync(new URL('lp/native.json', import.meta.url), 'utf8'))
const out = []
for (const r of native) {
  const highs = await highsLoader()          // a fresh instance per model, as a page would hold one
  const lp = readFileSync(new URL(`lp/${r.file}`, import.meta.url), 'utf8')
  const t0 = performance.now()
  let res, err = null
  try { res = highs.solve(lp, { time_limit: 30, threads: 1, output_flag: false }) } catch (e) { err = String(e) }
  const s = (performance.now() - t0) / 1000
  const row = { file: r.file, native_s: r.native_s, native_obj: r.native_obj, wasm_s: +s.toFixed(3),
                wasm_status: res?.Status ?? err, wasm_obj: res?.ObjectiveValue ?? null }
  row.same_obj = row.wasm_obj != null && Math.abs(row.wasm_obj - r.native_obj) <= 1e-6 * Math.max(1, Math.abs(r.native_obj)) + 0.01
  out.push(row); console.log(JSON.stringify(row))
}
writeFileSync(new URL('wasm.json', import.meta.url), JSON.stringify(out, null, 1))

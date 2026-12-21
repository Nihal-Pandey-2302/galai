// Spike for the backup route: Galai's planner (sim/src/galai) in Pyodide, milp._HiGHS swapped for a solver that
// hands the model to highs-js as LP text. Each plan's cost is compared with the demo file. npm install && npm run planner
import { loadPyodide } from 'pyodide'
import highsLoader from 'highs'
import { readFileSync, readdirSync, statSync } from 'node:fs'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
const REPO = fileURLToPath(new URL('../..', import.meta.url))
const t0 = performance.now()
const py = await loadPyodide()
await py.loadPackage('micropip')
await py.runPythonAsync(`import micropip; await micropip.install('pulp==3.3.2')`)
const tLoad = performance.now()
function put(src, dst) {
  py.FS.mkdirTree(dst)
  for (const f of readdirSync(src)) {
    const s = join(src, f), d = `${dst}/${f}`
    if (statSync(s).isDirectory()) { if (f !== '__pycache__' && f !== 'rig' && f !== 'api') put(s, d) }
    else if (/\.(py|json)$/.test(f)) py.FS.writeFile(d, readFileSync(s))
  }
}
put(`${REPO}/sim/src/galai`, '/app/sim/src/galai')
py.FS.mkdirTree('/demo'); for (const k of ['kolhapur_small','kolhapur_medium','agra_night']) py.FS.writeFile(`/demo/${k}.json`, readFileSync(`${REPO}/web/public/demo/units/${k}.json`))
const highs = await highsLoader()
globalThis.solve_lp = (text, opts) => JSON.stringify(highs.solve(text, JSON.parse(opts)))
const out = await py.runPythonAsync(`
import sys, json, time
sys.path.insert(0, '/app/sim/src')
import js, pulp
from galai import milp, planning

class Info:
    def __init__(self, gap, bound, nodes): self.mip_gap, self.mip_dual_bound, self.mip_node_count = gap, bound, nodes

class JsHiGHS(pulp.LpSolver):
    """milp._HiGHS's place in the browser: the model as LP text to highs-js (no MIP start, no node limit)."""
    def __init__(self, start=None, node_limit=None, msg=False, timeLimit=None, threads=1, gapRel=None, **kw):
        super().__init__(msg=msg, timeLimit=timeLimit)
        self.gapRel = gapRel
    def available(self): return True
    def actualSolve(self, lp):
        lp.writeLP('/tmp/m.lp')
        opts = {"time_limit": float(self.timeLimit or 30), "output_flag": False}
        if self.gapRel is not None: opts["mip_rel_gap"] = self.gapRel
        r = json.loads(js.solve_lp(open('/tmp/m.lp').read(), json.dumps(opts)))
        cols = r.get("Columns", {})
        for v in lp.variables():
            if v.name in cols: v.varValue = cols[v.name]["Primal"]
        st = r["Status"]
        proven = st == "Optimal"
        has = bool(cols)
        lp.assignStatus(pulp.LpStatusOptimal if has else pulp.LpStatusNotSolved,
                        pulp.LpSolutionOptimal if proven else (pulp.LpSolutionIntegerFeasible if has else pulp.LpSolutionNoSolutionFound))
        lp.solverModel = type("M", (), {"getInfo": lambda self: Info(0.0 if proven else float("nan"), r.get("ObjectiveValue", float("nan")), 1)})()
        return lp.status

milp._HiGHS = JsHiGHS
rows = []
for key in ["kolhapur_small", "kolhapur_medium", "agra_night"]:
    u = json.load(open(f"/demo/{key}.json"))
    t = time.perf_counter()
    p = planning.plan_day(u["unit"]["profile"], u["unit"]["tariff_id"], "2026-11-13", {}, time_limit=20)
    rows.append({"unit": key, "s": round(time.perf_counter() - t, 2), "total_rs": p["numbers"]["total_rs"],
                 "demo_total_rs": u["tomorrow"]["plan"]["numbers"]["total_rs"], "proven": p["solver"]["proven_optimal"],
                 "heats": len(p["heats"])})
json.dumps(rows)
`).catch((e) => { console.error(String(e).slice(-3000)); process.exit(1) })
console.log('load+install s', ((tLoad - t0) / 1000).toFixed(1))
console.log(out)

"""Write every MILP the live demo solves (each unit's plan for tomorrow and its scripted furnace-trip re-plan) as an
LP file, with native HiGHS's time, objective and proof beside it in lp/native.json.

    cd sim && uv run python ../deploy/browser_spike/export_lp.py
"""
import json
import time
from pathlib import Path

import pulp

from galai import live, planning

OUT = Path(__file__).resolve().parent / "lp"
OUT.mkdir(exist_ok=True)
rows, cur = [], {}
_solve = pulp.LpProblem.solve


def solve(self, solver=None, **kw):
    path = OUT / f"{cur['name']}-{len(rows)}.lp"
    self.writeLP(str(path))
    t0 = time.perf_counter()
    r = _solve(self, solver, **kw)
    rows.append({"file": path.name, "native_s": round(time.perf_counter() - t0, 3), "native_obj": pulp.value(self.objective),
                 "native_proven": self.sol_status == pulp.LpSolutionOptimal,
                 "vars": len(self.variables()), "rows": len(self.constraints)})
    return r


pulp.LpProblem.solve = solve
for k in live.units():
    u = live._unit_file(k)                                     # noqa: SLF001
    cur["name"] = f"{k}.plan"
    planning.plan_day(u["unit"]["profile"], u["unit"]["tariff_id"], live.index()["date_tomorrow"], {}, time_limit=30)
    r = next(x for x in u["replans"] if x["fault"] == "furnace_trip")
    cur["name"] = f"{k}.replan"
    planning.replan(live._stored(u["today"]), r["now"], [r["change"]], tariff=u["unit"]["tariff_id"], time_limit=30)  # noqa: SLF001
(OUT / "native.json").write_text(json.dumps(rows, indent=1))
print(f"{len(rows)} models written to {OUT}")

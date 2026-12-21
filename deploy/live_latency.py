"""Measure the hosted live solver: cold start and warm latency, into data/live_latency.json (row X1).

    cd sim && uv run python ../deploy/live_latency.py [--url URL] [--cold 5] [--rounds 2]

Cold: every galai-live container is stopped (`modal container stop`, needs the Modal CLI and token),
then one plan request is timed from here: the whole wait a first visitor has. Warm: for each demo unit,
the plan for tomorrow and the re-plans for the demo's three scripted changes, `--rounds` times, paced
under the endpoint's per-caller limit. Each row keeps the round trip measured here and what the answer
says (wall_ms in the server, the solver's seconds, proven_optimal, mip_gap); a scripted re-plan also
records whether its day cost (numbers.total_rs, the evaluator's) equals the precomputed demo's.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import statistics
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = "https://pandeynihal232--galai-live.us-east.modal.run"
OUT = ROOT / "data" / "live_latency.json"
DEMO = ROOT / "web" / "public" / "demo"
PACE_S = 6.5                  # under 10 requests a minute per caller (modal_app.PER_CALLER)


def post(url: str, path: str, body: dict) -> tuple[int, dict, float]:
    req = urllib.request.Request(f"{url}{path}", data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.loads(r.read())
            code = r.status
    except urllib.error.HTTPError as e:
        out, code = {"detail": e.read().decode()[:300]}, e.code
    return code, out, 1000 * (time.perf_counter() - t0)


def stop_containers() -> int:
    rows = subprocess.run(["modal", "container", "list", "--json"], capture_output=True, text=True, check=True).stdout
    ids = [c["container_id"] for c in json.loads(rows) if c.get("app_name") == "galai-live"]
    for i in ids:
        subprocess.run(["modal", "container", "stop", "-y", i], capture_output=True, check=True)
    return len(ids)


def row(kind: str, unit: str, code: int, out: dict, rtt: float, extra: dict | None = None) -> dict:
    lv = out.get("live") or {}
    return {"kind": kind, "unit": unit, "status": code, "round_trip_ms": round(rtt), "server_ms": lv.get("wall_ms"),
            "solve_s": lv.get("solve_s"), "proven_optimal": lv.get("proven_optimal"), "mip_gap": lv.get("mip_gap"),
            **(extra or {})}


def summary(xs: list[float]) -> dict:
    if not xs:
        return {"n": 0}
    s = sorted(xs)
    p90 = s[min(len(s) - 1, int(round(0.9 * (len(s) - 1))))]
    return {"n": len(s), "median": round(statistics.median(s)), "p90": round(p90), "max": round(s[-1])}


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("--url", default=URL)
    a.add_argument("--cold", type=int, default=5)
    a.add_argument("--rounds", type=int, default=2)
    args = a.parse_args()
    index = json.loads((DEMO / "index.json").read_text())
    rows = []
    health = json.loads(urllib.request.urlopen(f"{args.url}/health", timeout=60).read())
    for i in range(args.cold):
        n = stop_containers()
        time.sleep(5)
        unit = list(index["units"])[i % len(index["units"])]
        code, out, rtt = post(args.url, "/plan", {"unit": unit, "day": "tomorrow"})
        rows.append(row("cold_plan", unit, code, out, rtt, {"stopped": n}))
        print(rows[-1], flush=True)
        time.sleep(PACE_S)
    for _ in range(args.rounds):
        for unit, ref in index["units"].items():
            f = json.loads((DEMO / ref["file"]).read_text())
            code, out, rtt = post(args.url, "/plan", {"unit": unit, "day": "tomorrow"})
            same = None
            if code == 200:
                same = abs(out["plan"]["numbers"]["total_rs"] - f["tomorrow"]["plan"]["numbers"]["total_rs"]) < 0.5
            rows.append(row("warm_plan", unit, code, out, rtt, {"same_cost_as_precomputed": same}))
            print(rows[-1], flush=True)
            time.sleep(PACE_S)
            for r in f["replans"]:
                code, out, rtt = post(args.url, "/replan", {"unit": unit, "now": r["now"], "changes": [r["change"]]})
                same = None
                if code == 200 and r["plan"]:
                    same = abs(out["plan"]["numbers"]["total_rs"] - r["plan"]["plan"]["numbers"]["total_rs"]) < 0.5
                rows.append(row("warm_replan", unit, code, out, rtt, {"fault": r["fault"], "now": r["now"],
                                                                      "same_cost_as_precomputed": same}))
                print(rows[-1], flush=True)
                time.sleep(PACE_S)
    ok = [r for r in rows if r["status"] == 200]
    by = {}
    for k in ("cold_plan", "warm_plan", "warm_replan"):
        rs = [r for r in ok if r["kind"] == k]
        by[k] = {"round_trip_ms": summary([r["round_trip_ms"] for r in rs]),
                 "server_ms": summary([r["server_ms"] for r in rs if r["server_ms"] is not None]),
                 "proven_share": round(sum(bool(r["proven_optimal"]) for r in rs) / len(rs), 3) if rs else None,
                 "same_cost_as_precomputed": sum(r.get("same_cost_as_precomputed") is True for r in rs)}
    OUT.write_text(json.dumps({
        "what": "Hosted live solver (deploy/modal_app.py on Modal): cold start and warm latency, measured by "
                "deploy/live_latency.py. round_trip_ms is the whole wait seen by the client; server_ms is the "
                "call inside the container (the 2.8 s budget). Synthetic demo units.",
        "measured_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30))).isoformat(timespec="minutes"),
        "client": "a laptop in India on a home connection", "url": args.url, "region": "us-east (Modal default)",
        "code": health.get("code"), "budget_s": health.get("budget_s"), "errors": len(rows) - len(ok),
        "summary": by, "rows": rows}, indent=1) + "\n")
    print(json.dumps(by, indent=1))


if __name__ == "__main__":
    main()

"""`galai demo-data`: everything the static demo shows, precomputed by the model (row 10a).

The hosted demo is the web app with no server (GitHub or Cloudflare Pages). It tells the live story
from files this command writes, every record tagged `"precomputed": true` with the command that made it:

    web/public/demo/
      index.json                  what is here: dates, units, files, generator, sources
      units/<key>.json            per fleet unit:
                                    unit       the portfolio row (UnitSummary shape) + profile
                                    today      PlanOut: the plan for the demo date (heats with "why this time")
                                    tomorrow   PlanOut for the next day
                                    replans    [{fault, change, plan: PlanOut}] for the scripted faults:
                                               furnace trip (first furnace, shift + 4 h 05, 45 min), power cut
                                               (+ 7 h 35, 30 min), moulding line stop (+ 10 h 05, 30 min),
                                               each re-planned from today's plan at that time
                                    md_alerts  planning.md_alert answers from the scripted demo day
      rig/<key>.json              the scripted demo day on the software-in-the-loop rig (`galai rig
                                  --scenario demo`), one /state frame and one /registers table every
                                  simulated 15 minutes, for the meter panel to play back; md_events, the
                                  day's demand alerts and what came of them (as GET /rig/state carries them)
      heats/<key>.json            one day of measured heats (P10, heats.py): the shape of GET
                                  /units/{id}/heats?date= (the day, its month so far, the trend), from the site meter
                                  and the heat log of today's plan run on the minute-level shop (losses.py,
                                  fixed seed), cause costs fitted over the 22 operating days before it
      learn/<key>.json            learning from the floor (P9, learn.py) on one unit: week by week, each learned
                                  quantity's estimate and 90% interval against the simulator's hidden long-run
                                  value (learn_validate.py, holdout seed, 1-minute site meter), and the
                                  GET /units/{id}/learn answer after the last week
      pilot.json, pilot/<key>.json the simulated pilot (P17, data/pilot.json) as GET /pilot and GET /pilot/{key}
                                  serve it; absent until `galai pilot` has run

PlanOut is the API's shape (sim/src/galai/api/schemas.py): {id, unit_id, date, parent_id, kind, synthetic,
wall_s, tod, md_alert, plan}. Plans are solved offline with a long limit (proven where HiGHS proves them
inside it; `solver.proven_optimal` says so), on one HiGHS thread. Wall-clock fields (seconds, wall_s,
replan_wall_s) are null, so a rerun gives byte-identical files; live timings are in deploy/README.md.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import time
from pathlib import Path

from . import tariff as tariffs
from .fleet import FORMS, unit
from .planning import clock, md_alert, plan_day, replan
from .shop import window_of

ROOT = Path(__file__).resolve().parents[3]
OUT = ROOT / "web" / "public" / "demo"
DEMO_DATE = "2026-11-12"                 # a Thursday in the Oct-Mar ToD season; the demo's "today"
PLAN_LIMIT_S = 60.0
FAULTS = (                              # the rig's scripted faults (rig/driver.py schedule_faults("script"))
    ("furnace_trip", 16 * 15 + 5, 45),
    ("power_cut", 30 * 15 + 5, 30),
    ("mould_line_stop", 40 * 15 + 5, 30),
)
TAG = {"precomputed": True, "generated_by": "galai demo-data", "synthetic": True}
TIMING = {"seconds", "wall_s", "replan_wall_s"}      # wall-clock fields: null here, so a rerun gives the same bytes


def _untimed(o):
    if isinstance(o, dict):
        return {k: (None if k in TIMING else _untimed(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [_untimed(v) for v in o]
    return o


def _write(path: Path, obj) -> None:
    path.write_text(json.dumps(_untimed(obj), separators=(",", ":"), default=str))


def _plan_out(plan: dict, key: str, pid: str, parent: str | None, wall: float, t: dict) -> dict:
    from .api.routes import tod_block
    return {"id": pid, "unit_id": key, "date": plan.get("date"), "parent_id": parent, "kind": "live",
            "synthetic": True, "precomputed": True, "wall_s": round(wall, 3), "tod": tod_block(t, plan["month"]),
            "md_alert": None, "plan": plan}


def _hhmm(minutes: int) -> str:
    return f"{minutes // 60 % 24:02d}:{minutes % 60:02d}"


def unit_file(key: str, date: str, limit: float) -> dict:
    from .api.routes import _furnaces_text, usual_numbers
    u = unit(key)
    p, t = u["profile"], tariffs.load(u["tariff_id"])
    usual, shop = usual_numbers(p, t)
    summary = {"id": key, "name": p.name, "cluster": u["cluster"], "tariff_id": u["tariff_id"], "synthetic": True,
               "planning_mode": "daily", "furnaces": _furnaces_text(p), "good_t_month": p.good_t_month,
               "rs_t": usual["rs_t"], "kwh_t": usual["kwh_t"], "melt_utilisation_pct": 100 * shop.melt_utilisation(),
               "calibration_confidence": None, "bills": 12, "status": "planning", "owner_id": None,
               "auditor_id": None, "fleet_key": key}
    d0 = dt.date.fromisoformat(date)
    plans = {}
    for name, d in (("today", d0), ("tomorrow", d0 + dt.timedelta(days=1))):
        t0 = time.perf_counter()
        plans[name] = (plan_day(p, t, d.isoformat(), {}, time_limit=limit), time.perf_counter() - t0)
    today, wall = plans["today"]
    shift0 = window_of(p.shifts)[0][0] * 15                       # minutes from midnight
    reps = []
    for kind, offset, minutes in FAULTS:
        now = _hhmm(shift0 + offset)
        until = _hhmm(shift0 + offset + minutes)
        change = {"kind": "furnace_down", "furnace": p.furnaces[0].id, "from": now, "until": until} \
            if kind == "furnace_trip" else {"kind": kind, "from": now, "until": until}
        t0 = time.perf_counter()
        try:
            r = replan(today, now, change, tariff=t, time_limit=limit)
            reps.append({"fault": kind, "now": now, "minutes": minutes, "change": change,
                         "plan": _plan_out(r, key, f"{key}-{kind}", f"{key}-today", time.perf_counter() - t0, t)})
        except RuntimeError as e:          # the shop keeps its plan: say so, as the API would (409)
            reps.append({"fault": kind, "now": now, "minutes": minutes, "change": change, "plan": None,
                         "error": str(e)})
    return {**TAG, "date": date, "unit": {**summary, "profile": p.to_dict(), "provenance": u["provenance"]},
            "today": _plan_out(today, key, f"{key}-today", None, wall, t),
            "tomorrow": _plan_out(plans["tomorrow"][0], key, f"{key}-tomorrow", None, plans["tomorrow"][1], t),
            "replans": reps}


def rig_file(key: str, date: str, plan: dict | None = None) -> dict:
    """The scripted demo day, stepped headless: a /state and a /registers frame every simulated 15 min.
    On today's plan (`plan`); the overrun is placed by the live rig's rule (rig.driver.demo_cue, recorded in
    scenario.placement), the trip at shift + 6 h 05 (13:05 on a 07:00 shift). A unit with no heat due beside
    another furnace's heat gets the scripted day without the overrun."""
    from .rig import registers as rg
    from .rig.driver import Driver, NoDemoCue
    from .rig.meter import LABEL
    u = unit(key)
    o = window_of(u["profile"].shifts)[0][0]
    plan = plan or plan_day(u["profile"], u["tariff_id"], date, {}, time_limit=PLAN_LIMIT_S)
    common = dict(unit=key, policy="replan", dist=u["disturbances"], standby_kw=u["standby_kw"], speed=60.0, plan=plan)
    try:            # the overrun placed by the live rig's rule (driver.demo_cue), so both tell the same story
        d = Driver(u["profile"], u["tariff_id"], date, scenario="demo", trip_at=_hhmm(o * 15 + 6 * 60 + 5), **common)
    except NoDemoCue:
        d = Driver(u["profile"], u["tariff_id"], date, scenario=None, disturb="none", **common)
        d.schedule_faults("script")          # the same scripted faults as the re-plans, live on the rig day
    frames, alerts = [], []

    table = rg.table()
    plans: list[dict] = []          # each distinct plan view once; frames point at it by index

    def plan_ref(view: dict) -> int:
        key_ = json.dumps(view, sort_keys=True, default=str)
        for i, pv in enumerate(plans):
            if pv["_k"] == key_:
                return i
        plans.append({"_k": key_, **view})
        return len(plans) - 1

    def snap():
        st = dict(d.state())
        st["plan_original"] = plan_ref(st["plan_original"])
        st["plan_current"] = plan_ref(st["plan_current"])
        v = d.meter.values()
        frames.append({"state": st,
                       "registers": [[[f"0x{x:04X}" for x in d.meter.words(r["address"], r["size"])], v.get(r["key"])]
                                     for r in table]})

    snap()
    while not d.done:
        d.tick()
        if d.T % 900 == 0:
            if d.alert and d.alert_slot == d.slot:
                alerts.append(d.alert)
            snap()
    return {**TAG, "label": LABEL, "scenario": d.scenario, "unit": key,
            "date": date, "frame_every_min": 15,
            "registers_source": {"list": rg.LIST, "url": rg.LIST_URL},
            "register_table": table,
            "layout": "frames[i].state is GET /rig/state with plan_original and plan_current replaced by an index "
                      "into plans[]; frames[i].registers[j] = [words, value] for register_table[j] (GET /rig/registers)",
            "plans": [{k: v for k, v in pv.items() if k != "_k"} for pv in plans],
            "md_alerts": alerts, "md_events": d.md_events, "frames": frames}


HEATS_SEED = 0
HEATS_FIT_DAYS = 22


def heats_file(key: str, date: str, plan: dict) -> dict:
    """One day of measured heats on today's plan: the unit's hidden habits (losses.draw_rates, fixed seed),
    the plan run minute by minute for the 22 operating days before and the day itself, the site meter split
    with the heat log (heats.analyse, Level 1), flags at the thresholds frozen in data/heats_validation.json."""
    p, meter, log = heats_data(key, date, plan)
    from .api.heats_api import view
    return {**TAG, "unit": key, "analytics_level": "Level 1", **view(p, meter, log, date, date[:7])}


def heats_data(key: str, date: str, plan: dict) -> tuple:
    """The site meter (1-minute kW) and heat log of heats_file's days: (profile, meter, log). The live demo
    stores the same data for its seeded units (api/heats_api.py), so live and static show the same day."""
    from . import losses as L
    u = unit(key)
    p = u["profile"]
    rates = L.draw_rates(HEATS_SEED, key)
    peak = max(plan["numbers"]["load_kw"])
    heats = L.plan_heats(plan, p)
    day = dt.date.fromisoformat(date)
    days, d = [], day - dt.timedelta(days=1)
    while len(days) < HEATS_FIT_DAYS:
        if d.weekday() != 6:
            days.append(d)
        d -= dt.timedelta(days=1)
    days = sorted(days) + [day]
    meter = {"interval_min": 1, "site_kw": []}
    log, prev = [], None
    for dd in days:
        hs = heats if dd == day else [dict(h, id=f"{dd:%m%d}-{h['id']}") for h in heats]
        r = L.run_day(p, dd, hs, rates, HEATS_SEED, guard_kw=peak, guard_wait_min=60)
        s = dt.datetime.fromisoformat(r["meter"]["start"])
        if prev is None:
            meter["start"] = r["meter"]["start"]
        else:
            meter["site_kw"] += [p.off_shift_kw] * int((s - prev).total_seconds() / 60 - 1440)
        prev = s
        meter["site_kw"] += r["meter"]["site_kw"]
        log += r["log"]
    return p, meter, log


LEARN_UNIT, LEARN_SEED = "kolhapur_medium", 101


def learn_file(key: str = LEARN_UNIT, seed: int = LEARN_SEED) -> dict:
    """Learning curves for the demo: learn_validate.run_unit on a holdout seed, per furnace|grade and quantity
    {prior, target (hidden long-run mean), weeks: [{week, mean, low, high, n_eff}]}, plus what GET
    /units/{id}/learn answers after the last week."""
    from . import learn as LN
    from . import learn_validate as LV
    r = LV.run_unit(key, seed, 1)
    curves: dict = {}
    for row in r["rows"]:
        c = curves.setdefault(row["key"], {}).setdefault(
            row["quantity"], {"unit": LN.UNITS[row["quantity"]], "prior": LN.PRIOR[row["quantity"]][0],
                              "target": row["target"], "weeks": []})
        c["weeks"].append({w: row[k] for w, k in (("week", "week"), ("mean", "estimate"), ("low", "low"),
                                                   ("high", "high"), ("n_eff", "n_eff"))})
    st = r["state"]
    _p, proposed = LN.apply(unit(key)["profile"], st)
    return {**TAG, "unit": key, "seed": seed, "meter_min": 1, "weeks": LV.LEARN_WEEKS, "prior_n": LN.PRIOR_N,
            "conf": LN.CONF, "curves": curves,
            "learn": {"heats_total": sum(k["heats"] for k in st["keys"].values()), "summary": LN.summary(st),
                      "margins": LN.margins(st), "proposed": proposed}}


def pilot_files(out: Path) -> str | None:
    """The simulated pilot (data/pilot.json, `galai pilot`) as GET /pilot and GET /pilot/{key} serve it;
    nothing when the pilot has not been run."""
    from .api import pilot_api as P
    if not P.PILOT_JSON.exists():
        return None
    f = json.loads(P.PILOT_JSON.read_text())
    (out / "pilot").mkdir(parents=True, exist_ok=True)
    _write(out / "pilot.json", {**TAG, **P.summary(f)})
    for k in f["units"]:
        _write(out / "pilot" / f"{k}.json", {**TAG, **P.unit_full(f, k)})
    return "pilot.json"


def build(out: Path = OUT, date: str = DEMO_DATE, keys: list[str] | None = None, rig_keys: list[str] | None = None,
          limit: float = PLAN_LIMIT_S) -> dict:
    keys = keys or list(FORMS)
    rig_keys = rig_keys if rig_keys is not None else keys
    (out / "units").mkdir(parents=True, exist_ok=True)
    (out / "rig").mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    index = {**TAG, "date_today": date,
             "date_tomorrow": (dt.date.fromisoformat(date) + dt.timedelta(days=1)).isoformat(),
             "units": {}, "faults": [{"kind": k, "at": f"shift + {o // 60} h {o % 60:02d}", "minutes": m}
                                     for k, o, m in FAULTS],
             "note": "Precomputed by the model for the static demo; the live system computes the same in the request."}
    for k in keys:
        uf = unit_file(k, date, limit)
        rf = rig_file(k, date, uf["today"]["plan"]) if k in rig_keys else None
        if rf is not None:
            uf["md_alerts"] = rf["md_alerts"]
            uf["md_events"] = rf["md_events"]
            _write(out / "rig" / f"{k}.json", rf)
        else:
            uf["md_alerts"], uf["md_events"] = [], []
        _write(out / "units" / f"{k}.json", uf)
        hf = heats_file(k, date, uf["today"]["plan"])
        (out / "heats").mkdir(parents=True, exist_ok=True)
        _write(out / "heats" / f"{k}.json", hf)
        index["units"][k] = {"name": uf["unit"]["name"], "file": f"units/{k}.json",
                             "rig": f"rig/{k}.json" if rf is not None else None,
                             "today_proven": uf["today"]["plan"]["solver"]["proven_optimal"],
                             "replans": [r["fault"] for r in uf["replans"] if r["plan"] is not None],
                             "md_alerts": len(uf["md_alerts"]), "md_events": len(uf["md_events"]),
                             "heats": f"heats/{k}.json"}
        print(f"{k:22} today {'proven' if index['units'][k]['today_proven'] else 'unproven'}, "
              f"{len(index['units'][k]['replans'])} re-plans, {len(uf['md_alerts'])} MD alerts"
              + (f", {len(rf['frames'])} rig frames" if rf else ""))
    (out / "learn").mkdir(parents=True, exist_ok=True)
    _write(out / "learn" / f"{LEARN_UNIT}.json", learn_file())
    index["learn"] = f"learn/{LEARN_UNIT}.json"
    index["pilot"] = pilot_files(out)
    (out / "index.json").write_text(json.dumps(index, indent=1, default=str) + "\n")
    return {**index, "seconds": round(time.perf_counter() - t0, 1)}


def add_parser(sub) -> None:
    p = sub.add_parser("demo-data", help="precompute the static demo's plans, re-plans, MD alerts and rig day")
    p.add_argument("-o", "--out", default=str(OUT))
    p.add_argument("--date", default=DEMO_DATE, help="the demo's 'today' (YYYY-MM-DD)")
    p.add_argument("--units", nargs="*", help="fleet keys (default: all five)")
    p.add_argument("--rig-units", nargs="*", help="units to record a rig day for (default: all)")
    p.add_argument("--limit", type=float, default=PLAN_LIMIT_S, help="solver seconds per plan (offline)")


def main(a: argparse.Namespace) -> None:
    idx = build(Path(a.out), a.date, a.units, a.rig_units, a.limit)
    print(f"wrote {a.out} in {idx['seconds']} s")


__all__ = ["build", "clock", "md_alert"]

"""Simulated pilot (P17): 30 days observed, then 30 days with Galai, per fleet unit.

Each fleet unit runs on the minute-level shop (losses.py: its hidden operational habits,
drawn per unit and seed as in P10; pilot_day.py: the day minute by minute with row 5's
disturbances and Galai's live re-planning). Arms, per seed:
  A   observe: the shop's usual day (B2), as it runs today
  B0  Galai's standing plan run as written (no re-plan): the rigid reference
  B1  Galai's plan, re-planned live on the rig's triggers (overrun, late heat, trip,
      power cut, line stop), the demand alert's advice included: what planning delivers.
      This is also Level 0 (bill only): a supervisor reports what changed in the app, no meter
  C   B1 + heat-analytics prompts (Level 1: site meter + log), each acted on with
      probability 40, 60 or 80% (follow-through), at low / mid / high effect (EFFECTS)
B1 and C run the same days with the same hidden draws, so the simulator's own split is
C - B1 (prompts) and B1 - A (planning). A real pilot has A and its Galai days only: the
estimate splits them with a switchback, prompts on a random half of the Galai days
(those days are C's, the others B1's): prompts = on - off days, planning = off days - A.
The floor's guard (row 5's reading): a heat waits up to 30 or 60 min (swept, the same in
every arm) rather than lift the current plan's peak.

Prompts. The observe month's analytics (site meter + log, P10 Level 1) estimates the
avoidable kWh/t by cause; a cause above MATERIAL kWh/t gets a standing prompt on each
heat it would hit. A followed prompt (EFFECTS):
  holding      extra holding minutes cut 25/50/75%                 ASSUMPTION, swept
  part_power   part-power charging minutes cut 25/50/75%           ASSUMPTION, swept (energy per minute
                                                                    BEE_MAP p.137)
  overshoot    degrees above target cut 50/75/100%                 ASSUMPTION, swept (kWh per degree TERI14)
  slow_charge  compacted charge (95:5): melts as a normal charge   BEE_MAP p.137 (compaction cost not in Rs)
  lid_open     lid closed (only where a lid is fitted; no fleet    BEE_MAP p.108, TERI14
               furnace has one)
Holding: the planner prices holding as the simulator draws it, holding_frac of rated plus the
open bath's radiation on a furnace without a lid (shop.heat_kind, params.open_bath_kw; it priced
holding_frac alone before, 2.8x too low on every fleet furnace).

Outputs (`galai pilot` -> data/pilot.json, byte-identical across runs: re-plans and
standing plans stop on work, not time, as row 3c's fleet runs): per unit, kWh/t, Rs/t
(the whole bill, evaluate.month_bill) and tCO2/t (flat CEA), with 95% percentile
bootstrap intervals over (seed, day), throughput (heats tapped of planned), and the
planning / prompts split as the switchback estimates it and as the simulator had it.
"""

import datetime as dt
import functools
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from . import heats as H
from . import losses as L
from . import tariff as tariffs
from .evaluate import FLAT_CI, load_kw, month_bill
from .fleet import REPLAN_NODE_LIMIT, STANDING_NODE_LIMIT
from .fleet import unit as fleet_unit
from .pilot_day import _hhmm, run_live_day
from .planning import plan_day
from .shop import from_profile, window_of

UNITS = ("kolhapur_medium", "kolhapur_small", "rajkot_shared3", "belagavi_changeover", "agra_night")
SEEDS = tuple(range(201, 205))          # fresh: P10 used 1-3 (development) and 101-105 (holdout)
RERUN_SEEDS = tuple(range(211, 221))
# The first run (seeds 201-204) was made on this commit and is kept in data/pilot.json as it ran. Later
# fixes to the shop floor (a heat the re-plan cannot fit is melted late; re-plans on events only; the
# guard lets a heat start that must start to tap in time; a heat on a downed furnace moves to one that is
# up) changed the usual arm as well, so it does not repeat on later code, by design
# The sources the pilot's numbers depend on (the modules a run imports, and the tariff files), in a fixed
# order: source_sha256() over them says whether data/pilot.json is current for this code, without the git
# hash changing on every docs commit (scripts/reproduce.sh reads PILOT_SOURCES and compares with design.source_sha256)
PILOT_SOURCES = tuple(f"sim/src/galai/{n}" for n in (
    "baselines.py", "evaluate.py", "fleet.py", "heats.py", "losses.py", "milp.py", "moulding.py", "params.py",
    "pilot.py", "pilot_day.py", "planning.py", "profile.py", "rules.py", "scenarios.py", "shop.py", "simulator.py",
    "solar.py", "tariff.py", "tariffs"))      # paths from the repo root; a directory means every file in it


def source_sha256(root: Path | None = None) -> str:
    """sha256 over PILOT_SOURCES under `root` (default: this checkout's repo root): for each path, sorted,
    a directory expanded to its files, sorted, the path from the root, a NUL, the file's bytes as read, a NUL."""
    import hashlib
    root = Path(root) if root is not None else Path(__file__).resolve().parents[3]
    files = []
    for rel in sorted(PILOT_SOURCES):
        p = root / rel
        files += sorted((q for q in p.rglob("*") if q.is_file() and "__pycache__" not in q.parts),
                        key=lambda q: q.relative_to(root).as_posix()) if p.is_dir() else [p]
    h = hashlib.sha256()
    for p in files:
        h.update(p.relative_to(root).as_posix().encode() + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()


FIRST_RUN_CODE = "08394a6"
FIRST_RUN_NOTE = ("no, by design: later fixes to the shop floor (late heats melted, re-plans on events only, "
                  "the guard's tap-in-time exception, heats moved off a downed furnace) changed the usual arm too")    # the re-run after fixes (spec 7.10, registered before any fix); 201-210
                                        # are retired, and fixes are diagnosed on DEV_SEEDS only
DEV_SEEDS = tuple(range(301, 305))
FOLLOW = (0.4, 0.6, 0.8)
EFFECTS = {
    "low":  {"holding": 0.25, "part_power": 0.25, "overshoot": 0.5, "slow_charge": 1.0, "lid_open": 1.0},
    "mid":  {"holding": 0.5, "part_power": 0.5, "overshoot": 0.75, "slow_charge": 1.0, "lid_open": 1.0},
    "high": {"holding": 0.75, "part_power": 0.75, "overshoot": 1.0, "slow_charge": 1.0, "lid_open": 1.0},
}
CONFIGS = (("mid", 0.4), ("mid", 0.6), ("mid", 0.8), ("low", 0.6), ("high", 0.6))
PROMPTABLE = ("holding", "part_power", "slow_charge", "overshoot", "lid_open")
MATERIAL = 2.0                           # kWh/t: a cause worth a standing prompt (ASSUMPTION)
DAYS = 30
OBSERVE_START, GALAI_START = "2026-12-01", "2027-01-07"   # both in every unit's Oct-Mar ToD season
GUARD_WAITS = (30, 60)                   # minutes the floor waits rather than lift the plan's peak (ASSUMPTION)
PROMPT_GUARD = 60                        # the prompts arms run at this guard
BOOT = 2000
PLAN_LIMIT_S, LIVE_LIMIT_S = 300.0, 60.0


def _dates(start: str, n: int) -> list[dt.date]:
    d, out = dt.date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() != 6:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


@functools.lru_cache(maxsize=None)
def standing_plan(key: str, date: str) -> dict:
    """Galai's plan for the period's season (planning.plan_day; stops on work, not time)."""
    u = fleet_unit(key)
    return plan_day(u["profile"], u["tariff_id"], date, {}, time_limit=PLAN_LIMIT_S, why=False,
                    node_limit=STANDING_NODE_LIMIT)


def usual(profile) -> tuple[list[dict], float]:
    from .baselines import as_moulds_come
    from .rules import on_timeline
    shop = from_profile(profile)
    window = [tuple(w) for w in window_of(profile.shifts)]
    sched = [on_timeline(h, window) for h in as_moulds_come(shop, window)]
    return L.usual_heats(profile), max(load_kw(sched, shop, window))


def arm(key: str, seed: int, policy: str, prompts: dict | None, start: str, guard: int) -> list[dict]:
    """DAYS days of one arm: per day the site meter (1 min), the log, the re-plans (and the truth, for checks)."""
    u = fleet_unit(key)
    p = u["profile"]
    t = tariffs.load(u["tariff_id"])
    rates = L.draw_rates(seed, key)
    if policy == "usual":
        heats, peak = usual(p)
        plan = None
    else:
        plan = standing_plan(key, start)
        heats, peak = L.plan_heats(plan, p), max(plan["numbers"]["load_kw"])
    out = []
    for d in _dates(start, DAYS):
        r = run_live_day(p, t, d, policy, [dict(h, id=f"{d:%m%d}-{h['id']}") for h in heats], rates, seed, plan=plan,
                         prompts=prompts, guard_kw=peak, guard_wait=guard, dist=u["disturbances"],
                         live_limit=LIVE_LIMIT_S, node_limit=REPLAN_NODE_LIMIT)
        out.append({"date": d, "site": r["meter"]["site_kw"], "start": r["meter"]["start"], "log": r["log"],
                    "replans": r["replans"], "planned": len(heats), "truth": r["truth"]})
    return out


# ---------------------------------------------------------------- single-day replays (diagnosis)
def replay_day(key: str, seed: int, date: str, policy: str, guard: int = PROMPT_GUARD, prompts: dict | None = None,
               start: str | None = None) -> dict:
    """One day of one arm, as arm() runs it, with what a diagnosis needs: each heat as run (furnace,
    switch-on, tap, status), the heats that never started, the re-plans and the day's disturbances.
    The standing plan is the one for `start` (default: the Galai period's)."""
    u = fleet_unit(key)
    p = u["profile"]
    t = tariffs.load(u["tariff_id"])
    rates = L.draw_rates(seed, key)
    d = dt.date.fromisoformat(date)
    if policy == "usual":
        heats, peak = usual(p)
        plan = None
    else:
        plan = standing_plan(key, start or GALAI_START)
        heats, peak = L.plan_heats(plan, p), max(plan["numbers"]["load_kw"])
    r = run_live_day(p, t, d, policy, [dict(h, id=f"{d:%m%d}-{h['id']}") for h in heats], rates, seed, plan=plan,
                     prompts=prompts, guard_kw=peak, guard_wait=guard, dist=u["disturbances"],
                     live_limit=LIVE_LIMIT_S, node_limit=REPLAN_NODE_LIMIT)
    st = day_stats(p, {"site": r["meter"]["site_kw"], "start": r["meter"]["start"], "log": r["log"],
                       "replans": r["replans"], "planned": len(heats)}, seed)
    return {"unit": key, "seed": seed, "date": date, "policy": policy, "guard_wait": guard,
            "planned": len(heats), "tapped": st["tapped"], "kwh": round(st["kwh"], 1), "good_t": round(st["good_t"], 3),
            "peak_kva": round(max(sum(r["meter"]["site_kw"][i:i + 15]) / 15
                                  for i in range(0, len(r["meter"]["site_kw"]) - 14, 15)) / p.pf, 1),
            "heats": [{"id": h["heat_id"], "furnace": h["furnace"], "grade": h["grade"], "switch_on": h["switch_on"][11:],
                       "tap": h["tap"][11:], "status": h.get("status", "tapped")} for h in r["log"]],
            "unstarted": r["unstarted"], "disturbances": r["disturbances"],
            "replans": [dict(x, at=_hhmm(x["minute"])) for x in r["replans"]]}


def arm_diff(key: str, seed: int, date: str, a: str = "usual", b: str = "replan", guard: int = PROMPT_GUARD) -> dict:
    """The same day and disturbances under two arms: totals side by side, and the heats one arm
    tapped and the other did not (matched by furnace and order of start)."""
    ra, rb = replay_day(key, seed, date, a, guard), replay_day(key, seed, date, b, guard)

    def seq(r):
        by: dict = {}
        for h in r["heats"]:
            by.setdefault(h["furnace"], []).append(h)
        return by
    sa, sb = seq(ra), seq(rb)
    per_furnace = {f: {"tapped": [sum(1 for h in sa.get(f, []) if h["status"] == "tapped"),
                                  sum(1 for h in sb.get(f, []) if h["status"] == "tapped")],
                       a: [(h["switch_on"], h["tap"], h["status"]) for h in sa.get(f, [])],
                       b: [(h["switch_on"], h["tap"], h["status"]) for h in sb.get(f, [])]}
                   for f in sorted(set(sa) | set(sb))}
    return {"unit": key, "seed": seed, "date": date, "guard_wait": guard, "arms": [a, b],
            "totals": {k: [ra[k], rb[k]] for k in ("planned", "tapped", "kwh", "good_t", "peak_kva")},
            "per_furnace": per_furnace, "unstarted": {a: ra["unstarted"], b: rb["unstarted"]},
            "disturbances": ra["disturbances"], "replans": {a: ra["replans"], b: rb["replans"]}}


# ---------------------------------------------------------------- what a real pilot measures
def day_stats(profile, day: dict, seed: int) -> dict:
    """From the site meter and the log only: kWh, good tonnes, heats, 96 clock-slot kW for the bill."""
    s = dt.datetime.fromisoformat(day["start"])
    o = s.hour * 60 + s.minute
    slots = [0.0] * 96
    for i, v in enumerate(day["site"]):
        slots[((o + i) // 15) % 96] += v / 15
    tapped = [h for h in day["log"] if h.get("status", "tapped") == "tapped"]
    metal = sum(h["tonnes"] for h in tapped)
    return {"seed": seed, "kwh": sum(day["site"]) / 60, "good_t": metal / profile.metal_per_good_t, "slots": slots,
            "tapped": len(tapped), "planned": day["planned"], "replans": len(day["replans"]),
            "replans_ok": sum(1 for x in day["replans"] if x["ok"]),
            "replans_proven": sum(1 for x in day["replans"] if x["ok"] and x.get("proven")),
            "replans_rejected": sum(1 for x in day["replans"] if x.get("outcome") == "rejected")}


def analytics_avoidable(profile, days: list[dict]) -> dict:
    """P10 Level 1: the site meter split with the log; the period's avoidable kWh/t by cause."""
    meter = {"start": days[0]["start"], "interval_min": 1, "site_kw": []}
    log, prev = [], None
    for d in days:
        s = dt.datetime.fromisoformat(d["start"])
        if prev is not None:
            meter["site_kw"] += [profile.off_shift_kw] * int((s - prev).total_seconds() / 60 - 1440)
        prev = s
        meter["site_kw"] += d["site"]
        log += d["log"]
    mo = H.monthly(H.analyse(profile, meter, log)["heats"])
    return dict(mo["avoidable_kwh_per_t"], _unexplained=mo["unexplained_kwh_per_t"])


# ---------------------------------------------------------------- statistics
def _ratio(xs, num, den):
    return sum(x[num] for x in xs) / sum(x[den] for x in xs)


def _r(x, k=3):
    return None if x is None else round(x, k)


def boot_ci(a: list, b: list, f, seed: str, n: int = BOOT) -> tuple[float, float, float]:
    """95% percentile bootstrap of f(b) - f(a), resampling each period's (seed, day) rows with replacement."""
    rng = random.Random(seed)
    point = f(b) - f(a)
    reps = sorted(f([b[rng.randrange(len(b))] for _ in b]) - f([a[rng.randrange(len(a))] for _ in a]) for _ in range(n))
    return point, reps[int(0.025 * n)], reps[int(0.975 * n) - 1]


def _effects(A: list, C: list, profile, tariff, key: str, boot: int) -> dict:
    kwh_t = lambda r: _ratio(r, "kwh", "good_t")                                   # noqa: E731
    co2_t = lambda r: kwh_t(r) * FLAT_CI / 1e3                                     # noqa: E731

    def rs_t(rows, month):
        rec, _b = month_bill(tariff, month, [x["slots"] for x in rows], profile.pf, profile.contract_demand_kva,
                             tonnage=sum(x["good_t"] for x in rows), calendar_days=31, operating_days=len(rows))
        return rec["charges"]["total"] / sum(x["good_t"] for x in rows)

    out = {}
    for name, f, k in (("kwh_t", kwh_t, 3), ("tco2_t", co2_t, 5)):
        pt, lo, hi = boot_ci(A, C, f, f"{key}|{name}", boot)
        base = f(A)
        out[name] = {"before": _r(base, k), "after": _r(base + pt, k), "effect": _r(pt, k), "ci95": [_r(lo, k), _r(hi, k)],
                     "pct": _r(100 * pt / base, 2), "pct_ci95": [_r(100 * lo / base, 2), _r(100 * hi / base, 2)],
                     "excludes_zero": lo > 0 or hi < 0}
    # the bill: resample days, rebill (energy lines by sum, demand from the resampled days' highest quarter hour)
    rng = random.Random(f"{key}|rs")
    base = rs_t(A, "2026-12")
    pt = rs_t(C, "2027-01") - base
    nb = max(200, boot // 10)
    reps = sorted(rs_t([C[rng.randrange(len(C))] for _ in C], "2027-01") - rs_t([A[rng.randrange(len(A))] for _ in A], "2026-12")
                  for _ in range(nb))
    lo, hi = reps[int(0.025 * nb)], reps[int(0.975 * nb) - 1]
    out["rs_t"] = {"before": _r(base, 1), "after": _r(base + pt, 1), "effect": _r(pt, 1), "ci95": [_r(lo, 1), _r(hi, 1)],
                   "pct": _r(100 * pt / base, 2), "pct_ci95": [_r(100 * lo / base, 2), _r(100 * hi / base, 2)],
                   "excludes_zero": lo > 0 or hi < 0}
    gd, ogd = sum(x["good_t"] for x in C) / len(C), sum(x["good_t"] for x in A) / len(A)
    out["throughput"] = {"tapped": sum(x["tapped"] for x in C), "planned": sum(x["planned"] for x in C),
                         "observe_tapped": sum(x["tapped"] for x in A), "observe_planned": sum(x["planned"] for x in A),
                         "good_t_day": _r(gd), "observe_good_t_day": _r(ogd), "change_pct": _r(100 * (gd / ogd - 1), 2)}
    out["replans_per_day"] = _r(sum(x["replans"] for x in C) / len(C), 2)
    # of all re-plans: those that returned a plan (ok), those proven best within the node limit (a node-limit
    # stop is not proven: milp._HiGHS reports it as an iteration-limit stop), those the rules check refused
    n_rp = max(1, sum(x["replans"] for x in C))
    out["replans_ok_share"] = _r(sum(x["replans_ok"] for x in C) / n_rp, 3)
    out["replans_proven_share"] = _r(sum(x["replans_proven"] for x in C) / n_rp, 3)
    out["replans_rejected_share"] = _r(sum(x["replans_rejected"] for x in C) / n_rp, 3)
    return out


def run_unit(key: str, seeds=SEEDS, boot: int = BOOT) -> dict:
    u = fleet_unit(key)
    p = u["profile"]
    t = tariffs.load(u["tariff_id"])
    kwh_t = lambda r: _ratio(r, "kwh", "good_t")                                   # noqa: E731
    plan = standing_plan(key, GALAI_START)
    out = {"unit": key, "tariff_id": u["tariff_id"], "seeds": list(seeds), "days_per_period": DAYS,
           "standing_plan": {"proven": plan["solver"]["proven_optimal"], "gap": _r(plan["solver"]["mip_gap"], 4),
                             "heats": len(plan["heats"])},
           "by_guard_wait": {}}
    rows = {}
    for g in GUARD_WAITS:
        days = {pol: {s: arm(key, s, pol, None, OBSERVE_START if pol == "usual" else GALAI_START, g) for s in seeds}
                for pol in ("usual", "plan", "replan")}
        rows[g] = days
        st = {pol: [day_stats(p, d, s) for s in seeds for d in days[pol][s]] for pol in days}
        out["by_guard_wait"][str(g)] = {
            "observe": {"kwh_t": _r(kwh_t(st["usual"]))},
            "rigid_plan": _effects(st["usual"], st["plan"], p, t, f"{key}|{g}|rigid", boot),
            "level0_plan_and_replan": _effects(st["usual"], st["replan"], p, t, f"{key}|{g}|L0", boot)}
    # prompts (Level 1), at the prompts guard
    g = PROMPT_GUARD
    obs, b1 = rows[g]["usual"], rows[g]["replan"]
    A = [day_stats(p, d, s) for s in seeds for d in obs[s]]
    B1 = [day_stats(p, d, s) for s in seeds for d in b1[s]]
    avoid_obs = {s: analytics_avoidable(p, obs[s]) for s in seeds}
    prompted = {s: [c for c in PROMPTABLE if avoid_obs[s].get(c, 0.0) > MATERIAL
                    and (c != "lid_open" or all(f.has_lid for f in p.furnaces))] for s in seeds}
    lvl1 = {"guard_wait": g, "prompted": {str(s): prompted[s] for s in seeds}}
    for eff_name, ft in CONFIGS:
        eff = EFFECTS[eff_name]
        C, D_on, D_off, C_days = [], [], [], {}
        for s in seeds:
            pr = {c: (ft, eff[c]) for c in prompted[s]}
            C_days[s] = arm(key, s, "replan", pr, GALAI_START, g) if pr else b1[s]
            C += [day_stats(p, d, s) for d in C_days[s]]
            sw = random.Random(f"switchback|{key}|{s}")
            for dc, db in zip(C_days[s], b1[s]):
                if sw.random() < 0.5:
                    D_on.append(day_stats(p, dc, s))
                else:
                    D_off.append(day_stats(p, db, s))
        res = _effects(A, C, p, t, f"{key}|{g}|L1|{eff_name}|{ft}", boot)
        if D_on and D_off:
            pr_pt, pr_lo, pr_hi = boot_ci(D_off, D_on, kwh_t, f"{key}|sw|p|{eff_name}|{ft}", boot)
            pl_pt, pl_lo, pl_hi = boot_ci(A, D_off, kwh_t, f"{key}|sw|l|{eff_name}|{ft}", boot)
        else:                                       # too few days to split them both ways
            pr_pt = pr_lo = pr_hi = pl_pt = pl_lo = pl_hi = None
        view = 0.0
        for s in seeds:
            after = analytics_avoidable(p, C_days[s])
            view += sum(after.get(c, 0.0) - avoid_obs[s].get(c, 0.0) for c in prompted[s]) / len(seeds)
        res["split_kwh_t"] = {
            "switchback": {"prompts": _r(pr_pt), "prompts_ci95": [_r(pr_lo), _r(pr_hi)], "planning": _r(pl_pt),
                           "planning_ci95": [_r(pl_lo), _r(pl_hi)], "days_with_prompts": len(D_on), "days_without": len(D_off)},
            "simulator": {"prompts": _r(kwh_t(C) - kwh_t(B1)), "planning": _r(kwh_t(B1) - kwh_t(A))},
            "analytics_view_prompted_causes": _r(view)}
        lvl1[f"{eff_name}|{ft}"] = res
    out["level1_prompts"] = lvl1
    return out


def _job(args):
    key, seeds, boot = args
    return key, run_unit(key, seeds, boot)


def run(units=UNITS, seeds=SEEDS, boot: int = BOOT, workers: int = 1) -> dict:
    design = {"units": list(units), "seeds": list(seeds), "days_per_period": DAYS, "follow_through": list(FOLLOW),
              "configs": [f"{e}|{f}" for e, f in CONFIGS], "effects": EFFECTS, "material_kwh_t": MATERIAL,
              "observe_start": OBSERVE_START, "galai_start": GALAI_START, "bootstrap": boot,
              "guard_waits_min": list(GUARD_WAITS), "prompt_guard_min": PROMPT_GUARD,
              "replan_node_limit": REPLAN_NODE_LIMIT, "standing_node_limit": STANDING_NODE_LIMIT,
              "level1": "site meter + heat log (P10)", "level0": "bills only: Galai's plans and live re-plans, no prompts"}
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            res = dict(ex.map(_job, [(k, seeds, boot) for k in units]))
    else:
        res = dict(_job((k, seeds, boot)) for k in units)
    return {"design": design, "units": {k: res[k] for k in units}}

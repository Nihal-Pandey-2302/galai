"""One pilot day on the minute-level shop, with Galai's live re-planning (P17).

losses.run_day places a fixed list of heats. Here a day unfolds minute by minute
and the floor follows one of three policies:
  usual    the shop's usual day (B2): each heat as soon as it can go at or after its
           time; after a moulding-line stop the floor follows Disturbances.usual_on_mould_stop
           (catch_up: the line paces the catch-up; push_all: every later heat moves by the stop)
  plan     Galai's plan, run as written (no re-plan): the rigid reference
  replan   Galai's plan, re-planned live (planning.replan, the 3 s path) on the rig
           driver's triggers: a heat still melting 15 min past its planned melt end, a
           heat 30 min late, a furnace trip, a power cut, a moulding-line stop. The
           re-plan gets the tap log, the overrunning furnace busy until it will tap (the
           supervisor sees the bath; ASSUMPTION, as in the rig), and the day's metered
           highest 15-min kVA so far; so a heat that would start beside an overrun is
           placed after it when that pays, which is the demand alert's advice.
In every policy the floor keeps the supply (a changeover feeds one crucible at a time, a shared supply
caps its kW: simulator._Day._fits's rule) and the moulding line (moulding.FloorLine: a heat starts when
its moulds will be ready by its tap, and holds its metal if they are not). Neither has a wait limit.
The floor's guard then holds a heat up to `guard_wait` minutes rather than lift the site load above
the current plan's peak (row 5's guard reading), unless waiting would stop it tapping in time
(throughput first, as the simulator's guard).

Disturbances are row 5's (simulator.draw_day, the unit's rates: feeder outages,
furnace trips, moulding-line stops; relines left out), drawn per seed and date, the
same in every policy. A heat cut by an outage or a trip is billed for what it drew
and its charge melts again from cold (planning.replan's rule). Each heat's hidden
causes come from losses.draw_heat on a stream keyed by furnace and start count, so
every policy meets the same heats; prompts act as in losses.run_day.
"""

import datetime as dt
import math
import random

from . import losses as L
from .moulding import FloorLine
from .planning import replan as plan_replan
from .shop import from_profile, window_of
from .simulator import Disturbances, _heats_per_furnace, draw_day, furnace_order, mould_stop_shift
from .tariff import SLOTS, zones

# Galai re-plans on events, not on drift (as the rig and the simulator: Disturbances.replan_late_min None;
# P17 diagnosis, docs/PRODUCT.md 7.10). Minutes here restore a drift trigger, for comparison only:
OVERRUN_TRIGGER_MIN: int | None = None   # a heat still melting this long past its plan
LATE_TRIGGER_MIN: int | None = None      # a heat this long past its planned start
OVERTIME_MIN = 60             # a heat still runs if it taps within 1 h of the shift's end (simulator)
RECHARGE_MIN = 15


def run_live_day(profile, tariff: dict, date: dt.date, policy: str, heats: list[dict], rates: L.Rates, seed,
                 plan: dict | None = None, prompts: dict | None = None, guard_kw: float | None = None,
                 guard_wait: int = 30, dist: Disturbances | None = None, live_limit: float = 3.0,
                 node_limit: int | None = None) -> dict:
    """One day; returns {"meter", "log", "truth", "replans"} (meter and log as losses.run_day)."""
    shop = from_profile(profile)
    window = [tuple(w) for w in window_of(profile.shifts)]
    o = window[0][0] * 15
    end = window[-1][1] * 15
    span = 1440
    nf = shop.n_furnaces
    kw = [[0.0] * span for _ in range(nf)]
    month = date.month
    zone = zones(tariff, month)
    counted = {z for z in set(zone)} - set(tariff["billing_demand"].get("md_excluded_zones", []))
    base_in = shop.base_kw * shop.shift_slots / sum(b - a for a, b in window)
    in_shift = set()
    for a, b in window:
        in_shift.update(range(a * 15, b * 15))
    # row 5's disturbances, the same in every policy
    dist = dist or Disturbances()
    dd = draw_day(random.Random(f"dist|{seed}|{date}"), shop, window, dist, _heats_per_furnace(shop))
    outages = [(a * 15, b * 15) for a, b in dd.outages]
    trips = [(f, a * 15, b * 15) for f, a, b in dd.trips]
    stops = [(a * 15, b * 15) for a, b in dd.mould_stops]
    no_power: set[int] = set()
    off = [set() for _ in range(nf)]
    pending = [dict(h, remelt=False) for h in heats]
    free = [None] * nf
    n_start = [0] * nf
    running: list[dict | None] = [None] * nf
    started: list[dict] = []
    log, truth, replans = [], [], []
    triggered: set = set()
    cold_gap = shop.cold_gap_slots * 15
    peak = guard_kw
    line = FloorLine(shop, window, end + OVERTIME_MIN, per_slot=15)   # the planner's moulding line, on the floor
    fi = {f.id: i for i, f in enumerate(profile.furnaces)}
    gi = {g.name: i for i, g in enumerate(profile.grades)}

    def draws(f: int, n: int, k, fur, cold: bool, hold_planned: float, hid: str):
        d = L.draw_heat(k, fur, rates, random.Random(f"heat|{seed}|{date}|{f}|{n}"))
        acted = L.apply_prompts(d, prompts, f"follow|{seed}|{date}|{f}|{n}", fur) if prompts else {}
        prof, info = L.heat_profile(k, fur, d, cold, hold_planned)
        return d, acted, prof, info

    def nominal_min(p: dict) -> float:
        k = shop.kinds[p["furnace"]][p["grade"]]
        return (k.kwh / max(k.kw_slots) * 60 if k else 0.0) + p["hold_planned_min"]

    def tonnes(f: int, g: int) -> float:
        k = shop.kinds[f][g] or next(ks[g] for ks in shop.kinds if ks[g] is not None)
        return k.t

    def melting() -> list[tuple[int, float]]:
        return [(r["tap"], tonnes(r["f"], r["g"])) for r in started if r.get("cut") is None and not r["poured"]]

    def waiting(m: int, but=None) -> list[tuple[int, float]]:
        return [(math.ceil(max(p["first_min"], m) + nominal_min(p)), tonnes(p["furnace"], p["grade"]))
                for p in pending if p is not but]

    def pour_moulds(m: int) -> None:
        """Heats tapping at m pour into the line's moulds; one whose moulds are not ready holds its
        metal a minute more at holding power (past the overtime it pours as it is)."""
        for r in sorted((r for r in started if r.get("cut") is None and not r["poured"] and r["tap"] <= m),
                        key=lambda r: r["tap"]):
            if line.pour(m, tonnes(r["f"], r["g"])) or m >= end + OVERTIME_MIN:
                r["poured"] = True
                continue
            v = shop.kinds[r["f"]][r["g"]].hold_kw + r["hold_rad"]
            if 0 <= m - o < span:
                kw[r["f"]][m - o] += v
            r["prof"].append(v)
            r["tap"] += 1
            r["free"] += 1
            free[r["f"]] = max(free[r["f"]] or 0, r["free"])
            r["mould_wait"] += 1
            r["truth"]["total_kwh"] += v / 60
            r["truth"]["hold_min"] += 1
            r["truth"]["mould_wait_min"] = r["mould_wait"]
            r["log"]["tap"] = (dt.datetime.combine(date, dt.time()) + dt.timedelta(minutes=r["tap"])).strftime("%Y-%m-%d %H:%M")

    def cut(r: dict, at: int, remelt_from: int) -> None:
        f = r["f"]
        mm = at - o
        for j in range(max(0, mm), min(span, r["m0"] + len(r["prof"]))):
            kw[f][j] -= r["prof"][j - r["m0"]] if 0 <= j - r["m0"] < len(r["prof"]) else 0.0
        r["cut"] = at
        free[f] = at
        running[f] = None
        drew = sum(r["prof"][:max(0, mm - r["m0"])]) / 60
        tr = r["truth"]
        tr.update(status="cut_short", total_kwh=drew)
        r["log"].update(status="cut_short",
                        tap=(dt.datetime.combine(date, dt.time()) + dt.timedelta(minutes=at)).strftime("%Y-%m-%d %H:%M"))
        pending.append({"id": r["id"] + "R", "furnace": f, "grade": r["g"], "first_min": remelt_from,
                        "hold_planned_min": 0, "plan_heat_id": None, "remelt": True})

    def md_so_far(m: int) -> float:
        best = 0.0
        for s0 in range(o, m - 14, 15):
            if zone[(s0 // 15) % SLOTS] not in counted:
                continue
            seg = range(s0 - o, min(span, s0 - o + 15))
            v = sum(sum(kw[f][j] for f in range(nf)) + (base_in if (o + j) in in_shift and (o + j) not in no_power
                                                        else 0.0) for j in seg) / 15
            best = max(best, v / profile.pf)
        return best

    def do_replan(m: int, changes: list[dict], cause: str) -> None:
        nonlocal plan, pending, peak
        now = math.ceil(m / 15)
        actual = []
        for r in started:
            actual.append({"id": r["id"], "furnace": profile.furnaces[r["f"]].id, "start": (r["first"] + r["reheat"]) // 15,
                           "grade": profile.grades[r["g"]].name, "hold_min": r["hold"],
                           "cut": (r["cut"] // 15) if r.get("cut") is not None else None})
        extra = [{"kind": "furnace_down", "furnace": profile.furnaces[r["f"]].id, "from": now,
                  "until": math.ceil((r["free"]) / 15)} for r in running if r is not None and r["free"] > now * 15]
        try:
            new = plan_replan(plan, now, changes + extra + [{"kind": "actual", "heats": actual}], profile=profile,
                              tariff=tariff, time_limit=live_limit, why=False, md_so_far_kva=md_so_far(m),
                              node_limit=node_limit)
        except (RuntimeError, ValueError) as e:
            # outcome: "rejected" when the rules check refused the scheduler's plan (code: the rule), else
            # "error" (no plan in time, an infeasible day); either way the floor keeps the current plan
            msg = str(e)
            rule = msg.split("breaks ", 1)[1].split(" ", 1)[0] if "returned a plan that breaks " in msg else None
            replans.append({"minute": m, "cause": cause, "ok": False, "outcome": "rejected" if rule else "error",
                            "code": rule or type(e).__name__, "proven": None, "error": msg[:80]})
            return
        plan = new
        peak = max(new["numbers"]["load_kw"])
        pending = [{"id": h["id"], "furnace": fi[h["furnace"]], "grade": gi[h["grade"]], "first_min": h["first_slot"] * 15,
                    "hold_planned_min": h["hold_min"], "plan_heat_id": h["id"], "remelt": False}
                   for h in new["heats"] if h["status"] == "planned"]
        # row 5's rule (simulator.LiveDay): a heat the re-plan could not fit (it keeps every rule,
        # the moulds' included) is melted as soon as a furnace can take it, late, as the static
        # arms do with a late heat, on a furnace that is up now (simulator._Day._replan's rule); the
        # floor's moulding line (moulding.FloorLine) still decides when it can go, as in every arm
        want = [t["target"] for t in new["targets"]]
        have = [sum(1 for r in started if r.get("cut") is None and r["g"] == g) + sum(1 for p in pending if p["grade"] == g)
                for g in range(len(want))]
        late = 0
        for g, (w, h) in enumerate(zip(want, have)):
            for _i in range(max(0, w - h)):
                f = min(range(nf), key=lambda f: (shop.kinds[f][g] is None, m in off[f], free[f] or 0, f))
                pending.append({"id": f"{date:%m%d}-L{len(replans)}{late}", "furnace": f, "grade": g, "first_min": m,
                                "hold_planned_min": 0, "plan_heat_id": None, "remelt": True})
                late += 1
        replans.append({"minute": m, "cause": cause, "ok": True, "outcome": "plan", "code": None,
                        "proven": new["solver"]["proven_optimal"],
                        "heats": len(new["heats"]), "melted_late": late})

    for m in range(o, o + span):
        changes, causes = [], []
        for a, b in outages:
            if a == m:
                no_power.update(range(a, b))
                line.stop(a, b)
                changes.append({"kind": "power_cut", "from": a // 15, "until": math.ceil(b / 15)})
                causes.append("power_cut")
                for r in list(running):
                    if r is not None:
                        cut(r, m, b)
        for f, a, b in trips:
            if a == m:
                off[f].update(range(a, b))
                changes.append({"kind": "furnace_down", "furnace": profile.furnaces[f].id, "from": a // 15,
                                "until": math.ceil(b / 15)})
                causes.append("furnace_trip")
                if running[f] is not None:
                    cut(running[f], m, b)
        for a, b in stops:
            if a == m:
                line.stop(a, b)
                changes.append({"kind": "mould_line_stop", "from": a // 15, "until": math.ceil(b / 15)})
                causes.append("mould_line_stop")
                if policy != "replan":
                    for p in pending:
                        k = shop.kinds[p["furnace"]][p["grade"]]
                        pour = p["first_min"] + k.kwh / max(k.kw_slots) * 60 + p["hold_planned_min"]
                        p["first_min"] += math.ceil(mould_stop_shift(dist.usual_on_mould_stop, pour, a, b))
        # drift (off by default): a heat still melting past its plan, or one waiting too long
        for r in running:
            if OVERRUN_TRIGGER_MIN is not None and r is not None and r["id"] not in triggered \
                    and m >= r["nominal_melt_end"] + OVERRUN_TRIGGER_MIN and m < r["melt_end"]:
                triggered.add(r["id"])
                causes.append("overrun")
        for p in pending:
            if LATE_TRIGGER_MIN is not None and not p["remelt"] and (p["id"], "late") not in triggered \
                    and m - p["first_min"] >= LATE_TRIGGER_MIN:
                triggered.add((p["id"], "late"))
                causes.append("late")
        if policy == "replan" and causes:
            do_replan(m, changes, "+".join(sorted(set(causes))))     # on success the plan places the re-melts
        pour_moulds(m)
        # start what can start
        for p in sorted(pending, key=lambda p: (p["first_min"], p["furnace"])):
            if p["first_min"] > m or m in no_power:
                continue
            # another furnace when this one is down: the shop simulator's and the rig's rule
            for f in furnace_order(policy, p["furnace"], p["remelt"], m in off[p["furnace"]], nf):
                if (free[f] is not None and free[f] > m) or m in off[f] or shop.kinds[f][p["grade"]] is None:
                    continue
                k = shop.kinds[f][p["grade"]]
                fur = profile.furnaces[f]
                cold = free[f] is None or m - free[f] >= cold_gap
                d, acted, prof, info = draws(f, n_start[f], k, fur, cold, p["hold_planned_min"], p["id"])
                if m + len(prof) > end + OVERTIME_MIN:
                    continue
                mm = m - o
                # the supply, as the simulator's floor and the planner keep it (a physical limit: no guard
                # wait overrides it): a changeover feeds one crucible at a time, a shared supply caps its kW
                sup = shop.supply_of[f]
                skind, scap = shop.supplies[sup]
                mates = [g for g in range(nf) if g != f and shop.supply_of[g] == sup]
                if skind == "changeover":
                    if any(running[g] is not None and running[g]["tap"] > m for g in mates):
                        continue
                elif mates and any(sum(kw[g][mm + j] for g in mates) + v > scap + 1e-6
                                   for j, v in enumerate(prof) if 0 <= mm + j < span):
                    continue
                # the guard holds a heat for the plan's peak unless waiting would stop it tapping in time
                # (throughput first), as row 5's simulator guard does (be0236d): a heat that must start now
                # to tap by the shift's end plus the overtime hour starts now
                in_time = m + 1 + len(prof) <= end + OVERTIME_MIN
                if peak is not None and m - p["first_min"] < guard_wait and in_time:
                    top = max((sum(kw[x][mm + j] for x in range(nf)) + v + base_in
                               for j, v in enumerate(prof) if 0 <= mm + j < span), default=0.0)
                    if top > peak + 1e-6:
                        continue
                if not line.ready_by(m, m + len(prof), k.t, melting(), waiting(m, p)):
                    continue                     # its moulds would not be ready when it taps
                for j, v in enumerate(prof):
                    if 0 <= mm + j < span:
                        kw[f][mm + j] += v
                tap = m + len(prof)
                n_start[f] += 1
                hrec = {"id": p["id"], "hold_planned_min": p["hold_planned_min"], "plan_heat_id": p.get("plan_heat_id")}
                tr = L.heat_truth(hrec, fur, k, d, cold, info, acted)
                lg = L.heat_log(hrec, fur, profile.grades[p["grade"]].name, k, d, date, m, tap)
                truth.append(tr)
                log.append(lg)
                r = {"id": p["id"], "f": f, "g": p["grade"], "first": m, "m0": mm, "prof": prof, "reheat": info["reheat_min"],
                     "melt_end": m + info["reheat_min"] + info["melt_min"],
                     "nominal_melt_end": m + info["reheat_min"] + int(round(info["nominal_melt_min"])),
                     "free": tap + RECHARGE_MIN, "hold": p["hold_planned_min"], "truth": tr, "log": lg, "cut": None,
                     "tap": tap, "poured": False, "mould_wait": 0, "hold_rad": info["hold_rad"]}
                running[f] = r
                started.append(r)
                free[f] = r["free"]
                pending.remove(p)
                break
        line.make(m, [(max(t, m), q) for t, q in melting()] + waiting(m + 1))
        for f in range(nf):
            r = running[f]
            if r is not None and m >= r["free"]:
                running[f] = None
        pending = [p for p in pending if p["first_min"] < o + span]
    out = L.meter_out(profile, shop, window, date, seed, kw, no_power)
    # for replays (pilot.replay_day): what never started, and the day's disturbances, by clock time
    unstarted = [{"id": p["id"], "furnace": profile.furnaces[p["furnace"]].id, "grade": profile.grades[p["grade"]].name,
                  "from": _hhmm(p["first_min"]), "remelt": p["remelt"]} for p in pending]
    events = ([{"kind": "power_cut", "from": _hhmm(a), "until": _hhmm(b)} for a, b in outages]
              + [{"kind": "furnace_trip", "furnace": profile.furnaces[f].id, "from": _hhmm(a), "until": _hhmm(b)}
                 for f, a, b in trips]
              + [{"kind": "mould_line_stop", "from": _hhmm(a), "until": _hhmm(b)} for a, b in stops])
    return {**out, "log": log, "truth": truth, "replans": replans, "plan": plan, "unstarted": unstarted,
            "disturbances": events}


def _hhmm(x: int) -> str:
    return f"{(x // 60) % 24:02d}:{x % 60:02d}"

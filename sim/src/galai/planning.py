"""Planning modes (docs/PRODUCT.md 3.2): daily plan, weekly standing plan,
re-plan from now, and "why this time" for each heat.

API-shaped: plain dicts in and out, so the backend (row 6) can store and serve
them unchanged and the shop simulator (row 5) can call replan() as its day
unfolds. The solver only chooses the heats; every number in a plan comes from
evaluate, and every plan is checked against the shop floor by rules.

Times: "HH:MM" clock times, or slots on the plan's timeline (15-minute slots
from midnight before the first shift; past 96 after the next midnight). A plan
reports both.

inputs (plan_day), all optional:
    heats        15 | {"min": 13, "target": 15} | {"Grey iron": 11, "SG iron": {"min": 4, "target": 5}}
                 default: the profile's tonnes per day
    furnaces     ids available all day, e.g. ["A"]; default: the profile's available furnaces
    shifts       [["07:00", "23:00"]]; default: the profile's shifts
    shortfall_rs_per_heat   Rs the owner puts on a heat not melted; default: a heat is dropped
                 only if it cannot fit (heats below "min" never)
    objective    "cost" (default) | "co2"
    changes      changes already known for the day, as for replan()
    heat_time_p90  the 90th-percentile heat-time factor learned from the unit's measured heats
                 (learn.margins); sets the slack a plan made ahead keeps after each heat

change (replan), one dict or a list:
    {"kind": "furnace_down", "furnace": "B", "from": "11:00", "until": "14:00"}   from defaults to now, until to the day's end
    {"kind": "power_cut", "from": "11:00", "until": "12:30"}
    {"kind": "mould_line_stop", "from": "13:00", "until": "13:45"}
    {"kind": "extra_heats", "n": 2, "grade": "Grey iron"}                        grade defaults to the first
    {"kind": "heats", "heats": <as inputs.heats>}                                 a new range for the day
    {"kind": "actual", "heats": [{"furnace": "A", "start": "07:15", "grade": "Grey iron", "hold_min": 0}, ...]}
        the tap log: heats that started, as they ran; replaces the plan's view of what has started.
        A heat may carry "cut": "HH:MM" (or a slot; null if it was not cut): once any heat carries
        the key, the log decides which heats were cut short, not the plan's draw times
    {"kind": "moulds_ready", "tonnes": 2.0}
        finished moulds waiting on the floor now (the supervisor's count, moulds for heats still
        melting included); applies to this re-plan only. Default: what the plan's moulding pace
        made since the last plan less what was poured, and never less than the heats still melting
        need (their moulds were made before now)

The month so far (docs/PRODUCT.md 3.2). The demand charge is billed on the
month's highest demand, so a day plan alone cannot price it. Three numbers do:
    md_so_far_kva    the month's highest recorded demand so far, in the slots the billing demand
                     counts (evaluate.counted_md_kva; MSEDCL leaves out zone A), today's metered
                     load before now included
    demand_cap_kva   the month's planned demand: chosen once per month by its standing plan
                     (plan_week, or plan_day with no month inputs), carried in every plan
    demand_floor_kva the least billing demand whatever the load (default: the tariff's floor % of
                     the contract demand and its minimum; pass evaluate.demand_floor_kva(tariff,
                     cd, history) to add the ratchet on earlier months)
kVA up to max(md so far, cap, floor) is billed anyway and is free to a plan;
each kVA above it costs the monthly demand charge, all of it on the day that
sets it. Every re-plan prices demand this way. A standing plan (no month
inputs) chooses its cap as a year of identical days would, which is right for
a level every day of the month will reach.

A started heat (its first busy slot, lining re-heat included, is before now)
is kept as it is. If its furnace goes down or the power is cut before it taps,
it is cut short: what it drew is billed ("lost" kWh) and its charge is melted
again as a new heat, from cold, at full energy (ASSUMPTION: conservative; a
partly melted charge needs less).
"""

import datetime as dt
import math
import time
from dataclasses import replace

from . import tariff as tariffs
from .baselines import as_moulds_come
from . import rules
from .evaluate import energy_cap_kwh, extra_kwh
from .evaluate import (annualise, cold_starts, counted_md_kva, demand_floor_kva, kwh_breakdown, load_kw, month_demand,
                       score)
from .milp import solve_live
from .profile import ShopProfile
from .rules import heat_load, on_timeline, violations
from .shop import Day, Heat, Shop, from_profile, heat_row, window_of, with_overrides
from .tariff import SLOT_H, SLOTS, zones

LIVE_LIMIT_S = 3.0          # the API solves inside the request (docs/PRODUCT.md 8)
EVAL_RESERVE_S = 0.3        # of a live budget, kept for the evaluator's numbers, the rules check and "why this time"
# A re-plan that would lift the month's billed demand or drop a heat is tried
# again with the last heats allowed to tap up to this long after the shift's
# end (the base load running until they do); the one dropping fewer heats, then
# costing the month less, is kept.
# ASSUMPTION: the crew stays up to 1 h to pour, as the shop simulator assumes
# for every policy (simulator.Disturbances.overtime_min); crew overtime pay is
# not priced. inputs "overtime_min" changes it; 0 turns it off.
OVERTIME_MIN = 60
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


# ---------------------------------------------------------------- times
def clock(slot: int) -> str:
    s = slot % SLOTS
    return f"{s // 4:02d}:{s % 4 * 15:02d}"


def to_slot(t, window, up: bool = False) -> int:
    """A time on the plan's timeline, rounded down to its slot (up: to the next
    slot boundary, so 10:20 "now" means nothing new starts before 10:30).
    "HH:MM" before the first shift's start means the next morning if the plan
    runs past midnight to then, else today."""
    if isinstance(t, int):
        return t
    h, m = str(t).split(":")
    minutes = int(h) * 60 + int(m)
    s = -(-minutes // 15) if up else minutes // 15
    o, end = window[0][0], window[-1][1]
    return s + SLOTS if s < o and s + SLOTS <= end else s


# ---------------------------------------------------------------- context
def _context(profile: ShopProfile, inputs: dict) -> tuple[ShopProfile, Shop, list]:
    """The day's profile (furnaces, shifts) and its compiled shop and window."""
    if inputs.get("furnaces") is not None:
        avail = set(inputs["furnaces"])
        unknown = avail - {f.id for f in profile.furnaces}
        if unknown:
            raise ValueError(f"unknown furnaces {sorted(unknown)}")
        profile = replace(profile, furnaces=tuple(replace(f, available=f.id in avail) for f in profile.furnaces))
    if inputs.get("shifts"):
        profile = replace(profile, shifts=tuple(tuple(s) for s in inputs["shifts"]))
    shop = from_profile(profile)
    return profile, shop, [tuple(w) for w in window_of(profile.shifts)]


def _default_heats(shop: Shop) -> list[int]:
    cmax = max(k[0].t for k in shop.kinds if k[0] is not None)
    return [math.ceil(round(t / cmax, 6)) for t in shop.melt_t]


def _ranges(spec, profile: ShopProfile, shop: Shop) -> list[tuple[int, int]] | None:
    """inputs.heats as (min, target) per grade; None = the profile's tonnes, exactly."""
    if spec is None:
        return None
    names = [g.name for g in profile.grades]

    def one(v):
        if isinstance(v, dict):
            return int(v.get("min", v["target"])), int(v["target"])
        return int(v), int(v)

    if isinstance(spec, dict) and not {"min", "target"} >= set(spec):
        unknown = set(spec) - set(names)
        if unknown:
            raise ValueError(f"unknown grades {sorted(unknown)}")
        default = _default_heats(shop)
        return [one(spec[n]) if n in spec else (d, d) for n, d in zip(names, default)]
    if len(names) > 1:
        raise ValueError("this unit melts more than one grade: give heats per grade")
    return [one(spec)]


def _furnace_index(profile: ShopProfile, fid: str) -> int:
    for i, f in enumerate(profile.furnaces):
        if f.id == fid:
            return i
    raise ValueError(f"unknown furnace {fid}")


def _grade_index(profile: ShopProfile, name: str | None) -> int:
    if name is None:
        return 0
    for i, g in enumerate(profile.grades):
        if g.name == name:
            return i
    raise ValueError(f"unknown grade {name}")


# ---------------------------------------------------------------- the day
def _apply(changes: list[dict], profile: ShopProfile, shop: Shop, window, now: int | None,
           started: list[Heat], targets: list[tuple[int, int]] | None, retarget: list[dict] | None = None,
           logged_cuts: dict | None = None):
    """Fold the day's changes into a Day. Returns (day, started heats kept,
    heats cut short with the slot they stopped, targets). Changes to the heats
    wanted come from `retarget` (default: all changes), since the targets
    carried in a plan already include the earlier ones."""
    retarget = changes if retarget is None else retarget
    end = window[-1][1]
    off: dict[int, set[int]] = {}
    no_power: set[int] = set()
    mould_off: set[int] = set()
    stops: list[tuple[int | None, int, int]] = []        # (furnace or None for all, from, until)
    for ch in changes:
        kind = ch["kind"]
        a = to_slot(ch["from"], window) if ch.get("from") is not None else (now if now is not None else window[0][0])
        b = to_slot(ch["until"], window, up=True) if ch.get("until") is not None else end
        if kind == "furnace_down":
            f = _furnace_index(profile, ch["furnace"])
            off.setdefault(f, set()).update(range(a, b))
            stops.append((f, a, b))
        elif kind == "power_cut":
            no_power.update(range(a, b))
            stops.append((None, a, b))
        elif kind == "mould_line_stop":
            mould_off.update(range(a, b))
        elif kind in ("extra_heats", "heats") and not any(ch is c for c in retarget):
            continue
        elif kind == "extra_heats":
            g = _grade_index(profile, ch.get("grade"))
            targets = targets or [(d, d) for d in _default_heats(shop)]
            lo, hi = targets[g]
            targets[g] = (lo, hi + int(ch.get("n", 1)))
        elif kind == "heats":
            targets = _ranges(ch["heats"], profile, shop)
        elif kind in ("actual", "moulds_ready"):
            pass                       # handled by the caller
        else:
            raise ValueError(f"unknown change {kind}")
    cold = set(cold_starts(started, shop))
    kept, lost = [], []
    for h in started:
        first, tap = _first(h, shop, h in cold), h.start + shop.kind(h).power_slots + h.hold
        if logged_cuts is not None:
            stop = logged_cuts.get(h)
        else:
            stop = min((max(a, first) for f, a, b in stops if (f is None or f == h.furnace) and a < tap and b > first),
                       default=None)
        if stop is None:
            kept.append(h)
        else:
            lost.append((h, stop))
    lost_kw = []
    for h, stop in lost:
        for t, v in heat_load(h, shop, h in cold).items():
            if t < stop:
                lost_kw.append((t, v))
    day = Day(fixed=tuple(kept), now=now,
              furnace_off=tuple((f, frozenset(s)) for f, s in sorted(off.items())),
              no_power=frozenset(no_power), mould_off=frozenset(mould_off), lost_kw=tuple(lost_kw))
    return day, kept, lost, targets


def _finished_by_next(started: list[Heat], shop: Shop, cuts: dict | None = None) -> dict[Heat, Heat]:
    """Started heat -> the heat as the floor must have run it. A logged heat that ran faster than nominal
    is taken to have finished by the next logged start on its furnace: its draw keeps its first slots
    (Heat.run, at least one) so that its hold and recharge end where the next heat's furnace time
    (lining re-heat included) begins; the tail slots, and their kWh, are dropped (shop.Shop.kind). The
    tap log gives start slots, rounded down, and the plan rebuilds each heat at its nominal length, so a
    heat a few minutes fast and the next one started at once would otherwise overlap on the furnace
    (a re-plan rejected on furnace_busy). Two logged starts in one slot on one furnace are not clipped:
    that is a logging error, and rules.violations reports it. A heat cut short ends at its cut."""
    out = {h: h for h in started}
    for _ in range(3):              # a clipped heat can turn the next one cold; settle it
        now_ran = [out[h] for h in started]
        cold = set(cold_starts(now_ran, shop))
        changed = False
        for f in {h.furnace for h in started}:
            mine = sorted((h for h in started if h.furnace == f), key=lambda h: h.start)
            for a, b in zip(mine, mine[1:]):
                if b.start == a.start or (cuts and cuts.get(a) is not None):
                    continue
                k, kb = shop.kinds[a.furnace][a.grade], shop.kind(out[b])
                room = b.start - (kb.cold_extra if out[b] in cold else 0) - a.start - a.hold - k.recharge_slots
                run = max(1, room) if room < k.power_slots else 0
                if out[a].run != run:
                    out[a] = a._replace(run=run)
                    changed = True
        if not changed:
            break
    return out


def _first(h: Heat, shop: Shop, cold: bool) -> int:
    return h.start - (shop.kind(h).cold_extra if cold else 0)


def busy_margin(shop: Shop, heat_time_p90: float | None = None) -> dict[tuple[int, int], int]:
    """Plans with slack (row 3c): slots a heat of each kind may run past its draw
    at the 90th percentile of the heat-time spread the shop simulator draws
    (simulator.Disturbances.heat_time, BEE_MAP p.137 / TERI14; energy moving
    with it). A planned heat keeps its furnace that much longer, so one long
    heat does not push the next heat on that furnace into the other furnace's
    draw. None where only one crucible draws at a time (one furnace, or one
    changeover supply). 1 slot on Kolhapur medium, Rajkot and Agra."""
    from .simulator import Disturbances, realised_draw
    used = [f for f, ks in enumerate(shop.kinds) if any(k is not None for k in ks)]
    supplies = {shop.supply_of[f] for f in used}
    if len(used) < 2 or (len(supplies) == 1 and shop.supplies[next(iter(supplies))][0] == "changeover"):
        return {}            # one crucible draws at a time: a long heat cannot put two at full power
    # the 90th-percentile heat-time factor: learned from the unit's own measured heats when there are enough
    # (learn.margins "heat_time_p90", planning inputs "heat_time_p90"), else the simulator's spread (1.255)
    lo, hi = Disturbances().heat_time
    p90 = heat_time_p90 if heat_time_p90 is not None else lo + 0.9 * (hi - lo)
    el = Disturbances().heat_energy_elasticity
    out = {}
    for f, ks in enumerate(shop.kinds):
        for g, k in enumerate(ks):
            if k is not None:
                out[(f, g)] = max(0, len(realised_draw(shop, Heat(f, 0, g, 0), p90, el)) - k.power_slots)
    return out


# The floor (row 3d): a plan is never worse than what the shop already does.
# The floor is the better, on the day's own objective, of two plans that keep
# every rule under the day's conditions: the usual day (for a re-plan, the
# current plan's remainder) and the greedy plan. On the live path (wall clock,
# at most SEED_MAX_S) it is HiGHS's starting plan (when the plan keeps slack
# the usual day may not be a feasible start, so the check below is what holds
# the line). Offline runs (proven, or a node limit) keep their search exactly as
# it was, so results.json, fleet.json and views.json do not move. On every path
# a plan the evaluator scores worse than the floor (milp.objective_value: the
# day's objective, Rs or kg CO2, with the demand term solve() uses; heats not
# melted come first unless the owner put a price on a lost heat) is replaced by
# the floor, unproven, with the floor's reason as solver.status. So is a plan
# that is the floor itself, unproven, and the case of no plan at all.
SEED_MAX_S = 10.0
KEPT = {"usual": "kept_usual_day", "current": "kept_current_plan", "rules": "kept_rule_plan",
        "rules_more_heats": "kept_rule_plan_more_heats"}
# The greedy floor keeps the solver's slack (busy_margin, row X6), so the solver's answer is held to a plan
# it could have made. Slack never costs a heat: the greedy plan without slack is kept instead of the day's
# plan when it melts more heats and ranks better the way the floor ranks plans (_score), as
# kept_rule_plan_more_heats.


# The energy guard (row X13), on by default: a plan spends no more holding and cold-start kWh than the
# usual day (B2) does for the shop's heats, counted as evaluate.kwh_breakdown counts them, so moving heats
# to cheaper hours never raises kWh per tonne (melt and base kWh are the same for the same heats).
# Day.energy_cap_kwh carries the cap into milp.solve. A day that cannot keep it (a re-plan after a trip
# left a furnace idle long enough to start cold again) gets the cap raised one cold start at a time, up
# to GUARD_RAISE_MAX, and then none; solver.energy_guard says which. A floor plan that breaks the cap the
# solve kept is not kept over the solver's plan. inputs "energy_guard": false is price only.
GUARD_RAISE_MAX = 2


def _cold_kwh(shop: Shop) -> float:
    """The most one cold start adds (lining re-heat plus the flat top-up), over the shop's furnace kinds."""
    return max(sum(k.cold_pre_kw) * SLOT_H + shop.cold_start_kwh for ks in shop.kinds for k in ks if k is not None)


def _guard_ok(schedule, shop: Shop, window, d: Day, cap: float | None = None) -> bool:
    cap = d.energy_cap_kwh if cap is None else cap
    return cap is None or extra_kwh(schedule, shop, window, d) <= cap + 1e-6


# Throughput first on a disturbed day (fleet diagnosis, docs/PRODUCT.md 7.4): a plan that leaves a
# furnace idle in the early, costly hours and taps its last heat at the shift's end has no room left
# when a furnace goes down later (a reline, a trip) or a heat is delayed, where the usual day, which
# melts as the moulds come, still has it. PACE_K: a plan made ahead for an ordinary day (the shop's
# heats, nothing changed) keeps, by each hour, at most this many heats behind the usual day's heats
# started (None: no pace). END_SLACK_SLOTS: its heats tap that many slots before the last shift's end.
# Chosen by a rule fixed before measuring (k 0 or 1, end slack 0 or 1 slot, on 400 disturbed dev days
# per unit): re-planned days lose no more heats than the usual day on every unit, then the highest
# whole-bill saving, the simpler option within 0.1 points. Only k = 0 passes on Agra (with or without
# end slack, 1.80% and 1.81% mean whole-bill saving): k = 0, no end slack.
PACE_K: int | None = 0
END_SLACK_SLOTS = 0


def pace_of(shop: Shop, window, k: int | None) -> tuple[tuple[int, int], ...]:
    """(slot, heats) on the timeline: by each hour from the first shift's start, the usual day's heats
    started (melt start) less k. () when k is None or the usual day cannot be made."""
    if k is None:
        return ()
    try:
        usual = [on_timeline(h, window) for h in as_moulds_come(shop, window)]
    except RuntimeError:
        return ()
    o, end = window[0][0], window[-1][1]
    out = []
    for t in range(o + 4, end + 1, 4):
        need = sum(1 for h in usual if h.start < t) - k
        if need > 0:
            out.append((t, need))
    return tuple(out)


def _floor_terms(d: Day, shop: Shop, objective: str, month) -> dict:
    cost = objective == "cost"
    return {"demand": ("month" if d.demand_threshold_kva is not None else "year") if cost else None,
            "penalty": d.shortfall_rs or 0.0, "targets": d.heats or [(None, h) for h in _default_heats(shop)],
            "objective": objective, "energy_charge": None, "month": month}


def _score(schedule, shop, window, tariff, d: Day, terms: dict) -> tuple:
    """How the floor ranks a plan: (heats not melted, kVA above the contract demand less
    its headroom, objective) by default; heats at the owner's price when the owner set one."""
    from .milp import objective_value
    tl = [on_timeline(h, window) for h in schedule]
    val = objective_value(tl, shop, window, tariff, d, terms)
    over = round(rules.over_cap_kva(tl, shop, window, d), 3)
    return (0, over, val) if d.shortfall_rs is not None else (_short(schedule, d, shop), over, val)


def _better(a: tuple, b: tuple) -> bool:
    return a[:2] < b[:2] or (a[:2] == b[:2] and a[2] < b[2] - 1e-6)


def _solve_day(shop, window, tariff, month, day: Day, targets, inputs, start, time_limit, t_request=None,
               node_limit: int | None = None, floors=()):
    """_solve_core, with the floor (see above). `floors`: candidate (schedule on
    the timeline, reason code) pairs, each already rule-checked; the best on
    the day's objective is the floor."""
    objective = inputs.get("objective", "cost")
    if inputs.get("energy_guard", True) and day.energy_cap_kwh is None:
        day = replace(day, energy_cap_kwh=energy_cap_kwh(shop, window))
    elif not inputs.get("energy_guard", True):
        day = replace(day, energy_cap_kwh=None)
    d0 = replace(day, heats=tuple(targets) if targets else None, shortfall_rs=inputs.get("shortfall_rs_per_heat"))
    terms = _floor_terms(d0, shop, objective, month)
    loose = next((s for s, r in floors if s and r == KEPT["rules_more_heats"]), None)
    floors = [(s, r) for s, r in floors if s and r != KEPT["rules_more_heats"]]

    def best(cands, d):
        ranked = sorted(((_score(s, shop, window, tariff, d, terms), k, s, r) for k, (s, r) in enumerate(cands)),
                        key=lambda x: (x[0], x[1]))
        return (ranked[0][2], ranked[0][3]) if ranked else (None, None)
    held = [(s, r) for s, r in floors if _guard_ok(s, shop, window, d0)]      # a floor keeps the guard too
    sched, reason = best(held, d0)
    if d0.energy_cap_kwh is None:
        sched, reason = best(floors, d0)
    live = node_limit is None and time_limit <= SEED_MAX_S
    if live and sched:
        start = sched
    try:
        p, d, sec = _solve_core(shop, window, tariff, month, day, targets, inputs, start, time_limit, t_request,
                                node_limit)
    except RuntimeError:
        if not sched:
            sched, reason = best(floors, d0)
        if not sched:
            raise
        p, d, sec = _kept(sched, reason, shop, window, tariff, month, d0, inputs), d0, 0.0
    else:
        used = getattr(p, "guard_cap", d0.energy_cap_kwh)
        if used != d0.energy_cap_kwh:            # the day could not keep the cap: floors within the one it kept
            sched, reason = best([(s, r) for s, r in floors if used is None or _guard_ok(s, shop, window, d0, used)],
                                 d0)
        if sched:
            terms = _floor_terms(d, shop, objective, month)
            mine, base = (_score(s, shop, window, tariff, d, terms) for s in (p.schedule, sched))
            same = {on_timeline(h, window) for h in p.schedule} == set(sched)
            if _better(base, mine) or (same and not p.proven_optimal):
                p = _kept(sched, reason, shop, window, tariff, month, d, inputs)
    if loose and _short(loose, d, shop) < _short(p.schedule, d, shop):
        terms = _floor_terms(d, shop, objective, month)
        if _better(_score(loose, shop, window, tariff, d, terms), _score(p.schedule, shop, window, tariff, d, terms)):
            p = _kept(loose, KEPT["rules_more_heats"], shop, window, tariff, month, d, inputs)
    return p, d, sec


def _short(schedule, d: Day, shop: Shop) -> int:
    want = [hi for _lo, hi in d.heats] if d.heats else _default_heats(shop)
    return sum(max(0, w - sum(1 for h in schedule if h.grade == g)) for g, w in enumerate(want))


def _kept(schedule, reason, shop, window, tariff, month, d: Day, inputs):
    """The floor as the day's plan, priced by the evaluator (milp.priced)."""
    from .milp import priced
    terms = _floor_terms(d, shop, inputs.get("objective", "cost"), month)
    p = replace(priced(schedule, shop, window, tariff, d, terms), status=reason)
    p.short = [max(0, w - sum(1 for h in schedule if h.grade == g))
               for g, w in enumerate([hi for _lo, hi in terms["targets"]])]
    p.slack = False
    return p


def _rule_ok(schedule, shop, window, day: Day) -> bool:
    return bool(schedule) and not violations(schedule, shop, window, day, first_only=True)


def _floor_margin(shop: Shop, inputs: dict) -> dict:
    """The slack the solve keeps (_solve_core), for the greedy floor to keep too (row X6)."""
    return busy_margin(shop, inputs.get("heat_time_p90")) if inputs.get("slack", True) else {}


def _usual_floors(shop: Shop, window, day: Day, targets, margin: dict | None = None) -> list:
    """Candidates for a day plan's floor: the usual day (B2), if it keeps every
    rule under today's conditions and melts the heats wanted, and the greedy plan."""
    out = []
    want = [hi for _lo, hi in targets] if targets else _default_heats(shop)
    if want == _default_heats(shop):
        try:
            usual = [on_timeline(h, window) for h in as_moulds_come(shop, window)]
        except RuntimeError:
            usual = None
        if _rule_ok(usual, shop, window, day):
            out.append((usual, KEPT["usual"]))
    return out + _greedy_floor(shop, window, day, targets, margin)


def _greedy_floor(shop: Shop, window, day: Day, targets, margin: dict | None = None) -> list:
    """The greedy plan as a floor candidate, with the solve's slack (margin); without it when the greedy
    plan cannot keep it, as _solve_core plans without slack only when the day is too tight. With slack,
    the slack-free greedy plan comes too, as KEPT["rules_more_heats"]: _solve_day keeps it only when it
    melts more heats than the day's plan (slack never costs a heat)."""
    from .milp import greedy
    d = replace(day, heats=tuple(targets) if targets else None)

    def plan(mg):
        g = greedy(shop, window, d, mg)
        g = [on_timeline(h, window) for h in g] if g else None
        return g if _rule_ok(g, shop, window, day) else None
    loose = plan(None)
    tight = plan(margin) if margin and any(margin.values()) else None
    if tight is None:                    # no slack, or the greedy plan cannot keep it: as before
        return [(loose, KEPT["rules"])] if loose else []
    # the slack-free plan rides along, kept only if it melts more heats than the day's plan (_solve_day)
    return [(tight, KEPT["rules"])] + ([(loose, KEPT["rules_more_heats"])] if loose and loose != tight else [])


def _solve_core(shop, window, tariff, month, day: Day, targets, inputs, start, time_limit, t_request=None,
                node_limit: int | None = None):
    """Solve; a day that cannot meet its heats exactly is solved again as a
    range down to the heats already started, so there is always a plan.
    The time limit runs from `t_request` (the request's start) and leaves
    EVAL_RESERVE_S for what follows the solve.

    Slack by default (inputs "slack": false turns it off): a plan made ahead
    keeps busy_margin slots of slack after each heat on its furnace, and its
    last heats are priced as if they could start that late (milp._late_start_load).
    A day too tight for that slack is planned without it (solver.slack says
    which). Re-plans keep the same slack: Galai re-plans on events only (a trip,
    a power cut, a moulding stop, a furnace down, the supervisor's "something
    changed"), not on drift, and a re-plan on nominal heat times put the day's
    last heats later than the floor runs them (P17 diagnosis, docs/PRODUCT.md 7.10)."""
    objective = inputs.get("objective", "cost")
    pen = inputs.get("shortfall_rs_per_heat")
    d = replace(day, heats=tuple(targets) if targets else None, shortfall_rs=pen)
    t0 = time.perf_counter() if t_request is None else t_request
    budget = max(0.3, time_limit - EVAL_RESERVE_S)
    # slack for plans made ahead and for re-plans alike: the floor's heats run longer than nominal
    # (busy_margin's p90); a re-plan too tight for it is made without it, as a day plan is
    margin = busy_margin(shop, inputs.get("heat_time_p90")) if inputs.get("slack", True) else {}
    margins = [margin, {}] if any(margin.values()) else [{}]
    # slack goes first, then the energy guard (row X13): a day too tight for both is planned without them
    caps = ([d.energy_cap_kwh + n * _cold_kwh(shop) for n in range(GUARD_RAISE_MAX + 1)] + [None]
            if d.energy_cap_kwh is not None else [None])

    def with_cap(d, cap):
        for mg in margins:
            try:
                p = solve_live(shop, window, tariff, budget, objective, start=start, month=month,
                               day=replace(d, energy_cap_kwh=cap), started=t0, busy_margin=mg, node_limit=node_limit)
                p.slack = bool(mg and any(mg.values()))
                p.guard_cap = cap
                return p
            except RuntimeError as e:
                if "Infeasible" not in str(e):
                    raise
        return None

    def attempt(d):
        """The tightest cap with a plan; the guard never costs a heat: a capped plan short of its targets
        gives way to the tightest cap (or none) that melts as many heats as a plan without the guard."""
        first = None
        for i, cap in enumerate(caps):
            first = with_cap(d, cap)
            if first is not None:
                break
        if first is None or cap is None or not sum(first.short):
            return first
        free = with_cap(d, None)
        if free is None or sum(free.short) >= sum(first.short):
            return first
        for cap in caps[i + 1:-1]:
            p = with_cap(d, cap)
            if p is not None and sum(p.short) <= sum(free.short):
                return p
        return free
    p = attempt(d)
    if p is not None:
        return p, d, time.perf_counter() - t0
    hi = targets or [(t, t) for t in _default_heats(shop)]
    done = [sum(1 for h in day.fixed if h.grade == g) for g in range(len(hi))]
    d = replace(d, heats=tuple((done[g], t) for g, (_lo, t) in enumerate(hi)))
    p = attempt(d)
    if p is not None:
        return p, d, time.perf_counter() - t0
    raise RuntimeError("scheduler: Infeasible")


def _good_t(shop: Shop, schedule) -> float:
    """Good tonnes the day's heats make: the shop's daily tonnes scaled by the
    tonnes melted against what the shop's usual heats melt."""
    nominal = sum(shop.kinds[f][g].t for f, g in shop.heat_list)
    return shop.good_t_day * sum(shop.kind(h).t for h in schedule) / nominal


def _numbers(schedule, shop: Shop, window, tariff, month, day: Day | None) -> dict:
    """The day's numbers, from the evaluator."""
    s = with_overrides(shop, good_t_day=_good_t(shop, schedule) or shop.good_t_day)
    day = replace(day, pv="mean") if day is not None else None     # numbers on the expected PV day (P7)
    sc = score(schedule, s, window, tariff, month=month, day=day)
    yr = annualise(sc, s, tariff)
    demand_day = yr["annual_demand_cost_lakh"] * 1e5 / s.operating_days
    month_part = {}
    if day is not None and day.demand_threshold_kva is not None:
        md = month_demand(tariff, sc.load_kw, s.pf, month, day.demand_threshold_kva)
        md["spread_days"] = day.demand_spread_days
        # the day's cost to the month: its energy lines plus what it adds to the demand charge
        month_part = {"month_demand": md, "month_rs": sc.cost + md["rise_rs"] / day.demand_spread_days}
    return {**month_part,
        "good_t": s.good_t_day,
        "energy_rs": sc.cost,                # every per-unit line and its duty
        "demand_rs": demand_day,             # demand charge per operating day if every day ran like this
        "total_rs": sc.cost + demand_day,
        "kwh": sc.kwh, "kwh_t": sc.kwh_t, "rs_t": (sc.cost + demand_day) / s.good_t_day,
        "energy_rs_t": sc.cost / s.good_t_day,          # same basis as evaluate.Score.cost_t (results.json cost_t)
        "demand_rs_t": demand_day / s.good_t_day,
        "tco2": sc.co2_flat / 1e3, "tco2_t": sc.co2_flat_t / 1e3, "tco2_t_hourly": sc.co2_t / 1e3,
        "peak_kva": sc.peak_kva, "billing_demand_kva": yr["billing_demand_kva"],
        "cold_starts": sc.cold_starts, "hold_min": sc.hold_slots * 15,
        "kwh_by_cause": kwh_breakdown(schedule, s, window, day),
        "load_kw": sc.load_kw,
        "counted_md_kva": counted_md_kva(tariff, sc.load_kw, s.pf, month),
        **({"pv": {"kwp": s.solar.kwp, "arrangement": s.solar.arrangement, "pv_kwh": sc.pv_kwh,
                   "self_kwh": sc.self_kwh, "export_kwh": sc.export_kwh, "curtailed_kwh": sc.curtailed_kwh,
                   "grid_kwh": sc.grid_kwh, "grid_kwh_t": sc.grid_kwh / s.good_t_day,
                   "gsc_rs": sc.gsc_rs, "surplus_rs": sc.surplus_rs, "site_load_kw": sc.site_load_kw,
                   **sc.pv_slots,
                   # per slot, % of the plant's load that the plant's own PV covered
                   "solar_share_pct": [100 * s_ / l if l > 1e-9 else 0.0
                                       for s_, l in zip(sc.pv_slots["self_kw"], sc.site_load_kw)],
                   "source": s.pv_site.get("source"), "planned_on": "p10", "priced_on": "mean"}}
           if getattr(s, "solar", None) is not None and s.solar.kwp else {}),
    }


def _id_number(i) -> int:
    return int("0" + "".join(c for c in str(i) if c.isdigit()))


def _heat_rows(schedule, shop: Shop, profile: ShopProfile, window, tariff, month, day: Day,
               now: int | None, ids: dict | None = None, id_floor: int = 0) -> list[dict]:
    """One row per heat. New heats get ids above every id used so far today
    (id_floor), so a heat cut short never lends its id to a new one."""
    cold = set(cold_starts(schedule, shop))
    z = zones(tariff, month or 1)
    fixed = set(day.fixed)
    ids = dict(ids or {})
    rows, k = [], max([_id_number(i) for i in ids.values()] + [id_floor])
    for h in sorted(schedule, key=lambda h: (h.start, h.furnace)):
        kind = shop.kind(h)
        first, tap = _first(h, shop, h in cold), h.start + kind.power_slots + h.hold
        if h not in ids:
            k += 1
            ids[h] = f"H{k}"
        status = "planned"
        if h in fixed:
            status = "tapped" if now is not None and tap <= now else "running"
        rows.append({
            "id": ids[h], "furnace": profile.furnaces[h.furnace].id, "grade": profile.grades[h.grade].name,
            "tonnes": kind.t, "status": status, "cold": h in cold,
            "first_slot": first, "start_slot": h.start, "tap_slot": tap, "free_slot": tap + kind.recharge_slots,
            "first": clock(first), "start": clock(h.start), "melt_end": clock(h.start + kind.power_slots),
            "tap": clock(tap), "free": clock(tap + kind.recharge_slots),
            "hold_min": h.hold * 15, "zone": z[h.start % SLOTS],
        })
    return rows


def _plan_dict(profile, tariff, date, month, inputs, changes, now, shop, window, p, d: Day, seconds,
               time_limit, lost=(), ids=None, with_why=True, month_ctx=None, moulds_before=None,
               id_floor: int = 0) -> dict:
    sched = [on_timeline(h, window) for h in p.schedule]
    v = violations(sched, shop, window, d)
    if v:     # never hand out a plan the shop floor cannot run
        raise RuntimeError(f"scheduler returned a plan that breaks {v[0].code} at {clock(v[0].slot or 0)}")
    targets = list(d.heats) if d.heats else [(t, t) for t in _default_heats(shop)]
    o = window[0][0]
    first = o if d.now is None else min(max(d.now, o), window[-1][1])
    moulds = list(p.moulds)
    if moulds_before is not None:          # a re-plan keeps the moulds made before now as the last plan had them
        moulds[:first - o] = moulds_before[:first - o]
    numbers = _numbers(sched, shop, window, tariff, month, d)
    ctx = dict(month_ctx or {})
    if ctx.get("demand_cap_kva") is None:   # a standing plan: its own demand is the month's cap
        ctx["demand_cap_kva"] = numbers["counted_md_kva"]
    out = {
        "kind": "day",
        "date": date.isoformat() if date else None, "month": month,
        "weekday": WEEKDAYS[date.weekday()] if date else None,
        "profile": profile.to_dict(), "tariff_id": tariff.get("id"),
        "inputs": inputs, "changes": list(changes), "now": clock(now) if now is not None else None,
        "now_slot": now,
        "window": [list(w) for w in window], "shifts": [list(s) for s in profile.shifts],
        "heats": _heat_rows(sched, shop, profile, window, tariff, month, d, now, ids, id_floor),
        "lost": [{"furnace": profile.furnaces[h.furnace].id, "grade": profile.grades[h.grade].name,
                  "start": clock(h.start), "stopped": clock(stop), "start_slot": h.start, "stopped_slot": stop}
                 for h, stop in lost],
        "targets": [{"grade": g.name, "min": lo, "target": hi, "planned": sum(1 for h in sched if h.grade == i)}
                    for i, (g, (lo, hi)) in enumerate(zip(profile.grades, targets))],
        "shortfall": sum(p.short),
        "cd": _cd_block(sched, shop, window, d),
        "numbers": numbers,
        "moulds_t": moulds,
        # moulds waiting at the plan's start (its first slot, or now): the next re-plan starts from it
        "mould_state": {"slot": first, "ready_t": rules.moulds_waiting(shop, window, d) if d.now is not None else 0.0},
        "demand_cap_kva": ctx["demand_cap_kva"],
        "month_inputs": {k: ctx.get(k) for k in ("md_so_far_kva", "demand_cap_kva", "demand_floor_kva")},
        "solver": {"proven_optimal": p.proven_optimal, "mip_gap": p.mip_gap, "seconds": round(p.seconds or seconds, 3),
                   "status": p.status, "slack": getattr(p, "slack", False),
                   "energy_guard": _guard_dict(sched, shop, window, d),
                   "time_limit_s": time_limit, "objective": inputs.get("objective", "cost")},
        "day": _day_dict(d),
    }
    if with_why:
        why = why_this_time(sched, shop, window, tariff, month, d)
        for row, h in zip(out["heats"], sorted(sched, key=lambda h: (h.start, h.furnace))):
            row["why"] = why.get(h)
    return out


def _cd_block(sched, shop: Shop, window, d: Day) -> dict:
    """The plan against its contract demand: the cap it keeps (CD less params.CD_HEADROOM_PCT,
    as an MD controller's set point) and, if it could not keep it without dropping a heat,
    reason "cd_headroom" and the kVA above it (heats come first; the CD itself is never crossed)."""
    over = rules.over_cap_kva(sched, shop, window, d)
    return {"contract_demand_kva": shop.contract_demand_kva, "headroom_pct": shop.cd_headroom_pct,
            "cap_kva": shop.cd_cap_kva, "over_cap_kva": round(over, 3) if over > 1e-6 else 0.0,
            "reason": "cd_headroom" if over > 1e-6 else None}


def _guard_dict(sched, shop: Shop, window, d: Day) -> dict | None:
    """The energy guard on this plan (row X13): its cap, the plan's holding plus cold-start kWh, held or not.
    None: price only (inputs "energy_guard": false)."""
    if d.energy_cap_kwh is None:
        return None
    kwh = extra_kwh(sched, shop, window, d)
    return {"cap_kwh": round(d.energy_cap_kwh, 3), "kwh": round(kwh, 3), "held": kwh <= d.energy_cap_kwh + 1e-6,
            "cold_starts_over": max(0, math.ceil(round((kwh - d.energy_cap_kwh) / _cold_kwh(shop), 6)))}


def _day_dict(d: Day) -> dict:
    return {"fixed": [heat_row(h) for h in d.fixed], "now": d.now,
            "furnace_off": [[f, sorted(s)] for f, s in d.furnace_off], "no_power": sorted(d.no_power),
            "mould_off": sorted(d.mould_off), "lost_kw": [list(x) for x in d.lost_kw],
            "heats": [list(r) for r in d.heats] if d.heats else None, "shortfall_rs": d.shortfall_rs,
            "moulds_ready": d.moulds_ready, "demand_threshold_kva": d.demand_threshold_kva,
            "demand_spread_days": d.demand_spread_days, "overtime_slots": d.overtime_slots}


def _threshold(tariff: dict, shop: Shop, md_so_far, cap, floor) -> tuple[float, float]:
    """(threshold kVA, floor kVA): the kVA the month is billed for anyway."""
    floor = demand_floor_kva(tariff, shop.contract_demand_kva) if floor is None else float(floor)
    return max(float(md_so_far or 0.0), float(cap or 0.0), floor), floor


def plan_day(profile: ShopProfile | dict, tariff: dict | str, date: dt.date | str | None = None,
             inputs: dict | None = None, time_limit: float = LIVE_LIMIT_S, why: bool = True,
             month: int | None = None, md_so_far_kva: float | None = None, demand_cap_kva: float | None = None,
             demand_floor_kva: float | None = None, demand_spread_days: float = 1.0,
             node_limit: int | None = None) -> dict:
    """The day's plan: which furnace melts when, and what it costs. `date` (or
    `month`) picks the ToD season; with neither, the year's typical day.

    With any month input (module docstring), demand above the month's
    threshold costs the monthly charge, spread over `demand_spread_days`
    (1: this day alone). Without, the plan is a standing plan: it chooses the
    month's demand cap and carries it (plan["demand_cap_kva"]).

    node_limit (offline, reproducible runs): HiGHS stops after that many
    branch-and-bound nodes instead of at time_limit, so the plan does not
    depend on machine load (milp.solve)."""
    t_request = time.perf_counter()
    profile = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    tariff = tariffs.load(tariff) if isinstance(tariff, str) else tariff
    date = dt.date.fromisoformat(date) if isinstance(date, str) else date
    month = date.month if date else month
    inputs = dict(inputs or {})
    profile, shop, window = _context(profile, inputs)
    targets = _ranges(inputs.get("heats"), profile, shop)
    changes = list(inputs.get("changes", []))
    day, _kept, _lost, targets = _apply(changes, profile, shop, window, None, [], targets)
    ctx = {"md_so_far_kva": md_so_far_kva, "demand_cap_kva": demand_cap_kva, "demand_floor_kva": demand_floor_kva}
    plain = day
    if any(v is not None for v in ctx.values()):
        thr, _floor = _threshold(tariff, shop, md_so_far_kva, demand_cap_kva, demand_floor_kva)
        day = replace(day, demand_threshold_kva=thr, demand_spread_days=float(demand_spread_days))
    if profile.solar is not None and profile.solar.kwp:
        day = replace(day, pv="p10")       # plan on a cloudy day: no heat waits for sun that may not come
    if targets is None and plain == Day():      # an ordinary day: the usual day's pace is the reference
        day = replace(day, pace=pace_of(shop, window, inputs.get("pace_k", PACE_K)))
    day = replace(day, end_slack_slots=int(inputs.get("end_slack_slots", END_SLACK_SLOTS)))
    p, d, sec = _solve_day(shop, window, tariff, month, day, targets, inputs, None, time_limit, t_request, node_limit,
                           floors=_usual_floors(shop, window, day, targets, _floor_margin(shop, inputs)))
    out = _plan_dict(profile, tariff, date, month, inputs, changes, None, shop, window, p, d, sec, time_limit,
                     with_why=why, month_ctx=ctx)
    if targets is None and plain == Day() and p.short == [0] * len(p.short):
        # the usual day (B2: heats spaced evenly through the shift), for the saving
        usual = as_moulds_come(shop, window)
        base = _numbers(usual, shop, window, tariff, month, day)
        out["vs_usual"] = {"usual_total_rs": base["total_rs"], "saving_rs": base["total_rs"] - out["numbers"]["total_rs"],
                           "usual_peak_kva": base["peak_kva"],
                           # the usual day's kWh per tonne, beside the plan's numbers.kwh_t (same evaluator)
                           "usual_kwh_t": base["kwh_t"]}
        if "month_rs" in base:
            out["vs_usual"].update(usual_month_rs=base["month_rs"], saving_month_rs=base["month_rs"] - out["numbers"]["month_rs"])
        # the same usual day's heats, row for row as the plan's, for the chart's faint lane under the plan
        out["usual_heats"] = _heat_rows([on_timeline(h, window) for h in usual], shop, profile, window, tariff, month,
                                        day, None)
    return out


def replan(plan: dict, now, change, profile: ShopProfile | dict | None = None, tariff: dict | str | None = None,
           time_limit: float = LIVE_LIMIT_S, why: bool = True, md_so_far_kva: float | None = None,
           node_limit: int | None = None) -> dict:
    """The rest of the day from `now`, after `change` (a dict or a list).
    Started heats stay as they ran; the current plan seeds the solver.

    Demand is priced for the month (module docstring): kVA above max(the
    month's MD so far, the plan's demand cap, the floor) costs the monthly
    charge. md_so_far_kva defaults to the value the plan was made with.
    node_limit: as for plan_day (offline, reproducible runs)."""
    t_request = time.perf_counter()
    profile = profile or plan["profile"]
    profile = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    tariff = tariff or plan["tariff_id"]
    tariff = tariffs.load(tariff) if isinstance(tariff, str) else tariff
    inputs = dict(plan.get("inputs") or {})
    month = plan.get("month")
    date = dt.date.fromisoformat(plan["date"]) if plan.get("date") else None
    profile, shop, window = _context(profile, inputs)
    now = to_slot(now, window, up=True)
    new = [change] if isinstance(change, dict) else list(change or [])
    changes = list(plan.get("changes", [])) + new

    # heats as planned (on the timeline), their ids, and which have started
    planned = {}
    for r in plan["heats"]:
        h = Heat(_furnace_index(profile, r["furnace"]), r["start_slot"], _grade_index(profile, r["grade"]),
                 r["hold_min"] // 15)
        planned[h] = r["id"]
    sched = list(planned)
    cold = set(cold_starts(sched, shop))
    started = [h for h in sched if _first(h, shop, h in cold) < now]
    ids = {h: planned[h] for h in started}
    actual = [c for c in changes if c["kind"] == "actual"]
    logged_cuts = None
    if actual:
        started = []
        log = actual[-1]["heats"]
        for r in log:
            hold = int(r.get("hold_min", 0)) // 15
            started.append(Heat(_furnace_index(profile, r["furnace"]), to_slot(r["start"], window),
                                _grade_index(profile, r.get("grade")), hold))
        ids = {h: r.get("id") or f"T{i + 1}" for i, (h, r) in enumerate(zip(started, log))}
        if any("cut" in r for r in log):
            logged_cuts = {h: None if r.get("cut") is None else to_slot(r["cut"], window)
                           for h, r in zip(started, log)}
    # a logged heat that ran faster than nominal is taken to have finished by the next logged start on its furnace
    ran = _finished_by_next(started, shop, logged_cuts)
    started = [ran[h] for h in started]
    ids = {ran.get(h, h): i for h, i in ids.items()}
    if logged_cuts is not None:
        logged_cuts = {ran[h]: c for h, c in logged_cuts.items()}
    id_floor = max((_id_number(i) for i in list(planned.values()) + list(ids.values())), default=0)

    targets = [(t["min"], t["target"]) for t in plan["targets"]]
    day, kept, lost, targets = _apply(changes, profile, shop, window, now, started, targets, retarget=new,
                                      logged_cuts=logged_cuts)
    # Re-planning keeps the targets but insists only on the heats still
    # running: a heat that no longer fits is dropped, and shown as short.
    done = [sum(1 for h in kept if h.grade == g) for g in range(len(targets))]
    targets = [(done[g], max(hi, done[g])) for g, (_lo, hi) in enumerate(targets)]   # done past target: met

    # the month so far: every re-plan prices demand against it
    mi = dict(plan.get("month_inputs") or {})
    cap = plan.get("demand_cap_kva")
    if cap is None:                       # a plan made before the month inputs existed: its own demand
        cap = counted_md_kva(tariff, plan["numbers"]["load_kw"], shop.pf, month)
    md_so_far = md_so_far_kva if md_so_far_kva is not None else mi.get("md_so_far_kva")
    thr, _floor = _threshold(tariff, shop, md_so_far, cap, mi.get("demand_floor_kva"))
    ctx = {"md_so_far_kva": md_so_far, "demand_cap_kva": cap, "demand_floor_kva": mi.get("demand_floor_kva")}

    # moulds waiting now: the supervisor's count, else the plan's pace since its last state
    ready = [c for c in new if c["kind"] == "moulds_ready"]
    if ready:
        moulds = float(ready[-1]["tonnes"])
    else:
        moulds = _moulds_estimate(plan, shop, window, now, kept, day)
    day = replace(day, moulds_ready=moulds, demand_threshold_kva=thr, demand_spread_days=1.0,
                  pv="p10" if profile.solar is not None and profile.solar.kwp else "mean")

    # the floor: the current plan's remainder (started heats as they ran, the planned heats not
    # started, matched by id, as planned), and the greedy plan
    begun = set(ids.values())
    rest = [h for h, i in planned.items() if i not in begun and _first(h, shop, h in cold) >= now]
    remainder = sorted(kept + rest, key=lambda h: (h.start, h.furnace))
    floor = ([(remainder, KEPT["current"])] if _rule_ok(remainder, shop, window, day) else []) \
        + _greedy_floor(shop, window, day, targets, _floor_margin(shop, inputs))
    p, d, sec = _solve_day(shop, window, tariff, month, day, targets, inputs, sched, time_limit, t_request, node_limit,
                           floors=floor)
    args = dict(lost=lost, ids={h: i for h, i in ids.items() if h in kept}, with_why=why, month_ctx=ctx,
                moulds_before=_moulds_before(plan, day, window), id_floor=id_floor)
    out = _plan_dict(profile, tariff, date, month, inputs, changes, now, shop, window, p, d, sec, time_limit, **args)
    ot = int(inputs.get("overtime_min", OVERTIME_MIN)) // 15
    if ot and (out["numbers"]["month_demand"]["rise_kva"] > 1e-6 or out["shortfall"] > 0):
        # running into the overtime hour may beat lifting the month's MD or dropping a heat:
        # fewer heats dropped first, then the evaluator's cost to the month
        try:
            p2, d2, sec2 = _solve_day(shop, window, tariff, month, replace(day, overtime_slots=ot), targets, inputs,
                                      sched, time_limit, t_request, node_limit, floors=floor)
            out2 = _plan_dict(profile, tariff, date, month, inputs, changes, now, shop, window, p2, d2, sec2,
                              time_limit, **args)
            if (out2["shortfall"], out2["numbers"]["month_rs"]) < (out["shortfall"], out["numbers"]["month_rs"] - 1e-6):
                out = out2
        except RuntimeError:
            pass
    before = plan["numbers"]["total_rs"]
    prev_month = plan["numbers"]["energy_rs"] + month_demand(tariff, plan["numbers"]["load_kw"], shop.pf, month,
                                                             thr)["rise_rs"]
    out["vs_previous"] = {"previous_total_rs": before, "change_rs": out["numbers"]["total_rs"] - before,
                          "previous_month_rs": prev_month, "change_month_rs": out["numbers"]["month_rs"] - prev_month,
                          "previous_heats": len(plan["heats"]), "heats": len(out["heats"])}
    return out


def _stopped(day: Day) -> set[int]:
    return set(day.mould_off) | set(day.no_power)


def _moulds_before(plan: dict, day: Day, window) -> list[float]:
    """The last plan's moulds per slot, less any slot the line was in fact stopped."""
    o = window[0][0]
    stop = _stopped(day)
    return [0.0 if o + i in stop else v for i, v in enumerate(plan.get("moulds_t") or [])]


def _moulds_estimate(plan: dict, shop: Shop, window, now: int, kept: list[Heat], day: Day) -> float:
    """Moulds waiting at `now` when the supervisor has not counted them: the
    moulds waiting at the last plan's state, plus what its moulding pace made
    since (less any slot the line was stopped), less what the started heats
    poured since; never so few that the heats still melting could not be poured
    with the line at its most until each one taps. Rounding up to their whole
    need instead credited moulds the line had not made yet (it makes them
    before those taps, and the re-plan's rows count that output again): on
    Kolhapur medium's demo day a re-plan with nothing changed priced the day up
    to Rs 1,314 below the plan it replaced. Not clipped at the floor's cap (mould_max_waiting_t):
    no floor-side count exists (row 5's simulator keeps none), so this timeline
    is the only consistent one, and the re-plan's rows (milp, rules._mould_pass)
    already raise the cap to what waits. Clipping deleted moulds the timeline
    says were made, and a late day lost a heat to it (Agra, dev seed 301)."""
    o = window[0][0]
    st = plan.get("mould_state") or {"slot": o, "ready_t": 0.0}
    s0, r0 = st["slot"], st["ready_t"]
    made = sum(_moulds_before(plan, day, window)[max(s0 - o, 0):max(now - o, 0)])
    poured, melting = 0.0, []
    for h in kept:
        k = shop.kind(h)
        tap = h.start + k.power_slots + h.hold
        if tap >= now:
            melting.append((tap, k.t))
        elif tap >= s0:
            poured += k.t
    est = max(0.0, r0 + made - poured)
    # the least that keeps every melting heat's tap reachable: its moulds and those of the heats tapping
    # before it, less the most the line can finish from now to that tap (rules.mould_bounds, as the
    # re-plan's rows: stops, cuts and the shifts included)
    hi = [b for _, b in rules.mould_bounds(shop, window, day)]
    need, least = 0.0, 0.0
    for tap, t in sorted(melting):
        need += t
        least = max(least, need - sum(hi[max(now - o, 0):max(tap - o, 0)]))
    return max(est, least)


# ---------------------------------------------------------------- weekly standing plan
def plan_week(profile: ShopProfile | dict, tariff: dict | str, patterns: dict[str, dict],
              days: dict[str, str | None], month: int | None = None, time_limit: float = LIVE_LIMIT_S,
              md_so_far_kva: float | None = None, days_left: float | None = None,
              demand_floor_kva: float | None = None) -> dict:
    """One standing plan per weekday pattern, reused until changed.

    patterns: {"weekday": inputs, "saturday": {"heats": 10, "shifts": [["07:00", "15:00"]]}}
    days:     {"Mon": "weekday", ..., "Sat": "saturday", "Sun": None}   (None: no melting)
    month:    the ToD season the plans are priced in (a standing plan is redone when the season turns)

    The month's demand cap is chosen once: the highest counted MD of the
    patterns' plans, carried in each (week["demand_cap_kva"]). Made mid-month
    (md_so_far_kva given), kVA above the MD so far costs the monthly charge
    spread over the `days_left` operating days still to run these plans
    (default: a month's operating days)."""
    profile = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    tariff = tariffs.load(tariff) if isinstance(tariff, str) else tariff
    unknown = {p for p in days.values() if p is not None} - set(patterns)
    if unknown or set(days) - set(WEEKDAYS):
        raise ValueError(f"unknown patterns {sorted(unknown)} or days {sorted(set(days) - set(WEEKDAYS))}")
    plans = {}
    month_kw = {}
    if md_so_far_kva is not None:
        month_kw = {"md_so_far_kva": md_so_far_kva, "demand_floor_kva": demand_floor_kva,
                    "demand_spread_days": days_left or max(1, round(profile.operating_days / 12))}
    for name, inputs in patterns.items():
        p = plan_day(profile, tariff, None, inputs, time_limit, month=month, **month_kw)
        p["pattern"] = name
        plans[name] = p
    cap = max(max(p["numbers"]["counted_md_kva"] for p in plans.values()), md_so_far_kva or 0.0)
    for p in plans.values():
        p["demand_cap_kva"] = cap
        p["month_inputs"] = {**p["month_inputs"], "demand_cap_kva": cap}
    return {"kind": "week", "month": month, "tariff_id": tariff.get("id"), "profile": profile.to_dict(),
            "days": {d: days.get(d) for d in WEEKDAYS}, "patterns": plans, "demand_cap_kva": cap}


def plan_for(week: dict, date: dt.date | str) -> dict | None:
    """The standing plan for a date (None on a day off), dated, ready to re-plan."""
    date = dt.date.fromisoformat(date) if isinstance(date, str) else date
    name = week["days"].get(WEEKDAYS[date.weekday()])
    if name is None:
        return None
    p = dict(week["patterns"][name])
    p["date"], p["weekday"] = date.isoformat(), WEEKDAYS[date.weekday()]
    return p


# ---------------------------------------------------------------- why this time
def why_this_time(schedule, shop: Shop, window, tariff: dict, month: int | None = None,
                  day: Day | None = None) -> dict[Heat, dict]:
    """For each heat not yet started: what moving it one slot earlier or later
    would do. Re-evaluated, not re-solved: the other heats stay put. A move the
    shop floor cannot take gives the rule it breaks; a move it can take gives
    the change in the day's Rs (energy, and the demand charge if the peak moves),
    kWh and peak kVA. Positive Rs = the move costs more."""
    day = day or Day()
    sched = [on_timeline(h, window) for h in schedule]
    base = _numbers(sched, shop, window, tariff, month, day)
    fixed = set(day.fixed)
    out = {}
    for k, h in enumerate(sched):
        if h in fixed:
            continue
        moves = {}
        for name, step in (("earlier", -1), ("later", 1)):
            moved = h._replace(start=h.start + step)
            trial = sched[:k] + [moved] + sched[k + 1:]
            v = violations(trial, shop, window, day, first_only=True, cd_cap=True)
            if v:
                moves[name] = {"ok": False, "rule": v[0].code, "at": clock(v[0].slot) if v[0].slot is not None else None}
                continue
            n = _numbers(trial, shop, window, tariff, month, day)
            if "month_rs" in base:        # the month so far: demand is what the move adds to the month's charge
                rs = n["month_rs"] - base["month_rs"]
                dem = (n["month_demand"]["rise_rs"] - base["month_demand"]["rise_rs"]) / day.demand_spread_days
            else:
                rs, dem = n["total_rs"] - base["total_rs"], n["demand_rs"] - base["demand_rs"]
            moves[name] = {"ok": True, "rs": rs, "energy_rs": n["energy_rs"] - base["energy_rs"], "demand_rs": dem,
                           "kwh": n["kwh"] - base["kwh"], "peak_kva": n["peak_kva"] - base["peak_kva"]}
        out[h] = moves
    return out


# ---------------------------------------------------------------- MD alert (supervisor view)
def _day_of(plan: dict) -> Day:
    d = plan.get("day") or {}
    return Day(fixed=tuple(Heat(*h) for h in d.get("fixed", [])), now=d.get("now"),
               furnace_off=tuple((f, frozenset(s)) for f, s in d.get("furnace_off", [])),
               no_power=frozenset(d.get("no_power", [])), mould_off=frozenset(d.get("mould_off", [])),
               lost_kw=tuple(tuple(x) for x in d.get("lost_kw", [])), moulds_ready=d.get("moulds_ready"),
               overtime_slots=d.get("overtime_slots", 0))


def md_alert(plan: dict, now, meter_kva: float | None = None, md_so_far_kva: float | None = None,
             profile: ShopProfile | dict | None = None, tariff: dict | str | None = None,
             heat_id: str | None = None, running_kw: dict[int, float] | None = None) -> dict | None:
    """Would starting the next heat now lift the month's billed demand? None if not.

    The heat is `heat_id`, else the planned heat most recently due: its first
    busy slot (lining re-heat included) at or before the end of the current
    15-minute interval and at most 2 h ago. Planned heats due before it are
    taken as started on time (the tap log, through replan, says otherwise).
    Starting it now is priced against the month's threshold (module
    docstring: max of the MD so far, the plan's demand cap, the floor):
        now_kva        load now: the meter's reading, else the plan's
        start_now_kva  the highest counted kVA while the heat draws if it starts now; the
                       meter's excess over the plan is taken to last this interval only
        rs_month       what that adds to this month's demand charge, duty included
        wait_min       minutes until starting it (the other heats as planned) keeps the load at
                       or under the threshold, with start_at; None if no wait does
        wait_rs        the evaluator's change in today's energy lines from waiting that long
                       instead of starting now (ToD zone, holding, cold start)
        wait_blocked   if waiting breaks a shop-floor rule first, its rules.violations code
                       (wait_min is then None): re-plan instead
    md_so_far_kva defaults to the plan's; a meter reading in a counted slot raises it.

    running_kw (optional): what the heats already running will draw, kW per timeline slot from now
    (for a heat running long: the supervisor's view of when it will tap). Where it is above the
    plan's draw for those heats, the difference is added to the load both for starting now and for
    every wait, so wait_min covers the whole overrun. Without it the meter's excess counts for this
    interval only and not for waits (the behaviour before)."""
    profile = profile or plan["profile"]
    profile = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    tariff = tariff or plan["tariff_id"]
    tariff = tariffs.load(tariff) if isinstance(tariff, str) else tariff
    month = plan.get("month")
    _p, shop, window = _context(profile, dict(plan.get("inputs") or {}))
    t = to_slot(now, window)
    pf = shop.pf
    sched = [Heat(_furnace_index(profile, r["furnace"]), r["start_slot"], _grade_index(profile, r["grade"]),
                  r["hold_min"] // 15) for r in plan["heats"]]
    if heat_id is not None:
        due = [(0, k) for k, r in enumerate(plan["heats"]) if r["id"] == heat_id and r["status"] == "planned"]
    else:
        due = [(r["first_slot"], k) for k, r in enumerate(plan["heats"])
               if r["status"] == "planned" and t - 8 <= r["first_slot"] <= t + 1]
    if not due:
        return None
    k = max(due)[1]
    row, h = plan["heats"][k], sched[k]
    others = sched[:k] + sched[k + 1:]
    day0 = _day_of(plan)
    begun = tuple(x for x, r in zip(sched, plan["heats"]) if x is not h and r["first_slot"] < t)
    day = replace(day0, now=t, fixed=tuple(dict.fromkeys(day0.fixed + begun)))
    base_kw = load_kw(others, shop, window, day=day)
    excluded = set(tariff["billing_demand"].get("md_excluded_zones", []))
    counted = {s for s, z in enumerate(zones(tariff, month or 1)) if z not in excluded}
    now_kva = meter_kva if meter_kva is not None else plan["numbers"]["load_kw"][t % SLOTS] / pf
    excess = max(0.0, now_kva * pf - base_kw[t % SLOTS]) if meter_kva is not None else 0.0
    ahead: dict[int, float] = {}                 # slot -> kW the running heats draw above the plan
    if running_kw is not None:
        heats_only = [a - b for a, b in zip(load_kw(list(begun), shop, window, day=day), load_kw([], shop, window, day=day))]
        ahead = {s: max(0.0, v - heats_only[s % SLOTS]) for s, v in running_kw.items() if s >= t}
        ahead[t] = max(ahead.get(t, 0.0), excess)

    mi = plan.get("month_inputs") or {}
    md = md_so_far_kva if md_so_far_kva is not None else (mi.get("md_so_far_kva") or 0.0)
    if meter_kva is not None and t % SLOTS in counted:
        md = max(md, meter_kva)
    cap = plan.get("demand_cap_kva") or 0.0
    floor = demand_floor_kva(tariff, shop.contract_demand_kva) if mi.get("demand_floor_kva") is None \
        else mi["demand_floor_kva"]
    billed = max(md, cap, floor)
    # Galai also keeps the contract demand's headroom (shop.cd_cap_kva; the plan's cap), unless the
    # month's MD is already above it
    threshold = min(billed, max(shop.cd_cap_kva, md))

    def placed(first: int) -> Heat:
        """The heat with its first busy slot at `first` (lining re-heat if it is then cold)."""
        warm = h._replace(start=first)
        cold = warm in set(cold_starts(others + [warm], shop))
        return h._replace(start=first + (shop.kind(h).cold_extra if cold else 0))

    def peak_kva(moved: Heat, with_excess: bool) -> float:
        kw = load_kw(others + [moved], shop, window, day=day)
        if running_kw is not None:
            for s, e in ahead.items():
                kw[s % SLOTS] += e
        elif with_excess:
            kw[t % SLOTS] += excess
        return max((kw[x % SLOTS] / pf for x in _busy_slots(moved, shop, others) if x % SLOTS in counted), default=0.0)

    start_now = placed(t)
    start_now_kva = peak_kva(start_now, True)
    if start_now_kva <= threshold + 1e-6:
        return None
    duty = 1 + tariff["duty"]["pct"] / 100 * ("demand" in tariff["duty"]["base"])
    rs_month = (tariffs.demand_rs(tariff, start_now_kva) - tariffs.demand_rs(tariff, threshold)) * duty
    out = {"heat_id": row["id"], "furnace": row["furnace"], "planned_start": row["first"], "now": clock(t),
           "now_kva": now_kva, "md_so_far_kva": md, "floor_kva": floor, "demand_cap_kva": cap,
           "threshold_kva": threshold, "cd_cap_kva": shop.cd_cap_kva,
           "reason": "cd_headroom" if start_now_kva <= billed + 1e-6 else "md",
           "start_now_kva": start_now_kva, "rs_month": rs_month,
           "wait_min": None, "start_at": None, "wait_rs": None, "wait_blocked": None}
    energy_now = _numbers(others + [start_now], shop, window, tariff, month, day)["energy_rs"]
    for d in range(1, window[-1][1] - t):
        moved = placed(t + d)
        v = violations(others + [moved], shop, window, day, first_only=True, cd_cap=True)
        if v:
            out["wait_blocked"] = v[0].code
            return out
        if peak_kva(moved, False) <= threshold + 1e-6:
            out.update(wait_min=d * 15, start_at=clock(t + d),
                       wait_rs=_numbers(others + [moved], shop, window, tariff, month, day)["energy_rs"] - energy_now)
            return out
    out["wait_blocked"] = "outside_shift"
    return out


def _busy_slots(h: Heat, shop: Shop, others) -> list[int]:
    cold = h in set(cold_starts(list(others) + [h], shop))
    return list(rules.heat_load(h, shop, cold))

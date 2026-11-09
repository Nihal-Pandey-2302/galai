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

change (replan), one dict or a list:
    {"kind": "furnace_down", "furnace": "B", "from": "11:00", "until": "14:00"}   from defaults to now, until to the day's end
    {"kind": "power_cut", "from": "11:00", "until": "12:30"}
    {"kind": "mould_line_stop", "from": "13:00", "until": "13:45"}
    {"kind": "extra_heats", "n": 2, "grade": "Grey iron"}                        grade defaults to the first
    {"kind": "heats", "heats": <as inputs.heats>}                                 a new range for the day
    {"kind": "actual", "heats": [{"furnace": "A", "start": "07:15", "grade": "Grey iron", "hold_min": 0}, ...]}
        the tap log: heats that started, as they ran; replaces the plan's view of what has started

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
from .evaluate import annualise, cold_starts, kwh_breakdown, score
from .milp import solve_live
from .profile import ShopProfile
from .rules import heat_load, on_timeline, violations
from .shop import Day, Heat, Shop, from_profile, window_of, with_overrides
from .tariff import SLOTS, zones

LIVE_LIMIT_S = 3.0          # the API solves inside the request (docs/PRODUCT.md 8)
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
           started: list[Heat], targets: list[tuple[int, int]] | None, retarget: list[dict] | None = None):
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
        elif kind == "actual":
            pass                       # handled by the caller
        else:
            raise ValueError(f"unknown change {kind}")
    cold = set(cold_starts(started, shop))
    kept, lost = [], []
    for h in started:
        first, tap = _first(h, shop, h in cold), h.start + shop.kind(h).power_slots + h.hold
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


def _first(h: Heat, shop: Shop, cold: bool) -> int:
    return h.start - (shop.kind(h).cold_extra if cold else 0)


def _solve_day(shop, window, tariff, month, day: Day, targets, inputs, start, time_limit):
    """Solve; a day that cannot meet its heats exactly is solved again as a
    range down to the heats already started, so there is always a plan."""
    objective = inputs.get("objective", "cost")
    pen = inputs.get("shortfall_rs_per_heat")
    d = replace(day, heats=tuple(targets) if targets else None, shortfall_rs=pen)
    t0 = time.perf_counter()
    try:
        p = solve_live(shop, window, tariff, time_limit, objective, start=start, month=month, day=d)
    except RuntimeError as e:
        if "Infeasible" not in str(e):
            raise
        hi = targets or [(t, t) for t in _default_heats(shop)]
        done = [sum(1 for h in day.fixed if h.grade == g) for g in range(len(hi))]
        d = replace(d, heats=tuple((done[g], t) for g, (_lo, t) in enumerate(hi)))
        p = solve_live(shop, window, tariff, time_limit, objective, start=start, month=month, day=d)
    return p, d, time.perf_counter() - t0


def _good_t(shop: Shop, schedule) -> float:
    """Good tonnes the day's heats make: the shop's daily tonnes scaled by the
    tonnes melted against what the shop's usual heats melt."""
    nominal = sum(shop.kinds[f][g].t for f, g in shop.heat_list)
    return shop.good_t_day * sum(shop.kind(h).t for h in schedule) / nominal


def _numbers(schedule, shop: Shop, window, tariff, month, day: Day | None) -> dict:
    """The day's numbers, from the evaluator."""
    s = with_overrides(shop, good_t_day=_good_t(shop, schedule) or shop.good_t_day)
    sc = score(schedule, s, window, tariff, month=month, day=day)
    yr = annualise(sc, s, tariff)
    demand_day = yr["annual_demand_cost_lakh"] * 1e5 / s.operating_days
    return {
        "good_t": s.good_t_day,
        "energy_rs": sc.cost,                # every per-unit line and its duty
        "demand_rs": demand_day,             # demand charge per operating day if every day ran like this
        "total_rs": sc.cost + demand_day,
        "kwh": sc.kwh, "kwh_t": sc.kwh_t, "rs_t": (sc.cost + demand_day) / s.good_t_day,
        "tco2": sc.co2_flat / 1e3, "tco2_t": sc.co2_flat_t / 1e3, "tco2_t_hourly": sc.co2_t / 1e3,
        "peak_kva": sc.peak_kva, "billing_demand_kva": yr["billing_demand_kva"],
        "cold_starts": sc.cold_starts, "hold_min": sc.hold_slots * 15,
        "kwh_by_cause": kwh_breakdown(schedule, s, window, day),
        "load_kw": sc.load_kw,
    }


def _heat_rows(schedule, shop: Shop, profile: ShopProfile, window, tariff, month, day: Day,
               now: int | None, ids: dict | None = None) -> list[dict]:
    cold = set(cold_starts(schedule, shop))
    z = zones(tariff, month or 1)
    fixed = set(day.fixed)
    ids = dict(ids or {})
    rows, k = [], max((int("0" + "".join(c for c in str(i) if c.isdigit())) for i in ids.values()), default=0)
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
               time_limit, lost=(), ids=None, with_why=True) -> dict:
    sched = [on_timeline(h, window) for h in p.schedule]
    v = violations(sched, shop, window, d)
    if v:     # never hand out a plan the shop floor cannot run
        raise RuntimeError(f"scheduler returned a plan that breaks {v[0].code} at {clock(v[0].slot or 0)}")
    targets = list(d.heats) if d.heats else [(t, t) for t in _default_heats(shop)]
    out = {
        "kind": "day",
        "date": date.isoformat() if date else None, "month": month,
        "weekday": WEEKDAYS[date.weekday()] if date else None,
        "profile": profile.to_dict(), "tariff_id": tariff.get("id"),
        "inputs": inputs, "changes": list(changes), "now": clock(now) if now is not None else None,
        "now_slot": now,
        "window": [list(w) for w in window], "shifts": [list(s) for s in profile.shifts],
        "heats": _heat_rows(sched, shop, profile, window, tariff, month, d, now, ids),
        "lost": [{"furnace": profile.furnaces[h.furnace].id, "grade": profile.grades[h.grade].name,
                  "start": clock(h.start), "stopped": clock(stop), "start_slot": h.start, "stopped_slot": stop}
                 for h, stop in lost],
        "targets": [{"grade": g.name, "min": lo, "target": hi, "planned": sum(1 for h in sched if h.grade == i)}
                    for i, (g, (lo, hi)) in enumerate(zip(profile.grades, targets))],
        "shortfall": sum(p.short),
        "numbers": _numbers(sched, shop, window, tariff, month, d),
        "moulds_t": p.moulds,
        "solver": {"proven_optimal": p.proven_optimal, "mip_gap": p.mip_gap, "seconds": round(p.seconds or seconds, 3),
                   "time_limit_s": time_limit, "objective": inputs.get("objective", "cost")},
        "day": _day_dict(d),
    }
    if with_why:
        why = why_this_time(sched, shop, window, tariff, month, d)
        for row, h in zip(out["heats"], sorted(sched, key=lambda h: (h.start, h.furnace))):
            row["why"] = why.get(h)
    return out


def _day_dict(d: Day) -> dict:
    return {"fixed": [list(h) for h in d.fixed], "now": d.now,
            "furnace_off": [[f, sorted(s)] for f, s in d.furnace_off], "no_power": sorted(d.no_power),
            "mould_off": sorted(d.mould_off), "lost_kw": [list(x) for x in d.lost_kw],
            "heats": [list(r) for r in d.heats] if d.heats else None, "shortfall_rs": d.shortfall_rs}


def plan_day(profile: ShopProfile | dict, tariff: dict | str, date: dt.date | str | None = None,
             inputs: dict | None = None, time_limit: float = LIVE_LIMIT_S, why: bool = True,
             month: int | None = None) -> dict:
    """The day's plan: which furnace melts when, and what it costs. `date` (or
    `month`) picks the ToD season; with neither, the year's typical day."""
    profile = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    tariff = tariffs.load(tariff) if isinstance(tariff, str) else tariff
    date = dt.date.fromisoformat(date) if isinstance(date, str) else date
    month = date.month if date else month
    inputs = dict(inputs or {})
    profile, shop, window = _context(profile, inputs)
    targets = _ranges(inputs.get("heats"), profile, shop)
    changes = list(inputs.get("changes", []))
    day, _kept, _lost, targets = _apply(changes, profile, shop, window, None, [], targets)
    p, d, sec = _solve_day(shop, window, tariff, month, day, targets, inputs, None, time_limit)
    out = _plan_dict(profile, tariff, date, month, inputs, changes, None, shop, window, p, d, sec, time_limit,
                     with_why=why)
    if targets is None and day == Day() and p.short == [0] * len(p.short):
        # the usual day (B2: heats spaced evenly through the shift), for the saving
        base = _numbers(as_moulds_come(shop, window), shop, window, tariff, month, None)
        out["vs_usual"] = {"usual_total_rs": base["total_rs"], "saving_rs": base["total_rs"] - out["numbers"]["total_rs"],
                           "usual_peak_kva": base["peak_kva"]}
    return out


def replan(plan: dict, now, change, profile: ShopProfile | dict | None = None, tariff: dict | str | None = None,
           time_limit: float = LIVE_LIMIT_S, why: bool = True) -> dict:
    """The rest of the day from `now`, after `change` (a dict or a list).
    Started heats stay as they ran; the current plan seeds the solver."""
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
    if actual:
        started = []
        for r in actual[-1]["heats"]:
            hold = int(r.get("hold_min", 0)) // 15
            started.append(Heat(_furnace_index(profile, r["furnace"]), to_slot(r["start"], window),
                                _grade_index(profile, r.get("grade")), hold))
        ids = {h: r.get("id") or f"T{i + 1}" for i, (h, r) in enumerate(zip(started, actual[-1]["heats"]))}

    targets = [(t["min"], t["target"]) for t in plan["targets"]]
    day, kept, lost, targets = _apply(changes, profile, shop, window, now, started, targets, retarget=new)
    # Re-planning keeps the targets but insists only on the heats still
    # running: a heat that no longer fits is dropped, and shown as short.
    done = [sum(1 for h in kept if h.grade == g) for g in range(len(targets))]
    targets = [(done[g], hi) for g, (_lo, hi) in enumerate(targets)]
    p, d, sec = _solve_day(shop, window, tariff, month, day, targets, inputs, sched, time_limit)
    out = _plan_dict(profile, tariff, date, month, inputs, changes, now, shop, window, p, d, sec, time_limit,
                     lost=lost, ids={h: i for h, i in ids.items() if h in kept}, with_why=why)
    before = plan["numbers"]["total_rs"]
    out["vs_previous"] = {"previous_total_rs": before, "change_rs": out["numbers"]["total_rs"] - before,
                          "previous_heats": len(plan["heats"]), "heats": len(out["heats"])}
    return out


# ---------------------------------------------------------------- weekly standing plan
def plan_week(profile: ShopProfile | dict, tariff: dict | str, patterns: dict[str, dict],
              days: dict[str, str | None], month: int | None = None, time_limit: float = LIVE_LIMIT_S) -> dict:
    """One standing plan per weekday pattern, reused until changed.

    patterns: {"weekday": inputs, "saturday": {"heats": 10, "shifts": [["07:00", "15:00"]]}}
    days:     {"Mon": "weekday", ..., "Sat": "saturday", "Sun": None}   (None: no melting)
    month:    the ToD season the plans are priced in (a standing plan is redone when the season turns)
    """
    profile = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    tariff = tariffs.load(tariff) if isinstance(tariff, str) else tariff
    unknown = {p for p in days.values() if p is not None} - set(patterns)
    if unknown or set(days) - set(WEEKDAYS):
        raise ValueError(f"unknown patterns {sorted(unknown)} or days {sorted(set(days) - set(WEEKDAYS))}")
    plans = {}
    for name, inputs in patterns.items():
        p = plan_day(profile, tariff, None, inputs, time_limit, month=month)
        p["pattern"] = name
        plans[name] = p
    return {"kind": "week", "month": month, "tariff_id": tariff.get("id"), "profile": profile.to_dict(),
            "days": {d: days.get(d) for d in WEEKDAYS}, "patterns": plans}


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
            v = violations(trial, shop, window, day, first_only=True)
            if v:
                moves[name] = {"ok": False, "rule": v[0].code, "at": clock(v[0].slot) if v[0].slot is not None else None}
                continue
            n = _numbers(trial, shop, window, tariff, month, day)
            moves[name] = {"ok": True, "rs": n["total_rs"] - base["total_rs"],
                           "energy_rs": n["energy_rs"] - base["energy_rs"],
                           "demand_rs": n["demand_rs"] - base["demand_rs"],
                           "kwh": n["kwh"] - base["kwh"], "peak_kva": n["peak_kva"] - base["peak_kva"]}
        out[h] = moves
    return out

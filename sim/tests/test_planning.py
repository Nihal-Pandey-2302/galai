"""Planning modes (docs/PRODUCT.md 3.2, 7.3): daily plan, weekly standing plan,
re-plan from now, heats as a range, "why this time".

Every plan is checked against the shop floor by rules.violations (a second
reading of the rules, independent of the MILP rows) and every number against
the evaluator.
"""

import os
from dataclasses import replace
from functools import partial

import pytest

from galai import milp, planning
from galai.evaluate import counted_md_kva, demand_floor_kva, month_demand, score
from galai.milp import LIVE_RESERVE_S, NoPlanInTime, greedy, objective_value, solve, solve_live
from galai.planning import LIVE_LIMIT_S, clock, plan_for, to_slot
from galai.profile import Supply, archetype
from galai.rules import mould_infeasible, mould_schedule, on_timeline, violations
from galai.scenarios import SG_MIX, TARIFFS
from galai.baselines import as_moulds_come
from galai.shop import WINDOWS, Day, Heat, from_profile
from galai.tariff import SLOTS

MSEDCL = TARIFFS["msedcl"]
TID = "msedcl/ht-ia/2026-04-01"
DATE = "2026-11-11"          # a Wednesday in the Oct-Mar season

# Load-proof (row 3b): a test that asserts what the best plan is gives HiGHS
# room to prove it on a loaded machine, and says so (proven_optimal). What the
# live 3 s budget does is tested without the clock (solve_live below); the
# speed claim itself is measured only on an idle machine.
PROVE_S = 120
plan_day = partial(planning.plan_day, time_limit=PROVE_S)
replan = partial(planning.replan, time_limit=PROVE_S)
plan_week = partial(planning.plan_week, time_limit=PROVE_S)
IDLE = os.getloadavg()[0] < (os.cpu_count() or 1) / 4


@pytest.fixture(scope="module")
def day_plan():
    return plan_day(archetype(), TID, DATE)


def heats_of(plan):
    return [(h["furnace"], h["start_slot"], h["grade"], h["hold_min"]) for h in plan["heats"]]


def schedule_of(plan, profile):
    ids = [f.id for f in profile.furnaces]
    names = [g.name for g in profile.grades]
    return [Heat(ids.index(h["furnace"]), h["start_slot"], names.index(h["grade"]), h["hold_min"] // 15)
            for h in plan["heats"]]


# ---------------------------------------------------------------- the checker agrees with the solver
@pytest.mark.parametrize("profile, window", [
    (archetype(), WINDOWS["day_07_23"]),
    (archetype(supply="changeover", supply_kw=None), WINDOWS["day_07_23"]),
    (archetype(max_hold_min=45, holding_frac=0.06), WINDOWS["day_07_23"]),
    (archetype(furnace_t=0.5, good_castings_tpa=600, moulding_shift=("22:00", "06:00")), [(88, 120)]),
    (archetype(furnace_t=0.5, good_castings_tpa=600, moulding_shift=("11:00", "21:00")), [(44, 84)]),
])
def test_solver_plans_pass_the_independent_rules(profile, window):
    shop = from_profile(profile)
    p = solve(shop, window, TARIFFS["tnerc"])
    assert p.proven_optimal
    assert violations(p.schedule, shop, window) == []


def test_rules_catch_a_broken_plan():
    shop, win = from_profile(archetype()), WINDOWS["day_07_23"]
    p = solve(shop, win, MSEDCL)
    h = p.schedule[3]
    clash = p.schedule + [h._replace(start=h.start + 1)]                 # same furnace, overlapping
    assert "furnace_busy" in {v.code for v in violations(clash, shop, win)}
    late = [x._replace(start=91) if x == p.schedule[-1] else x for x in p.schedule]
    assert "outside_shift" in {v.code for v in violations(late, shop, win)}
    # all heats in the first half of the shift: the line cannot make the moulds that fast
    rushed = [x._replace(start=x.start - 16) if x.start >= 60 else x for x in p.schedule]
    assert mould_infeasible(rushed, shop, win) is not None
    assert "moulds" in {v.code for v in violations(rushed, shop, win)}


# ---------------------------------------------------------------- daily plan
def test_day_plan_is_valid_proven_and_priced_by_the_evaluator(day_plan):
    p = day_plan
    profile = archetype()
    shop, win = from_profile(profile), WINDOWS["day_07_23"]
    sched = schedule_of(p, profile)
    assert len(sched) == 15 and p["shortfall"] == 0
    assert p["solver"]["proven_optimal"]
    assert violations(sched, shop, win) == []
    sc = score(sched, shop, win, MSEDCL, month=11)
    assert p["numbers"]["energy_rs"] == pytest.approx(sc.cost)
    assert p["numbers"]["kwh"] == pytest.approx(sc.kwh)
    assert p["numbers"]["good_t"] == pytest.approx(shop.good_t_day)
    assert p["vs_usual"]["saving_rs"] > 0
    assert p["weekday"] == "Wed" and p["month"] == 11


def test_day_plan_exports_the_usual_day_it_prices(day_plan):
    """usual_heats (the chart's faint lane) is the day vs_usual prices: the
    evaluator scores those heats to the same total and peak."""
    p = day_plan
    profile = archetype()
    shop, win = from_profile(profile), WINDOWS["day_07_23"]
    rows = p["usual_heats"]
    usual = schedule_of({"heats": rows}, profile)
    assert sorted(usual) == sorted(on_timeline(h, win) for h in as_moulds_come(shop, win))
    assert violations(usual, shop, win) == []
    priced = planning._numbers(usual, shop, win, MSEDCL, 11, Day())
    assert priced["total_rs"] == pytest.approx(p["vs_usual"]["usual_total_rs"])
    assert priced["peak_kva"] == pytest.approx(p["vs_usual"]["usual_peak_kva"])
    assert priced["kwh_t"] == pytest.approx(p["vs_usual"]["usual_kwh_t"])
    # the energy guard (on by default): the plan's kWh per tonne is no more than the usual day's
    assert p["numbers"]["kwh_t"] <= p["vs_usual"]["usual_kwh_t"] * (1 + 1e-9)
    assert [h["start_slot"] for h in rows] == sorted(h["start_slot"] for h in rows)
    assert {h["status"] for h in rows} == {"planned"} and all(h["first_slot"] <= h["start_slot"] < h["tap_slot"] for h in rows)
    assert len(rows) == len(p["heats"])


def test_month_prices_the_season():
    may = plan_day(archetype(), TID, "2026-05-13", why=False)
    nov = plan_day(archetype(), TID, "2026-11-11", why=False)
    # zone C rebate is -15% in Apr-Sep, -25% in Oct-Mar (MERC Case 75 of 2025)
    assert may["numbers"]["energy_rs"] > nov["numbers"]["energy_rs"]


def test_day_plan_round_trips_through_json(day_plan):
    import json
    again = json.loads(json.dumps(day_plan))
    assert again["heats"] == day_plan["heats"]


def test_heats_range_drops_heats_only_when_they_cannot_fit():
    # one furnace for the day: 15 one-tonne heats do not fit, so the plan says how many do
    p = plan_day(archetype(), TID, DATE, {"furnaces": ["A"]}, why=False)
    assert 0 < len(p["heats"]) < 15 and p["shortfall"] == 15 - len(p["heats"])
    assert {h["furnace"] for h in p["heats"]} == {"A"}
    # with both furnaces and a range, every heat that fits is melted
    q = plan_day(archetype(), TID, DATE, {"heats": {"min": 12, "target": 15}}, why=False)
    assert q["solver"]["proven_optimal"]
    assert len(q["heats"]) == 15 and q["shortfall"] == 0


def test_heats_range_with_a_price_on_a_lost_heat():
    # a heat worth Rs 1 to the owner is never worth melting: the plan goes to the minimum
    p = plan_day(archetype(), TID, DATE, {"heats": {"min": 12, "target": 15}, "shortfall_rs_per_heat": 1}, why=False)
    assert p["solver"]["proven_optimal"]
    assert len(p["heats"]) == 12
    assert p["targets"][0] == {"grade": "Grey iron", "min": 12, "target": 15, "planned": 12}


def test_heats_per_grade():
    p = plan_day(archetype(grades=SG_MIX), TID, DATE, {"heats": {"Grey iron": 10, "SG iron": 4}}, why=False)
    assert [t["planned"] for t in p["targets"]] == [10, 4]
    assert all(h["hold_min"] == 0 for h in p["heats"] if h["grade"] == "SG iron")
    with pytest.raises(ValueError, match="per grade"):
        plan_day(archetype(grades=SG_MIX), TID, DATE, {"heats": 14}, why=False)


def test_known_power_cut_in_a_day_plan():
    p = plan_day(archetype(), TID, DATE, {"changes": [{"kind": "power_cut", "from": "11:00", "until": "12:30"}]},
                 why=False)
    kw = p["numbers"]["load_kw"]
    assert all(kw[s] == 0 for s in range(44, 50))
    assert len(p["heats"]) == 15


# ---------------------------------------------------------------- weekly standing plan
def test_week_reuses_one_plan_per_pattern():
    week = plan_week(archetype(), TID,
                     patterns={"weekday": {}, "saturday": {"heats": 8, "shifts": [["07:00", "15:00"]]}},
                     days={"Mon": "weekday", "Tue": "weekday", "Wed": "weekday", "Thu": "weekday",
                           "Fri": "weekday", "Sat": "saturday", "Sun": None}, month=11)
    assert set(week["patterns"]) == {"weekday", "saturday"}
    sat = week["patterns"]["saturday"]
    assert len(sat["heats"]) == 8 and all(28 <= h["first_slot"] and h["tap_slot"] <= 60 for h in sat["heats"])
    assert plan_for(week, "2026-11-14")["pattern"] == "saturday"           # a Saturday
    assert plan_for(week, "2026-11-11")["heats"] == week["patterns"]["weekday"]["heats"]
    assert plan_for(week, "2026-11-15") is None                            # Sunday: no melting


# ---------------------------------------------------------------- re-plan
def started_before(plan, now):
    return [h for h in plan["heats"] if h["first_slot"] < now]


def check(plan, profile=None):
    profile = profile or archetype()
    p = replace(profile, furnaces=profile.furnaces)
    shop, win = from_profile(p), [tuple(w) for w in plan["window"]]
    d = plan["day"]
    day = Day(fixed=tuple(Heat(*h) for h in d["fixed"]), now=d["now"],
              furnace_off=tuple((f, frozenset(s)) for f, s in d["furnace_off"]),
              no_power=frozenset(d["no_power"]), mould_off=frozenset(d["mould_off"]),
              moulds_ready=d.get("moulds_ready"), overtime_slots=d.get("overtime_slots", 0))
    assert violations(schedule_of(plan, profile), shop, win, day) == []


def test_replan_furnace_down(day_plan):
    now = to_slot("10:20", [(28, 92)], up=True)
    r = replan(day_plan, "10:20", {"kind": "furnace_down", "furnace": "B", "until": "14:00"})
    # proven, or the current plan's remainder kept because the evaluator prices it below the re-plan's
    # (row 3d's floor; with slack in re-plans, here Rs 1,59,780 against the slack plan's dearer one)
    assert r["solver"]["proven_optimal"] or r["solver"]["status"] == "kept_rule_plan"
    check(r)
    lost = {(x["furnace"], x["start_slot"]) for x in r["lost"]}
    for h in started_before(day_plan, now):
        if (h["furnace"], h["start_slot"]) not in lost:          # started heats stay as they ran, with their ids
            assert any(x["id"] == h["id"] and x["start_slot"] == h["start_slot"] for x in r["heats"])
    assert not any(h["furnace"] == "B" and h["status"] == "planned" and h["first_slot"] < 56 for h in r["heats"])
    assert all(h["first_slot"] >= now for h in r["heats"] if h["status"] == "planned")
    if r["lost"]:
        assert r["numbers"]["kwh_by_cause"]["lost"] > 0
    assert len(r["heats"]) + r["shortfall"] == 15


def test_replan_power_cut_and_extra_heats(day_plan):
    r = replan(day_plan, "09:00", {"kind": "power_cut", "from": "11:00", "until": "12:30"})
    check(r)
    assert all(r["numbers"]["load_kw"][s] == 0 for s in range(44, 50))
    # The line stops with the power (ASSUMPTION) and a mould waits at most 1 h,
    # so moulds cannot carry across a 90 min cut. In the overtime hour the line
    # runs too (rules.mould_span), so one extra heat fits there; the other does
    # not, and the plan says so.
    r2 = replan(r, "09:30", {"kind": "extra_heats", "n": 2})
    check(r2)
    assert r2["targets"][0]["target"] == 17 and len(r2["heats"]) == 16 and r2["shortfall"] == 1
    assert r2["day"]["overtime_slots"] > 0 and max(h["tap_slot"] for h in r2["heats"]) > max(w[1] for w in r2["window"])
    assert [c["kind"] for c in r2["changes"]] == ["power_cut", "extra_heats"]      # changes add up
    r3 = replan(r2, "10:00", {"kind": "mould_line_stop", "from": "20:00", "until": "20:30"})
    assert r3["targets"][0]["target"] == 17                                          # not counted twice


def test_replan_extra_heats(day_plan):
    r = replan(day_plan, "09:30", {"kind": "extra_heats", "n": 2})
    check(r)
    assert len(r["heats"]) == 17 and r["shortfall"] == 0
    assert r["vs_previous"]["change_rs"] > 0


def test_replan_mould_line_stop(day_plan):
    r = replan(day_plan, "11:00", {"kind": "mould_line_stop", "from": "12:00", "until": "13:00"})
    check(r)
    o = r["window"][0][0]
    assert all(r["moulds_t"][s - o] == 0 for s in range(48, 52))


def test_replan_keeps_the_moulds_a_late_day_left_waiting(day_plan):
    """Heats running late leave the line's output waiting: the uncounted-moulds estimate is the
    timeline's own count (last plan's pace less what was poured), not clipped at the floor's
    cap, and the re-plan keeps every heat and stays rule-clean with more than the cap waiting."""
    late = lambda t: f"{(int(t[:2]) * 60 + int(t[3:]) + 60) // 60:02d}:{(int(t[:2]) * 60 + int(t[3:]) + 60) % 60:02d}"
    acts = [{"id": h["id"], "furnace": h["furnace"], "start": late(h["start"]), "grade": h["grade"]}
            for h in day_plan["heats"][:3]]                      # the first three heats each an hour late
    r = replan(day_plan, "10:30", [{"kind": "actual", "heats": acts}])
    check(r)
    assert r["mould_state"]["ready_t"] > archetype().moulding.max_waiting_t     # 1.94 t against a 1.5 t floor
    assert len(r["heats"]) == len(day_plan["heats"]) and r["shortfall"] == 0


def test_replan_from_the_tap_log(day_plan):
    first = day_plan["heats"][0]
    late = dict(furnace=first["furnace"], start=clock(first["start_slot"] + 1), grade=first["grade"], id=first["id"])
    r = replan(day_plan, "08:00", {"kind": "actual", "heats": [late]})
    check(r)
    h1 = next(h for h in r["heats"] if h["id"] == first["id"])
    assert h1["start_slot"] == first["start_slot"] + 1 and h1["status"] == "running"


@pytest.mark.skipif(not IDLE, reason="a speed claim: measured only on an idle machine")
def test_replan_is_fast_with_the_seed(day_plan):
    """Spec row 3: re-plan under 3 s with a valid plan (archetype, this laptop, idle)."""
    import time
    t = time.perf_counter()
    r = planning.replan(day_plan, "12:00", {"kind": "furnace_down", "furnace": "A", "from": "13:00", "until": "15:00"})
    assert time.perf_counter() - t < LIVE_LIMIT_S
    assert r["solver"]["proven_optimal"] or r["solver"]["status"] == "kept_rule_plan"     # as test_replan_furnace_down
    check(r)


def test_replan_past_midnight():
    p = archetype(furnace_t=0.5, good_castings_tpa=600, moulding_shift=("22:00", "06:00"))
    plan = plan_day(p, "tnerc/ht-ia/2025-07-01", "2026-11-11", why=False)
    assert to_slot("02:00", [tuple(w) for w in plan["window"]]) == 8 + SLOTS
    r = replan(plan, "02:00", {"kind": "power_cut", "from": "03:00", "until": "03:30"}, profile=p)
    check(r, p)
    assert all(h["first_slot"] >= 104 for h in r["heats"] if h["status"] == "planned")


def test_hard_case_returns_best_plan_in_time_with_its_gap():
    """30% SG iron takes ~20 s to prove; live, a valid plan comes back unproven,
    with its gap shown (HiGHS's plan with a gap, or the greedy plan, whichever
    the machine's load allows in 1 s). Asserted on what comes back, not the clock."""
    p = planning.plan_day(archetype(grades=SG_MIX), TID, DATE, why=False, time_limit=1.0)
    gap = p["solver"]["mip_gap"]
    assert not p["solver"]["proven_optimal"] and (gap is None or gap > 0)
    check(p, archetype(grades=SG_MIX))


def test_no_plan_in_time_falls_back_to_greedy():
    """A 1,000 kW cap rarely has a HiGHS plan after 0.3 s; whatever comes back is valid, unproven, with its gap."""
    prof = archetype(supply_kw=1000)
    p = planning.plan_day(prof, TID, DATE, why=False, time_limit=0.3)
    gap = p["solver"]["mip_gap"]
    assert len(p["heats"]) == 15 and not p["solver"]["proven_optimal"] and (gap is None or 0 < gap < 1)
    check(p, prof)


def test_live_budget_covers_the_whole_call(monkeypatch):
    """The budget runs from the request's start: HiGHS's deadline is that
    start + budget - LIVE_RESERVE_S, whatever building the model took; and
    planning keeps EVAL_RESERVE_S for the numbers after it (no clock involved)."""
    seen = []

    def fake(*a, time_limit, deadline, **kw):
        seen.append(deadline)
        raise NoPlanInTime(None, {"demand": "year", "targets": [(None, 15)], "objective": "cost", "month": 11})
    monkeypatch.setattr(milp, "solve", fake)
    shop, win = from_profile(archetype()), WINDOWS["day_07_23"]
    t0 = 1000.0
    p = solve_live(shop, win, MSEDCL, 3.0, month=11, started=t0)
    assert seen == [pytest.approx(t0 + 3.0 - LIVE_RESERVE_S)]
    assert p.status == "Greedy" and not p.proven_optimal and p.mip_gap is None
    seen.clear()
    q = planning.plan_day(archetype(), TID, DATE, why=False, time_limit=3.0)
    assert len(seen) == 1 and q["solver"]["status"] == "kept_rule_plan"     # the greedy fallback is the floor (3d)
    # the deadline sits LIVE_RESERVE_S + EVAL_RESERVE_S before the end of the 3 s
    import time
    assert seen[0] <= time.perf_counter() + 3.0 - LIVE_RESERVE_S - planning.EVAL_RESERVE_S


@pytest.mark.parametrize("threshold", [None, 1237.5])
def test_greedy_fallback_is_priced_by_the_evaluator(monkeypatch, threshold):
    """Row 4 finding 2: the fallback plan is priced by the evaluator, with no
    second HiGHS solve (which could itself run out of time). The price is
    what solve()'s objective would say: checked against a proven solve of
    the same plan."""
    shop, win = from_profile(archetype()), WINDOWS["day_07_23"]
    day = Day(demand_threshold_kva=threshold)
    sched = greedy(shop, win, day)
    pinned = solve(shop, win, MSEDCL, month=11, day=replace(day, fixed=tuple(sched)), time_limit=PROVE_S)
    calls = []

    def no_plan(*a, **kw):          # HiGHS timing out with no plan, as solve() would raise it
        calls.append(1)
        raise NoPlanInTime(pinned.objective - 1.0, _terms(threshold))
    monkeypatch.setattr(milp, "solve", no_plan)
    p = solve_live(shop, win, MSEDCL, 3.0, month=11, day=day)
    assert len(calls) == 1 and p.status == "Greedy" and not p.proven_optimal
    assert p.objective == pytest.approx(pinned.objective, rel=1e-6)
    assert 0 < p.mip_gap < 1e-3
    assert violations(p.schedule, shop, win, day) == []
    assert sum(p.moulds) == pytest.approx(len(sched) * 1.0)


def _terms(threshold):
    return {"demand": "year" if threshold is None else "month", "penalty": 0.0, "targets": [(None, 15)],
            "objective": "cost", "energy_charge": None, "month": 11}


@pytest.mark.parametrize("threshold", [None, 1237.5, 1400.0])
def test_solver_objective_matches_the_evaluator(threshold):
    """objective_value (the fallback's price) and solve()'s objective agree on the optimum."""
    shop, win = from_profile(archetype()), WINDOWS["day_07_23"]
    day = Day(demand_threshold_kva=threshold)
    p = solve(shop, win, MSEDCL, month=11, day=day, time_limit=PROVE_S)
    assert p.proven_optimal
    assert objective_value(p.schedule, shop, win, MSEDCL, day, _terms(threshold)) == pytest.approx(p.objective,
                                                                                                    rel=1e-6)


@pytest.mark.parametrize("profile", [archetype(), archetype(grades=SG_MIX), archetype(supply_kw=1000),
                                     archetype(supply="changeover", supply_kw=None)])
def test_greedy_plan_is_valid(profile):
    shop, win = from_profile(profile), WINDOWS["day_07_23"]
    g = greedy(shop, win)
    assert g is not None and len(g) == shop.heats
    assert violations(g, shop, win) == []


# ---------------------------------------------------------------- why this time
def test_why_this_time(day_plan):
    """Each heat says what moving it one slot would do. The plan is proven
    optimal, so no move the floor allows makes the day cheaper."""
    moves = [m for h in day_plan["heats"] for m in h["why"].values()]
    assert moves and all("ok" in m for m in moves)
    ok = [m for m in moves if m["ok"]]
    blocked = [m for m in moves if not m["ok"]]
    assert ok and blocked
    assert all(m["rs"] >= -1e-4 * day_plan["numbers"]["total_rs"] for m in ok)
    assert all(m["rule"] in {"past", "outside_shift", "hold", "furnace_busy", "furnace_down", "power_cut",
                             "supply", "contract_demand", "cd_headroom", "moulds"} for m in blocked)
    # the Rs are the evaluator's: re-score one move by hand
    profile = archetype()
    shop, win = from_profile(profile), WINDOWS["day_07_23"]
    sched = schedule_of(day_plan, profile)
    k, h = next((k, h) for k, h in enumerate(day_plan["heats"]) if h["why"]["later"]["ok"])
    moved = sched[:k] + [sched[k]._replace(start=sched[k].start + 1)] + sched[k + 1:]
    d = score(moved, shop, win, MSEDCL, month=11).cost - score(sched, shop, win, MSEDCL, month=11).cost
    assert h["why"]["later"]["energy_rs"] == pytest.approx(d)


def test_supply_cap_plan_is_valid():
    p = archetype(furnace_t=0.5, good_castings_tpa=600, moulding_shift=("11:00", "21:00"))
    p = replace(p, supplies=(Supply("S1", "shared", 400),))
    plan = plan_day(p, TID, DATE, why=False)
    check(plan, p)


# ---------------------------------------------------------------- the month so far (row 3b)
WEEK_DAYS = {"Mon": "weekday", "Tue": "weekday", "Wed": "weekday", "Thu": "weekday", "Fri": "weekday",
             "Sat": "saturday", "Sun": None}


def test_standing_plan_carries_its_demand_cap(day_plan):
    n = day_plan["numbers"]
    assert day_plan["demand_cap_kva"] == pytest.approx(n["counted_md_kva"])
    assert "month_rs" not in n          # a standing plan prices demand as a year of identical days


def test_week_chooses_one_cap_for_the_month():
    week = plan_week(archetype(), TID, patterns={"weekday": {}, "saturday": {"heats": 8, "shifts": [["07:00", "15:00"]]}},
                     days=WEEK_DAYS, month=11)
    cap = week["demand_cap_kva"]
    assert cap == max(p["numbers"]["counted_md_kva"] for p in week["patterns"].values())
    assert all(p["demand_cap_kva"] == cap for p in week["patterns"].values())
    assert plan_for(week, "2026-11-14")["demand_cap_kva"] == cap


def test_month_pricing_never_lifts_the_month_md_more_than_a_year_of_days():
    """kVA above the month's threshold costs the whole monthly charge (~Rs 700),
    not a 25th of it, so the optimum's MD can only fall (exchange argument)."""
    inputs = {"heats": 17}
    year = plan_day(archetype(), TID, DATE, inputs, why=False)
    month = plan_day(archetype(), TID, DATE, inputs, why=False, md_so_far_kva=0.0)
    assert year["solver"]["proven_optimal"] and month["solver"]["proven_optimal"]
    floor = demand_floor_kva(MSEDCL, archetype().contract_demand_kva)
    assert month["day"]["demand_threshold_kva"] == pytest.approx(floor)
    assert month["numbers"]["counted_md_kva"] <= year["numbers"]["counted_md_kva"] + 1e-6


def test_replan_prices_demand_for_the_month(day_plan):
    floor = demand_floor_kva(MSEDCL, archetype().contract_demand_kva)
    low = replan(day_plan, "09:30", {"kind": "extra_heats", "n": 2})
    high = replan(day_plan, "09:30", {"kind": "extra_heats", "n": 2}, md_so_far_kva=1700)
    assert low["day"]["demand_threshold_kva"] == pytest.approx(max(floor, day_plan["demand_cap_kva"]))
    assert high["day"]["demand_threshold_kva"] == 1700
    for r in (low, high):
        assert r["solver"]["proven_optimal"]
        check(r)
        n, md = r["numbers"], r["numbers"]["month_demand"]
        assert md["day_md_kva"] == pytest.approx(counted_md_kva(MSEDCL, n["load_kw"], archetype().pf, 11))
        assert md == pytest.approx(month_demand(MSEDCL, n["load_kw"], archetype().pf, 11, md["threshold_kva"])
                                   | {"spread_days": 1.0})
        assert n["month_rs"] == pytest.approx(n["energy_rs"] + md["rise_rs"])
        assert r["vs_previous"]["change_month_rs"] == pytest.approx(n["month_rs"] - r["vs_previous"]["previous_month_rs"])
    # demand the month already pays for is free: the plan can only save energy
    assert high["numbers"]["month_demand"]["rise_rs"] == 0
    assert high["numbers"]["energy_rs"] <= low["numbers"]["energy_rs"] + 1e-6
    # the month so far rides along with the plan to the next re-plan
    again = replan(high, "10:00", {"kind": "mould_line_stop", "from": "20:00", "until": "20:30"})
    assert again["day"]["demand_threshold_kva"] == 1700


def test_why_this_time_prices_the_month(day_plan):
    r = replan(day_plan, "09:30", {"kind": "extra_heats", "n": 1})
    for h in r["heats"]:
        for m in (h["why"] or {}).values():
            if m["ok"]:
                assert m["rs"] == pytest.approx(m["energy_rs"] + m["demand_rs"])


# ---------------------------------------------------------------- moulds made before now (row 3b)
def test_replan_credits_moulds_made_before_now(day_plan):
    """Row 5 open item 1: a moulding stop from now, with a heat melting that
    taps inside it, left no plan: its moulds were made before now, which the
    re-plan did not count. They are now waiting moulds."""
    h = next(h for h in day_plan["heats"] if h["start_slot"] >= 48)
    now = h["start_slot"] + 1
    r = replan(day_plan, now, {"kind": "mould_line_stop", "from": now, "until": h["tap_slot"] + 2})
    check(r)
    assert r["day"]["moulds_ready"] >= h["tonnes"]
    assert any(x["id"] == h["id"] and x["status"] == "running" for x in r["heats"])
    assert len(r["heats"]) + r["shortfall"] == 15


def test_supervisor_counts_moulds_ready(day_plan):
    r = replan(day_plan, "12:00", {"kind": "moulds_ready", "tonnes": 1.5})
    check(r)
    assert r["day"]["moulds_ready"] == 1.5 and r["mould_state"] == {"slot": 48, "ready_t": 1.5}
    r2 = replan(r, "12:30", {"kind": "furnace_down", "furnace": "A", "from": "13:00", "until": "13:30"})
    check(r2)
    assert r2["day"]["moulds_ready"] is not None          # the count applies once; then the plan's pace


def test_waiting_moulds_nobody_can_pour_are_scrapped_not_infeasible():
    """Moulds waiting at now count as finished then: poured within the wait, or scrapped."""
    shop, win = from_profile(archetype()), WINDOWS["day_07_23"]
    late = [Heat(0, 70), Heat(1, 74)]
    day = Day(now=48, moulds_ready=1.5)
    assert mould_infeasible(late, shop, win, day) is None
    sched = mould_schedule(late, shop, win, day)
    assert sched is not None and all(v == 0 for v in sched[:48 - 28])


def test_tap_log_says_which_heats_were_cut(day_plan):
    first = day_plan["heats"][0]
    log = [{"furnace": first["furnace"], "start": first["start_slot"], "grade": first["grade"], "id": first["id"],
            "cut": first["start_slot"] + 2}]
    r = replan(day_plan, first["start_slot"] + 3, {"kind": "actual", "heats": log})
    check(r)
    assert [x["start_slot"] for x in r["lost"]] == [first["start_slot"]]
    assert r["numbers"]["kwh_by_cause"]["lost"] > 0
    assert first["id"] not in {x["id"] for x in r["heats"]}           # a new heat never takes a cut heat's id


# ---------------------------------------------------------------- MD alert (row 3b, for the supervisor view)
def test_md_alert(day_plan):
    from galai.tariff import demand_rs
    h = day_plan["heats"][5]
    assert planning.md_alert(day_plan, h["first"]) is None                 # as planned: under the floor
    # the other furnace's heat runs long: the meter reads base + one furnace when this heat is due
    a = planning.md_alert(day_plan, h["first"], meter_kva=(138 + 700) / 0.95)
    assert a["heat_id"] == h["id"] and a["threshold_kva"] == pytest.approx(1237.5)
    assert a["start_now_kva"] == pytest.approx((138 + 700 + 700) / 0.95, rel=1e-3)
    duty = 1 + MSEDCL["duty"]["pct"] / 100
    assert a["rs_month"] == pytest.approx((demand_rs(MSEDCL, a["start_now_kva"]) - demand_rs(MSEDCL, 1237.5)) * duty)
    assert (a["wait_min"] is None) == (a["wait_blocked"] is not None)
    if a["wait_min"] is not None:
        assert a["start_at"] and isinstance(a["wait_rs"], float)
    # the month already billed that much: no alert
    assert planning.md_alert(day_plan, h["first"], meter_kva=(138 + 700) / 0.95, md_so_far_kva=1700) is None


# ---------------------------------------------------------------- plans with slack (row 3c)
def test_plans_made_ahead_keep_slack_after_each_heat(day_plan):
    """A heat that runs to the 90th percentile of the heat-time spread does not
    delay the next heat on its furnace: every planned heat leaves its furnace
    free that much longer. On the archetype it costs nothing on a calm day."""
    shop = from_profile(archetype())
    margin = planning.busy_margin(shop)
    assert set(margin.values()) == {1} and day_plan["solver"]["slack"]
    by_f = {}
    for h in day_plan["heats"]:
        by_f.setdefault(h["furnace"], []).append(h)
    for hs in by_f.values():
        for a, b in zip(hs, hs[1:]):
            assert b["first_slot"] >= a["free_slot"] + 1
    # price only (no energy guard, row X13), slack costs nothing on the archetype's calm day
    loose = plan_day(archetype(), TID, DATE, {"energy_guard": False}, why=False)
    plain = plan_day(archetype(), TID, DATE, {"slack": False, "energy_guard": False}, why=False)
    assert loose["numbers"]["total_rs"] == pytest.approx(plain["numbers"]["total_rs"], rel=1e-9)
    # under the guard it costs a little (no metal may wait to fill the gap slack leaves): never less than without
    tight = plan_day(archetype(), TID, DATE, {"slack": False}, why=False)
    assert day_plan["numbers"]["total_rs"] >= tight["numbers"]["total_rs"] - 1e-6
    assert day_plan["solver"]["energy_guard"]["held"] and tight["solver"]["energy_guard"]["held"]


def test_one_crucible_at_a_time_needs_no_slack():
    assert planning.busy_margin(from_profile(archetype(supply="changeover", supply_kw=None))) == {}
    assert planning.busy_margin(from_profile(archetype(n_furnaces=1))) == {}


def test_event_replans_keep_slack(day_plan):
    """An event re-plan keeps the plan's slack after each heat (the floor's heats run longer than nominal);
    P17's diagnosis: re-plans without it put the day's last heats later than the floor could run them."""
    r = replan(day_plan, "12:00", {"kind": "furnace_down", "furnace": "A", "from": "12:00", "until": "13:00"})
    assert r["solver"]["slack"]
    check(r)


def test_replan_runs_a_heat_into_overtime_rather_than_drop_it():
    """Three extra heats at 21:00 fit only if the last taps after 23:00: the
    re-plan uses the overtime hour (base load billed until the tap) instead of
    dropping a heat. The rules and the evaluator read the same overtime."""
    prof = archetype(mould_max_waiting_t=3.0, mould_cap_factor=2.0)
    p = plan_day(prof, TID, DATE, why=False)
    r = replan(p, "21:00", {"kind": "extra_heats", "n": 3}, profile=prof)
    assert r["day"]["overtime_slots"] == 4 and r["shortfall"] == 0
    assert max(h["tap_slot"] for h in r["heats"]) > 92
    check(r, prof)
    from galai.shop import base_kw_in
    assert r["numbers"]["load_kw"][92] >= base_kw_in(from_profile(prof), WINDOWS["day_07_23"]) - 1e-6   # base runs on
    p_off = dict(p, inputs={**p["inputs"], "overtime_min": 0})
    off = replan(p_off, "21:00", {"kind": "extra_heats", "n": 3}, profile=prof)
    assert off["day"]["overtime_slots"] == 0 and off["shortfall"] >= 1


def test_overtime_is_outside_the_shift_without_it():
    shop, win = from_profile(archetype()), WINDOWS["day_07_23"]
    late = [Heat(0, 90)]                                          # taps at 23:30
    assert [v.code for v in violations(late, shop, win, Day(now=80))][:1] == ["outside_shift"]
    assert "outside_shift" not in [v.code for v in violations(late, shop, win, Day(now=80, overtime_slots=4))]


# ---------------------------------------------------------------- reproducible solves (row 3c)
def test_node_limit_gives_the_same_plan_whatever_the_clock():
    """30% SG iron does not prove in 20 nodes: the plan HiGHS stops with is the
    same every time, because the stop is on work done, not on time."""
    a = planning.plan_day(archetype(grades=SG_MIX), TID, DATE, why=False, node_limit=20)
    b = planning.plan_day(archetype(grades=SG_MIX), TID, DATE, why=False, node_limit=20)
    assert heats_of(a) == heats_of(b) and a["solver"]["mip_gap"] == b["solver"]["mip_gap"]
    assert a["numbers"]["total_rs"] == b["numbers"]["total_rs"]


# ---------------------------------------------------------------- the floor (row 3d)
@pytest.mark.parametrize("key", ["agra_night", "kolhapur_medium"])
def test_a_live_plan_is_never_dearer_than_the_usual_day(key):
    """At a budget far too small to solve (0.05 s; the API on a starved CPU),
    the plan is still no dearer than the usual day and keeps every rule."""
    from galai import fleet
    from galai.tariff import load
    u = fleet.unit(key)
    p = planning.plan_day(u["profile"], load(u["tariff_id"]), None, {}, why=False, month=4, time_limit=0.05)
    assert p["vs_usual"]["saving_rs"] >= -1e-6
    check(p, u["profile"])


def test_a_plan_dearer_than_the_floor_is_replaced(monkeypatch):
    """Belt and braces: if the solver hands back a plan the evaluator prices
    above the usual day, the usual day is returned, unproven, with the reason."""
    shop, win = from_profile(archetype()), WINDOWS["day_07_23"]

    def dear(shop, window, tariff, budget, objective="cost", **kw):   # the greedy plan: Rs 632 dearer than B2 in April
        from galai.milp import priced
        day = kw["day"]
        return priced(greedy(shop, window, day), shop, window, tariff, day,
                      {"demand": "year", "targets": [(None, 15)], "objective": "cost", "month": 4})
    monkeypatch.setattr(planning, "solve_live", dear)
    p = planning.plan_day(archetype(), TID, "2026-04-15", why=False)
    assert p["solver"]["status"] == "kept_usual_day" and not p["solver"]["proven_optimal"]
    assert p["vs_usual"]["saving_rs"] == pytest.approx(0, abs=1e-6)
    check(p)


def _no_plan(*a, **kw):
    raise RuntimeError("scheduler: no plan found in the time limit")


def test_no_plan_at_all_returns_the_better_floor(monkeypatch):
    """The floor is the better of the usual day and the greedy plan on the day's
    objective: in November the greedy plan is Rs 109 cheaper, in April Rs 632 dearer."""
    monkeypatch.setattr(planning, "solve_live", _no_plan)
    nov = planning.plan_day(archetype(), TID, DATE, why=False)
    apr = planning.plan_day(archetype(), TID, "2026-04-15", why=False)
    assert nov["solver"]["status"] == "kept_rule_plan" and apr["solver"]["status"] == "kept_usual_day"
    assert nov["vs_usual"]["saving_rs"] > 0 and apr["vs_usual"]["saving_rs"] == pytest.approx(0, abs=1e-6)
    assert len(nov["heats"]) == len(apr["heats"]) == 15
    check(nov)
    check(apr)


def test_the_floor_ranks_on_the_days_own_objective():
    """A CO2 plan is dearer in rupees than the usual day by design; the floor
    compares kg CO2, so the proven CO2 plan stands."""
    p = plan_day(archetype(), TID, DATE, {"objective": "co2"}, why=False)
    assert p["solver"]["proven_optimal"] and not p["solver"]["status"].startswith("kept_")


def test_the_seed_returned_unchanged_says_so(monkeypatch):
    """If HiGHS stops on its starting plan, unproven, the plan carries the floor's reason, not "Optimal"."""
    def seed_back(shop, window, tariff, budget, objective="cost", **kw):
        from galai.milp import priced
        p = priced(kw["start"], shop, window, tariff, kw["day"],
                   {"demand": "year", "targets": [(None, 15)], "objective": "cost", "month": 4})
        return replace(p, status="Optimal", mip_gap=1.0)
    monkeypatch.setattr(planning, "solve_live", seed_back)
    p = planning.plan_day(archetype(), TID, "2026-04-15", why=False, time_limit=3)
    assert p["solver"]["status"] == "kept_usual_day" and not p["solver"]["proven_optimal"]


def test_the_remainder_matches_started_heats_by_id(day_plan, monkeypatch):
    """A heat logged as starting a slot early is the same heat: the current
    plan's remainder still keeps every rule and is the floor."""
    h = day_plan["heats"][1]
    log = {"kind": "actual", "heats": [
        dict(furnace=x["furnace"], start=x["start_slot"] - (1 if x is h else 0), grade=x["grade"], id=x["id"])
        for x in day_plan["heats"][:2]]}
    monkeypatch.setattr(planning, "solve_live", _no_plan)
    monkeypatch.setattr(planning, "_greedy_floor", lambda *a: [])      # the remainder is the only candidate
    r = planning.replan(day_plan, clock(h["start_slot"] + 1), log)
    assert r["solver"]["status"] == "kept_current_plan" and len(r["heats"]) == 15
    check(r)


def test_a_replan_is_never_dearer_than_the_current_plan(day_plan, monkeypatch):
    """A heat runs 15 min late: the current plan's remainder still keeps every
    rule, so it is the floor. With no plan from the solver the re-plan returns
    it (kept_current_plan); a live re-plan at 0.05 s costs no more than it."""
    first = day_plan["heats"][0]
    late = {"kind": "actual", "heats": [dict(furnace=first["furnace"], start=first["start_slot"] + 1,
                                             grade=first["grade"], id=first["id"])]}
    live = planning.replan(day_plan, "08:00", late, time_limit=0.05)
    check(live)

    monkeypatch.setattr(planning, "solve_live", _no_plan)
    kept = planning.replan(day_plan, "08:00", late)
    check(kept)
    assert kept["solver"]["status"] == "kept_current_plan" and len(kept["heats"]) == 15
    assert live["numbers"]["month_rs"] <= kept["numbers"]["month_rs"] + 1e-6


def test_a_plan_made_ahead_keeps_the_usual_days_pace():
    """planning.PACE_K (docs/PRODUCT.md 7.4): by each hour, a day plan has started at least as many heats as
    the usual day (k = 0), so idle early hours are not lost for good when a furnace goes down later; a
    re-plan and a day with changes are not held to it."""
    p = archetype()
    shop = from_profile(p)
    window = [tuple(w) for w in shop.window]
    pace = planning.pace_of(shop, window, planning.PACE_K)
    assert planning.PACE_K == 0 and pace and planning.pace_of(shop, window, None) == ()
    plan = planning.plan_day(p, TID, why=False, node_limit=20000)
    starts = [h["start_slot"] for h in plan["heats"]]
    for t, need in pace:
        assert sum(1 for s in starts if s < t) >= need, (t, need)
    free = planning.plan_day(p, TID, inputs={"pace_k": None}, why=False, node_limit=20000)
    assert free["numbers"]["total_rs"] <= plan["numbers"]["total_rs"] + 1e-6


def test_a_tap_log_after_a_fast_heat_on_one_furnace_still_re_plans():
    """Kolhapur small (one furnace, 4-slot heats): H3 switched on at 11:15 and tapped at 12:10, 5 min
    early, so the floor started H4 at 12:25, which the tap log rounds down to 12:15. Rebuilt at its
    nominal 4 slots plus recharge, H3 would hold the furnace to 12:30, so the logged heats clash on
    furnace_busy and the re-plan used to be rejected (pilot seed 211, 2027-01-09, at 15:45)."""
    from galai import pilot as P
    from galai.fleet import unit
    u = unit("kolhapur_small")
    plan = P.standing_plan("kolhapur_small", P.GALAI_START)
    log = [{"id": f"H{i + 1}", "furnace": "A", "start": s, "grade": "Grey iron", "hold_min": 0, "cut": None}
           for i, s in enumerate(["08:30", "10:03", "11:15", "12:25", "13:36", "14:47"])]
    new = planning.replan(plan, "15:45", [{"kind": "mould_line_stop", "from": "15:45", "until": "16:30"},
                                          {"kind": "furnace_down", "furnace": "A", "from": "15:45", "until": "16:45"},
                                          {"kind": "actual", "heats": log}],
                          profile=u["profile"], tariff=u["tariff_id"], why=False, node_limit=P.REPLAN_NODE_LIMIT)
    kept = [h["id"] for h in new["heats"] if h["status"] != "planned"]
    assert kept[:6] == [h["id"] for h in log]


def test_a_started_heat_is_clipped_to_the_next_logged_start_and_two_starts_in_a_slot_still_clash():
    """planning._finished_by_next: the clipped heat ends (hold and recharge included) where the next
    logged heat begins, so the rules hold with no rule relaxed; a heat logged in the same slot as
    another on its furnace is a logging error and stays a furnace_busy clash."""
    from galai.fleet import unit
    from galai.shop import Day, Heat, from_profile, window_of
    prof = unit("kolhapur_small")["profile"]
    shop, window = from_profile(prof), [tuple(w) for w in window_of(prof.shifts)]
    k = shop.kinds[0][0]
    a, b = Heat(0, 45, 0, 0), Heat(0, 45 + k.power_slots, 0, 0)          # b starts as a nominally taps
    assert [v.code for v in violations([a, b], shop, window, Day(fixed=(a, b)))] == ["furnace_busy"]
    ran = planning._finished_by_next([a, b], shop)
    assert ran[a].run == k.power_slots - k.recharge_slots and ran[b] == b
    assert shop.kind(ran[a]).kw_slots == k.kw_slots[:ran[a].run]
    assert violations([ran[a], b], shop, window, Day(fixed=(ran[a], b))) == []
    same = [a, Heat(0, 45, 0, 0)]
    assert planning._finished_by_next(same, shop) == {a: a}
    assert "furnace_busy" in [v.code for v in violations(same, shop, window, Day(fixed=tuple(same)))]


def test_an_unclipped_heat_serializes_as_before_and_a_clipped_one_round_trips():
    """shop.heat_row: four fields (furnace, start, grade, wait) unless the heat was clipped, so results,
    plans and the API carry the same rows as before the clip; Heat(*row) reads both."""
    from galai.shop import Heat, heat_row
    assert heat_row(Heat(0, 45, 0, 1)) == [0, 45, 0, 1]
    assert Heat(*heat_row(Heat(1, 50, 0, 0, 3))) == Heat(1, 50, 0, 0, 3)
    assert planning._day_dict(planning.Day(fixed=(Heat(0, 45, 0, 0),)))["fixed"] == [[0, 45, 0, 0]]

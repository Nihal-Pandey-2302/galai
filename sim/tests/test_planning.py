"""Planning modes (docs/PRODUCT.md 3.2, 7.3): daily plan, weekly standing plan,
re-plan from now, heats as a range, "why this time".

Every plan is checked against the shop floor by rules.violations (a second
reading of the rules, independent of the MILP rows) and every number against
the evaluator.
"""

from dataclasses import replace

import pytest

from galai.evaluate import score
from galai.milp import greedy, solve
from galai.planning import LIVE_LIMIT_S, clock, plan_day, plan_for, plan_week, replan, to_slot
from galai.profile import Supply, archetype
from galai.rules import mould_infeasible, violations
from galai.scenarios import SG_MIX, TARIFFS
from galai.shop import WINDOWS, Day, Heat, from_profile
from galai.tariff import SLOTS

MSEDCL = TARIFFS["msedcl"]
TID = "msedcl/ht-ia/2026-04-01"
DATE = "2026-11-11"          # a Wednesday in the Oct-Mar season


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
    assert len(q["heats"]) == 15 and q["shortfall"] == 0


def test_heats_range_with_a_price_on_a_lost_heat():
    # a heat worth Rs 1 to the owner is never worth melting: the plan goes to the minimum
    p = plan_day(archetype(), TID, DATE, {"heats": {"min": 12, "target": 15}, "shortfall_rs_per_heat": 1}, why=False)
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
              no_power=frozenset(d["no_power"]), mould_off=frozenset(d["mould_off"]))
    assert violations(schedule_of(plan, profile), shop, win, day) == []


def test_replan_furnace_down(day_plan):
    now = to_slot("10:20", [(28, 92)], up=True)
    r = replan(day_plan, "10:20", {"kind": "furnace_down", "furnace": "B", "until": "14:00"})
    assert r["solver"]["proven_optimal"] and r["solver"]["seconds"] < LIVE_LIMIT_S + 0.5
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
    # so moulds cannot carry across a 90 min cut: 4 t before it and 11 t after
    # is all the line can make. Two extra heats do not fit; the plan says so.
    r2 = replan(r, "09:30", {"kind": "extra_heats", "n": 2})
    check(r2)
    assert r2["targets"][0]["target"] == 17 and len(r2["heats"]) == 15 and r2["shortfall"] == 2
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


def test_replan_from_the_tap_log(day_plan):
    first = day_plan["heats"][0]
    late = dict(furnace=first["furnace"], start=clock(first["start_slot"] + 1), grade=first["grade"], id=first["id"])
    r = replan(day_plan, "08:00", {"kind": "actual", "heats": [late]})
    check(r)
    h1 = next(h for h in r["heats"] if h["id"] == first["id"])
    assert h1["start_slot"] == first["start_slot"] + 1 and h1["status"] == "running"


def test_replan_is_fast_with_the_seed(day_plan):
    """Spec row 3: re-plan under 3 s with a valid plan (archetype, this laptop)."""
    import time
    t = time.perf_counter()
    r = replan(day_plan, "12:00", {"kind": "furnace_down", "furnace": "A", "from": "13:00", "until": "15:00"})
    assert time.perf_counter() - t < LIVE_LIMIT_S
    assert r["solver"]["proven_optimal"]
    check(r)


def test_replan_past_midnight():
    p = archetype(furnace_t=0.5, good_castings_tpa=600, moulding_shift=("22:00", "06:00"))
    plan = plan_day(p, "tnerc/ht-ia/2025-07-01", "2026-11-11", why=False)
    assert to_slot("02:00", [tuple(w) for w in plan["window"]]) == 8 + SLOTS
    r = replan(plan, "02:00", {"kind": "power_cut", "from": "03:00", "until": "03:30"}, profile=p)
    check(r, p)
    assert all(h["first_slot"] >= 104 for h in r["heats"] if h["status"] == "planned")


def test_hard_case_returns_best_plan_in_time_with_its_gap():
    """30% SG iron takes ~20 s to prove; live, the plan comes back in the limit with its gap shown."""
    p = plan_day(archetype(grades=SG_MIX), TID, DATE, why=False, time_limit=1.0)
    assert p["solver"]["seconds"] < 1.5
    assert not p["solver"]["proven_optimal"] and p["solver"]["mip_gap"] > 0
    check(p, archetype(grades=SG_MIX))


def test_no_plan_in_time_falls_back_to_greedy():
    """A 1,000 kW cap has no HiGHS plan after 0.3 s; the greedy plan comes back, valid, with its gap."""
    prof = archetype(supply_kw=1000)
    p = plan_day(prof, TID, DATE, why=False, time_limit=0.3)
    gap = p["solver"]["mip_gap"]
    assert len(p["heats"]) == 15 and not p["solver"]["proven_optimal"] and (gap is None or 0 < gap < 1)
    check(p, prof)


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
                             "supply", "contract_demand", "moulds"} for m in blocked)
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

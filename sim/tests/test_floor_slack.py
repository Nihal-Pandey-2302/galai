"""The floor's greedy plan keeps the same slack the solver keeps (row X6).

A re-plan (and a plan made ahead) is solved with busy_margin: a heat not yet started keeps its furnace
that many slots past its recharge (planning._solve_core, milp.solve). The floor is the plan the solver's
answer must beat on the evaluator (planning._solve_day). A greedy floor built without that slack is a
plan the solver may not make, so it could beat the solver's proven optimum and be kept in its place,
unproven. The case: the demo's Kolhapur medium day, at 11:15, furnace B down 13:00 to 14:00.
"""
import pytest

from galai import live, planning
from galai import tariff as tariffs
from galai.rules import cold_starts, span

KEY, NOW = "kolhapur_medium", "11:15"
CHANGE = [{"kind": "furnace_down", "furnace": "B", "from": "13:00", "until": "14:00"}]


def _case():
    u = live._unit_file(KEY)
    return live._stored(u["today"]), tariffs.load(u["unit"]["tariff_id"])


def _keeps_margin(schedule, shop, fixed, margin, now=None) -> list[tuple]:
    """Pairs on one furnace where a heat not yet tapped (started or not) is followed sooner than its slack allows."""
    cold = set(cold_starts(schedule, shop))
    bad = []
    for f in {h.furnace for h in schedule}:
        hs = sorted((h for h in schedule if h.furnace == f), key=lambda h: h.start)
        for a, b in zip(hs, hs[1:]):
            done = a in fixed and now is not None and span(a, shop, a in cold)[2] <= now
            mg = 0 if done else margin.get((a.furnace, a.grade), 0)
            if span(b, shop, b in cold)[0] < span(a, shop, a in cold)[3] + mg:
                bad.append((f, a.start, b.start, mg))
    return bad


def test_the_greedy_floor_in_a_replan_keeps_the_solvers_slack(monkeypatch):
    seen = []
    orig = planning._solve_day

    def spy(shop, window, tariff, month, day, targets, inputs, start, time_limit, t_request=None, node_limit=None,
            floors=()):
        seen.append((shop, window, day, inputs, floors))
        return orig(shop, window, tariff, month, day, targets, inputs, start, time_limit, t_request, node_limit, floors)

    monkeypatch.setattr(planning, "_solve_day", spy)
    today, t = _case()
    planning.replan(today, NOW, CHANGE, tariff=t, time_limit=30.0)
    shop, window, day, inputs, floors = seen[0]
    margin = planning.busy_margin(shop, inputs.get("heat_time_p90"))
    assert any(margin.values())
    greedy = [s for s, r in floors if s and r == planning.KEPT["rules"]]
    assert greedy, "the re-plan has a greedy floor"
    fixed = {planning.on_timeline(h, window) for h in day.fixed}
    assert _keeps_margin(greedy[0], shop, fixed, margin, day.now) == []


def test_the_solvers_proven_replan_is_kept_when_the_floor_plays_by_the_same_slack():
    today, t = _case()
    # price only (row X13's guard off): the solver's proven plan with slack is kept, not a floor. When this was
    # measured (the demo day before the guard) the slack optimum was Rs 291.55 above the slack-free greedy plan
    # kept before (151,262.16); on the guarded demo day's morning plan slack costs nothing here, price only or
    # guarded (the same totals with slack off), so the total is pinned as measured on it
    loose = planning.replan({**today, "inputs": {**(today.get("inputs") or {}), "energy_guard": False}}, NOW, CHANGE,
                            tariff=t, time_limit=30.0)
    s = loose["solver"]
    assert s["status"] == "Optimal" and s["proven_optimal"] is True and s["slack"] is True
    assert loose["numbers"]["total_rs"] == pytest.approx(151135.88, abs=0.02)
    # with the guard (the default) the proven plan holds no metal beyond the usual day's: dearer, never more kWh
    out = planning.replan(today, NOW, CHANGE, tariff=t, time_limit=30.0)
    assert out["solver"]["proven_optimal"] is True and out["solver"]["energy_guard"]["held"]
    assert out["numbers"]["total_rs"] >= loose["numbers"]["total_rs"] - 1e-6


def test_a_greedy_plan_made_ahead_keeps_the_end_slack_and_the_margin():
    # end slack is off by default (END_SLACK_SLOTS = 0); a plan made ahead with it set keeps it, as solve() does
    from galai.milp import greedy
    from galai.profile import ShopProfile
    from galai.shop import Day
    prof = ShopProfile.from_dict(live._unit_file(KEY)["unit"]["profile"])
    _p, shop, window = planning._context(prof, {})
    margin = planning.busy_margin(shop)
    day = Day(end_slack_slots=2)
    tl = [planning.on_timeline(h, window) for h in greedy(shop, window, day, margin)]
    assert planning._rule_ok(tl, shop, window, day)
    a, b = window[-1]
    assert all(span(h, shop, False)[2] <= b - 2 for h in tl if a <= h.start < b)
    assert _keeps_margin(tl, shop, set(), margin) == []


def test_slack_never_costs_a_heat_the_slack_free_greedy_plan_melts(monkeypatch):
    # When every plan that keeps the slack (the solver's and the greedy one) melts one heat fewer than the
    # greedy plan without slack, the slack-free plan is kept, as kept_rule_plan_more_heats. Forced here on the
    # demo case by dropping the last heat from both slack plans (on real data the slack greedy usually fits them)
    from dataclasses import replace as dc_replace
    from galai import milp
    orig_core, orig_greedy = planning._solve_core, milp.greedy

    def core(*a, **k):
        p, d, sec = orig_core(*a, **k)
        return dc_replace(p, schedule=sorted(p.schedule, key=lambda h: h.start)[:-1]), d, sec

    def greedy(shop, window, day=None, busy_margin=None):
        g = orig_greedy(shop, window, day, busy_margin)
        return sorted(g, key=lambda h: h.start)[:-1] if g and busy_margin else g

    monkeypatch.setattr(planning, "_solve_core", core)
    monkeypatch.setattr(milp, "greedy", greedy)
    today, t = _case()
    out = planning.replan(today, NOW, CHANGE, tariff=t, time_limit=30.0)
    assert out["solver"]["status"] == "kept_rule_plan_more_heats"
    assert out["solver"]["proven_optimal"] is False
    assert len(out["heats"]) == 15 and out.get("shortfall", 0) == 0


def test_a_cheaper_slack_plan_with_every_heat_is_not_replaced_by_the_slack_free_one():
    # the real case: the slack-free greedy plan is Rs 291.55 cheaper but melts no more heats, so it is not kept
    today, t = _case()
    out = planning.replan(today, NOW, CHANGE, tariff=t, time_limit=30.0)
    assert out["solver"]["status"] == "Optimal" and len(out["heats"]) == 15

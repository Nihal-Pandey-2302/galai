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


def _keeps_margin(schedule, shop, fixed, margin) -> list[tuple]:
    """Pairs on one furnace where a heat not yet started is followed sooner than its slack allows."""
    cold = set(cold_starts(schedule, shop))
    bad = []
    for f in {h.furnace for h in schedule}:
        hs = sorted((h for h in schedule if h.furnace == f), key=lambda h: h.start)
        for a, b in zip(hs, hs[1:]):
            mg = 0 if a in fixed else margin.get((a.furnace, a.grade), 0)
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
    assert _keeps_margin(greedy[0], shop, fixed, margin) == []


def test_the_solvers_proven_replan_is_kept_when_the_floor_plays_by_the_same_slack():
    today, t = _case()
    out = planning.replan(today, NOW, CHANGE, tariff=t, time_limit=30.0)
    s = out["solver"]
    assert s["status"] == "Optimal" and s["proven_optimal"] is True and s["slack"] is True
    # the slack optimum, priced by the evaluator: Rs 291.55 above the slack-free greedy plan that was kept before
    # (that plan's total_rs: 151,262.16), all of it in the energy term (one more holding slot, later evening heats)
    assert out["numbers"]["total_rs"] == pytest.approx(151262.16 + 291.55, abs=0.02)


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

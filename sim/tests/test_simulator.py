"""Stochastic shop simulator (P3, docs/PRODUCT.md 7.3) and the evaluator's
realised-load pricing. An undisturbed simulated day must reproduce the
evaluator's planned day exactly; a disturbed one must still run only what the
shop floor allows."""

import datetime as dt
import math
import random

import pytest

from galai.baselines import as_moulds_come
from galai.evaluate import load_kw, month_bill, score, score_load
from galai.planning import plan_day
from galai.profile import archetype
from galai.rules import mould_infeasible, on_timeline
from galai.scenarios import TARIFFS
from galai.shop import Day, Heat, from_profile, window_of
from galai.simulator import (POLICIES, DayDraw, Disturbances, _Day, _pending_from_plan, _pending_from_schedule,
                             disturbed_days, draw_day, operating_dates, realised_draw, run_day, score_day,
                             standing_plans, summarise, year)
from galai.tariff import SLOTS, bill

MSEDCL = TARIFFS["msedcl"]
P = archetype()
SHOP = from_profile(P)
WIN = [tuple(w) for w in window_of(P.shifts)]
CALM = Disturbances(heat_time=(1.0, 1.0), outages_per_month=(0, 0), trips_per_furnace_day=0,
                    lining_heats=(1e12, 1e12), mould_stops_per_day=0)


def calm_draw():
    return DayDraw([[1.0] * 64 for _ in range(SHOP.n_furnaces)], [], [], [], [])


@pytest.fixture(scope="module")
def plan():
    return plan_day(P, MSEDCL, None, {}, why=False, month=11)


def test_realised_draw():
    h = as_moulds_come(SHOP, WIN)[0]
    k = SHOP.kind(h)
    assert realised_draw(SHOP, h, 1.0, 0.27) == k.kw_slots
    slow = realised_draw(SHOP, h, 1.3, 0.27)
    assert sum(slow) * 0.25 == pytest.approx(k.kwh * (1 + 0.27 * 0.3))
    assert len(slow) > k.power_slots and max(slow) <= k.kw + 1e-9
    fast = realised_draw(SHOP, h, 0.85, 0.27)
    assert max(fast) <= k.kw + 1e-9 and sum(fast) * 0.25 == pytest.approx(k.kwh * (1 - 0.27 * 0.15))


def test_score_load_matches_score():
    b2 = as_moulds_come(SHOP, WIN)
    a = score(b2, SHOP, WIN, MSEDCL, month=11)
    b = score_load(load_kw(b2, SHOP, WIN), SHOP.pf, MSEDCL, SHOP.good_t_day, 11)
    assert b.cost == pytest.approx(a.cost) and b.kwh == pytest.approx(a.kwh) and b.peak_kva == pytest.approx(a.peak_kva)
    assert b.co2 == pytest.approx(a.co2)


def test_calm_day_reproduces_the_evaluator(plan):
    """No disturbance: the usual day is B2 to the rupee, the plan is the plan."""
    b2 = as_moulds_come(SHOP, WIN)
    r = run_day(P, MSEDCL, "usual", calm_draw(), CALM, 11, schedule=b2)
    assert r.tapped == r.target == SHOP.heats and r.cut == 0 and r.late_slots == 0
    assert r.kw == pytest.approx(load_kw(b2, SHOP, WIN))
    from galai.evaluate import kwh_breakdown
    br = kwh_breakdown(b2, SHOP, WIN)
    for c in ("melt", "cold_start", "holding"):
        assert r.kwh_by_cause[c] == pytest.approx(br[c])
    row = score_day(r, P, MSEDCL, 11)
    assert row["energy_rs"] == pytest.approx(score(b2, SHOP, WIN, MSEDCL, month=11).cost)
    for pol in ("plan", "replan"):
        r = run_day(P, MSEDCL, pol, calm_draw(), CALM, 11, plan=plan)
        assert r.replans == 0 and r.tapped == len(plan["heats"])
        assert score_day(r, P, MSEDCL, 11)["energy_rs"] == pytest.approx(plan["numbers"]["energy_rs"])


def test_draws_are_common_and_deterministic():
    a = draw_day(random.Random("x"), SHOP, WIN, Disturbances(), [7.5, 7.5])
    b = draw_day(random.Random("x"), SHOP, WIN, Disturbances(), [7.5, 7.5])
    assert a == b
    assert all(0.85 <= f <= 1.3 for fs in a.factors for f in fs)


def _check_floor(d: _Day):
    """What ran never overlaps on a furnace, never exceeds a supply, never draws in a cut, and every tap
    fits the planner's moulding line (rules.mould_infeasible, an independent reading: the line's pace,
    its catch-up factor, the buffer and the floor space, stopped in a moulding stop or a power cut)."""
    shop = d.shop
    taps = [Heat(r.furnace, r.tap - shop.kinds[r.furnace][r.grade].power_slots, r.grade, 0)
            for r in d.ran if r.cut is None]
    stops = {t for a, b in d.draw.mould_stops for t in range(a, b)}
    day = Day(mould_off=frozenset(stops), no_power=frozenset(d.no_power), overtime_slots=d.last - d.end)
    assert mould_infeasible(taps, shop, d.window, day) is None
    for f in range(shop.n_furnaces):
        rs = sorted((r for r in d.ran if r.furnace == f), key=lambda r: r.first)
        for a, b in zip(rs, rs[1:]):
            assert b.first >= (a.free if a.cut is None else a.cut)
    for t in range(d.o, d.horizon):
        for s, (kind, cap) in enumerate(shop.supplies):
            on = [r for r in d.ran if shop.supply_of[r.furnace] == s and r.kw.get(t, 0) > 0]
            if kind == "shared":
                assert sum(r.kw[t] for r in on) <= cap + 1e-6
        if t in d.no_power:
            assert all(r.kw.get(t, 0) == 0 for r in d.ran)


def _mid_draw(plan, lo: int = 40) -> int:
    """The first slot from 10:00 where a heat is mid-draw both in the plan and on the usual day, so a
    power cut there cuts a running heat under every policy."""
    k = SHOP.kinds[0][0]
    spans = [[(h["start_slot"], h["start_slot"] + k.power_slots) for h in plan["heats"]],
             [(on_timeline(h, WIN).start, on_timeline(h, WIN).start + SHOP.kind(h).power_slots)
              for h in as_moulds_come(SHOP, WIN)]]
    return next(t for t in range(lo, WIN[-1][1]) if all(any(a < t < b for a, b in sp) for sp in spans))


@pytest.mark.parametrize("policy", POLICIES)
def test_outage_cuts_and_remelts(policy, plan):
    s0 = _mid_draw(plan)
    draw = calm_draw()
    draw.outages = [(s0, s0 + 4)]                # one hour, from a slot where a heat is drawing
    heats = (_pending_from_schedule(as_moulds_come(SHOP, WIN), SHOP, WIN) if policy == "usual"
             else _pending_from_plan(plan, P))
    d = _Day(P, SHOP, WIN, MSEDCL, 11, draw, CALM, policy, plan=plan)
    r = d.run(heats)
    _check_floor(d)
    cut = [x for x in d.ran if x.cut is not None]
    assert r.cut == len(cut) >= 1
    assert all(x.cut == s0 and max(x.kw) < s0 for x in cut)
    assert all(r.kw[s % SLOTS] == pytest.approx(0) for s in range(s0, s0 + 4))   # no base load either
    if policy == "replan":
        assert r.replans >= 1
    assert r.tapped >= r.target - 2


def test_disturbed_days_keep_the_floor(plan):
    """A week of real draws under every policy: the floor rules hold on what ran."""
    hpf = [7.5, 7.5]
    for k in range(6):
        draw = draw_day(random.Random(f"floor{k}"), SHOP, WIN, Disturbances(trips_per_furnace_day=0.5,
                                                                          mould_stops_per_day=1), hpf)
        for pol in POLICIES:
            heats = (_pending_from_schedule(as_moulds_come(SHOP, WIN), SHOP, WIN) if pol == "usual"
                     else _pending_from_plan(plan, P))
            d = _Day(P, SHOP, WIN, MSEDCL, 11, draw, Disturbances(), pol, plan=plan)
            r = d.run(heats)
            _check_floor(d)
            assert r.tapped <= r.target + r.cut


def test_disturbed_days_summary():
    dates = [d for m in operating_dates(dt.date(2026, 10, 1), 2, 25) for d in m][:30]
    plans = standing_plans(P, MSEDCL, [d.month for d in dates])
    rows = disturbed_days(P, MSEDCL, dates, plans, seed=3)
    s = summarise(rows, P, MSEDCL)
    assert s["days"] == 30 and s["months"] == 2
    u, rp = s["policies"]["usual"], s["policies"]["replan"]
    assert u["energy_rs_t_saving_pct"]["mean"] == 0
    assert rp["energy_rs_t_saving_pct"]["mean"] > 0          # the plan still saves on disturbed days
    assert rp["replans_per_day"] > 0


def test_operating_dates():
    cal = operating_dates(dt.date(2026, 4, 1), 12, 25)
    assert len(cal) == 12 and all(len(m) == 25 for m in cal if m[0].month != 2)
    assert len(cal[10]) == 24                       # February 2027 has 24 days that are not Sundays
    assert all(d.weekday() != 6 for m in cal for d in m)


def test_month_bill_reconciles_with_tariff_bill():
    """A month of identical B2 days billed through month_bill = tariff.bill on the same units."""
    b2 = as_moulds_come(SHOP, WIN)
    kw = load_kw(b2, SHOP, WIN)
    rec, basis = month_bill(MSEDCL, "2026-11", [kw] * 25, SHOP.pf, P.contract_demand_kva, tonnage=200)
    from galai.tariff import zones
    z = zones(MSEDCL, 11)
    units = {}
    for zz, k in zip(z, kw):
        units[zz] = units.get(zz, 0) + 25 * k * 0.25 / SHOP.pf
    md = max(k for zz, k in zip(z, kw) if zz != "A") / SHOP.pf
    # a monthly bill is in whole kVA, half up, as MSEDCL prints it (75% x 1,650 = 1,237.5 -> 1,238)
    assert rec["billing_demand_kva"] == math.floor(max(md, 0.75 * P.contract_demand_kva) + 0.5)
    ref = bill(MSEDCL, 11, units, sum(kw) * 0.25 * 25, rec["billing_demand_kva"],
               contract_demand_kva=P.contract_demand_kva, hours=24 * 30)
    assert rec["charges"]["total"] == pytest.approx(ref["total"])
    for key in ("month", "tariff_id", "kwh", "kvah", "zone_units", "billing_demand_kva", "contract_demand_kva"):
        assert rec[key] is not None
    assert rec["synthetic"] is True and rec["operating_days"] == 25


def test_year_of_bills():
    y = year(P, MSEDCL, start="2025-04", seed=2, standby_kw=20)
    assert len(y["bills"]) == 12
    assert len(y["series"]["kwh"]) == 365 * SLOTS
    t = sum(b["tonnage"] for b in y["bills"])
    assert 0.85 * 2880 < t < 1.1 * 2880
    tr = y["truth"]
    # 600 / 0.65 = 923 per tonne dispatched, plus ~2% from slow heats (elasticity) and a little from
    # heats cut short whose metal never became castings
    assert 923 < tr["melt_kwh_per_good_t"] < 923 * 1.04
    assert tr["melt_kwh_per_good_t"] < tr["furnace_kwh_per_good_t"] < 1.15 * tr["melt_kwh_per_good_t"]
    assert all(math.isclose(sum(m["pattern"].values()), 1.0) for m in tr["months"])
    # a day off (a Sunday) is billed for the standby load only
    sunday = 5 * SLOTS                               # 2025-04-06
    assert sorted(y["series"]["kwh"][sunday:sunday + SLOTS])[48] == pytest.approx(20 * 0.25, rel=0.05)
    # the ratchet history runs through the year
    assert all(b["billing_demand_kva"] >= 0.75 * P.contract_demand_kva - 1e-6 for b in y["bills"])


# ---------------------------------------------------------------- the month so far (row 3b)
def test_every_replan_is_told_the_month_so_far(plan, monkeypatch):
    from galai import simulator
    from galai.evaluate import counted_md_kva
    seen = []
    real = simulator.replan

    def spy(*a, **kw):
        seen.append(kw["md_so_far_kva"])
        return real(*a, **kw)
    monkeypatch.setattr(simulator, "replan", spy)
    stop = DayDraw([[1.0] * 64 for _ in range(SHOP.n_furnaces)], [], [], [], [(50, 52)])
    run_day(P, MSEDCL, "replan", stop, CALM, 11, plan=plan, md_before_kva=1500.0)
    assert seen and all(v == 1500.0 for v in seen)          # higher than today's load so far
    seen.clear()
    res = run_day(P, MSEDCL, "replan", stop, CALM, 11, plan=plan)
    assert seen and 0 < seen[0] <= counted_md_kva(MSEDCL, res.kw, P.pf, 11) + 1e-9


def test_disturbed_days_carry_each_policys_month_md(plan, monkeypatch):
    from galai import simulator
    from galai.evaluate import counted_md_kva
    calls = []
    real = simulator.run_day

    def spy(*a, **kw):
        r = real(*a, **kw)
        calls.append((a[2], kw.get("md_before_kva"), counted_md_kva(MSEDCL, r.kw, P.pf, a[5])))
        return r
    monkeypatch.setattr(simulator, "run_day", spy)
    dates = [dt.date(2026, 11, 2), dt.date(2026, 11, 3), dt.date(2026, 12, 1)]
    disturbed_days(P, MSEDCL, dates, {11: plan, 12: plan}, dist=CALM)
    by_pol = {pol: [c for c in calls if c[0] == pol] for pol in POLICIES}
    for pol, cs in by_pol.items():
        assert cs[0][1] is None and cs[1][1] == pytest.approx(cs[0][2]) and cs[2][1] is None, pol


def test_guard_holds_the_month_not_the_planned_peak(plan):
    """The guard's level is the highest of the planned peak, the month's MD so far and the floor."""
    from galai.evaluate import demand_floor_kva
    d = _Day(P, SHOP, WIN, MSEDCL, 11, calm_draw(), CALM, "usual", md_before_kva=1500.0)
    d.guard_kw = 900.0
    assert d._guard_level(40) == pytest.approx(1500.0 * SHOP.pf)
    d = _Day(P, SHOP, WIN, MSEDCL, 11, calm_draw(), CALM, "usual")
    d.guard_kw = 900.0
    assert d._guard_level(40) == pytest.approx(demand_floor_kva(MSEDCL, SHOP.contract_demand_kva) * SHOP.pf)


def test_galai_guard_keeps_the_contract_demand_headroom(plan):
    """Galai's guard holds a late heat below the contract demand less its headroom in every slot, unless
    waiting would stop it tapping in time (throughput first); the usual day keeps no headroom."""
    hpf = [7.5, 7.5]
    for k in range(4):
        draw = draw_day(random.Random(f"cd{k}"), SHOP, WIN, Disturbances(trips_per_furnace_day=0.5,
                                                                       mould_stops_per_day=1), hpf)
        d = _Day(P, SHOP, WIN, MSEDCL, 11, draw, Disturbances(), "replan", plan=plan, node_limit=100)
        d.run(_pending_from_plan(plan, P), guard_kw=max(plan["numbers"]["load_kw"]))
        assert d.cd_kw == pytest.approx(SHOP.cd_cap_kva * SHOP.pf)
        for x in range(d.o, d.horizon):
            if d._running_kw(x) > d.cd_kw + 1e-6:
                assert any(x in r.kw and r.tap + 2 > d.last for r in d.ran)
    u = _Day(P, SHOP, WIN, MSEDCL, 11, calm_draw(), CALM, "usual")
    u.run(_pending_from_schedule(as_moulds_come(SHOP, WIN), SHOP, WIN), guard_kw=900.0)
    assert u.cd_kw is None


def test_replan_tops_up_on_a_furnace_that_is_up(plan, monkeypatch):
    """A heat the re-plan could not fit is melted late on a furnace that is up: never on one relined
    or tripped at that moment, where it could not start and would be lost (the static policies move
    such a heat to another furnace)."""
    draw = calm_draw()
    draw.reline = [(1, 2)]                       # furnace B relined after its second tap, freed before A: A alone after
    d = _Day(P, SHOP, WIN, MSEDCL, 11, draw, CALM, "replan", plan=plan, node_limit=100)
    tops = []
    orig = _Day._replan

    def spy(self, t, changes):
        before = {p.id for p in self.pending}
        orig(self, t, changes)
        tops.extend((t, p) for p in self.pending if p.remelt and p.id not in before)
    monkeypatch.setattr(_Day, "_replan", spy)
    r = d.run(_pending_from_plan(plan, P))
    assert tops, "the day should leave heats the re-plan cannot fit"
    assert all(t not in d.off[p.furnace] for t, p in tops)
    relined = min(d.off[1])
    assert not any(x.furnace == 1 and x.first >= relined for x in d.ran)
    assert any(p.furnace == 0 for _t, p in tops)                # they go to the furnace that is up
    assert r.tapped <= r.target                            # the rest are counted short (target - tapped)


def _usual_taps(dist, stops):
    """The usual day's heats as they tapped, (furnace, tap slot), with these moulding stops and no other upset."""
    d = _Day(P, SHOP, WIN, MSEDCL, 11, DayDraw([[1.0] * 64 for _ in range(SHOP.n_furnaces)], [], [], [], stops),
             dist, "usual")
    d.run(_pending_from_schedule(as_moulds_come(SHOP, WIN), SHOP, WIN))
    return sorted((r.furnace, r.first, r.tap) for r in d.ran)


def test_the_two_moulding_stop_rules_move_what_they_say():
    """push_all moves every heat due to pour from the stop on by its length; catch_up moves none by rule: the
    floor's moulding line decides, so heats pour from the moulds already waiting, then catch up no faster than
    the line makes moulds (Disturbances.usual_on_mould_stop)."""
    from dataclasses import replace

    from galai.simulator import mould_stop_shift
    assert [mould_stop_shift("push_all", p, 50, 54) for p in (49, 50, 52, 60)] == [0, 4, 4, 4]
    assert [mould_stop_shift("catch_up", p, 50, 54) for p in (49, 50, 52, 54, 60)] == [0, 0, 0, 0, 0]
    calm, at, until = _usual_taps(CALM, []), 52, 60
    push = _usual_taps(replace(CALM, usual_on_mould_stop="push_all"), [(at, until)])
    catch = _usual_taps(replace(CALM, usual_on_mould_stop="catch_up"), [(at, until)])
    started = {(f, s) for f, s, _t in calm if s < at}         # melting when the stop came: they start as planned
    assert all(started <= {(f, s) for f, s, _t in hs} for hs in (catch, push))
    later = lambda hs: sorted(t for _f, s, t in hs if s >= at)
    # no heat taps earlier than planned; a stop of 2 h delays some, and catch-up leaves fewer short than push_all
    assert all(a >= b for a, b in zip(later(catch), later(calm)))
    assert later(catch) != later(calm)[:len(later(catch))]
    assert len(push) <= len(catch) <= len(calm)
    assert all(t >= until for f, s, t in push if s >= at)


def test_a_floor_that_does_not_re_plan_catches_up_no_faster_than_the_line():
    """After a moulding stop the floor's taps still fit the planner's moulding line: at most
    mould_cap_factor x its pace, fresh moulds, the floor space (rules.mould_infeasible)."""
    from dataclasses import replace
    for rule in ("catch_up", "push_all"):
        d = _Day(P, SHOP, WIN, MSEDCL, 11, DayDraw([[1.0] * 64 for _ in range(SHOP.n_furnaces)], [], [], [],
                                                   [(52, 60)]), replace(CALM, usual_on_mould_stop=rule), "usual")
        d.run(_pending_from_schedule(as_moulds_come(SHOP, WIN), SHOP, WIN))
        _check_floor(d)
        # only a heat already melting when the line stopped holds its metal for moulds; the rest wait to start
        assert all(r.first < 52 for r in d.ran if r.mould_wait)


def test_a_day_run_as_written_is_never_held_up_by_the_line(plan):
    """With nothing disturbed, the floor's line has every heat's moulds on time in every arm."""
    for heats in (_pending_from_schedule(as_moulds_come(SHOP, WIN), SHOP, WIN), _pending_from_plan(plan, P)):
        d = _Day(P, SHOP, WIN, MSEDCL, 11, calm_draw(), CALM, "plan", plan=plan)
        d.run(list(heats))
        assert sorted((r.furnace, r.first) for r in d.ran) == sorted((h.furnace, h.first) for h in heats)
        assert d.result.mould_wait_slots == 0 and d.line.scrapped == 0


def test_the_default_moulding_stop_rule_is_catch_up_and_is_serialised():
    assert Disturbances().usual_on_mould_stop == "catch_up"
    assert Disturbances().to_dict()["usual_on_mould_stop"] == "catch_up"
    assert Disturbances(usual_on_mould_stop="push_all").to_dict()["usual_on_mould_stop"] == "push_all"
    with pytest.raises(ValueError):
        Disturbances(usual_on_mould_stop="wait")

"""The generalised model: one test per constraint (docs/PRODUCT.md 7.2).

Plans are checked against the shop floor from the schedule alone, using the
evaluator's rules (cold start, holding, taps), so the solver is not trusted to
grade itself.
"""

import json
from dataclasses import replace

import pytest

from galai import params
from galai.baselines import as_moulds_come
from galai.evaluate import annualise, cold_starts, kwh_breakdown, score
from galai.milp import solve
from galai.profile import Furnace, Grade, ShopProfile, Supply, archetype
from galai.scenarios import TARIFFS
from galai.shop import SLOT_H, SLOTS, WINDOWS, Day, from_profile, window_of

MSEDCL = TARIFFS["msedcl"]


def expand(schedule, shop):
    """Per heat: (heat, first busy slot, kW per slot from there, tap instant, furnace free again).
    Follows the evaluator: a cold heat re-heats the lining just before its start."""
    cold = set(cold_starts(schedule, shop))
    out = []
    for h in schedule:
        k = shop.kind(h)
        pre = k.cold_pre_kw if h in cold else ()
        kw = list(pre) + list(k.kw_slots) + [k.hold_kw] * h.hold
        tap = h.start + k.power_slots + h.hold
        out.append((h, h.start - len(pre), kw, tap, tap + k.recharge_slots))
    return out


def unwrap(schedule, window):
    """Starts as absolute slots on the window's own timeline (a night shift runs past 96)."""
    o = window[0][0]
    return [h._replace(start=h.start if h.start >= o else h.start + SLOTS) for h in schedule]


def small(**kw) -> ShopProfile:
    """A quick test shop: 2 x 0.5 t at 350 kW on a shared supply, 7 heats in a 10 h shift across the 17:00 peak edge."""
    p = archetype(furnace_t=0.5, good_castings_tpa=600, moulding_shift=("11:00", "21:00"))
    return replace(p, **kw)


# ---------------------------------------------------------------- profile
def test_profile_round_trips_through_json():
    p = archetype(grades=(("Grey iron", 0.7, 1.0, True), ("SG iron", 0.3, 1.1, False)))
    assert ShopProfile.from_dict(json.loads(json.dumps(p.to_dict()))) == p


def test_archetype_follows_the_research_sheet():
    shop = from_profile(archetype())
    assert shop.heats == 15                                   # 2,880 t/yr / 0.65 yield / 300 d = 14.8 t liquid
    assert sum(shop.melt_t) == pytest.approx(2880 / 0.65 / 300)
    assert shop.base_kw == pytest.approx(230 * 9.6 / 16)      # 138 kW over the 16 h shift
    k = shop.kinds[0][0]
    assert k.kw_slots == pytest.approx((700, 700, 700, 300))  # 600 kWh at 700 kW: 51 min
    assert k.cold_pre_kw == pytest.approx((480,))            # +20% energy (120 kWh) and one slot, re-heating the lining first
    # holding: 4.5% of rating (31.5 kW) plus the open bath's radiation, no lid (params.open_bath_kw: 56.5 kW at 1 t)
    assert k.hold_kw == pytest.approx(31.5 + 56.54, abs=0.01) and k.max_hold == 2
    assert shop.contract_demand_kva == 1650
    assert shop.melt_utilisation() == pytest.approx(15 * 600 / (1400 * 16))
    w = WINDOWS["day_07_23"]
    sec = score(as_moulds_come(shop, w), shop, w, MSEDCL).kwh_t
    assert 1100 <= sec <= 1200                                # SEC 1,000-1,200 kWh/t good [SAM_KOL p.19]


# ---------------------------------------------------------------- shifts
@pytest.mark.parametrize("shifts, window", [
    ((("22:00", "06:00"),), [(88, 120)]),
    ((("07:00", "15:00"), ("15:00", "23:00")), [(28, 92)]),
    ((("00:00", "06:00"), ("22:00", "24:00")), [(88, 120)]),
    ((("06:00", "14:00"), ("22:00", "06:00")), [(88, 152)]),
    ((("06:00", "12:00"), ("14:00", "20:00")), [(24, 48), (56, 80)]),
])
def test_shifts_merge_and_wrap(shifts, window):
    assert window_of(shifts) == window


def test_night_shift_past_midnight():
    p = small(shifts=(("22:00", "06:00"),))
    shop, win = from_profile(p), window_of(p.shifts)
    plan = solve(shop, win, TARIFFS["tnerc"])
    assert len(plan.schedule) == shop.heats
    for _h, first, _kw, tap, _end in expand(unwrap(plan.schedule, win), shop):
        assert 88 <= first and tap <= 120


def test_split_shift_heats_stay_inside_one_segment():
    p = small(shifts=(("10:00", "14:00"), ("15:00", "19:00")))
    shop, win = from_profile(p), window_of(p.shifts)
    plan = solve(shop, win, MSEDCL)
    for _h, first, _kw, tap, _end in expand(plan.schedule, shop):
        assert any(a <= first and tap <= b for a, b in win)


# ---------------------------------------------------------------- supply and demand
@pytest.fixture(scope="module")
def archetype_plan():
    shop, win = from_profile(archetype()), WINDOWS["day_07_23"]
    return shop, win, solve(shop, win, MSEDCL)


def test_shared_supply_and_contract_demand(archetype_plan):
    shop, win, plan = archetype_plan
    sc = score(plan.schedule, shop, win, MSEDCL)
    assert sc.peak_kva <= shop.contract_demand_kva + 1e-6
    furnace_kw = [kw - (shop.base_kw if s in range(28, 92) else 0) for s, kw in enumerate(sc.load_kw)]
    assert max(furnace_kw) <= 1400 + 1e-6


def test_shared_supply_cap_binds():
    p = small(supplies=(Supply("S1", "shared", 400),))
    shop, win = from_profile(p), window_of(p.shifts)
    plan = solve(shop, win, MSEDCL)
    kw = [0.0] * SLOTS
    for _h, first, load, _tap, _end in expand(plan.schedule, shop):
        for i, v in enumerate(load):
            kw[(first + i) % SLOTS] += v
    assert max(kw) <= 400 + 1e-6


def test_changeover_feeds_one_crucible_at_a_time():
    p = small(supplies=(Supply("S1", "changeover"),))
    shop, win = from_profile(p), window_of(p.shifts)
    plan = solve(shop, win, MSEDCL)
    use = [0] * SLOTS
    for _h, first, load, _tap, _end in expand(plan.schedule, shop):
        for i in range(len(load)):
            use[(first + i) % SLOTS] += 1
    assert max(use) == 1


def test_contract_demand_binds():
    p = small(contract_demand_kva=520)              # base ~46 kW: one 350 kW draw fits, two do not
    shop, win = from_profile(p), window_of(p.shifts)
    plan = solve(shop, win, MSEDCL)
    assert score(plan.schedule, shop, win, MSEDCL).peak_kva <= 520 + 1e-6


def test_contract_demand_too_small_is_reported():
    with pytest.raises(RuntimeError, match="contract demand"):
        p = small(contract_demand_kva=300)
        solve(from_profile(p), window_of(p.shifts), MSEDCL)


def test_objective_equals_evaluated_energy_and_demand(archetype_plan):
    """The solver's own number is never reported, but it must price the plan as the evaluator does
    (less the base load's energy, a constant it leaves out)."""
    shop, win, plan = archetype_plan
    sc = score(plan.schedule, shop, win, MSEDCL)
    demand_day = annualise(sc, shop, MSEDCL)["annual_demand_cost_lakh"] * 1e5 / shop.operating_days
    base_only = score([], shop, win, MSEDCL).cost
    assert plan.objective == pytest.approx(sc.cost - base_only + demand_day, rel=1e-6)


# ---------------------------------------------------------------- furnaces and grades
def test_unequal_furnaces():
    p = small(furnaces=(Furnace("A", 1.0, 700, supply="S1"), Furnace("B", 0.5, 350, supply="S1")))
    shop, win = from_profile(p), window_of(p.shifts)
    assert shop.kinds[0][0].kwh == pytest.approx(600) and shop.kinds[1][0].kwh == pytest.approx(300)
    plan = solve(shop, win, MSEDCL)
    assert sum(shop.kind(h).t for h in plan.schedule) >= sum(shop.melt_t) - 1e-6
    assert score(plan.schedule, shop, win, MSEDCL).kwh == pytest.approx(
        sum(kwh_breakdown(plan.schedule, shop, win).values()))


def test_grades_meet_tonnes_and_sg_pours_at_once():
    p = small(grades=(Grade("Grey iron", 0.5, 600), Grade("SG iron", 0.5, 665, can_hold=False)))
    shop, win = from_profile(p), window_of(p.shifts)
    assert shop.kinds[0][1].max_hold == 0 and shop.kinds[0][0].max_hold == 2
    plan = solve(shop, win, MSEDCL)
    for g in (0, 1):
        assert sum(shop.kind(h).t for h in plan.schedule if h.grade == g) >= shop.melt_t[g] - 1e-6
    assert all(h.hold == 0 for h in plan.schedule if h.grade == 1)


def test_superheat_adds_draw_time():
    base = from_profile(small()).kinds[0][0]
    hot = from_profile(small(grades=(Grade("Hot", 1.0, 600, superheat_min=20),))).kinds[0][0]
    assert hot.power_slots == base.power_slots + 1
    assert sum(hot.kw_slots) == pytest.approx(sum(base.kw_slots))   # same energy, spread longer


# ---------------------------------------------------------------- holding, cold start, moulds
def test_holding_is_bounded_and_counted(archetype_plan):
    shop, win, plan = archetype_plan
    assert all(0 <= h.hold <= shop.kind(h).max_hold for h in plan.schedule)
    br = kwh_breakdown(plan.schedule, shop, win)
    assert br["holding"] == pytest.approx(sum(h.hold * shop.kind(h).hold_kw for h in plan.schedule) * SLOT_H)


def test_holding_never_costs_more_than_no_holding():
    p = small()
    with_hold = solve(from_profile(p), window_of(p.shifts), MSEDCL).objective
    without = solve(from_profile(replace(p, max_hold_min=0)), window_of(p.shifts), MSEDCL).objective
    assert with_hold <= without + 1e-6


def test_cold_start_takes_more_energy_and_time(archetype_plan):
    shop, win, plan = archetype_plan
    cold = cold_starts(plan.schedule, shop)
    firsts = {min((h for h in plan.schedule if h.furnace == f), key=lambda h: h.start) for f in (0, 1)}
    assert firsts <= set(cold)                           # the day's first heat on each furnace is cold
    br = kwh_breakdown(plan.schedule, shop, win)
    assert br["cold_start"] == pytest.approx(0.2 * 600 * len(cold))
    # no heat (or its lining re-heat) starts before the previous one on its furnace is tapped and recharged
    for f in (0, 1):
        mine = sorted((e for e in expand(plan.schedule, shop) if e[0].furnace == f), key=lambda e: e[1])
        assert all(b[1] >= a[4] for a, b in zip(mine, mine[1:]))
        assert mine[0][1] >= win[0][0]                   # the first re-heat is inside the shift


def test_moulds_ready_fresh_and_within_floor_space(archetype_plan):
    shop, win, plan = archetype_plan
    o, L = win[0][0], win[0][1] - win[0][0]
    poured = [0.0] * (L + 1)
    for h, _first, _kw, tap, _end in expand(plan.schedule, shop):
        for t in range(tap - o, L + 1):
            poured[t] += shop.kind(h).t
    made = [sum(plan.moulds[:t]) for t in range(L + 1)]
    buf = shop.mould_buffer_slots
    for t in range(L + 1):
        assert poured[t] <= made[t] + 1e-6                             # every tap has moulds
        assert t < buf or poured[t] >= made[t - buf] - 1e-6            # no mould waits past the buffer
        assert made[t] - poured[t] <= shop.mould_max_waiting_t + 1e-6  # the floor holds so many


def test_throughput_preserved(archetype_plan):
    shop, _win, plan = archetype_plan
    assert len(plan.schedule) == shop.heats
    assert sum(shop.kind(h).t for h in plan.schedule) >= sum(shop.melt_t) - 1e-6


def test_scheduling_kwh_effect_is_explicit(archetype_plan):
    """Scheduling moves kWh only through cold starts and holding; melt and base energy are fixed."""
    shop, win, plan = archetype_plan
    b2 = as_moulds_come(shop, win)
    a, b = kwh_breakdown(plan.schedule, shop, win), kwh_breakdown(b2, shop, win)
    assert a["melt"] == pytest.approx(b["melt"]) and a["base"] == pytest.approx(b["base"])
    d_kwh = score(plan.schedule, shop, win, MSEDCL).kwh - score(b2, shop, win, MSEDCL).kwh
    assert d_kwh == pytest.approx((a["cold_start"] - b["cold_start"]) + (a["holding"] - b["holding"]))


def test_ecm_capex_scales_with_supply_kw():
    shop = from_profile(archetype(), ecm=("Thyristor -> IGBT induction furnace",))
    assert shop.ecm_capex_lakh == pytest.approx(105)             # 1,400 kW x Rs 7.5 lakh / 100 kW
    assert from_profile(archetype(supply="changeover", supply_kw=None),
                        ecm=("Thyristor -> IGBT induction furnace",)).ecm_capex_lakh == pytest.approx(52.5)
    assert params.ECM[0]["name"] == "Thyristor -> IGBT induction furnace"


def test_holding_kw_depends_on_the_lid():
    """Lidded: holding_frac of rating. Open: plus the bath's radiation (Stefan-Boltzmann, params.OPEN_BATH),
    about 53 kW at 1 t on OTTO JUNKER's 15 t lid-open figure (+325 kW) scaled by bath area. Planner and
    evaluator read the same HeatKind, so a held slot costs both the same."""
    from galai import params
    from galai.milp import objective_value, solve
    from galai.profile import with_ecm
    p = archetype()
    open_ = from_profile(p).kinds[0][0]
    lidded = from_profile(with_ecm(p, ("Furnace lid mechanism",))[0]).kinds[0][0]
    assert lidded.hold_kw == pytest.approx(0.045 * 700)
    assert open_.hold_kw - lidded.hold_kw == pytest.approx(params.open_bath_kw(1.0))
    assert 50 < params.open_bath_kw(1.0) < 60 and params.open_bath_kw(15) == pytest.approx(325, rel=0.1)
    assert params.open_bath_kw(1.0, 0.3) < params.open_bath_kw(1.0) < params.open_bath_kw(1.0, 0.5)
    hot = from_profile(archetype(open_bath_emissivity=0.5)).kinds[0][0]
    assert hot.hold_kw == pytest.approx(31.5 + params.open_bath_kw(1.0, 0.5))
    assert "open_bath_emissivity" not in p.to_dict()            # default profiles serialise as before
    # a plan that holds is priced the same by the planner and the evaluator
    shop = from_profile(p)
    w = WINDOWS["day_07_23"]
    plan = solve(shop, w, MSEDCL, time_limit=120)
    terms = {"demand": "year", "targets": [(None, shop.heats)], "objective": "cost", "month": None}
    assert objective_value(plan.schedule, shop, w, MSEDCL, Day(), terms) == pytest.approx(plan.objective, rel=1e-6)


def test_grid_co2_is_cea_v22_and_the_hourly_curve_keeps_its_level():
    """CEA v22.0 (Aug 2026), Table S p.6, FY2025-26: weighted average 0.675, simple OM 0.963 tCO2/MWh. Every
    tCO2 figure is grid kWh times this factor; the hourly curve is only a shape, rescaled to the same mean."""
    from galai.evaluate import FLAT_CI, hourly_ci
    c = params.CEA
    assert (c["weighted_avg_tco2_mwh"], c["operating_margin"], c["version"]) == (0.675, 0.963, "22.0")
    assert c["source"] in params.SOURCES and "Table S p.6" in params.SOURCES[c["source"]]
    assert FLAT_CI == c["weighted_avg_tco2_mwh"]
    ci = hourly_ci()
    demand = [None] * len(ci)
    anchors = params.HOURLY_ANCHORS
    hours = sorted(anchors)
    for i in range(len(ci)):
        t = i * SLOT_H
        a, b = next((a, b) for a, b in zip(hours, hours[1:]) if a <= t <= b)
        demand[i] = anchors[a][0] + (anchors[b][0] - anchors[a][0]) * (t - a) / (b - a)
    assert sum(x * d for x, d in zip(ci, demand)) / sum(demand) == pytest.approx(c["weighted_avg_tco2_mwh"])

"""Calibration recovery test, monthly savings check and the bill-to-plan timing (row 4).

Synthetic bills come from known profiles (tests/billsynth.py): days of the
shop's usual pattern, 1% noise on each zone's kWh. The fit never sees the
truth: its hint is the cluster archetype (600 kWh/t liquid, yield 0.65, base
230 kWh/t, no standby load) while each true shop melts at 640 kWh/t, yield
0.62, base 260 kWh/t, with 0-25 kW of standby load.

Declared tolerance (docs/PRODUCT.md 7.6), over 5 shops x 5 noise draws:
    one bill:            warm melt kWh per good t within 4%, base load within 8%
    three bills, tonnage spread 15-30%:
                         melt kWh/t within 7%, base load within 12%
    every case:          standby load within 1 kW, melt share per ToD zone within 2 points,
                         and the reported ranges hold the truth in at least 4 of 5 draws
                         (a 10-draw sweep: every case).
With the default 5% tolerance on reported tonnage, the monthly totals cannot
separate base load from melt by themselves; the zone structure and the
cluster prior carry the point values, and the ranges are wide (see calibrate.py).
"""

import sys
import time
from dataclasses import replace
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from billsynth import synth_bill  # noqa: E402

from galai import tariff as tariffs  # noqa: E402
from galai.baselines import back_to_back, block_slots  # noqa: E402
from galai.bill import read_bill  # noqa: E402
from galai.calibrate import bill_to_plan, calibrate, savings  # noqa: E402
from galai.milp import solve  # noqa: E402
from galai.profile import archetype  # noqa: E402

TID = "msedcl/ht-ia/2026-04-01"
TRUE = dict(melt_kwh_per_t_liquid=640, casting_yield=0.62, base_kwh_per_good_t=260)
NIGHT = (("12:00", "20:00"), ("22:00", "06:00"))
FIXTURE = Path(__file__).parent / "fixtures" / "bills" / "msedcl_ht-ia_2025-12.pdf"


def late(shop, window):
    """A shop that melts everything back to back at the end of the shift (not the hint's pattern)."""
    return back_to_back(shop, window[0][1] - block_slots(shop) - 4)


# name: (true profile, owner's hint, standby kW, usual day, tonnage factors for 3 bills)
SHOPS = {
    "archetype": (archetype(**TRUE), archetype(), 20.0, None, (0.85, 1.0, 1.15)),
    "changeover": (archetype(supply="changeover", supply_kw=None, **TRUE),
                   archetype(supply="changeover", supply_kw=None), 0.0, None, (0.75, 0.85, 0.95)),
    "high_utilisation": (archetype(furnace_kw_per_t=400, supply_kw=None, **TRUE),
                         archetype(furnace_kw_per_t=400, supply_kw=None), 15.0, None, (0.75, 0.82, 0.9)),
    "melts_late": (archetype(**TRUE), archetype(), 10.0, late, (0.85, 1.0, 1.15)),
    "night_shifts": (replace(archetype(**TRUE), shifts=NIGHT), replace(archetype(), shifts=NIGHT), 25.0, None,
                     (0.85, 1.0, 1.15)),
}
SEEDS = range(5)
TOL = {1: {"K": 0.04, "b": 0.08}, 3: {"K": 0.07, "b": 0.12}}


def _bills(name, factors, seed):
    true, _hint, standby, usual, _f = SHOPS[name]
    true = replace(true, off_shift_kw=standby)
    out = [synth_bill(true, TID, f"2026-{7 + k:02d}", true.good_t_month * f, noise=0.01, seed=seed,
                      schedule_fn=usual) for k, f in enumerate(factors)]
    return true, [b for b, _ in out], [t for _, t in out]


def _recover(name, factors):
    _true, hint, standby, _u, _f = SHOPS[name]
    errs = []
    for seed in SEEDS:
        true, bills, truths = _bills(name, factors, seed)
        good = sum(t["good_t"] for t in truths)
        K = sum(t["melt_kwh_per_good_t"] * t["good_t"] for t in truths) / good
        melt: dict[str, float] = {}
        for t in truths:
            for z, v in t["melt_kwh_zone"].items():
                melt[z] = melt.get(z, 0.0) + v
        share = {z: v / sum(melt.values()) for z, v in melt.items()}
        c = calibrate(hint, bills)
        f = c["fitted"]
        inside = lambda q, v: f[q]["low"] - 1e-6 <= v <= f[q]["high"] + 1e-6
        errs.append({
            "K": abs(f["melt_kwh_per_good_t"]["value"] / K - 1),
            "b": abs(f["base_kw"]["value"] / true.base_load_kw - 1),
            "b0": abs(f["off_shift_kw"]["value"] - standby),
            "pattern": max(abs(c["pattern"][z]["value"] - share[z]) for z in share),
            "covered": inside("melt_kwh_per_good_t", K) and inside("base_kw", true.base_load_kw)
                       and inside("off_shift_kw", standby)
                       and all(c["pattern"][z]["low"] - 1e-6 <= share[z] <= c["pattern"][z]["high"] + 1e-6
                               for z in share),
            "seconds": c["seconds"],
        })
    return errs


@pytest.mark.parametrize("name", list(SHOPS))
@pytest.mark.parametrize("n_bills", [1, 3])
def test_recovers_known_settings(name, n_bills):
    factors = SHOPS[name][4] if n_bills == 3 else (SHOPS[name][4][1],)
    errs = _recover(name, factors)
    tol = TOL[n_bills]
    assert max(e["K"] for e in errs) <= tol["K"]
    assert max(e["b"] for e in errs) <= tol["b"]
    assert max(e["b0"] for e in errs) <= 1.0
    assert max(e["pattern"] for e in errs) <= 0.02
    assert sum(e["covered"] for e in errs) >= len(errs) - 1
    assert max(e["seconds"] for e in errs) < 2.0


def test_one_bill_gives_low_confidence_and_says_why():
    _true, bills, _t = _bills("archetype", (1.0,), 0)
    c = calibrate(SHOPS["archetype"][1], bills)
    assert c["confidence"] == "low"
    assert any("one tonnage level" in r for r in c["reasons"])
    f = c["fitted"]
    assert f["melt_kwh_per_t_liquid"]["low"] >= 550 and f["melt_kwh_per_t_liquid"]["high"] <= 700
    assert 0.55 <= f["casting_yield"]["low"] <= f["casting_yield"]["high"] <= 0.75


def test_calibrated_profile_reproduces_the_bills():
    """The calibrated profile, run through the evaluator on the usual day, gives back each bill's kWh."""
    from galai.profile import ShopProfile
    true, bills, truths = _bills("archetype", (0.85, 1.0, 1.15), 1)
    c = calibrate(SHOPS["archetype"][1], bills)
    p = ShopProfile.from_dict(c["profile"])
    assert p.calibration["confidence"] == c["confidence"]
    assert p.contract_demand_kva == bills[-1]["contract_demand_kva"]
    for b in bills:
        p_m = replace(p, good_t_month=b["tonnage"] / b["operating_days"] * p.operating_days / 12)
        _, tr = synth_bill(p_m, TID, b["month"], b["tonnage"], noise=0.0)
        modelled = sum(tr["zone_kwh"].values())
        assert modelled == pytest.approx(b["kwh"], rel=0.03)


# ---------------------------------------------------------------- savings
# The month on Galai's plan: a shop the scheduler proves in ~2 s (at 640 kWh/t
# the day takes >8 s to prove; 600 kWh/t keeps the test fast). It still
# differs from the hint in yield, base load and standby load.
SAVINGS_SHOP = replace(archetype(casting_yield=0.62, base_kwh_per_good_t=260), off_shift_kw=20.0)


def _plan(month):
    t = tariffs.load(TID)
    return lambda shop, window: solve(shop, window, t, month=month, time_limit=10).schedule


def _pre_bills(seed=3):
    return [synth_bill(SAVINGS_SHOP, TID, f"2026-{7 + k:02d}", SAVINGS_SHOP.good_t_month * f, noise=0.01,
                       seed=seed)[0] for k, f in enumerate((0.85, 1.0, 1.15))]


@pytest.mark.parametrize("factor", [0.9, 1.0, 1.1])
def test_savings_check_finds_the_true_saving(factor):
    """Three pre-Galai bills; then a month on Galai's plan. The saving read from
    the bill is inside its own range and within 1.5% of the bill of the truth
    (the same month run the usual way).

    At 1.1x the month has one 18-heat day; the day's plan runs both furnaces
    at full power and that day sets the month's billed demand, so the month
    costs more than the usual way (the daily plan prices demand as if every
    day were like it: row 3's open point). The check must say so, and why."""
    true = SAVINGS_SHOP
    c = calibrate(archetype(), _pre_bills())
    month_t = true.good_t_month * factor
    actual, _ = synth_bill(true, TID, "2026-11", month_t, noise=0.0, schedule_fn=_plan(11))
    usual, _ = synth_bill(true, TID, "2026-11", month_t, noise=0.0)
    s = savings(c, actual)
    truth = usual["charges"]["total"] - actual["charges"]["total"]
    lo, hi = s["saving_range_rs"]
    assert lo - 1 <= truth <= hi + 1
    assert abs(s["saving_rs"] - truth) <= 0.015 * usual["charges"]["total"]
    assert s["zones"]["D"]["shift_pp"] < 0 < s["zones"]["C"]["shift_pp"]      # zone D down, C up
    if actual["billing_demand_kva"] > s["billing_demand_kva"]["baseline"] + 1:
        assert s["action"]["code"] == "peak"
    else:
        assert truth > 0 and s["rs_t"]["actual"] < s["rs_t"]["baseline"]
    assert "power factor (a better PF lowers kVAh and counts as saving)" in s["not_normalised"]


def test_savings_flags_an_over_contracted_demand():
    """A month whose billed demand sits on the contract-demand floor, far above its peak."""
    true = SAVINGS_SHOP
    c = calibrate(archetype(), _pre_bills())
    big = replace(true, contract_demand_kva=3000)
    b, _ = synth_bill(big, TID, "2026-11", true.good_t_month, noise=0.0, schedule_fn=_plan(11))
    s = savings(c, b)
    assert s["action"]["code"] == "contract_demand"
    assert "contract demand" in s["action"]["text"]


# ---------------------------------------------------------------- end to end
@pytest.mark.skipif(not FIXTURE.exists(), reason="bill fixture missing")
def test_bill_to_plan_under_a_minute():
    """Read the public MSEDCL bill PDF, calibrate, plan the first day: timed.

    The public bill is not a foundry's (its peak is 123 kVA), so the
    calibration and the plan run on a synthetic archetype bill rendered into
    the same record; the PDF read is the real one."""
    t0 = time.perf_counter()
    read_bill(FIXTURE)
    read_s = time.perf_counter() - t0
    _true, bills, _t = _bills("archetype", (1.0,), 0)
    t1 = time.perf_counter()
    out = bill_to_plan(bills[0], SHOPS["archetype"][1], tonnage=bills[0]["tonnage"],
                       operating_days=bills[0]["operating_days"])
    total = read_s + time.perf_counter() - t1
    assert out["plan"]["heats"]
    assert total < 60


def test_retrofits_run_on_nominal_energy_when_the_unit_measures_above_it():
    """A unit whose furnaces use 12% more per tonne and whose base load is 20% higher than the hint's sourced
    priors. Calibration recovers the measured energy; the audit's retrofit rows apply their sourced cuts to
    nominal energy (the hint's priors on the unit's own furnaces, shifts, tonnage, PF and contract demand),
    so the IGBT row is credited less than it would be on the measured energy, and says so."""
    from galai.profile import ShopProfile
    from galai.views import _ecm_basis, _ecm_row, _plan as view_plan
    from galai.profile import with_ecm
    hint = archetype()
    true = replace(hint, grades=tuple(replace(g, kwh_per_t=g.kwh_per_t * 1.12) for g in hint.grades),
                   base_load_kw=hint.base_load_kw * 1.2)
    bills = [synth_bill(true, TID, f"2026-{7 + k:02d}", true.good_t_month * f, noise=0.0, seed=5)[0]
             for k, f in enumerate((0.85, 1.0, 1.15))]
    c = calibrate(hint, bills)
    cal, nom = ShopProfile.from_dict(c["profile"]), ShopProfile.from_dict(c["nominal_profile"])
    assert nom.grades == hint.grades and nom.base_load_kw == hint.base_load_kw
    assert (nom.good_t_month, nom.pf, nom.contract_demand_kva, nom.shifts) == \
        (cal.good_t_month, cal.pf, cal.contract_demand_kva, cal.shifts)
    t = tariffs.load(TID)
    base = view_plan(cal, t, 20)
    p_e, base_e, basis = _ecm_basis(cal, t, c, base, 20)
    assert basis["code"] == "nominal" and basis["measured_above_nominal_pct"] > 5
    assert "conservative" in basis["text"] and p_e.base_load_kw == hint.base_load_kw
    igbt = "Thyristor -> IGBT induction furnace"
    on_nominal = _ecm_row(igbt, 0.0, base_e, view_plan(with_ecm(p_e, (igbt,))[0], t, 20), p_e)
    on_measured = _ecm_row(igbt, 0.0, base, view_plan(with_ecm(cal, (igbt,))[0], t, 20), cal)
    assert 0 < on_nominal["saving_lakh_yr"] < on_measured["saving_lakh_yr"]

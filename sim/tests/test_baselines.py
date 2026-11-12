"""The rule-based scenarios must reproduce the v1 reference numbers exactly.

These are the figures already in the deck (baseline Rs 10,219/t, legacy
check Rs 9,422 vs Rs 10,516/t). They are scored against the v1 tariff values,
frozen in tests/fixtures/v1, so any drift is in the code and not the tariff.
Scheduler scenarios come from the MILP and are checked separately.
The v1 baselines are the rows 1-2 even spacing (legacy=True), kept as a record;
see test_planning.py for the rule-compliant baselines used since row 3.
"""

import json
from pathlib import Path

import pytest

from galai import params
from galai.baselines import as_moulds_come, back_to_back
from galai.evaluate import score
from galai.shop import WINDOWS, v1_shop
from galai.tariff import from_file

V1 = Path(__file__).parent / "fixtures" / "v1"
MSEDCL, MSEDCL_OLD, TNERC = (from_file(V1 / f"{n}.json") for n in ("msedcl", "msedcl_old", "tnerc"))

REF = json.loads((Path(__file__).parents[2] / "data" / "results_v1_reference.json").read_text())
SHOP = v1_shop()
# The reference's CO2 was made with CEA v21's weighted average; CO2 is grid kWh times the factor (the
# hourly curve is rescaled to its mean), so the reference scales by today's factor over that one.
V1_CEA_TCO2_MWH = 0.710
CO2_SCALE = params.CEA["weighted_avg_tco2_mwh"] / V1_CEA_TCO2_MWH
CASES = {
    "B1": (as_moulds_come(SHOP, WINDOWS["legacy_night"], legacy=True), WINDOWS["legacy_night"]),
    "B2": (as_moulds_come(SHOP, WINDOWS["day_07_23"], legacy=True), WINDOWS["day_07_23"]),
    "R1": (back_to_back(SHOP, 36), WINDOWS["day_07_23"]),
}


def run(code, tariff):
    sched, win = CASES[code]
    return score(sched, SHOP, win, tariff)


def ref(code, key="msedcl"):
    return next(r for r in REF[key] if r["code"] == code)


def test_shop_archetype():
    assert SHOP.heats == 10
    assert SHOP.base_kw == pytest.approx(270.0)
    assert SHOP.good_t_day == pytest.approx(9.6)


@pytest.mark.parametrize("code", CASES)
def test_schedule_rule_matches_reference(code):
    sched, _ = CASES[code]
    assert sorted((h.furnace, h.start) for h in sched) == sorted(map(tuple, REF["starts"][code]))


@pytest.mark.parametrize("code", CASES)
def test_msedcl_energy_and_demand(code):
    sched, win = CASES[code]
    sc = score(sched, SHOP, win, MSEDCL)
    r = ref(code)
    assert sc.kwh == pytest.approx(r["kwh"], abs=0.01)
    assert sc.cold_starts == r["cold_starts"]
    assert sc.peak_kva == pytest.approx(r["peak_kva"], abs=0.01)
    assert sc.cost == pytest.approx(r["cost"], abs=0.01)


@pytest.mark.parametrize("code", ["B1", "B2"])
def test_hourly_co2_exact_for_baselines(code):
    sched, win = CASES[code]
    assert score(sched, SHOP, win, MSEDCL).co2 == pytest.approx(ref(code)["co2"] * CO2_SCALE, abs=0.01)


def test_r1_co2_within_tolerance():
    # v1 placed R1's cold-start energy slightly differently; 0.1% is noise.
    sched, win = CASES["R1"]
    assert score(sched, SHOP, win, MSEDCL).co2 == pytest.approx(ref("R1")["co2"] * CO2_SCALE, rel=1e-3)


def test_legacy_tariff_check():
    """The deck's headline: the night pattern won under the old tariff and no longer does."""
    lc = REF["legacy_check"]
    b1 = run("B1", MSEDCL_OLD)
    b2 = run("B2", MSEDCL_OLD)
    assert b1.cost_t == pytest.approx(lc["B1_old_cost_t"], abs=0.01)   # Rs 9,422/t
    assert b2.cost_t == pytest.approx(lc["B2_old_cost_t"], abs=0.01)   # Rs 10,516/t
    new_b1 = run("B1", MSEDCL)
    assert new_b1.cost_t == pytest.approx(ref("B1")["cost_t"], abs=0.01)  # Rs 9,982/t


# The naive rule starts when the cheap band opens: 09:00 MSEDCL, 10:00 TNERC.
TNERC_CASES = dict(CASES, R1=(back_to_back(SHOP, 40), WINDOWS["day_07_23"]))


@pytest.mark.parametrize("code", TNERC_CASES)
def test_tnerc_billed_on_kwh(code):
    # v1 divided TNERC energy by PF as if it were kVAh billing. TNERC HT bills
    # kWh, so rupees are 0.95x v1; percentage savings are unchanged.
    sched, win = TNERC_CASES[code]
    sc = score(sched, SHOP, win, TNERC)
    assert sc.cost == pytest.approx(ref(code, "tnerc")["cost"] * SHOP.pf, abs=0.01)

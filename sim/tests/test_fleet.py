"""The synthetic fleet (docs/PRODUCT.md 10): every unit onboards through the
wizard's answers, plans on its own tariff, has a rule-compliant usual day,
and has a year of bills; calibration (row 4) recovers its settings."""

import pytest

from galai import fleet
from galai.baselines import as_moulds_come
from galai.planning import plan_day
from galai.rules import violations
from galai.shop import from_profile, window_of
from galai.simulator import year
from galai.tariff import load

KEYS = list(fleet.FORMS)


def test_five_units_one_per_cluster():
    us = fleet.units()
    assert len(us) == 5
    assert {u["cluster"] for u in us} == {"Kolhapur", "Rajkot", "Belagavi", "Agra"}
    assert {u["tariff_id"].split("/")[0] for u in us} == {"msedcl", "gerc", "kerc", "uppcl"}
    assert all(u["synthetic"] and "synthetic" in u["profile"].name for u in us)


def test_medium_unit_is_the_archetype():
    assert fleet.matches_archetype()


@pytest.mark.parametrize("key", KEYS)
def test_every_value_has_a_source(key):
    u = fleet.unit(key)
    form = u["form"]
    assert set(u["provenance"]) >= {"output.good_t_month", "shop_floor.shifts", "priors.casting_yield"}
    assert all(v for v in u["provenance"].values())
    # every answer given in the form is sourced or labelled
    for k in ("furnaces", "output.good_t_month", "shop_floor.shifts"):
        assert k in form["sources"] or u["provenance"].get(k, "").startswith("default")


def test_onboard_defaults():
    """'I don't know' everywhere but the essentials: archetype defaults, and the record says so."""
    p, used = fleet.onboard({"unit": {"name": "x", "tariff_id": "msedcl/ht-ia/2026-04-01"},
                             "furnaces": {"count": 1, "capacity_t": 1.0},
                             "output": {"good_t_month": 100},
                             "shop_floor": {"mould_buffer_h": "unknown"}})
    assert p.furnaces[0].rated_kw == 700 and p.pf == 0.95 and p.operating_days == 300
    assert used["shop_floor.mould_buffer_h"].startswith("default")
    assert used["furnaces.rated_kw"].startswith("default")
    assert used["bill.contract_demand_kva"].startswith("derived")
    assert p.contract_demand_kva == 800        # (700 + base 46) / 0.95 -> 785 -> 800


@pytest.mark.parametrize("key", KEYS)
def test_unit_plans_and_baseline(key):
    u = fleet.unit(key)
    p, t = u["profile"], load(u["tariff_id"])
    shop = from_profile(p)
    w = [tuple(x) for x in window_of(p.shifts)]
    assert violations(as_moulds_come(shop, w), shop, w) == []
    plan = plan_day(p, t, None, {}, time_limit=300, why=False, month=1)
    assert plan["solver"]["proven_optimal"]
    assert plan["shortfall"] == 0
    # the plan is never dearer than the usual day it could have copied
    assert plan["vs_usual"]["saving_rs"] >= -1e-6


@pytest.mark.parametrize("key", KEYS)
def test_year_and_calibration(key):
    """Bills for a year, then row 4's calibrate() recovers the settings within its stated range.
    (Before s4 91f8162 two units missed: bill tonnage was the target, not the castings the whole
    heats made, and overtime leaked into the standby fit. Both fixed, one on each side.)"""
    u = fleet.unit(key)
    yr = year(u["profile"], load(u["tariff_id"]), start=fleet.YEAR_START, seed=0, dist=u["disturbances"],
              standby_kw=u["standby_kw"])
    assert len(yr["bills"]) == 12 and all(b["synthetic"] for b in yr["bills"])
    res = fleet.calibrate_unit(u, yr)
    if res["status"].startswith("pending"):
        pytest.skip(res["status"])
    for k, e in res["error"].items():
        assert e["inside_range"], (k, e)

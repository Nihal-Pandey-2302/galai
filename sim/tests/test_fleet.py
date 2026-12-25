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


def test_benefit_levels_quote_their_numbers():
    from galai.fleet import benefit

    def unit(bill, energy, bd_usual=1300, bd_galai=1300, short_u=0.1, short_r=0.1, use=40, changeover=False):
        pol = lambda b, e, bd, sh: {"bill_rs_t_saving_pct": {"mean": b}, "energy_rs_t_saving_pct": {"mean": e},
                                    "billing_demand_kva": bd, "heats_short_per_day": sh}
        rob = {"policies": {"replan": pol(bill, energy, bd_galai, short_r), "usual": pol(0, 0, bd_usual, short_u)}}
        sup = [{"id": "S1", "kind": "changeover" if changeover else "shared", "kw": None}]
        fur = [{"id": x, "supply": "S1", "available": True} for x in "AB"]
        return {"headline_guard": "guard", "disturbed_days": {"guard": rob, "no_guard": rob},
                "profile": {"furnaces": fur, "supplies": sup}, "shop": {"melt_utilisation_pct": use}}
    assert benefit(unit(2.4, 3.5))["level"] == "good"
    assert benefit(unit(0.8, 1.1, changeover=True, use=55))["level"] == "moderate"
    low = benefit(unit(-1.3, 2.2, bd_usual=1287, bd_galai=1578, short_u=0.14, short_r=0.17))
    assert low["level"] == "low" and [r["code"] for r in low["reasons"]] == ["savings", "md_rise", "heats_lost"]
    assert low["reasons"][1]["params"] == {"usual_kva": 1287, "galai_kva": 1578} and "1,578 kVA" in low["reasons"][1]["text"]
    assert low["reasons"][2]["params"] == {"extra_per_day": 0.03}
    assert [r["code"] for r in benefit(unit(0.8, 1.1, changeover=True, use=55))["reasons"]] == \
        ["savings", "one_crucible", "high_melt_use"]


def test_fleet_build_is_reproducible():
    """With node limits (the default) two builds are the same to the byte, and
    no wall-clock time is in fleet.json (it goes to fleet_timing.json)."""
    import json

    from galai.fleet import build
    a, b = (build(n_days=4, keys=["kolhapur_small"]) for _ in range(2))
    ta, tb = a.pop("timing"), b.pop("timing")
    assert a["reproducible"] and json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    text = json.dumps(a, default=str)
    assert "replan_wall_s" not in text and "day_seconds_max" not in text and "generated_s" not in text
    assert "generated_s" in ta and "kolhapur_small" in tb["units"]
    u = a["units"]["kolhapur_small"]
    gaps = u["cold_gap_sweep"]["by_gap_h"]
    assert list(gaps) == ["2", "2.5", "3"]
    head = u["disturbed_days"]["guard"]["policies"]
    assert gaps["2"]["policies"]["replan"]["energy_rs_t_saving_pct"]["mean"] == head["replan"]["energy_rs_t_saving_pct"]["mean"]
    stop = u["mould_stop_sweep"]
    assert (stop["rule"], stop["other_rule"]) == ("catch_up", "push_all")
    # re-plans never use the moulding-stop rule: under the other rule the re-planned days are the same ones
    assert stop["other"]["policies"]["replan"]["heats_short_per_day"] == head["replan"]["heats_short_per_day"]


def test_offline_runs_leave_half_the_machine(monkeypatch):
    """simulate, fleet and views use at most min(6, half the cores) processes unless GALAI_WORKERS says otherwise."""
    import os

    from galai.workers import default_workers
    monkeypatch.delenv("GALAI_WORKERS", raising=False)
    assert 1 <= default_workers() <= min(6, max(1, (os.cpu_count() or 2) // 2))
    monkeypatch.setenv("GALAI_WORKERS", "2")
    assert default_workers() == 2

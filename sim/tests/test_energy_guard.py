"""The energy guard (row X13): a plan spends no more holding and cold-start kWh than the usual day.

Price only (inputs energy_guard false, scenarios I1p) is the plan before the guard, kept for comparison."""
import json
from pathlib import Path

import pytest

from galai import fleet
from galai.baselines import as_moulds_come
from galai.evaluate import energy_cap_kwh, extra_kwh, kwh_breakdown
from galai.planning import plan_day, replan
from galai.profile import archetype
from galai.scenarios import run_tariff
from galai.shop import WINDOWS, Heat, from_profile
from galai.tariff import load

ROOT = Path(__file__).resolve().parents[2]
RESULTS = json.loads((ROOT / "data" / "results.json").read_text())
FLEET = json.loads((ROOT / "data" / "fleet.json").read_text())

# I1 before the guard (results.json at 4a07315): price only must reproduce it exactly
I1_PRICE_ONLY = {"cost_t_vs_B2_pct": 3.5555157796318904, "kwh_t_vs_B2_pct": -0.5767580606946376}


def test_cap_is_the_usual_days_holding_and_cold_start_kwh():
    shop = from_profile(archetype())
    win = WINDOWS["day_07_23"]
    b = kwh_breakdown(as_moulds_come(shop, win), shop, win)
    assert energy_cap_kwh(shop, win) == pytest.approx(b["holding"] + b["cold_start"]) == pytest.approx(240.0)


def test_price_only_reproduces_the_unguarded_plan():
    rows = {r["code"]: r for r in run_tariff("msedcl", codes=("I1", "I1p"))}
    for k, v in I1_PRICE_ONLY.items():
        assert rows["I1p"][k] == pytest.approx(v, abs=1e-9), k
    assert rows["I1p"]["kwh_holding"] > 0                    # the unguarded plan holds metal for cheap hours
    assert rows["I1"]["kwh_holding"] + rows["I1"]["kwh_cold_start"] <= 240.0 + 1e-6
    assert rows["I1"]["kwh_t_vs_B2_pct"] >= -1e-9            # never more kWh per tonne than the usual day
    assert 0 < rows["I1"]["cost_t_vs_B2_pct"] < rows["I1p"]["cost_t_vs_B2_pct"]



@pytest.mark.parametrize("key", ["msedcl", "tnerc", "gerc", "uppcl", "kerc"])
def test_guard_holds_on_every_results_plan(key):
    rows = RESULTS[key]
    for r in rows:
        if r["group"] not in ("scheduler", "scheduler+ecm") or r["code"] == "I1p":
            continue
        shop = from_profile(archetype(), ecm=r["group"] == "scheduler+ecm")
        win = [tuple(w) for w in r["window"]]
        sched = [Heat(*h) for h in r["heats"]]
        assert extra_kwh(sched, shop, win) <= energy_cap_kwh(shop, win) + 1e-6, (key, r["code"])
        assert r["kwh_holding"] + r["kwh_cold_start"] <= energy_cap_kwh(shop, win) + 1e-6, (key, r["code"])


def test_results_keep_the_price_only_row():
    i1p = next(r for r in RESULTS["msedcl"] if r["code"] == "I1p")
    for k, v in I1_PRICE_ONLY.items():
        assert i1p[k] == pytest.approx(v, abs=1e-9), k


@pytest.mark.parametrize("key", list(FLEET["units"]))
def test_guard_holds_on_every_fleet_standing_plan(key):
    for m, pl in FLEET["units"][key]["standing_plans"].items():
        assert (pl["solver"].get("energy_guard") or {}).get("held") is True, (key, m)


@pytest.mark.parametrize("key", list(FLEET["units"]))
def test_fleet_replans_report_the_guard(key):
    for g in ("guard", "no_guard"):
        r = FLEET["units"][key]["disturbed_days"][g]["policies"]["replan"]
        assert "energy_guard_over_share_pct" in r and 0 <= r["energy_guard_over_share_pct"] <= 100


def test_plan_day_and_replan_carry_the_guard():
    u = fleet.unit("kolhapur_medium")
    t = load(u["tariff_id"])
    p = plan_day(u["profile"], t, "2026-11-12", {}, time_limit=10)
    g = p["solver"]["energy_guard"]
    assert g["held"] and g["kwh"] <= g["cap_kwh"] + 1e-6
    off = plan_day(u["profile"], t, "2026-11-12", {"energy_guard": False}, time_limit=10)
    assert off["solver"]["energy_guard"] is None
    assert off["numbers"]["total_rs"] <= p["numbers"]["total_rs"] + 1e-6       # price only is never dearer
    r = replan(p, "11:15", {"kind": "furnace_down", "furnace": "B", "from": "13:00", "until": "14:00"}, time_limit=3)
    assert r["solver"]["energy_guard"]["held"]
    # B down from now to 13:30 leaves it idle long enough to start cold again: one cold start over, said so
    r = replan(p, "11:15", {"kind": "furnace_down", "furnace": "B", "from": "11:15", "until": "13:30"}, time_limit=3)
    assert r["solver"]["energy_guard"]["cold_starts_over"] <= 1

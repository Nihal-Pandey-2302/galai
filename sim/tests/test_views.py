"""Row 9 view data (views.py): owner card, audit and cluster blocks.

The web app only formats these numbers, so their internal consistency is
checked here: ranges bracket the point values, the cluster scales the units'
per-tonne figures by the sourced tonnage ends, and the monthly action carries
the numbers its text quotes.
"""

import json
from pathlib import Path

import pytest

from galai import params, views
from galai.calibrate import _action

ROOT = Path(__file__).parents[2]
FLEET = json.loads((ROOT / "data" / "fleet.json").read_text())
KEY = "kolhapur_medium"
U = FLEET["units"][KEY]


@pytest.fixture(scope="module")
def month():
    return views.galai_month(KEY, "2026-04", guard=U["headline_guard"] == "guard", baseline_bills=U["year"]["bills"])


@pytest.fixture(scope="module")
def card(month):
    return views.owner_card(U["profile"], U["tariff_id"], U["year"]["bills"], month["bill"])


@pytest.fixture(scope="module")
def aud():
    return views.audit(U["profile"], U["tariff_id"], U["year"]["bills"], U["calibration"])


def test_galai_month_is_a_billed_synthetic_month(month):
    b = month["bill"]
    assert b["synthetic"] and b["month"] == "2026-04" and b["tonnage"] > 0
    # the prompt payment discount is printed after the total, as a credit, not in it
    assert b["charges"]["total"] == pytest.approx(sum(v for k, v in b["charges"].items() if k not in ("total", "ppd")))
    assert b["policy"].startswith("replan")
    # every re-plan proven, so the month reproduces exactly
    assert b["replans"]["unproven"] == 0 and b["replans"]["time_limit_s"] == views.OFFLINE_REPLAN_S


def test_owner_card_carries_the_fleet_benefit():
    b = U["benefit"]
    c = views.owner_card(U["profile"], U["tariff_id"], U["year"]["bills"], U["year"]["bills"][-1], benefit=b)
    assert c["benefit"] == b and c["benefit"]["reasons"][0]["code"] == "savings"


def test_owner_card_is_savings_on_that_bill(card, month):
    s = card["savings"]
    assert card["marker"] == "synthetic"
    assert s["actual_rs"] == pytest.approx(month["bill"]["charges"]["total"])
    assert s["saving_rs"] == pytest.approx(s["baseline_rs"] - s["actual_rs"])
    lo, hi = s["saving_range_rs"]
    assert lo <= s["saving_rs"] <= hi
    assert sum(z["actual_pct"] for z in s["zones"].values()) == pytest.approx(100)
    assert "code" in s["action"] and "params" in s["action"]


@pytest.mark.parametrize("out, text_has", [
    ({"billing_demand_kva": {"actual": 1300, "baseline": 1200}, "zones": {}}, ["1300"]),
])
def test_action_params_match_its_text(out, text_has):
    bill = {"billing_demand_inputs": {"md_counted_kva": 1300}, "contract_demand_kva": 1650}
    from galai.tariff import load
    t = load("msedcl/ht-ia/2026-04-01")
    a = _action(out, bill, t, 4, {b["zone"]: b for b in t["tod"]["seasons"][0]["bands"]})
    assert a["code"] == "peak" and a["params"]["billing_demand_kva"] == 1300
    assert all(x in a["text"] for x in text_has)


def test_action_contract_demand_params():
    from galai.tariff import load
    t = load("msedcl/ht-ia/2026-04-01")
    out = {"billing_demand_kva": {"actual": 1237.5, "baseline": 1237.5},
           "zones": {"D": {"shift_pp": -5, "actual_pct": 3, "hours": "17:00-24:00"}}}
    bill = {"billing_demand_inputs": {"md_counted_kva": 700}, "contract_demand_kva": 1650}
    a = _action(out, bill, t, 4, {b["zone"]: b for b in t["tod"]["seasons"][0]["bands"]})
    assert a["code"] == "contract_demand"
    p = a["params"]
    # contract.safe_cd: 700 x 1.026 = 718.2, so 720 kVA; its 540 kVA floor is below the 700 kVA peak, so the
    # month would be billed on the peak: (1,237.5 - 700) x Rs 650
    assert p["new_contract_demand_kva"] == 720
    assert p["rs_month_before_duty"] == pytest.approx((1237.5 - 700) * 650)
    assert f"{p['new_contract_demand_kva']:.0f}" in a["text"]


def test_audit_ranges_bracket_the_model(aud):
    assert {e["name"] for e in aud["ecm"]} == {m["name"] for m in params.ECM}
    for e in aud["ecm"]:
        clo, chi = e["capex_lakh_range"]
        slo, shi = e["saving_lakh_yr_range"]
        assert clo <= e["capex_lakh"] <= chi, e["name"]
        assert slo <= e["saving_lakh_yr"] <= shi, e["name"]
        plo, phi = e["payback_yr_range"]
        assert plo <= e["payback_yr"] <= phi, e["name"]
        assert e["sources"]["capex"] and e["sources"]["effect"]
        assert e["proven_optimal"]
    paybacks = [e["payback_yr"] for e in aud["ecm"]]
    assert paybacks == sorted(paybacks)


def test_audit_package_and_adeetie(aud):
    pk = aud["package"]
    assert pk["passes_adeetie_energy_test"] == (pk["kwh_t_cut_pct"] >= 10)
    assert pk["capex_lakh"] == pytest.approx(sum(e["capex_lakh"] for e in aud["ecm"]))


def test_audit_flags(aud):
    codes = {f["code"]: f for f in aud["flags"]}
    assert set(codes) == {"contract_demand", "load_factor", "contract_demand_exceeded", "contract_demand_revision",
                          "zone_a_demand", "power_factor"}
    # a two-shift 07-23 unit never reaches zone A (00-06), and LF ~25% is far from the 75% incentive
    assert not codes["zone_a_demand"]["applies"]
    assert not codes["load_factor"]["applies"]
    ex = codes["contract_demand_exceeded"]
    assert ex["applies"] == (ex["evidence"]["months_over"] > 0)
    # rupees only when a month went over, at MSEDCL's 150% extra on the excess (MYT p.785)
    assert (ex["evidence"]["rs_year_before_duty"] > 0) == ex["applies"]
    rev = codes["contract_demand_revision"]
    # MSEDCL: three overruns in a financial year (SC21 Reg 7.6), revised to the year's highest MD
    assert rev["evidence"]["year_kind"] == "financial" and rev["evidence"]["trigger_overruns"] == 3
    assert (rev["evidence"]["revised_kva"] > 0) == rev["evidence"]["triggered"]
    assert rev["applies"] == (rev["evidence"]["triggered"] or rev["evidence"]["one_more_triggers"])
    # the contract-demand flag is the optimiser's recommendation (contract.py), on the same bills
    cdf, rec = codes["contract_demand"], aud["contract_demand"]
    assert cdf["evidence"]["new_contract_demand_kva"] == rec["recommended_kva"]
    assert cdf["applies"] == (rec["direction"] != "keep")
    assert next(c for c in rec["curve"] if c["cd_kva"] == rec["recommended_kva"])["allowed"]
    # the power-factor flag is the APFC row (apfc.py) on the same bills, outside the retrofit package
    pff, pr = codes["power_factor"], aud["apfc"]
    assert pff["applies"] == pr["flag"] and pff["evidence"]["added_kvar"] == pr["added_kvar"]
    assert not pr["in_package"] and pr["kwh_t_cut_pct"] == 0
    assert pr["name"] not in {e["name"] for e in aud["ecm"]}
    for f in aud["flags"]:
        assert f["rule"] and f["source"]


def test_cluster_scales_unit_figures_by_sourced_ends():
    shifts = {k: {"zone": "D", "zone_hours": "17:00-24:00", "mw_per_mt_yr": mw,
                  "tco2_t_hourly": {"usual": 0.80, "plan": 0.78}}
              for k, mw in (("kolhapur_medium", 50.0), ("kolhapur_small", 40.0))}
    c = views.cluster(FLEET, shifts)
    assert set(c["units"]) == {k for k, u in FLEET["units"].items() if u["cluster"] == "Kolhapur"}
    lo_t, hi_t = 600_000 * 0.25, 800_000 * 0.70
    assert c["induction_good_t_yr"] == {"low": lo_t, "high": hi_t}
    assert c["evening_peak_mw"]["low"] == pytest.approx(40.0 * lo_t / 1e6)
    assert c["evening_peak_mw"]["high"] == pytest.approx(50.0 * hi_t / 1e6)
    rs = [r["rs_t_saving"] for r in c["units"].values()]
    assert c["rs_cr_yr"]["low"] == pytest.approx(min(rs) * lo_t / 1e7)
    assert c["rs_cr_yr"]["high"] == pytest.approx(max(rs) * hi_t / 1e7)
    assert "shiftable_mw" in c["definitions"] and c["basis"] and c["replan_node_limit"] == FLEET["replan_node_limit"]


def test_unit_shift_moves_load_out_of_the_peak():
    s = views.unit_shift(U["profile"], U["tariff_id"], zone="D")
    assert s["zone_hours"] == "17:00-24:00"
    assert s["shifted_mw"] == pytest.approx((s["usual_kw_in_zone"] - s["plan_kw_in_zone"]) / 1e3)
    assert s["shifted_mw"] > 0 and s["proven_optimal"]

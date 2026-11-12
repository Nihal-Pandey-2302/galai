"""Contract demand optimiser (P11): the recommended contract demand keeps every month's recorded MD, raised by
the margin, inside it, and is the cheapest such year on the bill engine. Worked examples per direction."""

import math
from dataclasses import replace

import pytest

from galai import params
from galai import tariff as tariffs
from galai.calibrate import _action
from galai.contract import HEADROOM, recommend, safe_cd, year_at

MSEDCL, UPPCL, GERC, KERC = ("msedcl/ht-ia/2026-04-01", "uppcl/hv-2/2026-07-02", "gerc/htp-i/2026-04-01",
                             "kerc/ht-2a/2026-04-01")
MONTHS = [f"{2025 + (3 + k) // 12}-{(3 + k) % 12 + 1:02d}" for k in range(12)]      # 2025-04 .. 2026-03


def _bills(tid: str, cd: float, mds: list[float], units: float = 300_000.0) -> list[dict]:
    """A year of bills: the MD is set in the day zones (none in MSEDCL's excluded zone A)."""
    t = tariffs.load(tid)
    zones = sorted({b["zone"] for b in tariffs.season(t, 1)["bands"]})
    day = [z for z in zones if z not in t["billing_demand"].get("md_excluded_zones", [])]
    out = []
    for m, md in zip(MONTHS, mds):
        out.append({"month": m, "tariff_id": tid, "contract_demand_kva": cd, "kwh": units * 0.95, "days": 30,
                    "zone_units": {z: units / len(zones) for z in zones},
                    "zone_md_kva": {z: (md if z in day else 0.5 * md) for z in zones}, "md_kva": md,
                    "billing_demand_kva": max(md, t["billing_demand"]["cd_floor_pct"] / 100 * cd)})
    return out


def test_lower_when_billed_at_the_floor():
    """MSEDCL, CD 1,000 kVA, peaks 500-600 kVA: billed at the 75% floor (750) every month. The lowest contract
    demand whose cap, CD x (1 - 2.6%), keeps 600 inside it (600 / 0.974 = 616.0), in 10 kVA steps, is 620; the saving is the demand charge on
    the floor less the unit's own peak, with duty, every month."""
    mds = [500 + 100 * k / 11 for k in range(12)]
    bills = _bills(MSEDCL, 1000, mds)
    r = recommend(bills)
    assert r["direction"] == "lower" and r["recommended_kva"] == 620 == safe_cd(mds)
    t = tariffs.load(MSEDCL)
    duty = 1 + t["duty"]["pct"] / 100
    expect = sum((tariffs.demand_rs(t, 750) - tariffs.demand_rs(t, math.floor(md + 0.5))) * duty for md in mds)
    assert r["saving_rs_year"] == pytest.approx(expect, abs=1.0)
    assert r["current"]["months_at_floor"] == 12 and r["recommended"]["months_at_floor"] == 0
    # cheapest allowed: every allowed candidate on the curve costs at least as much
    allowed = [c for c in r["curve"] if c["allowed"]]
    assert min(c["year_rs"] for c in allowed) == pytest.approx(r["year_rs"]["recommended"])
    assert all(not c["allowed"] for c in r["curve"] if c["cd_kva"] < 620)


def test_raise_when_the_peak_passes_contract_demand():
    """UPPCL, CD 1,650 kVA: one month at 1,673 (23 kVA over: 2 x Rs 300 x 23 = Rs 13,800 extra) and one light
    month at 1,157 (billed at the 75% floor). 1,673 / 0.974 = 1,717.6, so 1,720: no overrun charge, but the
    light month's floor rises from 1,237.5 to 1,290 kVA."""
    mds = [1617, 1634, 1646, 1629, 1673, 1157, 1369, 1639, 1633, 1643, 1627, 1642]
    bills = _bills(UPPCL, 1650, mds)
    r = recommend(bills)
    t = tariffs.load(UPPCL)
    assert r["direction"] == "raise" and r["recommended_kva"] == 1720
    assert r["current"]["excess_rs_year"] == pytest.approx(2 * 300 * 23)
    assert r["lines_rs_year"]["excess_rs"]["recommended"] == 0
    duty = 1 + t["duty"]["pct"] / 100 * ("demand" in t["duty"]["base"])
    floor_rise = (tariffs.demand_rs(t, 0.75 * 1720) - tariffs.demand_rs(t, 0.75 * 1650)) * duty
    assert r["saving_rs_year"] == pytest.approx(2 * 300 * 23 - floor_rise, abs=1.0)
    # one overrun as billed; most months pass the cap (1,650 less 2.6%), and with that margin the DISCOM may revise it
    assert r["current"]["months_over"] == 1
    assert r["current"]["months_over_with_margin"] >= 3 and r["current"]["revision_triggered_with_margin"]
    # the margin is an ASSUMPTION, swept: no margin gives 1,680 (and a saving), 4% gives 1,750 (1,673 / 0.96)
    sweep = {s["headroom_pct"]: s["recommended_kva"] for s in r["sweep"]}
    assert sweep == {0.0: 1680, 100 * HEADROOM: 1720, 4.0: 1750}
    # the planning headroom is the one parameter (params.CD_HEADROOM_PCT), and a profile's own wins
    assert HEADROOM == params.CD_HEADROOM_PCT / 100
    from galai.profile import archetype
    assert recommend(bills, profile=replace(archetype(), cd_headroom_pct=0))["recommended_kva"] == 1680


def test_keep_when_lowering_saves_nothing_or_the_margin_is_tight():
    # MSEDCL, CD 800 kVA, peaks 700-720: the 600 kVA floor never binds, so a lower CD saves nothing
    r = recommend(_bills(MSEDCL, 800, [700 + 20 * k / 11 for k in range(12)]))
    assert r["direction"] == "keep" and r["recommended_kva"] == 800 and r["saving_rs_year"] == 0
    # KERC, CD 700 kVA, highest MD 681: 681 / 0.974 = 699.2, so 700 is already the lowest allowed
    r = recommend(_bills(KERC, 700, [681, 664, 674, 673, 668, 658, 657, 665, 658, 662, 657, 671]))
    assert r["direction"] == "keep" and r["recommended_kva"] == 700 == safe_cd([681])
    assert safe_cd([682]) == 710                  # 682 / 0.974 = 700.2


def test_gerc_slabs_and_floor():
    """GERC HTP-I: demand charge in slabs (150/260/475 per kVA), billed demand at least 85% of CD. Rajkot-like
    year: CD 1,050, highest MD 1,018 (/ 0.974 = 1,045.2, so 1,050 stays); with no margin 1,020 saves the floor
    in the months below 892.5 kVA."""
    mds = [834, 820, 819, 938, 920, 837, 848, 1018, 809, 814, 959, 921]
    bills = _bills(GERC, 1050, mds)
    assert recommend(bills)["direction"] == "keep"
    r0 = recommend(bills, headroom=0.0)
    assert r0["recommended_kva"] == 1020
    t = tariffs.load(GERC)
    duty = 1 + t["duty"]["pct"] / 100 * ("demand" in t["duty"]["base"])
    expect = sum((tariffs.demand_rs(t, 0.85 * 1050) - tariffs.demand_rs(t, max(md, 0.85 * 1020))) * duty
                 for md in mds if md < 0.85 * 1050)
    assert r0["saving_rs_year"] == pytest.approx(expect, abs=1.0)


def test_year_is_the_bill_engine():
    """A candidate's year is each month through tariff.bill: at the bills' own CD and MDs, the demand line
    of each month is the tariff's charge on the bill's billing demand."""
    bills = _bills(MSEDCL, 1650, [1600 + k for k in range(12)])
    y = year_at(bills, 1650)
    t = tariffs.load(MSEDCL)
    for m, b in zip(y["months"], bills):
        assert m["billing_demand_kva"] == math.floor(b["md_kva"] + 0.5)
        assert m["demand"] == pytest.approx(tariffs.demand_rs(t, m["billing_demand_kva"]))


def test_owner_action_uses_the_same_rule():
    """The owner's monthly card asks for a lower contract demand on the same rule as the auditor's flag."""
    t = tariffs.load(MSEDCL)
    bands = {b["zone"]: b for b in tariffs.season(t, 1)["bands"]}
    out = {"billing_demand_kva": {"actual": 750.0, "baseline": 750.0}, "zones": {}}
    bill = {"contract_demand_kva": 1000, "md_kva": 560.0,
            "billing_demand_inputs": {"md_counted_kva": 560.0, "ratchet_kva": 0.0}}
    a = _action(out, bill, t, 1, bands, md_history=[600.0, 540.0])
    assert a["code"] == "contract_demand"
    assert a["params"]["new_contract_demand_kva"] == safe_cd([560, 600, 540]) == 620
    assert a["params"]["rs_month_before_duty"] == pytest.approx(tariffs.demand_rs(t, 750) - tariffs.demand_rs(t, 560))
    # a history that peaks near the contract demand: no request
    a = _action(out, bill, t, 1, bands, md_history=[990.0])
    assert a["code"] != "contract_demand"


def test_uppcl_induction_furnace_floor_and_fees():
    """UPPCL: an induction foundry may not reduce contract demand below its furnaces' rating (ESC 4.41(f)(i),
    PDF p.277). Two 700 kW furnaces at PF 0.95: 1,473.7 kVA, so 1,480 however low the MD; fee Rs 15,000 for a
    final load of 501-4,000 kVA (ESC 4.41(a))."""
    from galai.profile import archetype
    from galai.contract import change_fee, furnace_floor_kva
    bills = _bills(UPPCL, 1650, [600.0] * 12)
    assert recommend(bills)["recommended_kva"] == 620            # no profile: only the HT minimum (56 kVA)
    p = archetype()
    assert furnace_floor_kva(p) == pytest.approx(sum(f.rated_kw for f in p.furnaces) / p.pf)
    r = recommend(bills, profile=p)
    assert r["recommended_kva"] == math.ceil(furnace_floor_kva(p) / 10) * 10
    assert r["change"]["lowest_allowed_why"].startswith("the installed furnaces")
    assert r["change"]["lowest_allowed_why_code"] == "furnace_rating"
    assert r["change"]["lowest_allowed_params"] == {"furnace_kw": sum(f.rated_kw for f in p.furnaces), "pf": p.pf}
    assert r["change"]["fee_rs"] == 15000
    # a reduction: the reduction's clause, and the 24-month lock-in counted from the start of supply
    assert r["direction"] == "lower" and r["change"]["effect_code"] == "month_after_sanction"
    assert r["change"]["effect_params"] == {"sanction_days": 30}
    lock = r["change"]["reduce_lock_in"]
    assert (lock["months"], lock["from"], lock["buyout"], lock["buyout_months_max"]) == (
        24, "start_of_supply", "fixed_charge_on_cut", 6)
    # fees on the other tariffs (MERC_M p.702; GERC_REC 8.2(A); KERC_COS 30.01)
    assert change_fee(tariffs.load(MSEDCL), 1000, 620) == 2780
    assert change_fee(tariffs.load(GERC), 1050, 1000) == 500 and change_fee(tariffs.load(GERC), 1050, 400) == 2000
    assert change_fee(tariffs.load(GERC), 1000, 4000) == 25000 and change_fee(tariffs.load(KERC), 700, 650) == 250
    assert change_fee(tariffs.load(KERC), 700, 700) == 0


def test_flag_wording_follows_the_year():
    """The auditor's flag names its wording from the recommendation: a raise that costs nothing on these bills
    (no overrun yet, the higher floor never binds) is not called a saving."""
    from galai.views import _cd_variant
    base = {"recommended_kva": 710, "max_md_kva": 682.16, "headroom_pct": 2.6, "step_kva": 10}
    assert _cd_variant({**base, "direction": "raise", "saving_rs_year": 0.0}) == "raise_free"
    assert _cd_variant({**base, "direction": "raise", "saving_rs_year": 13_800.0}) == "raise_saves"
    assert _cd_variant({**base, "direction": "raise", "saving_rs_year": -2_575.0}) == "raise_costs"
    assert _cd_variant({**base, "direction": "lower", "saving_rs_year": 9_000.0}) == "lower"
    # KERC, CD 700: a peak of 682.16 kVA is above the plans' cap (700 x 0.974 = 681.8), and 710 costs nothing
    r = recommend(_bills(KERC, 700, [682.16] + [660.0] * 11))
    assert r["recommended_kva"] == 710 and r["saving_rs_year"] == pytest.approx(0, abs=0.5)
    assert _cd_variant(r) == "raise_free"


def test_change_terms_follow_the_direction():
    """A raise and a reduction follow different clauses: UPPCL sanctions a raise within 7 days after an added
    security deposit (ESC 4.43), a reduction from the month after a sanction within 30 days (ESC 4.41(b), (e)).
    Every sentence on the card has a code and its numbers; the English text and the source stay."""
    up = recommend(_bills(UPPCL, 1650, [1617, 1634, 1646, 1629, 1673, 1157, 1369, 1639, 1633, 1643, 1627, 1642]))
    c = up["change"]
    assert up["direction"] == "raise" and c["effect_code"] == "sanction_after_security"
    assert c["effect_params"]["sanction_days"] == 7 and "ESC 4.43" in c["effect_source"]
    assert c["reduce_lock_in"]["months"] == 24          # the tariff's rule, for the web to show on a reduction only
    g = tariffs.load(GERC)["contract_demand_change"]["effect"]["raise"]
    assert g["params"] == {"band_kva": [100, 4000], "demand_note_days": 15, "pay_working_days": 30}
    assert c["lowest_allowed_why_code"] == "tariff_min_ht" and c["lowest_allowed_kva"] == 56
    assert up["headroom_basis"]["meter_class"] == "0.5S"
    # MSEDCL: no lock-in either way, and the floor is above the LT limit (SC21 Reg 3.2(b)-(c))
    ms = recommend(_bills(MSEDCL, 400, [80.0] * 12))
    assert ms["recommended_kva"] == 210 and ms["direction"] == "lower"
    c = ms["change"]
    assert c["reduce_lock_in"] is None and c["effect_code"] == "by_second_billing_cycle"
    assert c["lowest_allowed_kva"] == 201 and c["lowest_allowed_why_code"] == "above_lt_limit"
    assert c["lowest_allowed_params"] == {"lt_limit_kva": 200}
    # keep: nothing to ask, so no effect
    k = recommend(_bills(KERC, 700, [681, 664, 674, 673, 668, 658, 657, 665, 658, 662, 657, 671]))
    assert k["direction"] == "keep" and k["change"]["effect"] is None and k["change"]["effect_code"] is None


def test_every_tariff_codes_its_change_terms():
    """Each tariff's contract_demand_change carries a code for each sentence, both directions' effects, and
    every source it cites by key is in its own sources."""
    import json
    from pathlib import Path
    files = sorted(Path(tariffs.__file__).parent.glob("tariffs/*/*/*.json"))
    assert len(files) == 7
    keys = set()
    for f in files:
        keys |= set(json.loads(f.read_text()).get("sources", {}))
    for f in files:
        t = json.loads(f.read_text())
        c = t["contract_demand_change"]
        assert "lock_in_months" not in c and "reduce_lock_in" in c
        assert c["fee_note_code"] and c["min_kva_code"] and c["min_kva_text"] and isinstance(c["min_kva_params"], dict)
        for d in ("raise", "reduce"):
            assert c["effect"][d]["code"] and c["effect"][d]["text"] and c["effect"][d]["source"]
        lock = c["reduce_lock_in"]
        if lock:
            assert lock["months"] > 0 and lock["from"] == "start_of_supply" and lock["source"]
        cited = json.dumps(c)
        for k in keys:
            if f'"{k} ' in cited or f" {k} " in cited or f"; {k} " in cited:
                assert k in t["sources"], (f.name, k)
        rev = (t.get("excess_demand") or {}).get("revision")
        if rev:
            assert rev["period"] in ("financial", "last_financial", "calendar")


def test_gerc_revision_mean_of_four_highest_is_labelled():
    """GSC 4.95: the average of 'four recordings'; with more than four overruns of 5% or more the four
    highest are taken, labelled ASSUMPTION in the tariff."""
    t = tariffs.load(GERC)
    rev = t["excess_demand"]["revision"]
    assert rev["period"] == "last_financial" and rev["mean_of"] == {**rev["mean_of"], "n": 4, "pick": "highest",
                                                                      "assumption": True}
    assert "ASSUMPTION" in rev["mean_of"]["text"] and "average of four recordings" in rev["source"]
    mds = {"2025-04": 1105, "2025-05": 1110, "2025-06": 1120, "2025-07": 1130, "2025-08": 1140, "2025-09": 1060,
           "2025-10": 1040}     # 1,050 x 1.05 = 1,102.5: five overruns of 5% or more (1,060 and 1,040 are not)
    r = tariffs.cd_revision_risk(t, mds, 1050)
    assert r["worst_overruns"] == 5 and r["triggered"]
    assert r["revised_kva"] == pytest.approx((1140 + 1130 + 1120 + 1110) / 4)
    assert r["period"] == "last_financial" and r["mean_of"]["n"] == 4


def test_headroom_basis_adds_up():
    """The headroom's parts, as the card states them, add up to params.CD_HEADROOM_PCT."""
    b = params.CD_HEADROOM_BASIS
    assert 100 * (1 - b["pf_billed_low"] / b["pf_planned"]) == pytest.approx(b["pf_part_pct"], abs=0.01)
    assert b["pf_part_pct"] + b["meter_part_pct"] == pytest.approx(params.CD_HEADROOM_PCT)
    own = recommend(_bills(MSEDCL, 1000, [600.0] * 12), headroom=0.04)
    assert own["headroom_basis"] is None                     # a margin other than the parameter has no such parts


def test_rule_and_not_modelled_carry_codes_for_the_web():
    """The method sentence and the not-modelled list carry a code and the numbers in them, so the web can word
    them per language; the English text stays as the source line."""
    r = recommend(_bills(MSEDCL, 400, [80.0] * 12))
    p = r["rule_params"]
    assert r["rule_code"] == "lowest_safe_step"
    assert p["step_kva"] == r["step_kva"] == 10 and p["headroom_pct"] == pytest.approx(r["headroom_pct"])
    assert (p["sweep_low_pct"], p["sweep_high_pct"]) == (0.0, 4.0)
    assert set(p["assumptions"]) == {"step_kva", "headroom_pct"}
    assert f"{p['headroom_pct']:.1f}%" in r["rule"] and f"in {p['step_kva']:.0f} kVA steps" in r["rule"]
    assert r["not_modelled_codes"] == ["more_room_plans", "security_deposit"]
    assert len(r["not_modelled"]) == len(r["not_modelled_codes"]) and all(r["not_modelled"])

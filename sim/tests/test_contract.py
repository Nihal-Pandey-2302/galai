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
    assert r["change"]["fee_rs"] == 15000 and r["change"]["lock_in_months"] == 24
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

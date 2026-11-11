"""Contract-demand overruns, billing-demand rounding and net metering in the tariff library.

Each excess-demand example follows the clause the tariff file cites:
MSEDCL (MYT order p.785) the demand charge on the recorded MD plus 150% on the
excess; TNERC (Supply Code Reg 5(2)(i)) the excess at double the rate; UPPCL
(rate schedule 7(ii)(b)) 200% on top of the normal charge; KERC (Annexure-2
HT condition 1(B), read as twice the rate in all); GERC (clause 11.1.2) Rs 555
per kVA above contract demand in place of the slab rate.
"""

import pytest

from galai.tariff import bill, billing_demand, cd_revision_risk, demand_rs, excess_demand_rs, load, net_meter

CD, MD = 1000.0, 1100.0      # 100 kVA over


@pytest.mark.parametrize("tid, rate, multiple", [
    ("msedcl/ht-ia/2026-04-01", 650, 1.5),
    ("tnerc/ht-ia/2025-07-01", 608, 1.0),
    ("uppcl/hv-2/2026-07-02", 300, 2.0),
    ("kerc/ht-2a/2026-04-01", 350, 1.0),
])
def test_excess_over_contract_demand(tid, rate, multiple):
    t = load(tid)
    assert excess_demand_rs(t, MD, CD, MD) == pytest.approx(multiple * rate * 100)
    assert excess_demand_rs(t, CD, CD, CD) == 0 and excess_demand_rs(t, 900, CD, 900) == 0


def test_msedcl_worked_example_on_the_bill():
    t = load("msedcl/ht-ia/2026-04-01")
    zones = {"A": 0.0, "B": 50000.0, "C": 150000.0, "D": 100000.0}
    b = bill(t, 1, zones, kwh=285000, billing_demand_kva=MD, contract_demand_kva=CD, hours=744, md_kva=MD)
    assert b["demand"] == pytest.approx(1100 * 650)              # the recorded demand at the normal rate
    assert b["excess_demand"] == pytest.approx(1.5 * 650 * 100)  # plus 150% on the 100 kVA excess
    base = sum(b[k] for k in t["duty"]["base"])
    assert b["duty"] == pytest.approx(0.075 * base)               # the excess line is outside the duty base
    assert "excess_demand" not in t["duty"]["base"]
    within = bill(t, 1, zones, kwh=285000, billing_demand_kva=CD, contract_demand_kva=CD, hours=744, md_kva=CD)
    assert within["excess_demand"] == 0


def test_gerc_rate_above_contract_demand_replaces_the_slab():
    t = load("gerc/htp-i/2026-04-01")
    slabs_up_to_cd = 150 * 500 + 260 * 500                         # 2,05,000 for the first 1,000 kVA
    assert demand_rs(t, MD) + excess_demand_rs(t, MD, CD, MD) == pytest.approx(slabs_up_to_cd + 555 * 100)


def test_overrun_stops_the_lf_incentive():
    t = load("msedcl/ht-ia/2026-04-01")
    zones = {"A": 0.0, "B": 200000.0, "C": 300000.0, "D": 100000.0}     # 600,000 kVAh on 800 kVA: LF ~100%
    ok = bill(t, 1, zones, kwh=570000, billing_demand_kva=800, contract_demand_kva=800, hours=744, md_kva=800)
    over = bill(t, 1, zones, kwh=570000, billing_demand_kva=810, contract_demand_kva=800, hours=744, md_kva=810)
    assert ok["lf_incentive"] < 0 and over["lf_incentive"] == 0


def test_cd_revision_rules():
    # MSEDCL: three overruns in a financial year, revised to the year's highest MD (SC21 Reg 7.6, PDF p.27)
    msedcl = load("msedcl/ht-ia/2026-04-01")
    two = {"2026-01": 1010, "2026-02": 1005, "2026-03": 990}
    r = cd_revision_risk(msedcl, two, CD)
    assert r["worst_overruns"] == 2 and not r["triggered"] and r["one_more_triggers"] and r["revised_kva"] is None
    r = cd_revision_risk(msedcl, {**two, "2026-03": 1001}, CD)
    assert r["triggered"] and r["revised_to"] == "highest" and r["revised_kva"] == 1010
    # a calendar year spanning two financial years counts them apart
    r = cd_revision_risk(msedcl, {"2026-01": 1010, "2026-02": 1010, "2026-04": 1010, "2026-05": 1010}, CD)
    assert r["overruns_by_year"] == {"FY2025-26": 2, "FY2026-27": 2} and not r["triggered"]
    # UPPCL: at least three in a financial year, revised to the lowest of them (7(ii)(c)(i), p.411)
    uppcl = load("uppcl/hv-2/2026-07-02")
    r = cd_revision_risk(uppcl, {"2026-04": 1030, "2026-09": 1010, "2027-03": 1020}, CD)
    assert r["overruns_by_year"] == {"FY2026-27": 3} and r["triggered"] and r["revised_kva"] == 1010
    # GERC: four overruns of 5% or more in a financial year, to the mean of the four (GSC 4.95, p.38)
    gerc = load("gerc/htp-i/2026-04-01")
    small = {f"2026-{m:02d}": 1040 for m in range(4, 10)}            # 4% over: not counted
    assert not cd_revision_risk(gerc, small, CD)["triggered"]
    big = {"2026-04": 1050, "2026-05": 1060, "2026-06": 1070, "2026-07": 1080, "2026-08": 1000}
    r = cd_revision_risk(gerc, big, CD)
    assert r["triggered"] and r["revised_kva"] == pytest.approx(1065)
    assert cd_revision_risk(load("tnerc/ht-ia/2025-07-01"), two, CD) is None
    assert cd_revision_risk(load("kerc/ht-2a/2026-04-01"), two, CD) is None


@pytest.mark.parametrize("tid, cd, floor_kva, billed", [
    ("msedcl/ht-ia/2025-07-01", 190, 142.5, 143),     # the solar sample bill
    ("msedcl/ht-ia/2024-04-01", 1010, 757.5, 758),    # the open-access sample bill
    ("kerc/ht-2a/2026-04-01", 700, 630.0, 630),
])
def test_billing_demand_in_whole_kva(tid, cd, floor_kva, billed):
    t = load(tid)
    bd, _ = billing_demand(t, {z: 10.0 for z in "ABCD"}, cd, [], whole_kva=True)
    assert billing_demand(t, {z: 10.0 for z in "ABCD"}, cd, [])[0] == pytest.approx(floor_kva)   # the model: continuous
    assert floor_kva == pytest.approx(t["billing_demand"]["cd_floor_pct"] / 100 * cd)
    assert bd == billed
    if "kerc" in tid:
        assert billing_demand(t, {"normal": 700.4}, 700, [], whole_kva=True)[0] == 700


def test_net_meter_follows_the_slot_rules():
    t = load("msedcl/ht-ia/2026-04-01")
    # solar-hour surplus offsets only solar hours (MERC Case 75 para 18.21)
    r = net_meter(t, 1, {"A": 100, "B": 50, "C": 200, "D": 300}, {"C": 900})
    assert r["billed_units"] == {"A": 100, "B": 50, "C": 0, "D": 300}
    assert r["credit_out"] == {"C": 700}
    # banked in the normal slots: drawn in normal and solar hours, never in the peak
    r = net_meter(t, 1, {"A": 0, "B": 0, "C": 80, "D": 300}, {"A": 100})
    assert r["billed_units"]["C"] == 0 and r["billed_units"]["D"] == 300 and r["credit_out"] == {"A": 20}
    # banked in the peak: drawn anywhere, the dearest zone first (ASSUMPTION)
    r = net_meter(t, 1, {"A": 100, "B": 0, "C": 100, "D": 50}, {"D": 120})
    assert r["billed_units"]["D"] == 0 and r["billed_units"]["A"] == 30 and r["billed_units"]["C"] == 100
    assert ("D", "D", 50) in r["applied"]
    # credit banked earlier in a zone is used before moving
    r = net_meter(t, 1, {"C": 100}, {}, credit_in={"C": 40})
    assert r["billed_units"]["C"] == 60


def test_kerc_scope_wording_names_the_reason():
    scope = load("kerc/ht-2a/2026-04-01")["provenance"]["scope"]
    assert "ADEETIE" in scope and "Belagavi" in scope

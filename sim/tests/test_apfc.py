"""APFC panel (P12): each tariff's power-factor clause as written, and the row re-billing the unit's bills at a
better PF. Worked examples per clause."""

import math

import pytest

from galai import tariff as tariffs
from galai.apfc import RS_PER_KVAR, kvar, row

MSEDCL, TNERC, GERC, KERC = ("msedcl/ht-ia/2026-04-01", "tnerc/ht-ia/2025-07-01", "gerc/htp-i/2026-04-01",
                             "kerc/ht-2a/2026-04-01")


@pytest.mark.parametrize("pf, share", [
    (0.95, 0.0), (0.90, 0.0), (0.88, 0.02),        # 1% per 0.01 from 0.90
    (0.84, 0.09),                                  # below 0.85: 1.5% per 0.01, from 0.90 (as written)
    (0.70, 0.40),                                  # below 0.75: 2% per 0.01, from 0.90
])
def test_tnerc_low_pf_compensation(pf, share):
    """TNERC_TO6 para 3.1.1.6, PDF p.22."""
    assert tariffs.pf_adjustment(tariffs.load(TNERC), pf) == pytest.approx((share, 0.0))


@pytest.mark.parametrize("pf, share", [
    (0.95, 0.0), (0.951, -0.005),                  # rebate 0.5% per 1% or part above 95%
    (0.99, -0.02), (0.90, 0.0),
    (0.885, 0.02),                                 # 1% per 1% or part below 90%: 1.5 points -> 2
    (0.84, 0.05 + 0.02),                           # 5 points to 85% at 1%, then 1 point at 2%
])
def test_gerc_pf_adjustment(pf, share):
    """GERC_TO27 tariff schedule para 11.6.1-11.6.2, PDF p.173."""
    assert tariffs.pf_adjustment(tariffs.load(GERC), pf) == pytest.approx((share, 0.0))


@pytest.mark.parametrize("pf, rs_kwh", [(0.95, 0.0), (0.8951, 0.0), (0.8949, 0.03), (0.87, 0.09)])
def test_kerc_surcharge_and_rounding(pf, rs_kwh):
    """KERC_A2 HT condition 2: 3 ps per kWh per 0.01 below 0.90; PF cut to 3 decimals then rounded to 2
    (0.8951 -> 0.895 -> 0.90; 0.8949 -> 0.894 -> 0.89)."""
    assert tariffs.pf_adjustment(tariffs.load(KERC), pf) == pytest.approx((0.0, rs_kwh))


def test_bill_line_only_when_pf_is_given():
    """The bill engine adds the line only when the caller gives the month's PF, so every bill and plan that
    does not (the model's days, the synthetic fleet) is unchanged. GERC's base is the energy line alone."""
    t = tariffs.load(GERC)
    zones = {z: 100_000.0 for z in {b["zone"] for b in tariffs.season(t, 1)["bands"]}}
    kwh = sum(zones.values())
    plain = tariffs.bill(t, 1, zones, kwh, 900.0)
    assert "pf_adjustment" not in plain
    b = tariffs.bill(t, 1, zones, kwh, 900.0, pf=0.99)
    assert b["pf_adjustment"] == pytest.approx(-0.02 * b["energy"])
    assert b["total"] == pytest.approx(plain["total"] + b["pf_adjustment"])
    assert "pf_adjustment" not in tariffs.bill(tariffs.load(MSEDCL), 1, {"B": 1e5}, 9.5e4, 900.0, pf=0.9)


def test_kvar_textbook():
    # 1,000 kW from 0.95 to 0.99: 1,000 x (tan(acos 0.95) - tan(acos 0.99)) = 186.5 kVAr
    assert kvar(1000, 0.95, 0.99) == pytest.approx(1000 * (math.sqrt(1 - .95 ** 2) / .95 - math.sqrt(1 - .99 ** 2) / .99))
    assert kvar(1000, 0.99, 0.97) == 0.0


def _bills(tid, pf, mds, units_kwh=300_000.0, cd=1650.0):
    t = tariffs.load(tid)
    zs = sorted({b["zone"] for b in tariffs.season(t, 1)["bands"]})
    out = []
    for k, md in enumerate(mds):
        m = f"2025-{4 + k:02d}" if k < 9 else f"2026-{k - 8:02d}"
        per = units_kwh / len(zs) / (pf if tariffs.bills_kvah(t) else 1.0)
        out.append({"month": m, "tariff_id": tid, "contract_demand_kva": cd, "kwh": units_kwh, "kvah": units_kwh / pf,
                    "pf": pf, "days": 30, "zone_units": {z: per for z in zs},
                    "zone_md_kva": {z: md for z in zs}, "md_kva": md, "billing_demand_kva": md})
    return out


def test_kvah_row_is_the_bill_engine_at_both_pfs():
    """MSEDCL, PF 0.95 every month, MD 1,500 kVA (above the 1,237.5 floor): at 0.99 each month's kVAh and kVA
    fall by 0.95 / 0.99; the saving is the difference of the two bills, month by month."""
    bills = _bills(MSEDCL, 0.95, [1500.0] * 12)
    r = row(bills)
    t = tariffs.load(MSEDCL)
    k = 0.95 / 0.99
    expect = 0.0
    for b in bills:
        mon = int(b["month"][5:])
        kw = dict(kwh=b["kwh"], contract_demand_kva=1650, hours=720)
        cur = tariffs.bill(t, mon, b["zone_units"], billing_demand_kva=1500, md_kva=1500, pf=0.95, **kw)
        new = tariffs.bill(t, mon, {z: u * k for z, u in b["zone_units"].items()},
                           billing_demand_kva=math.floor(1500 * k + 0.5), md_kva=1500 * k, pf=0.99, **kw)
        expect += cur["total"] - new["total"]
    assert r["saving_lakh_yr"] * 1e5 == pytest.approx(expect, rel=1e-9)
    assert r["kwh_t_cut_pct"] == 0 and not r["in_package"]
    assert r["added_kvar"] == pytest.approx(kvar(1500 * 0.95, 0.95, 0.99))
    assert r["capex_lakh_range"] == pytest.approx([r["added_kvar"] * p / 1e5 for p in RS_PER_KVAR])
    assert r["saving_lakh_yr_range"][0] < r["saving_lakh_yr"]      # 0.97 saves less than 0.99


def test_kwh_tariff_row_counts_the_clause_and_the_demand():
    """GERC at PF 0.951: the 0.5% rebate now, 2% at 0.99 (1.5 points more of energy charges), plus kVA."""
    bills = _bills(GERC, 0.951, [1500.0] * 12)
    r = row(bills)
    t = tariffs.load(GERC)
    energy = sum(tariffs.bill(t, int(b["month"][5:]), b["zone_units"], b["kwh"], 1500)["energy"] for b in bills)
    assert r["current_pf_adjustment_rs"] == pytest.approx(-0.005 * energy)
    assert r["pf_adjustment_cut_rs"] == pytest.approx(0.015 * energy)
    assert r["demand_cut_rs"] > 0


def test_row_says_where_its_pf_comes_from():
    """Printed bills: their own PF. Synthetic bills: drawn around the profile's PF, an ASSUMPTION (0.95)."""
    bills = _bills(MSEDCL, 0.95, [1500.0] * 12)
    assert row(bills)["pf_source"].startswith("the bills' own PF")
    synth = [dict(b, synthetic=True) for b in bills]
    src = row(synth)["pf_source"]
    assert src.startswith("synthetic bills") and "0.95" in src and "ASSUMPTION" in src and "BEE_MAP p.107" in src
    assert (row(synth)["pf_source_code"], row(synth)["pf_assumed"]) == ("synthetic", 0.95)
    assert (row(bills)["pf_source_code"], row(bills)["pf_assumed"]) == ("bills", None)

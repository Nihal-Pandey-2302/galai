"""The tariff library: every file loads, and MSEDCL rebuilds a real bill.

The bill is MSEDCL's public HT-IA sample for Dec 2025
(mahadiscom.in/wp-content/uploads/2026/01/510_202512_normal.pdf). Its zone
units come from page 2: zone C 7,825 U and zone D 6,788 U are fixed by the
printed ToD charges (Rs -16,980.25 and Rs 14,729.96 at 25% of 8.68), and
zones A and B (18.34% and 12.47%) share the remaining 6,508 U.
"""

import pytest

from galai.baselines import as_moulds_come
from galai.evaluate import energy_profile
from galai.scenarios import TARIFFS, naive_start
from galai.shop import WINDOWS, build_shop
from galai.tariff import (SLOTS, annual_billing_demand, billing_demand, bill, kwh_price, library, load,
                          price_vector, zones)

MSEDCL = load("msedcl/ht-ia/2025-07-01")   # FY2025-26, the bill's tariff
DEC25 = {"A": 3874, "B": 2634, "C": 7825, "D": 6788}   # kVAh, sums to 21,121


@pytest.mark.parametrize("tid", library())
def test_library_files_load(tid):
    t = load(tid)
    assert t["id"] == tid
    assert len(zones(t, 1)) == SLOTS


def test_msedcl_rebuilds_dec_2025_bill():
    b = bill(MSEDCL, 12, DEC25, kwh=20128, billing_demand_kva=210)
    printed = {   # page 3, Rs
        "demand": 126000.00, "wheeling": 15629.54, "energy": 183330.28, "tod": -2250.29,
        "fac": 2112.10, "duty": 24361.62, "tax_on_sale": 5615.71, "total": 354798.96,
    }
    for line, rs in printed.items():
        assert b[line] == pytest.approx(rs, abs=0.02), line


def test_msedcl_dec_2025_billing_demand():
    # page 2: zone MD A 67, B 123, C 95, D 67; MD except zone A 123; 75% of the
    # preceding 11-month high 89 (Nov); 75% of CD 210; billed 210
    md = {"A": 67, "B": 123, "C": 95, "D": 67}
    bd, _ = billing_demand(MSEDCL, md, 280, history=[89 / 0.75])
    assert bd == pytest.approx(210)
    # without the CD floor, the parts of the rule show
    t = dict(MSEDCL, billing_demand=dict(MSEDCL["billing_demand"], cd_floor_pct=0))
    assert billing_demand(t, md, 280, history=[89 / 0.75])[0] == pytest.approx(123)
    assert billing_demand(t, {"A": 300, "B": 60, "C": 50, "D": 40}, 280, history=[89 / 0.75])[0] == pytest.approx(89)


def test_ratchet_carries_a_high_month():
    t = dict(MSEDCL, billing_demand=dict(MSEDCL["billing_demand"], cd_floor_pct=0))
    assert billing_demand(t, {"B": 100}, 280, history=[400] + [100] * 10)[0] == pytest.approx(300)
    assert billing_demand(t, {"B": 100}, 280, history=[400] + [100] * 11)[0] == pytest.approx(100)


@pytest.mark.parametrize("key", list(TARIFFS))
@pytest.mark.parametrize("month", [1, 6])
def test_slot_prices_agree_with_the_bill(key, month):
    """kwh_price (scheduler, day evaluator) and bill (monthly check) price a day identically."""
    t, shop, win = TARIFFS[key], build_shop(), WINDOWS["day_07_23"]
    kwh = energy_profile(as_moulds_come(shop, win), shop, win)
    by_slot = sum(k * p for k, p in zip(kwh, kwh_price(t, shop.pf, month=month)))
    units: dict[str, float] = {}
    for z, k in zip(zones(t, month), kwh):
        units[z] = units.get(z, 0.0) + (k / shop.pf if t["billing_unit"] == "kVAh" else k)
    b = bill(t, month, units, kwh=sum(kwh), billing_demand_kva=0)
    assert by_slot == pytest.approx(b["total"], rel=1e-12)


def test_year_price_weights_seasons_by_months():
    pf = 0.95
    year = kwh_price(MSEDCL, pf)
    months = [kwh_price(MSEDCL, pf, month=m) for m in range(1, 13)]
    assert year == pytest.approx([sum(col) / 12 for col in zip(*months)])
    noon = 48
    assert price_vector(MSEDCL)[noon] == pytest.approx(8.68 * 0.80 + 0.74)   # zone C -15% / -25%


def test_zone_a_md_not_billed():
    """Melting only at night: MD in zone A sets no billing demand above the CD floor."""
    load_kw = [1200 if i < 24 else 200 for i in range(SLOTS)]
    bd = annual_billing_demand(MSEDCL, load_kw, pf=1.0, contract_demand_kva=1000)
    assert bd == pytest.approx([750] * 12)


def test_naive_rule_opens_with_the_cheap_band():
    shop, win = build_shop(), WINDOWS["day_07_23"]
    assert naive_start(shop, TARIFFS["msedcl"], win) == 36   # 09:00 zone C
    assert naive_start(shop, TARIFFS["tnerc"], win) == 40    # 10:00, after the morning peak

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
from galai.tariff import (SLOTS, annual_billing_demand, billing_demand, bill, kwh_price, lf_incentive_frac, library, load,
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


def rule(t, **kw):
    return dict(t, billing_demand=dict(t["billing_demand"], **kw))


DEC25_MD = {"A": 67, "B": 123, "C": 95, "D": 67}   # page 2, kVA


def test_msedcl_dec_2025_billing_demand_as_billed():
    # page 2: MD except zone A 123; 75% of the preceding 11-month high 89 (Nov);
    # 75% of CD 210; billed 210. The bill runs the ratchet on recorded MD.
    bill_practice = rule(MSEDCL, ratchet_basis="counted_md")
    bd, basis = billing_demand(bill_practice, DEC25_MD, 280, history=[89 / 0.75])
    assert bd == pytest.approx(210)
    assert basis == pytest.approx(123)              # what this month adds to the look-back
    no_floor = rule(bill_practice, cd_floor_pct=0)
    assert billing_demand(no_floor, DEC25_MD, 280, history=[89 / 0.75])[0] == pytest.approx(123)
    assert billing_demand(no_floor, {"A": 300, "B": 60, "C": 50, "D": 40}, 280, history=[89 / 0.75])[0] == pytest.approx(89)


def test_msedcl_dec_2025_billing_demand_per_order():
    # The order's ratchet looks back at billing demand: eleven months floored at
    # 210 give 157.5, still under the 210 floor, so the bill's 210 stands.
    assert MSEDCL["billing_demand"]["ratchet_basis"] == "billing_demand"
    bd, basis = billing_demand(MSEDCL, DEC25_MD, 280, history=[210] * 11)
    assert bd == pytest.approx(210)
    assert basis == pytest.approx(210)


def test_ratchet_carries_a_high_month_capped_at_cd():
    t = rule(MSEDCL, cd_floor_pct=0)
    assert billing_demand(t, {"B": 100}, 500, history=[400] + [100] * 10)[0] == pytest.approx(300)
    assert billing_demand(t, {"B": 100}, 500, history=[400] + [100] * 11)[0] == pytest.approx(100)
    # "subject to the limit of Contract Demand"
    assert billing_demand(t, {"B": 100}, 280, history=[400] + [100] * 10)[0] == pytest.approx(280)


def test_tax_on_sale_by_area():
    city = load("msedcl/ht-ia/2025-07-01", area="city")
    assert bill(city, 12, DEC25, kwh=20128, billing_demand_kva=210)["tax_on_sale"] == pytest.approx(20128 * 0.2894)
    assert MSEDCL["options_applied"] == {"area": "non_city"}
    with pytest.raises(ValueError):
        load("msedcl/ht-ia/2025-07-01", zone="x")


@pytest.mark.parametrize("lf, frac", [(10, 0), (75, 0), (80, 0.0375), (85, 0.075), (90, 0.125), (95, 0.15), (100, 0.15)])
def test_lf_incentive_steps(lf, frac):
    # 0.75% per point 75-85, 1% per point above 85, ceiling 15% (MYT p.784-785)
    assert lf_incentive_frac(MSEDCL, lf) == pytest.approx(frac)


def test_lf_incentive_on_the_bill():
    # Dec 2025: LF = 21,121 / (280 x 744 h) = 10%, no incentive
    b = bill(MSEDCL, 12, DEC25, kwh=20128, billing_demand_kva=210, contract_demand_kva=280, hours=744)
    assert b["lf_incentive"] == 0 and b["total"] == pytest.approx(354798.96, abs=0.02)
    # the same units on a 32 kVA CD run at 88.7% LF: 7.5% + 3.7% of energy charges
    b = bill(MSEDCL, 12, DEC25, kwh=20128, billing_demand_kva=32, contract_demand_kva=32, hours=744)
    lf = 100 * 21121 / (32 * 744)
    assert b["lf_incentive"] == pytest.approx(-(7.5 + (lf - 85)) / 100 * 21121 * 8.68)
    assert bill(MSEDCL, 12, DEC25, kwh=20128, billing_demand_kva=32, contract_demand_kva=32, hours=744,
                prompt_payment=False)["lf_incentive"] == 0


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

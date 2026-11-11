"""Two more of MSEDCL's public sample bills, reproduced line by line.

- fixtures/bills/msedcl_ht-ia_2025-12_solar.pdf: an HT-IA unit with rooftop
  solar under net metering, Dec 2025
  (https://www.mahadiscom.in/wp-content/uploads/2026/01/510_202512_solar.pdf)
- fixtures/bills/msedcl_ht-ia_2024-11_open-access.pdf: an HT-IA unit drawing
  wind power under medium-term open access, Nov 2024 (pre-April-2025 tariff)
  (https://mahadiscom.in/consumer/wp-content/uploads/2024/12/155-519_170019002163_202411-oa-print1.pdf)

Every MSEDCL supply line of both reproduces to the paisa. Of the open-access
lines, wheeling and operating charges reproduce from sourced rates, the
transmission charge only at its printed rate (source NOT FOUND), and the duty
on open-access energy does not reproduce. The .txt files are `pdftotext
-layout` of the PDFs, so these tests run without poppler.
"""

from pathlib import Path

import pytest

from galai.bill import read_bill, reconcile

FIX = Path(__file__).parent / "fixtures" / "bills"
SOLAR = (FIX / "msedcl_ht-ia_2025-12_solar.txt").read_text()
OA = (FIX / "msedcl_ht-ia_2024-11_open-access.txt").read_text()


@pytest.fixture(scope="module")
def solar():
    return read_bill(SOLAR)


@pytest.fixture(scope="module")
def oa():
    return read_bill(OA)


def test_solar_bill_reproduces_to_the_paisa(solar):
    r = reconcile(solar)
    assert r["ok"], r["lines"]
    printed = {"demand": 85800.00, "energy": 40717.88, "tod": 10181.64, "wheeling": 3471.34, "fac": 469.10,
               "duty": 10548.00, "tax_on_sale": 1261.64, "total": 152449.60, "ppd": -1406.00}
    for k, v in printed.items():
        assert r["lines"][k]["model"] == pytest.approx(v, abs=0.011), k


def test_solar_bill_rules_inferred_from_it(solar):
    # billing demand 75% x 190 kVA = 142.5, billed as 143 (whole kVA, half up)
    assert solar["billing_demand_kva"] == 143
    # ToD units: all 4,692 in zone D; the energy charge uses the total, 4,691 kVAh
    assert solar["zone_units"] == {"A": 0.0, "B": 0.0, "C": 0.0, "D": 4692.0}
    assert solar["kvah"] == 4691
    # tax on sale on round(4,691 x 0.964) = 4,522 units, not the printed 4,523 kWh
    assert solar["kwh"] == 4523 and round(solar["kvah"] * solar["pf"]) == 4522
    # meter replaced on 26/12: the bill month's 31 days are used, with a warning
    assert solar["days"] == 31 and any("meter readings cover 5 days" in w for w in solar["warnings"])


def test_open_access_bill_msedcl_part_to_the_paisa(oa):
    assert oa["tariff_id"] == "msedcl/ht-ia/2024-04-01" and oa["month"] == "2024-11"
    # the old ToD as MSEDCL bills it: A 22-06, B 06-09 and 12-18, C 09-12, D 18-22
    assert oa["zone_units"] == {"A": 20098.0, "B": 16497.0, "C": 2970.0, "D": 9557.0}
    assert oa["billing_demand_kva"] == 758             # 75% x 1,010 kVA = 757.5, half up
    r = reconcile(oa)
    assert r["ok"], r["lines"]
    printed = {"demand": 416142.00, "energy": 410668.28, "tod": -17258.30, "fac": 31929.95, "wheeling": 29473.80,
               "duty": 65321.68, "tax_on_sale": 8960.19, "tcs": 1528.48, "total": 946766.08}
    for k, v in printed.items():
        assert r["lines"][k]["model"] == pytest.approx(v, abs=0.011), k
    assert r["lines"]["tcs"]["as_printed"]


def test_open_access_part_says_what_it_reproduces(oa):
    b = reconcile(oa)["open_access"]["lines"]
    assert b["wheeling"]["status"] == "reproduced" and b["wheeling"]["diff"] == 0
    assert b["operating"]["status"] == "reproduced" and b["operating"]["model"] == 30900
    assert b["transmission"]["status"] == "rate as printed" and "NOT FOUND" in b["transmission"]["why"]
    assert b["duty"]["status"] == "not reproduced" and b["duty"]["model"] is None
    oa_kvah = oa["open_access"]["kvah"]
    assert oa_kvah == 77120
    # the OA kVAh is also drawal / PF less MSEDCL's kVAh: 1,20,941 / 0.958 - 49,123
    assert oa["drawal_kwh"] / oa["pf"] - oa["kvah"] == pytest.approx(oa_kvah, abs=0.5)

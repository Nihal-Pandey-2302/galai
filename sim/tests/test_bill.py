"""The bill reader on MSEDCL's public HT-IA sample bill (Dec 2025).

The PDF (fixtures/bills/msedcl_ht-ia_2025-12.pdf) is mahadiscom.in's sample,
https://www.mahadiscom.in/wp-content/uploads/2026/01/510_202512_normal.pdf, a
scan with an OCR text layer. The .txt beside it is `pdftotext -layout` of it,
so the text tests run without poppler.
"""

import shutil
from pathlib import Path

import pytest

from galai.bill import bill_record, read_bill, reconcile, tariff_for

FIX = Path(__file__).parent / "fixtures" / "bills"
PDF = FIX / "msedcl_ht-ia_2025-12.pdf"
TXT = FIX / "msedcl_ht-ia_2025-12.txt"
needs_poppler = pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext (poppler-utils) not installed")

PRINTED = {   # page 3, Rs
    "demand": 126000.00, "wheeling": 15629.54, "energy": 183330.28, "tod": -2250.29, "fac": 2112.10,
    "duty": 24361.62, "tax_on_sale": 5615.71, "total": 354798.96,
}


@pytest.fixture(scope="module")
def from_text():
    return read_bill(TXT.read_text())


@pytest.fixture(scope="module")
def from_pdf():
    if shutil.which("pdftotext") is None:
        pytest.skip("pdftotext not installed")
    return read_bill(PDF)


def test_header_and_meter(from_text):
    b = from_text
    assert b["month"] == "2025-12"
    assert b["tariff_code"] == "155" and b["category"] == "HT-IA"
    assert b["tariff_id"] == "msedcl/ht-ia/2025-07-01"           # in force on 1 Dec 2025
    assert (b["kwh"], b["kvah"], b["rkvah_lag"], b["rkvah_lead"], b["md_kva"]) == (20128, 21121, 3757, 177, 123)
    assert b["contract_demand_kva"] == 280 and b["days"] == 31 and b["pf"] == 0.953
    assert b["area"] == "non_city"


def test_billing_demand_inputs(from_text):
    b = from_text
    assert b["billing_demand_kva"] == 210
    assert b["billing_demand_inputs"] == {"md_counted_kva": 123, "ratchet_kva": 89, "ratchet_month": "Nov",
                                          "cd_floor_kva": 210}


def test_zone_units_recovered_from_cut_short_ocr(from_text):
    """The OCR layer prints zone units cut short (3,87 for 3,874). C and D come
    from their ToD charges, A and B from their printed shares; all sum to kVAh."""
    b = from_text
    assert b["zone_units"] == {"A": 3874, "B": 2634, "C": 7825, "D": 6788}
    assert sum(b["zone_units"].values()) == b["kvah"]
    assert b["source"]["zone_units.C"].startswith("ToD charge")
    assert b["source"]["zone_units.A"].startswith("share 18.34%")
    assert b["tod_rs"]["C"] == -16980.25 and b["tod_rs"]["D"] == 14729.96


def test_every_charge_line_and_the_ocr_fix(from_text):
    b = from_text
    for line, rs in PRINTED.items():
        assert b["charges"][line] == pytest.approx(rs, abs=0.005), line
    # three '|0.00' cells read as '10.00'; the printed total decides
    assert b["charges"]["excess_demand"] == b["charges"]["tcs"] == b["charges"]["debit_adjustment"] == 0
    assert any(w.startswith("OCR:") for w in b["warnings"])
    assert b["rates"] == {"energy": 8.68, "demand": 600, "wheeling": 0.74, "fac": 10.0, "tax_on_sale": 27.9}
    assert b["duty"] == {"base_rs": 324821.63, "pct": 7.5}


def test_parsed_bill_reconciles_to_the_paisa(from_text):
    """The parsed units, demand and rates, fed to tariff.bill(), rebuild every printed line."""
    r = reconcile(from_text)
    assert r["ok"], r["lines"]
    for line in PRINTED:
        assert abs(r["lines"][line]["diff"]) <= 0.01, line


def test_text_layer_alone_cannot_place_the_zone_md_bars(from_text):
    assert from_text["zone_md_kva"] == {"A": None, "B": None, "C": None, "D": None}
    assert {"zone_md_kva.A", "tonnage", "operating_days"} <= set(from_text["missing"])


@needs_poppler
def test_pdf_reads_the_zone_md_bars_it_can(from_pdf):
    """Word positions place the bars' values over the zone letters. The OCR
    layer has 123 (B) and 95 (C); A and D (67 each on the image) are not in
    it, so the form asks for them."""
    b = from_pdf
    assert b["zone_md_kva"] == {"A": None, "B": 123, "C": 95, "D": None}
    assert b["missing"][:2] == ["zone_md_kva.A", "zone_md_kva.D"]
    assert reconcile(b)["ok"]


def test_manual_entry_uses_the_same_record():
    b = bill_record("2025-12", kwh=20128, zone_units={"A": 3874, "B": 2634, "C": 7825, "D": 6788},
                    billing_demand_kva=210, contract_demand_kva=280, tariff_id="msedcl/ht-ia/2025-07-01",
                    zone_md_kva={"A": 67, "B": 123, "C": 95, "D": 67},
                    rates={"energy": 8.68, "tax_on_sale": 27.9}, charges=dict(PRINTED))
    assert b["kvah"] == 21121 and b["md_kva"] == 123 and b["days"] == 31
    assert reconcile(b)["ok"]
    with pytest.raises(ValueError):
        bill_record("2025-12", kwh=20128, zone_units={"A": 1, "B": 1, "C": 1, "D": 1}, billing_demand_kva=210,
                    contract_demand_kva=280, tariff_id="msedcl/ht-ia/2025-07-01", kvah=21121)


def test_tariff_in_force_by_month():
    assert tariff_for("msedcl/ht-ia", "2026-05") == "msedcl/ht-ia/2026-04-01"
    assert tariff_for("msedcl/ht-ia", "2026-03") == "msedcl/ht-ia/2025-07-01"
    with pytest.raises(ValueError):
        tariff_for("msedcl/ht-ia", "2020-01")

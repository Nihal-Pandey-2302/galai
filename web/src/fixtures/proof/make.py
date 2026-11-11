"""Fixtures for the proof pages (s18), in the shape `galai demo-data` writes (agreed with its author): the public bills checked line by line (/demo/bill) and a savings
verification report (/u/:unit/mv), until `galai demo-data` writes demo/bill_check.json and
units/<key>.mv.json. bill_check.json: this script, the same code as the tests (bill.read_bill +
bill.reconcile on the public sample bills; tests/test_tariff.py, tests/test_bills_public.py).
mv.json: a sample of demo-data's own output (Kolhapur small, 12 simulated Galai months), copied as is.
Run from sim/ (a tree that has the bills: 1c adds the solar and open-access ones):

    uv run python ../web/src/fixtures/proof/make.py OUT_DIR
"""

import json
import sys
from pathlib import Path

SIM = Path.cwd()
sys.path.insert(0, str(SIM / "tests"))

from galai.bill import read_bill, reconcile  # noqa: E402

BILLS = [  # (fixture, kind, source URL)
    ("msedcl_ht-ia_2025-12", "normal",
     "https://www.mahadiscom.in/wp-content/uploads/2026/01/510_202512_normal.pdf"),
    ("msedcl_ht-ia_2025-12_solar", "solar",
     "https://www.mahadiscom.in/wp-content/uploads/2026/01/510_202512_solar.pdf"),
    ("msedcl_ht-ia_2024-11_open-access", "open_access",
     "https://mahadiscom.in/consumer/wp-content/uploads/2024/12/155-519_170019002163_202411-oa-print1.pdf"),
]
TITLES = {"normal": "MSEDCL sample HT-IA bill, Dec 2025", "solar": "MSEDCL sample HT-IA bill with rooftop solar, Dec 2025",
          "open_access": "MSEDCL sample HT-IA bill with open access, Nov 2024"}


def verdict(x: dict) -> str:
    if x.get("as_printed"):
        return "as printed"
    if x["printed"] is None:
        return "not printed"
    return "match" if abs(x["diff"]) <= 0.01 else "differs"


def bill_check() -> dict:
    out = []
    for name, kind, url in BILLS:
        f = SIM / "tests" / "fixtures" / "bills" / f"{name}.txt"
        if not f.exists():
            print(f"  {name}: not in this tree, skipped")
            continue
        b = read_bill(f.read_text())
        r = reconcile(b)
        keys = [k for k in r["lines"] if k != "total"] + ["total"]
        out.append({
            "id": name, "kind": kind, "title": TITLES[kind], "source_url": url,
            "month": b["month"], "tariff_id": r["tariff_id"], "ok": r["ok"],
            "lines": [{"line": k, "printed": r["lines"][k]["printed"], "engine": r["lines"][k]["model"],
                       "diff": r["lines"][k]["diff"], "verdict": verdict(r["lines"][k])} for k in keys],
            "inferred": [{"field": k, "label": v} for k, v in (b.get("source") or {}).items()],
            "billing_demand": {"billed_kva": b.get("billing_demand_kva"), "inputs": b.get("billing_demand_inputs")},
            "warnings": b.get("warnings") or [],
            **({"open_access": r["open_access"]} if "open_access" in r else {}),
        })
        print(f"  {name}: ok={r['ok']} lines={len(keys)}" + (" + open access" if "open_access" in r else ""))
    return {"sample": True, "precomputed": True, "synthetic": False, "public": True,
            "generated_by": "web/src/fixtures/proof/make.py", "bills": out}


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    (out / "bill_check.json").write_text(json.dumps(bill_check(), ensure_ascii=False, indent=1))
    print("written to", out)

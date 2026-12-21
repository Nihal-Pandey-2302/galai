"""`galai bill-reader`: the bill reader on its demo inputs; writes data/bill_reader.json and the static
demo's copy (web/public/demo/bill_reader.json).

Every input is a public MSEDCL sample bill (tests/fixtures/bills, sources in test_bills_public.py and
test_tariff.py) or made only from their pages; nothing is typed in:

    text layer   the three public PDFs as uploaded: their text layer is read by pdftotext, no SIE call
    sie          page images of the public PDFs (pages 1-3 at DPI), read by SIE as a photo or scan would be
    photo        a simulated phone photo, made from MSEDCL's public sample PDF by a script (tilt, shadow,
                 blur, JPEG; tests/fixtures/bills/photo/make_photos.py), consumer number and name blanked.
                 Not a camera photo. Real photos, if added, become a separate input with their own label
    bad          a deliberate mistake: pages 1-2 of one bill with page 3 of another (both Dec 2025);
                 it must be flagged, with the lines that disagree

By default the SIE calls are replayed from tests/fixtures/sie/bill_reader.json (no key needed);
`--record` makes the missing ones live (metered) and adds them to that file. The figures (read,
accepted, flagged, median latency, cost per bill) are counted from the calls the fixture recorded.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from pathlib import Path

from . import bill_reader as br

ROOT = Path(__file__).resolve().parents[3]
BILLS = ROOT / "sim" / "tests" / "fixtures" / "bills"
FIXTURE = ROOT / "sim" / "tests" / "fixtures" / "sie" / "bill_reader.json"
OUT = ROOT / "data" / "bill_reader.json"
DEMO_OUT = ROOT / "web" / "public" / "demo" / "bill_reader.json"

DEC = "msedcl_ht-ia_2025-12.pdf"
SOLAR = "msedcl_ht-ia_2025-12_solar.pdf"
OA = "msedcl_ht-ia_2024-11_open-access.pdf"
SOURCES = {
    DEC: "https://www.mahadiscom.in/wp-content/uploads/2026/01/510_202512.pdf",
    SOLAR: "https://www.mahadiscom.in/wp-content/uploads/2026/01/510_202512_solar.pdf",
    OA: "https://mahadiscom.in/consumer/wp-content/uploads/2024/12/155-519_170019002163_202411-oa-print1.pdf",
}

# id, kind, label, pages [(pdf, page)] or a photo folder, expected verdict (a test checks it)
INPUTS = [
    {"id": "text-2025-12", "kind": "text layer", "label": "MSEDCL public sample bill, HT-IA, Dec 2025 (PDF)",
     "pdf": DEC, "expect": "accepted"},
    {"id": "text-2025-12-solar", "kind": "text layer",
     "label": "MSEDCL public sample bill, HT-IA with rooftop solar, Dec 2025 (PDF)", "pdf": SOLAR,
     "expect": "accepted"},
    {"id": "text-2024-11-oa", "kind": "text layer",
     "label": "MSEDCL public sample bill, HT-IA with open access, Nov 2024 (PDF)", "pdf": OA, "expect": "accepted"},
    {"id": "sie-2025-12", "kind": "sie", "label": "The Dec 2025 public bill as page images (pages 1-3)",
     "pages": [(DEC, 1), (DEC, 2), (DEC, 3)], "expect": "accepted"},
    {"id": "sie-2025-12-solar", "kind": "sie",
     "label": "The Dec 2025 rooftop-solar public bill as page images (pages 1-3)",
     "pages": [(SOLAR, 1), (SOLAR, 2), (SOLAR, 3)], "expect": "accepted"},
    {"id": "photo-2025-12-simulated", "kind": "photo",
     "label": ("A simulated phone photo, made from MSEDCL's public sample PDF by a script (tilt, shadow, blur, "
               "JPEG): the Dec 2025 bill, pages 1-3, consumer number and name blanked"),
     "photos": "photo/2025-12", "source": DEC, "expect": "accepted",
     "note": ("the OCR left page 2's ToD pie chart as a picture, so the first pass has no zone units and is "
              "flagged for them; a second look at that page (the extraction model's image input) reads the "
              "four figures, and reconcile then rebuilds every line to the paisa"),
     # the onboarding fallback when a second look cannot read them either: the owner types the four
     # figures printed on the chart, and reconcile runs again
     "completion": {"zone_units": {"A": 3874, "B": 2634, "C": 7825, "D": 6788},
                    "label": "typed from the printed chart (page 2, TOD Consumption Breakup)"}},
    {"id": "bad-mixed-pages", "kind": "bad",
     "label": "Deliberate mistake: pages 1-2 of the Dec 2025 bill with page 3 of the rooftop-solar bill",
     "pages": [(DEC, 1), (DEC, 2), (SOLAR, 3)], "expect": "flagged"},
]

# OCR models tried on the same pages (the extraction model fixed): each trial reads the input again with
# that OCR model; the data file keeps every trial's verdict, latency and credits side by side.
OCR_TRIALS = [("sie-2025-12", "lightonai/LightOnOCR-2-1B")]

# the second-look trial (22 Dec): the extraction model's image input on page 2 of the simulated photo,
# a hand-placed crop of the ToD chart (px box) and the whole page; the reader uses the whole page
CHART_TRIALS = [("crop of the ToD chart", (140, 870, 725, 1285)), ("whole page 2", None)]

_render_cache: dict[str, list[bytes]] = {}


def _page(pdf: str, n: int, render: bool = True) -> tuple[bytes, str, str]:
    """Page n of a public PDF as JPEG at DPI, keyed by the PDF's sha256 (not the JPEG's: renders differ
    between poppler versions). A replay needs only the key, so it renders nothing."""
    data = (BILLS / pdf).read_bytes()
    if render and pdf not in _render_cache:
        _render_cache[pdf] = br.pdf_pages(data)
    img = _render_cache[pdf][n - 1] if render else b""
    return img, "jpeg", f"pdf:{hashlib.sha256(data).hexdigest()}:p{n}:dpi{br.DPI}"


def photos(inp: dict) -> list[Path]:
    d = BILLS / inp["photos"]
    return sorted(p for p in d.glob("*") if p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")) if d.exists() else []


def read_input(inp: dict, client, ocr_model: str = br.OCR_MODEL) -> dict | None:
    if inp["kind"] == "text layer":
        return br.read([(BILLS / inp["pdf"]).read_bytes()], client, label=inp["label"])
    if inp["kind"] == "photo":
        files = photos(inp)
        if not files:
            return None
        out = br.read([p.read_bytes() for p in files], client, label=inp["label"])
        if "completion" in inp:          # the same photo with no second look, completed by typed figures
            first = br.read([p.read_bytes() for p in files], client, label=inp["label"], second_look=False)
            c = br.complete(first["record"], {k: v for k, v in inp["completion"].items() if k != "label"})
            out["completion"] = {"label": inp["completion"]["label"], "typed": inp["completion"]["zone_units"],
                                 "before": first["verdict"], "after": c["verdict"],
                                 "lines": [{"line": k, "printed": x["printed"], "engine": x["model"],
                                            "diff": x["diff"]} for k, x in (c["reconcile"] or {"lines": {}})["lines"].items()]}
        return out
    render = not isinstance(client, br.Replay)
    return br.read_pages([_page(pdf, n, render) for pdf, n in inp["pages"]], client, label=inp["label"],
                         ocr_model=ocr_model)


def _row(inp: dict, out: dict) -> dict:
    b, r, v, rd = out["record"], out["reconcile"], out["verdict"], out["read"]
    pdfs = sorted({p for p, _ in inp.get("pages", [])} | ({inp["pdf"]} if "pdf" in inp else set())
                  | ({inp["source"]} if "source" in inp else set()))
    return {
        "id": inp["id"], "kind": inp["kind"], "label": inp["label"], "expect": inp["expect"],
        "note": inp.get("note"),
        "sources": [{"file": p, "url": SOURCES[p]} for p in pdfs],
        "pages": [f"{p} p{n}" for p, n in inp.get("pages", [])] or None,
        "reader": rd["reader"], "ocr_model": rd.get("ocr_model"), "extract_model": rd.get("extract_model"),
        # SIE time as recorded (slowest page, then the extraction); the text layer's wall time is not a recorded figure
        "ms": rd.get("bill_ms"), "calls": rd["calls"], "credits": rd.get("credits", 0), "usd": rd.get("usd", 0.0),
        "verdict": v,
        "month": b and b["month"], "tariff_id": b and b["tariff_id"],
        "fields": None if b is None else {
            "kwh": b["kwh"], "kvah": b["kvah"], "md_kva": b["md_kva"], "billing_demand_kva": b["billing_demand_kva"],
            "contract_demand_kva": b["contract_demand_kva"], "pf": b["pf"], "zone_units": b["zone_units"],
            "zone_md_kva": b["zone_md_kva"], "rates": b["rates"], "days": b["days"]},
        "warnings": [] if b is None else b["warnings"],
        "repairs": [] if b is None else b.get("repairs", []),
        "first_pass": rd.get("first_pass"), "second_look": None if b is None else b.get("second_look"),
        "completion": out.get("completion"),
        "lines": None if not r else [
            {"line": k, "printed": x["printed"], "engine": x["model"], "diff": x["diff"]} for k, x in r["lines"].items()],
    }


def summarise(rows: list[dict], pending: list[str]) -> dict:
    sie_rows = [r for r in rows if r["reader"] == "sie"]
    good = [r for r in sie_rows if r["kind"] != "bad"]
    ms = [r["ms"] for r in sie_rows]
    ocr = [c["latency_ms"] for r in sie_rows for c in r["calls"] if c["kind"] == "ocr"]
    ext = [c["latency_ms"] for r in sie_rows for c in r["calls"] if c["kind"] == "extract"]
    pages = sum(1 for r in sie_rows for c in r["calls"] if c["kind"] == "ocr")
    usd = sum(r["usd"] for r in sie_rows)
    return {
        "all": {"read": len(rows), "accepted": sum(r["verdict"]["accepted"] for r in rows),
                "flagged": sum(not r["verdict"]["accepted"] for r in rows),
                "as_expected": sum((r["verdict"]["status"] == r["expect"]) for r in rows)},
        "text_layer": {"read": sum(r["reader"] == "pdftotext" for r in rows),
                       "accepted": sum(r["reader"] == "pdftotext" and r["verdict"]["accepted"] for r in rows),
                       "sie_calls": 0},
        "sie": {
            "read": len(sie_rows), "accepted": sum(r["verdict"]["accepted"] for r in sie_rows),
            "flagged": sum(not r["verdict"]["accepted"] for r in sie_rows),
            "repaired": sum(bool(r["repairs"]) for r in sie_rows),
            "repaired_accepted": sum(bool(r["repairs"]) and r["verdict"]["accepted"] for r in sie_rows),
            "good_inputs_accepted": f"{sum(r['verdict']['accepted'] for r in good)} of {len(good)}",
            "second_look": sum(bool(r["second_look"]) for r in sie_rows),
            "second_look_accepted": sum(bool(r["second_look"]) and r["verdict"]["accepted"] for r in sie_rows),
            "flagged_unread": sum(r["verdict"]["reason"] == "unread" for r in sie_rows),
            "flagged_line_differs": sum(r["verdict"]["reason"] == "line differs" for r in sie_rows),
            "bad_inputs_flagged": f"{sum(not r['verdict']['accepted'] for r in sie_rows if r['kind'] == 'bad')} of "
                                  f"{sum(r['kind'] == 'bad' for r in sie_rows)}",
            "pages": pages, "calls": sum(len(r["calls"]) for r in sie_rows),
            "median_ms_per_bill": statistics.median(ms) if ms else None,
            "median_ms_ocr_page": statistics.median(ocr) if ocr else None,
            "median_ms_extract": statistics.median(ext) if ext else None,
            "credits": sum(r["credits"] for r in sie_rows),
            "usd_total": round(usd, 6),
            "usd_per_bill": round(usd / len(sie_rows), 6) if sie_rows else None,
            "usd_per_page": round(sum(c["usd"] or 0 for r in sie_rows for c in r["calls"] if c["kind"] == "ocr")
                                  / pages, 6) if pages else None,
        },
        "pending": pending,
    }


def run(client) -> dict:
    rows, pending = [], []
    for inp in INPUTS:
        out = read_input(inp, client)
        if out is None:
            pending.append(inp["id"])
            continue
        rows.append(_row(inp, out))
    trials = []
    for inp_id, model in OCR_TRIALS:
        inp = next(i for i in INPUTS if i["id"] == inp_id)
        for m in (br.OCR_MODEL, model):
            try:
                row = _row(inp, read_input(inp, client, m))
            except KeyError:                      # not recorded yet: run with --record
                continue
            ocr = [c for c in row["calls"] if c["kind"] == "ocr"]
            trials.append({"input": inp_id, "ocr_model": m, "status": row["verdict"]["status"], "ms": row["ms"],
                           "ocr_ms": [c["latency_ms"] for c in ocr], "credits": row["credits"], "usd": row["usd"],
                           "lines_differ": [x["line"] for x in row["verdict"]["lines"]],
                           "fields": row["verdict"]["fields"], "repairs": row["repairs"]})
    charts = []
    photo = next(i for i in INPUTS if i["kind"] == "photo")
    p2 = BILLS / photo["photos"] / "p2.jpg"
    if p2.exists():
        sha = hashlib.sha256(p2.read_bytes()).hexdigest()
        for what, box in CHART_TRIALS:
            key = f"img:{sha}" + (f":crop{box}" if box else "")
            try:
                units, rec = br.chart_zone_units(client if isinstance(client, br.Replay) else br.Replay(FIXTURE),
                                                 b"", "jpeg", key)
            except KeyError:
                continue
            charts.append({"input": photo["id"], "image": what, "box_px": box, "model": rec["model"],
                           "zone_units": units, "ms": rec["latency_ms"], "credits": rec["credits_debited"],
                           "usd": rec["est_cost_usd"]})
    return {
        "about": ("The bill reader (galai.bill_reader) on public MSEDCL sample bills and inputs made only from "
                  "their pages. A bill is accepted only when bill.reconcile rebuilds every printed line to "
                  "the paisa; otherwise it is flagged with the lines that disagree and the fields behind them. "
                  "SIE latency and credits are the gateway's, recorded when each call was made "
                  "(tests/fixtures/sie/bill_reader.json); USD at 0.00001 per credit (SIE docs)."),
        "generator": "uv run galai bill-reader",
        "models": {"ocr": br.OCR_MODEL, "extract": br.EXTRACT_MODEL, "dpi": br.DPI},
        "summary": summarise(rows, pending),
        "ocr_trials": trials,
        "chart_trials": charts,
        "inputs": rows,
    }


def add_parser(sub) -> None:
    p = sub.add_parser("bill-reader", help="the SIE bill reader on its demo inputs; writes data/bill_reader.json")
    p.add_argument("--record", action="store_true",
                   help="make SIE calls the fixture does not have yet (needs SIE_API_KEY; metered)")
    p.add_argument("-o", "--out", default=str(OUT))
    p.add_argument("--demo-out", default=str(DEMO_OUT))


def main(a: argparse.Namespace) -> None:
    client = br.Recorder(FIXTURE) if a.record else br.Replay(FIXTURE)
    res = run(client)
    text = json.dumps(res, indent=1, sort_keys=True) + "\n"
    for p in (Path(a.out), Path(a.demo_out)):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    s = res["summary"]
    print(json.dumps(s, indent=1))
    print(f"wrote {a.out} and {a.demo_out}")

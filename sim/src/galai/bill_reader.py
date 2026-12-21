"""Read any bill, a PDF or photos of its pages, into the same Bill record, and accept it only on
a paisa match (row X2).

    PDF with a text layer the pdftotext reader understands  ->  bill.read_bill (no SIE call)
    photo(s), a scan without a text layer, a layout that reader cannot parse
        -> each page image to Superlinked SIE OCR (OCR_MODEL)            text, as printed
        -> SIE extraction model (EXTRACT_MODEL), a fixed field schema     numbers copied, never computed
        -> fields_to_bill: the Bill dict of bill.py                       same keys as read_bill's
    -> bill.reconcile rebuilds every printed line from the bill's own units, demand and rates

The extractor never has the last word: a bill is accepted only when every printed line is rebuilt
to the paisa (reconcile ok). Otherwise it is flagged with the line that disagrees and the fields
that feed that line, or with the fields that could not be read, for the owner to check or type in.

SIE calls go through a client: `Live` (galai.sie, metered), `Recorder` (live, and keeps every
response in a fixture file) or `Replay` (a fixture file, no key, no network). Tests and the static
demo use Replay; each recorded call keeps its model, latency and credits, so the figures in
data/bill_reader.json come from the calls that were really made.
"""

from __future__ import annotations

import calendar
import datetime as dt
import hashlib
import html
import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from . import bill as billmod
from . import sie
from . import tariff as tariffs

OCR_MODEL = "lightonai/LightOnOCR-3-4B"
EXTRACT_MODEL = "google/gemma-4-31B-it:h100-96k-hires-out8k-no-spec"
DPI = 150                 # page render for OCR: 1240 x 1754 px on A4, digits read cleanly (probe 22 Dec)
MAX_PAGES = 3             # an MSEDCL HT bill prints everything Galai reads on pages 1-3
PAISA = 0.01


# ---------------------------------------------------------------- SIE clients
def _sha(b: bytes | str) -> str:
    return hashlib.sha256(b if isinstance(b, bytes) else b.encode()).hexdigest()


class Live:
    """Real SIE calls through galai.sie (metered, logged)."""
    name = "live"

    def ocr(self, image: bytes, fmt: str, key: str, model: str = OCR_MODEL) -> tuple[str, dict]:
        res, rec = sie.call("extract", model, {"images": [{"data": image, "format": fmt}]}, tag="bill-page")
        return ocr_text(res), rec

    def extract(self, prompt: str, key: str, model: str = EXTRACT_MODEL) -> tuple[str, dict]:
        out, rec = sie.chat(model, [{"role": "user", "content": prompt}], tag="bill-fields",
                            max_tokens=2500)
        return (out["choices"][0]["message"]["content"] or ""), rec


    def look(self, image: bytes, fmt: str, prompt: str, key: str, model: str = EXTRACT_MODEL) -> tuple[str, dict]:
        """One image and a question to the extraction model (vision input)."""
        import base64
        url = f"data:image/{fmt};base64,{base64.b64encode(image).decode()}"
        out, rec = sie.chat(model, [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": url}},
                                                                 {"type": "text", "text": prompt}]}],
                            tag="bill-chart", max_tokens=400)
        return (out["choices"][0]["message"]["content"] or ""), rec


class Recorder(Live):
    """Live calls, each response kept under its key in `path` (a fixture file)."""
    name = "record"

    def __init__(self, path: Path):
        self.path = Path(path)
        self.calls: dict[str, dict] = json.loads(self.path.read_text())["calls"] if self.path.exists() else {}

    def _keep(self, key: str, kind: str, text: str, rec: dict) -> None:
        self.calls[key] = {"kind": kind, "model": rec["model"], "text": text,
                           "usage": {k: rec.get(k) for k in ("latency_ms", "credits_debited", "est_cost_usd",
                                                             "tokens_in", "tokens_out", "ts")}}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"about": FIXTURE_ABOUT, "calls": self.calls}, indent=1, sort_keys=True)
                             + "\n")

    def _have(self, key: str) -> tuple[str, dict] | None:
        c = self.calls.get(key)
        return None if c is None else (c["text"], {"model": c["model"], **c["usage"], "replayed": True})

    def ocr(self, image, fmt, key, model=OCR_MODEL):
        if (hit := self._have(key)) is not None:      # recorded already: no second spend
            return hit
        text, rec = super().ocr(image, fmt, key, model)
        self._keep(key, "ocr", text, rec)
        return text, rec

    def extract(self, prompt, key, model=EXTRACT_MODEL):
        if (hit := self._have(key)) is not None:
            return hit
        text, rec = super().extract(prompt, key, model)
        self._keep(key, "extract", text, rec)
        return text, rec


    def look(self, image, fmt, prompt, key, model=EXTRACT_MODEL):
        if (hit := self._have(key)) is not None:
            return hit
        text, rec = super().look(image, fmt, prompt, key, model)
        self._keep(key, "look", text, rec)
        return text, rec


class Replay:
    """Recorded SIE responses (a fixture file written by Recorder): no key, no network."""
    name = "replay"

    def __init__(self, path: Path):
        self.path = Path(path)
        self.calls = json.loads(self.path.read_text())["calls"]

    def _get(self, key: str, kind: str) -> tuple[str, dict]:
        if key not in self.calls:
            raise KeyError(f"no recorded SIE {kind} for {key[:12]} in {self.path.name}: record it with a key")
        c = self.calls[key]
        return c["text"], {"model": c["model"], **c["usage"], "replayed": True}

    def ocr(self, image, fmt, key, model=OCR_MODEL):
        return self._get(key, "ocr")

    def extract(self, prompt, key, model=EXTRACT_MODEL):
        return self._get(key, "extract")

    def look(self, image, fmt, prompt, key, model=EXTRACT_MODEL):
        return self._get(key, "look")


FIXTURE_ABOUT = ("Recorded Superlinked SIE responses for galai.bill_reader (key: sha256 of the page source "
                 "or of the extraction prompt). Written by `galai bill-reader --record`; replayed by tests "
                 "and the static demo. Usage figures are the gateway's, as returned on the day.")


def default_client() -> Live | None:
    return Live() if sie.available() else None


# ---------------------------------------------------------------- OCR text
def ocr_text(res: dict) -> str:
    ents = res.get("entities") or []
    for e in ents:
        if isinstance(e, dict) and e.get("label") == "markdown":
            return str(e.get("text", ""))
    return "\n".join(str(e.get("text", "")) for e in ents if isinstance(e, dict))


def plain(markdown: str) -> str:
    """OCR markdown to plain lines: one table row per line, cells split by ' | ', chart notes kept."""
    t = re.sub(r"<!--(.*?)-->", r"\1", markdown, flags=re.S)
    t = re.sub(r"<div[^>]*>|</div>|<span[^>]*>|</span>", "", t, flags=re.I)
    t = re.sub(r"</t[dh]>\s*", " | ", t, flags=re.I)
    t = re.sub(r"</tr>|<br\s*/?>|</p>|</h\d>|</li>", "\n", t, flags=re.I)
    t = html.unescape(re.sub(r"<[^>]+>", "", t)).replace("**", "")
    t = re.sub(r"!\[image\]\([^)]*\)", "", t)
    lines = (re.sub(r"[ \t]+", " ", ln).strip(" |") for ln in t.splitlines())
    return "\n".join(ln for ln in lines if ln and not re.fullmatch(r"[-:| ]+", ln))


# ---------------------------------------------------------------- inputs
def sniff(data: bytes) -> str:
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    raise ValueError("not a PDF or a photo (JPEG, PNG or WebP)")


def pdf_pages(data: bytes, dpi: int = DPI, pages: int = MAX_PAGES) -> list[bytes]:
    """The first `pages` pages as JPEG (pdftoppm, poppler-utils)."""
    if shutil.which("pdftoppm") is None:
        raise RuntimeError("pdftoppm not found: install poppler-utils")
    with tempfile.TemporaryDirectory() as d:
        src = Path(d) / "in.pdf"
        src.write_bytes(data)
        subprocess.run(["pdftoppm", "-r", str(dpi), "-jpeg", "-f", "1", "-l", str(pages), str(src),
                        str(Path(d) / "p")], check=True, capture_output=True)
        return [p.read_bytes() for p in sorted(Path(d).glob("p-*.jpg"))]


def _text_layer(data: bytes) -> dict | None:
    """bill.read_bill on the PDF's text layer, or None if that reader cannot parse it."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "bill.pdf"
        p.write_bytes(data)
        try:
            b = billmod.read_bill(p)
        except (ValueError, RuntimeError, KeyError, subprocess.CalledProcessError):
            return None
    return b


# ---------------------------------------------------------------- extraction
ZONES = ("A", "B", "C", "D")
CHARGE_KEYS = ("demand", "wheeling", "energy", "tod", "fac", "duty", "tax_on_sale", "excess_demand", "tcs",
               "debit_adjustment", "ppd", "lf_incentive", "total")
SCHEMA = {
    "discom": "name of the distribution company as printed",
    "bill_month": "MMM-YYYY, from 'BILL OF SUPPLY FOR THE MONTH OF' or 'Bill Month'",
    "tariff": "the Tariff field as printed, e.g. '155 HT-I A'",
    "contract_demand_kva": "Contract Demand (KVA)",
    "urban_rural": "Urban/Rural field",
    "reading_current_date": "DD/MM/YYYY of the Current meter reading",
    "reading_previous_date": "DD/MM/YYYY of the Previous meter reading",
    "total_consumption": {"kwh": "", "kvah": "", "rkvah_lag": "", "rkvah_lead": "", "kw_md": "", "kva_md": "",
                          "_": "the 'Total Consumption' row, in the table's column order"},
    "zone_md_kva": {z: "" for z in ZONES} | {"_": "TOD Recorded MD per zone (bar chart values)"},
    "md_except_a_kva": "Recorded MD (except A Zone)",
    "ratchet_kva": "75% of Highest Demand preceding 11 months: the number",
    "ratchet_month": "the month in brackets after it, e.g. NOV",
    "cd_floor_kva": "75% of CD",
    "billed_demand_kva": "Billed Demand (KVA) (Max of above)",
    "zone_units": {z: "" for z in ZONES} | {"_": "TOD Consumption Breakup units per zone (not the %)"},
    "tod_charges_rs": {z: "" for z in ZONES} | {"_": "TOD CHARGES table, Charges Rs. per zone"},
    "billed_pf": "Billed PF",
    "rates": {"energy_industrial_rs_per_unit": "ENERGY CHARGE DETAILS, Industrial row, Rate",
              "demand_rs_per_kva": "the number after 'Demand Charges @ Rs.'",
              "wheeling_rs_per_unit": "the number in 'Wheeling Charge @ .. Rs/U'",
              "fac_paise_per_unit": "the number in 'FAC @ .. Ps./U'",
              "tax_on_sale_paise_per_unit": "the number in 'Tax on Sale @ .. Ps./U'"},
    "charges_rs": {
        "demand": "Demand Charges amount", "wheeling": "Wheeling Charge amount", "energy": "Energy Charges amount",
        "tod": "TOD Tariff EC amount (negative if printed with a minus)", "fac": "FAC amount",
        "duty": "Electricity Duty amount", "tax_on_sale": "Tax on Sale amount",
        "excess_demand": "Charges For Excess Demand", "tcs": "Tax Collection at Source",
        "debit_adjustment": "Debit Bill Adjustment", "ppd": "Prompt Payment Discount, Before PPD (negative)",
        "lf_incentive": "Load Factor Incentive, Before PPD", "total": "TOTAL CURRENT BILL AS PER TARIFF"},
    "duty_base_rs": "ELECTRICITY DUTY DETAILS: E.D. on (Rs.), first row",
    "duty_pct": "ELECTRICITY DUTY DETAILS: Rate %, first row",
}

PROMPT = """You read an Indian electricity bill (HT industrial supply). Below is the OCR text of its pages.
Fill this JSON object. Rules:
- Copy every number exactly as printed. Do not calculate, round, or correct anything.
- Write numbers as plain JSON numbers: no commas, no currency, no units. Keep the minus sign of a credit.
- Use null for anything not printed or not readable. Never guess.
- Keys starting with "_" are notes: leave them out of your answer.
Answer with the JSON object only.

Schema (key: where it is printed):
{schema}

OCR text:
{text}
"""


def build_prompt(pages_text: list[str]) -> str:
    text = "\n\n".join(f"--- page {i + 1} ---\n{t}" for i, t in enumerate(pages_text))
    return PROMPT.format(schema=json.dumps(SCHEMA, indent=1), text=text)


def parse_json(answer: str) -> dict:
    m = re.search(r"\{.*\}", answer, re.S)
    if not m:
        raise ValueError("the extraction model answered without a JSON object")
    return json.loads(m.group(0))


def _f(x) -> float | None:
    if x is None or isinstance(x, bool):
        return None
    if isinstance(x, (int, float)):
        return float(x)
    s = str(x).replace(",", "").replace(" ", "").replace("Rs.", "").replace("Rs", "")
    try:
        return float(s)
    except ValueError:
        return None


def _category(tariff_text: str | None) -> str | None:
    if not tariff_text:
        return None
    s = re.sub(r"^\s*\d+\s*", "", tariff_text).upper().replace(" ", "")
    return s or None


def fields_to_bill(f: dict) -> dict:
    """The Bill dict (bill.py's keys) from the extracted fields. Fields are taken as read; the
    rules bill.read_bill applies to a printed bill (tariff by month, billed demand from the demand
    charge, days from the reading dates) are applied the same way, each noted in `source`."""
    src: dict[str, str] = {}
    warn: list[str] = []
    m = re.match(r"\s*([A-Za-z]{3})[A-Za-z]*[-/ ]?(\d{4})", str(f.get("bill_month") or ""))
    if not m or m.group(1).upper() not in billmod.MONTHS:
        raise ValueError("bill month not read")
    month = f"{int(m.group(2)):04d}-{billmod.MONTHS[m.group(1).upper()]:02d}"
    discom = next((v for k, v in billmod.DISCOMS.items() if k in str(f.get("discom") or "").upper()), None)
    if discom is None:
        raise ValueError("bill is not from a DISCOM the reader knows (MSEDCL)")
    cat = _category(f.get("tariff"))
    folder = billmod.CATEGORIES[discom].get(cat or "")
    tariff_id = billmod.tariff_for(f"{discom}/{folder}", month) if folder else None
    if tariff_id is None:
        warn.append(f"tariff category {cat!r} is not in the library; pick the tariff by hand")
    t = tariffs.load(tariff_id) if tariff_id else None
    y, mo = (int(x) for x in month.split("-"))
    cal_days = calendar.monthrange(y, mo)[1]
    days = cal_days
    src["days"] = "calendar month (reading dates not read)"
    try:
        d1, d0 = (dt.datetime.strptime(str(f[k]), "%d/%m/%Y").date()
                  for k in ("reading_current_date", "reading_previous_date"))
        if (d1 - d0).days >= 0.8 * cal_days:
            days, src["days"] = (d1 - d0).days, "meter reading dates"
        else:
            warn.append(f"meter readings cover {(d1 - d0).days} days: the bill month's calendar days are used")
            src["days"] = "calendar month (meter readings cover part of it)"
    except (KeyError, TypeError, ValueError):
        pass

    tc = f.get("total_consumption") or {}
    kwh, kvah, kva_md = _f(tc.get("kwh")), _f(tc.get("kvah")), _f(tc.get("kva_md"))
    r = f.get("rates") or {}
    rates = {"energy": _f(r.get("energy_industrial_rs_per_unit")), "demand": _f(r.get("demand_rs_per_kva")),
             "wheeling": _f(r.get("wheeling_rs_per_unit")), "fac": _f(r.get("fac_paise_per_unit")),
             "tax_on_sale": _f(r.get("tax_on_sale_paise_per_unit"))}
    ch = f.get("charges_rs") or {}
    charges = {k: v for k in CHARGE_KEYS if (v := _f(ch.get(k))) is not None}
    lines = [k for k in billmod.IN_TOTAL if k in charges]
    if "total" in charges and abs(sum(charges[k] for k in lines) - charges["total"]) > PAISA / 2:
        warn.append(f"charge lines add up to {sum(charges[k] for k in lines):,.2f}, the bill prints "
                    f"{charges['total']:,.2f}")

    bd = _f(f.get("billed_demand_kva"))
    src["billing_demand_kva"] = "printed"
    if charges.get("demand") and rates["demand"]:
        from_charge = charges["demand"] / rates["demand"]
        if bd is None or abs(bd - from_charge) > 0.01:
            if bd is not None:
                warn.append(f"billed demand read as {bd}, demand charge says {from_charge:.2f}; using the charge")
            bd, src["billing_demand_kva"] = round(from_charge, 2), "demand charges / demand rate"
        else:
            src["billing_demand_kva"] = "printed, agrees with demand charges / rate"

    zones = sorted(set(tariffs.zones(t, mo))) if t else list(ZONES)
    zu, tod, zm = (f.get(k) or {} for k in ("zone_units", "tod_charges_rs", "zone_md_kva"))
    zone_units = {z: _f(zu.get(z)) for z in zones}
    tod_rs = {z: _f(tod.get(z)) for z in zones}
    zone_md = {z: _f(zm.get(z)) for z in zones}
    pf = _f(f.get("billed_pf"))
    b = {
        "month": month, "tariff_id": tariff_id, "tariff_code": (re.match(r"\s*(\d+)", str(f.get("tariff") or ""))
                                                                 or [None, None])[1],
        "category": cat, "billing_unit": t["billing_unit"] if t else "kVAh",
        "kwh": kwh, "kvah": kvah, "rkvah_lag": _f(tc.get("rkvah_lag")), "rkvah_lead": _f(tc.get("rkvah_lead")),
        "zone_units": zone_units, "zone_md_kva": zone_md, "md_kva": kva_md, "md_kw": _f(tc.get("kw_md")),
        "billing_demand_kva": bd,
        "billing_demand_inputs": {"md_counted_kva": _f(f.get("md_except_a_kva")), "ratchet_kva": _f(f.get("ratchet_kva")),
                                  "ratchet_month": (str(f["ratchet_month"]).title() if f.get("ratchet_month") else None),
                                  "cd_floor_kva": _f(f.get("cd_floor_kva"))},
        "contract_demand_kva": _f(f.get("contract_demand_kva")),
        "pf": pf if pf else (kwh / kvah if kwh and kvah else None),
        "area": "non_city" if str(f.get("urban_rural") or "").strip().lower() == "rural" else None,
        "rates": rates, "duty": {"base_rs": _f(f.get("duty_base_rs")), "pct": _f(f.get("duty_pct"))},
        "charges": charges, "tod_rs": tod_rs, "days": days,
        "tonnage": None, "operating_days": None, "synthetic": False,
        "source": src, "warnings": warn, "missing": [],
    }
    for k in ("kwh", "kvah", "rkvah_lag", "rkvah_lead", "md_kva"):
        src[k] = "read: Total Consumption row"
    for z in zones:
        src[f"zone_units.{z}"] = "read: TOD Consumption Breakup"
        src[f"zone_md_kva.{z}"] = "read: TOD Recorded MD bar chart"
    src["pf"] = "read: Billed PF" if pf else "kWh / kVAh"
    ref = kvah if b["billing_unit"] == "kVAh" else kwh
    repairs: list[dict] = []
    _fix_thousands(zone_units, ref, warn, repairs)
    b["repairs"] = repairs
    units = [v for v in zone_units.values() if v is not None]
    if len(units) == len(zone_units) and ref and abs(sum(units) - ref) > _tol(ref):
        warn.append(f"zone units add up to {sum(units):,.0f}, the bill's total is {ref:,.0f}")
    b["missing"] = [k for k in ("kwh", "kvah", "billing_demand_kva", "contract_demand_kva") if b[k] is None]
    b["missing"] += [f"zone_units.{z}" for z, v in zone_units.items() if v is None]
    b["missing"] += [f"zone_md_kva.{z}" for z, v in zone_md.items() if v is None]
    b["missing"] += [f"rates.{k}" for k in ("energy", "demand") if rates[k] is None]
    b["missing"] += ["charges.total"] if "total" not in charges else []
    b["missing"] += ["tonnage", "operating_days"]
    return b


def _tol(ref: float) -> float:
    return max(1.0, 0.001 * ref)        # as bill.bill_record: the solar sample's ToD units are 1 above its kVAh


def _fix_thousands(zone_units: dict, ref: float | None, warn: list[str], repairs: list | None = None) -> None:
    """OCR can read the thousands comma as a decimal point ("4,692" as 4.692; the rooftop-solar sample).
    The reader's only repair: one zone figure is multiplied by 1,000, and only if that makes the zones
    add up to the printed total. It is listed in the bill's `repairs`, and the bill is still accepted
    only if reconcile then rebuilds every line to the paisa."""
    if not ref or any(v is None for v in zone_units.values()) or abs(sum(zone_units.values()) - ref) <= _tol(ref):
        return
    for z, v in zone_units.items():
        if 0 < v < 1000 and v != int(v):
            trial = sum(zone_units.values()) - v + v * 1000
            if abs(trial - ref) <= _tol(ref):
                zone_units[z] = round(v * 1000, 3)
                if repairs is not None:
                    repairs.append({"field": f"zone_units.{z}", "read": v, "used": zone_units[z],
                                    "why": "thousands comma read as a point; the zones then add up to the "
                                           "bill's total units", "total": ref})
                warn.append(f"zone {z} units read as {v}; taken as {v * 1000:,.0f} (a thousands comma read as a "
                            f"point) so the zones add up to the bill's total")
                return


# ---------------------------------------------------------------- verdict
# the bill fields each rebuilt line depends on: what to check when that line disagrees
LINE_FIELDS = {
    "demand": ["billing_demand_kva", "rates.demand", "charges.demand"],
    "energy": ["kvah", "rates.energy", "charges.energy"],
    "wheeling": ["kvah", "rates.wheeling", "charges.wheeling"],
    "tod": ["zone_units", "charges.tod"],
    "fac": ["kvah", "rates.fac", "charges.fac"],
    "duty": ["charges.duty", "duty.pct"],
    "tax_on_sale": ["kwh", "pf", "rates.tax_on_sale", "charges.tax_on_sale"],
    "excess_demand": ["md_kva", "contract_demand_kva", "charges.excess_demand"],
    "lf_incentive": ["charges.lf_incentive"],
    "ppd": ["charges.ppd"],
    "total": ["charges.total"],
}
NEEDED = ("kwh", "kvah", "billing_demand_kva", "contract_demand_kva", "rates.energy", "charges.total")


def verdict(b: dict, rec: dict | None) -> dict:
    """accepted only on a paisa match; else the lines that disagree and the fields behind them."""
    need = [m for m in b.get("missing", []) if m in NEEDED or m.startswith("zone_units.")]
    if not b.get("tariff_id"):
        need.insert(0, "tariff_id")
    if rec is None or need:
        return {"status": "flagged", "accepted": False, "reason": "unread", "fields": need or ["charges.total"],
                "lines": []}
    if rec.get("error"):
        return {"status": "flagged", "accepted": False, "reason": "not rebuilt", "fields": [], "lines": [],
                "error": rec["error"]}
    if rec.get("ok"):
        return {"status": "accepted", "accepted": True, "reason": "paisa match", "fields": [], "lines": []}
    bad = [{"line": k, "printed": v["printed"], "model": v["model"], "diff": v["diff"]}
           for k, v in rec["lines"].items() if v["diff"] is None or abs(v["diff"]) > PAISA]
    # the total moves with any other line: name it only if it is the only one
    if len(bad) > 1:
        bad = [x for x in bad if x["line"] != "total"] or bad
    fields = list(dict.fromkeys(f for x in bad for f in LINE_FIELDS.get(x["line"], [f"charges.{x['line']}"])))
    return {"status": "flagged", "accepted": False, "reason": "line differs", "fields": fields, "lines": bad}


def _reconcile(b: dict) -> dict | None:
    if not b.get("tariff_id") or not b.get("charges") or b["charges"].get("total") is None:
        return None
    try:
        b2 = {**b, "zone_units": {z: (v or 0.0) for z, v in b["zone_units"].items()}}
        return billmod.reconcile(b2)
    except Exception as e:  # noqa: BLE001 - a bill that cannot be rebuilt is flagged, not lost
        return {"ok": False, "error": f"{type(e).__name__}: {e}", "lines": {}}


# ---------------------------------------------------------------- the reader
def read(inputs: list[bytes], client=None, *, force_sie: bool = False, label: str | None = None,
         on_page=None, second_look: bool = True) -> dict:
    """Read a bill from one PDF or one or more page photos.

    Returns {record, reconcile, verdict, read}: `read` says how (reader "pdftotext" or "sie", models,
    per-call latency and credits, total ms, credits and USD). With no SIE client the photo path
    raises sie.SieUnavailable."""
    t0 = time.perf_counter()
    kinds = [sniff(x) for x in inputs]
    if "pdf" in kinds and len(inputs) > 1:
        raise ValueError("send one PDF, or one or more photos")
    if kinds == ["pdf"] and not force_sie:
        b = _text_layer(inputs[0])
        if b is not None and b.get("charges", {}).get("total") is not None:
            r = _reconcile(b)
            return _out(b, r, {"reader": "pdftotext", "label": label, "calls": [],
                               "ms": round((time.perf_counter() - t0) * 1000)})
    if client is None:
        raise sie.SieUnavailable("this bill needs the SIE reader (a photo, a scan, or a layout the text reader "
                                 "cannot parse), and SIE is not configured")
    if kinds == ["pdf"]:
        pages = [(p, "jpeg", f"pdf:{_sha(inputs[0])}:p{i + 1}:dpi{DPI}") for i, p in enumerate(pdf_pages(inputs[0]))]
    else:
        pages = [(x, k, f"img:{_sha(x)}") for x, k in zip(inputs, kinds)]
    return read_pages(pages, client, label=label, t0=t0, on_page=on_page, second_look=second_look)


def call_key(model: str, source: str) -> str:
    """A recorded call's key: the model and its input (a page's source key, or the extraction prompt)."""
    return _sha(f"{model}|{source}")


def read_pages(pages: list[tuple[bytes, str, str]], client, *, label: str | None = None,
               t0: float | None = None, ocr_model: str = OCR_MODEL, extract_model: str = EXTRACT_MODEL,
               on_page=None, second_look: bool = True) -> dict:
    """The SIE path on page images [(bytes, format, source key)]: OCR every page at once, then one
    extraction call on their text, then the Bill and its reconcile."""
    from concurrent.futures import ThreadPoolExecutor
    t0 = time.perf_counter() if t0 is None else t0
    with ThreadPoolExecutor(max(1, len(pages))) as ex:
        futs = [ex.submit(client.ocr, p[0], p[1], call_key(ocr_model, p[2]), ocr_model) for p in pages]
        done = []
        for f in futs:
            done.append(f.result())
            if on_page:
                on_page(len(done), len(pages))
    texts = [plain(md) for md, _ in done]
    calls = [_call(rec, "ocr") for _, rec in done]
    prompt = build_prompt(texts)
    answer, rec = client.extract(prompt, call_key(extract_model, prompt), extract_model)
    calls.append(_call(rec, "extract"))
    try:
        fields = parse_json(answer)
        b = fields_to_bill(fields)
        err = None
    except (ValueError, json.JSONDecodeError) as e:
        fields, b, err = None, None, str(e)
    first_pass = None
    if b is not None and second_look and any(v is None for v in b["zone_units"].values()):
        first_pass = verdict(b, _reconcile(b))
        _second_look(b, pages, texts, client, extract_model, calls)
    read_info = {"reader": "sie", "label": label, "ocr_model": ocr_model, "extract_model": extract_model,
                 "pages": len(pages), "calls": calls,
                 # wall time; on replay, the recorded calls' time (pages in parallel, then the extraction)
                 "ms": round((time.perf_counter() - t0) * 1000) if client.name != "replay"
                 else max(c["latency_ms"] or 0 for c in calls if c["kind"] == "ocr")
                 + sum(c["latency_ms"] or 0 for c in calls if c["kind"] in ("extract", "look")),
                 "sie_ms": sum(c["latency_ms"] or 0 for c in calls),
                 # one bill's SIE time as recorded: the slowest page (pages are read at once), then the extraction
                 "bill_ms": max(c["latency_ms"] or 0 for c in calls if c["kind"] == "ocr")
                 + sum(c["latency_ms"] or 0 for c in calls if c["kind"] in ("extract", "look")),
                 "credits": sum(c["credits"] or 0 for c in calls),
                 "usd": round(sum(c["usd"] or 0 for c in calls), 6),
                 "fields": fields, "first_pass": first_pass}
    if b is None:
        return {"record": None, "reconcile": None, "read": read_info,
                "verdict": {"status": "flagged", "accepted": False, "reason": "unread", "fields": [],
                            "lines": [], "error": err}}
    b["source"]["*"] = f"read by Superlinked SIE ({ocr_model.split('/')[-1]} + {extract_model.split('/')[-1].split(':')[0]})"
    return _out(b, _reconcile(b), read_info)


def _second_look(b: dict, pages: list, texts: list[str], client, model: str, calls: list) -> None:
    """Zone units unread (the OCR left the ToD pie chart as a picture): show the page that carries the chart
    to the extraction model's vision input and fill only the unread zones. reconcile still decides."""
    i = next((k for k, t in enumerate(texts) if re.search(r"TOD Consumption Breakup", t, re.I)), None)
    if i is None:
        return
    data, fmt, key = pages[i]
    try:
        units, rec = chart_zone_units(client, data, fmt, key, model)
    except (KeyError, sie.SieUnavailable):
        return
    calls.append(_call(rec, "look"))
    filled = {z: v for z, v in units.items() if v is not None and z in b["zone_units"] and b["zone_units"][z] is None}
    for z, v in filled.items():
        b["zone_units"][z] = v
        b["source"][f"zone_units.{z}"] = f"read: ToD chart on page {i + 1}, second look ({model.split('/')[-1].split(':')[0]}, image)"
    if filled:
        b["second_look"] = {"page": i + 1, "fields": [f"zone_units.{z}" for z in filled], "values": filled}
        b["warnings"].append(f"zone units {', '.join(filled)} read from the ToD chart on page {i + 1} in a second "
                             f"look (the OCR left the chart as a picture)")
        b["missing"] = [m for m in b["missing"] if m.removeprefix("zone_units.") not in filled]


def complete(record: dict, typed: dict) -> dict:
    """The owner's completion of a flagged bill: the fields they type (e.g. {"zone_units": {"A": 3874, ...}}),
    each marked 'typed by the owner', then reconcile again. Accepted only at the paisa."""
    b = json.loads(json.dumps(record))
    for k, v in typed.items():
        if isinstance(v, dict):
            b[k] = {**(b.get(k) or {}), **{z: _f(x) for z, x in v.items()}}
            for z in v:
                b["source"][f"{k}.{z}"] = "typed by the owner"
        else:
            b[k] = _f(v)
            b["source"][k] = "typed by the owner"
    b["missing"] = [m for m in b.get("missing", []) if not _filled(b, m)]
    r = _reconcile(b)
    v = verdict(b, r)
    b["read"] = {**(b.get("read") or {}), "verified": v["accepted"], "status": v["status"],
                 "completed_by_owner": sorted(typed)}
    return {"record": b, "reconcile": r, "verdict": v}


def _filled(b: dict, path: str) -> bool:
    cur = b
    for part in path.split("."):
        if not isinstance(cur, dict) or cur.get(part) is None:
            return False
        cur = cur[part]
    return True


def _call(rec: dict, kind: str) -> dict:
    return {"kind": kind, "model": rec.get("model"), "latency_ms": rec.get("latency_ms"),
            "credits": rec.get("credits_debited"), "usd": rec.get("est_cost_usd"),
            "replayed": bool(rec.get("replayed"))}


def _out(b: dict, r: dict | None, read_info: dict) -> dict:
    v = verdict(b, r)
    b["read"] = {k: read_info.get(k) for k in ("reader", "ocr_model", "extract_model", "ms", "bill_ms")} | \
        {"verified": v["accepted"], "status": v["status"], "repairs": b.get("repairs", [])}
    return {"record": b, "reconcile": r, "verdict": v, "read": read_info}


# ---------------------------------------------------------------- a second look at a chart (trial, 22 Dec)
CHART_PROMPT = ("This is the 'TOD Consumption Breakup (Units)' pie chart from an MSEDCL electricity bill. "
                "Give the units printed for each zone A, B, C and D (the number before the percentage), "
                "exactly as printed, as JSON {\"A\": .., \"B\": .., \"C\": .., \"D\": ..}. Use null for a "
                "zone whose number you cannot read. Answer with the JSON only.")


def chart_zone_units(client, image: bytes, fmt: str, source_key: str,
                     model: str = EXTRACT_MODEL) -> tuple[dict[str, float | None], dict]:
    """The four zone units from a crop of the ToD pie chart, read by the extraction model's vision input."""
    text, rec = client.look(image, fmt, CHART_PROMPT, call_key(model, f"look|{source_key}|{CHART_PROMPT}"), model)
    try:
        got = parse_json(text)
    except (ValueError, json.JSONDecodeError):
        got = {}
    return {z: _f(got.get(z)) for z in ZONES}, rec

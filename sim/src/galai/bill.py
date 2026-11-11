"""The Bill record, and a reader for the MSEDCL HT bill PDF (docs/PRODUCT.md 3.1, 4).

A Bill is a plain dict, the same whether it was read from a PDF, typed in by
hand or generated for a synthetic unit:

    month                "YYYY-MM"
    tariff_id            library id (tariff.load); the reader picks it from the tariff code and month
    billing_unit         "kVAh" | "kWh" (the tariff's)
    kwh, kvah            the month's totals (kvah None on a kWh tariff without a kVAh meter)
    rkvah_lag, rkvah_lead
    zone_units           {"A": .., "B": .., ...} billed units per ToD zone, in billing_unit
    zone_md_kva          {"A": .., ...} recorded MD per zone; a value is None if it could not be read
    md_kva               recorded MD, all zones
    billing_demand_kva   billed demand
    billing_demand_inputs {"md_counted_kva", "ratchet_kva", "ratchet_month", "cd_floor_kva"}
    contract_demand_kva
    pf                   billed power factor (kWh / kVAh)
    rates                printed rates: energy (Rs/unit), demand (Rs/kVA), wheeling (Rs/unit), fac and tax_on_sale (paise)
    charges              the keys of tariff.bill(): demand, energy, tod, wheeling, fac, tax_on_sale, duty,
                         lf_incentive, total ("total current bill as per tariff"); plus any other printed line
    tod_rs               printed ToD charge per zone (None where unreadable)
    days                 calendar days in the billing period
    tonnage              good castings in the month (the owner adds it)
    operating_days       days the shop ran (the owner adds it)
    synthetic            True for generated bills
    source               {field: how it was read}
    warnings             what the reader had to infer or could not read
    missing              fields the onboarding form must ask for

The reader works on the PDF's text layer (`pdftotext -layout`, poppler). The
public sample bill is a scan with an OCR text layer, so some figures are cut
short or misread; each one is recovered from figures the bill prints twice
(zone C and D units from their ToD charges, the other zones from their
printed shares, the billed demand from the demand charge) and every line is
checked against the printed total and the tariff (`reconcile`).
"""

from __future__ import annotations

import calendar
import datetime as dt
import itertools
import re
import shutil
import subprocess
from pathlib import Path

from . import tariff as tariffs

MONTHS = {m.upper(): i for i, m in enumerate(calendar.month_abbr) if m}
MONEY = r"-?\s?\d[\d,]*\.\d{2}"
ZONE_OCR = {"A": "A", "B": "B", "C": "C", "D": "D", "8": "B"}   # OCR reads B as 8 on the sample bill

# discom name on the bill -> library prefix; category on the bill -> library folder
DISCOMS = {"MAHARASHTRA STATE ELECTRICITY DISTRIBUTION": "msedcl"}
CATEGORIES = {"msedcl": {"HT-IA": "ht-ia", "HT-I(A)": "ht-ia"}}

CHARGE_LINES = {   # printed label -> key (tariff.bill() keys first)
    "demand": r"Demand Charges",
    "wheeling": r"Wheeling Charge",
    "energy": r"Energy Charges",
    "tod": r"TOD Tariff EC",
    "fac": r"FAC\b",
    "duty": r"Electricity Duty(?!\s*DETAILS)",
    "tax_on_sale": r"Tax on Sale",
    "excess_demand": r"Charges For Excess Demand",
    "tcs": r"Tax Collection at Source",
    "debit_adjustment": r"Debit Bill Adjustment",
    "total": r"TOTAL CURRENT BILL AS PER TARIFF",
    "ppd": r"Prompt Payment Discount",
    "lf_incentive": r"Load Factor Incentive",
}
IN_TOTAL = ("demand", "wheeling", "energy", "tod", "fac", "duty", "tax_on_sale", "excess_demand", "tcs",
            "debit_adjustment")


# ---------------------------------------------------------------- the record
def bill_record(month: str, kwh: float, zone_units: dict[str, float], billing_demand_kva: float,
                contract_demand_kva: float, tariff_id: str | None = None, kvah: float | None = None,
                zone_md_kva: dict[str, float | None] | None = None, **fields) -> dict:
    """A Bill from typed-in fields (manual entry, synthetic bills). Fills
    kvah, pf, billing_unit and days, and checks the zones add up."""
    t = tariffs.load(tariff_id) if tariff_id else None
    unit = t["billing_unit"] if t else fields.pop("billing_unit", "kVAh")
    units = sum(zone_units.values())
    if kvah is None and unit == "kVAh":
        kvah = units
    ref = kvah if unit == "kVAh" else kwh
    if abs(units - ref) > max(1.0, 0.001 * ref):
        raise ValueError(f"zone units add up to {units:.0f}, the bill's total is {ref:.0f}")
    y, m = (int(x) for x in month.split("-"))
    b = {
        "month": f"{y:04d}-{m:02d}", "tariff_id": tariff_id, "billing_unit": unit,
        "kwh": kwh, "kvah": kvah, "rkvah_lag": None, "rkvah_lead": None,
        "zone_units": dict(zone_units), "zone_md_kva": dict(zone_md_kva or {z: None for z in zone_units}),
        "md_kva": None, "billing_demand_kva": billing_demand_kva, "billing_demand_inputs": {},
        "contract_demand_kva": contract_demand_kva, "pf": kwh / kvah if kvah else None,
        "rates": {}, "charges": {}, "tod_rs": {}, "days": calendar.monthrange(y, m)[1],
        "tonnage": None, "operating_days": None, "synthetic": False,
        "source": {}, "warnings": [], "missing": [],
    }
    unknown = set(fields) - set(b)
    if unknown:
        raise ValueError(f"unknown bill fields {sorted(unknown)}")
    b.update(fields)
    if b["md_kva"] is None and b["zone_md_kva"] and all(v is not None for v in b["zone_md_kva"].values()):
        b["md_kva"] = max(b["zone_md_kva"].values())
    return b


def tariff_for(prefix: str, month: str) -> str:
    """The library tariff in force on the first day of the bill month: the
    latest file under `prefix` (e.g. "msedcl/ht-ia") effective on or before it."""
    y, m = (int(x) for x in month.split("-"))
    first = dt.date(y, m, 1).isoformat()
    ids = [i for i in tariffs.library() if i.startswith(prefix + "/") and i.rsplit("/", 1)[1] <= first]
    if not ids:
        raise ValueError(f"no {prefix} tariff in force in {month}")
    return max(ids, key=lambda i: i.rsplit("/", 1)[1])


# ---------------------------------------------------------------- PDF text
def pdf_text(path: str | Path) -> str:
    """The text layer, laid out as printed (pdftotext -layout, poppler-utils)."""
    return _pdftotext(["-layout", str(path), "-"])


def pdf_words(path: str | Path) -> list[dict]:
    """Every word with its page and box (pdftotext -bbox)."""
    html = _pdftotext(["-bbox", str(path), "-"])
    out, page = [], 0
    for line in html.splitlines():
        if "<page " in line:
            page += 1
        m = re.search(r'xMin="([\d.]+)" yMin="([\d.]+)" xMax="([\d.]+)" yMax="([\d.]+)">(.*?)</word>', line)
        if m:
            x0, y0, x1, y1, w = m.groups()
            out.append({"page": page, "x0": float(x0), "y0": float(y0), "x1": float(x1), "y1": float(y1),
                        "text": _unescape(w)})
    return out


def _pdftotext(args: list[str]) -> str:
    if shutil.which("pdftotext") is None:
        raise RuntimeError("pdftotext not found: install poppler-utils, or pass the bill's text")
    return subprocess.run(["pdftotext", *args], check=True, capture_output=True, text=True).stdout


def _unescape(s: str) -> str:
    return s.replace("&amp;", "&").replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')


# ---------------------------------------------------------------- reading
def read_bill(src: str | Path, words: list[dict] | None = None) -> dict:
    """A Bill from an MSEDCL HT bill: a PDF path, or the text of its layer.

    With a PDF the zone MD bars are read from word positions too (`words`
    gives them for a text input). Every field says where it came from in
    `source`; anything inferred is in `warnings` and anything unread in
    `missing`, for the onboarding form to ask."""
    if isinstance(src, Path) or (isinstance(src, str) and "\n" not in src and src.lower().endswith(".pdf")):
        path = Path(src)
        text = pdf_text(path)
        words = pdf_words(path) if words is None else words
    else:
        text = str(src)
    return _parse(text, words)


def _num(s: str) -> float:
    s = s.replace(" ", "").replace(",", "")
    return float(s)


def _first(pattern: str, text: str, flags=re.I) -> re.Match | None:
    return re.search(pattern, text, flags)


def _parse(text: str, words: list[dict] | None) -> dict:
    if re.search(r"Bill for MSEDCL consumption", text, re.I):
        return _parse_oa(text)
    src: dict[str, str] = {}
    warn: list[str] = []

    # ---- header: month, discom, tariff, contract demand
    m = _first(r"FOR THE MONTH OF\s+([A-Z]{3})-(\d{4})", text) or _first(r"Bill Month\s*:\s*([A-Z]{3})-(\d{4})", text)
    if not m:
        raise ValueError("not an MSEDCL HT bill: no bill month found")
    month = f"{int(m.group(2)):04d}-{MONTHS[m.group(1).upper()]:02d}"
    discom = next((v for k, v in DISCOMS.items() if k in text.upper()), None)
    if discom is None:
        raise ValueError("bill is not from a DISCOM the reader knows (MSEDCL)")
    m = _first(r"Tariff:\s*(\d+)\s+([A-Z][A-Z()\-]*)", text)
    code, category = (m.group(1), m.group(2).upper()) if m else (None, None)
    folder = CATEGORIES[discom].get(category or "")
    tariff_id = tariff_for(f"{discom}/{folder}", month) if folder else None
    if tariff_id is None:
        warn.append(f"tariff category {category!r} is not in the library; pick the tariff by hand")
    t = tariffs.load(tariff_id) if tariff_id else None
    cd = _value(r"Contract Demand \(KVA\)\s*:\s*([\d,.]+)", text)
    area = _first(r"Urban/Rural:\s*([A-Za-z]+)", text)

    # ---- meter readings
    days = None
    cur = _first(r"Current\s+(\d\d/\d\d/\d{4})", text)
    prev = _first(r"Previous\s+(\d\d/\d\d/\d{4})", text)
    if cur and prev:
        d1, d0 = (dt.datetime.strptime(x.group(1), "%d/%m/%Y").date() for x in (cur, prev))
        days = (d1 - d0).days
        src["days"] = "meter reading dates"
        y, mo = (int(x) for x in month.split("-"))
        if days < 0.8 * calendar.monthrange(y, mo)[1]:
            warn.append(f"meter readings cover {days} days ({prev.group(1)} to {cur.group(1)}): meter replaced "
                        f"or a part reading; the bill month's calendar days are used")
            days = calendar.monthrange(y, mo)[1]
            src["days"] = "calendar month (meter readings cover part of it)"
    else:
        y, mo = (int(x) for x in month.split("-"))
        days = calendar.monthrange(y, mo)[1]
        src["days"] = "calendar month (reading dates not read)"
    tot = _consumption(text)
    if tot is None:
        raise ValueError("no 'Total Consumption' row found")
    kwh, kvah, rk_lag, rk_lead, kw_md, kva_md = tot
    for k in ("kwh", "kvah", "rkvah_lag", "rkvah_lead", "md_kva"):
        src[k] = "printed: Total Consumption row"

    # ---- charges (page 3)
    charges, raw = _charges(text)
    rates = {
        "energy": _value(r"Industrial\s*=?\s*[\d,]+\s+(\d+\.\d+)", text),
        "demand": _value(r"Demand Charges\s*@\s*Rs\.?\s*([\d.]+)", text),
        "wheeling": _value(r"Wheeling Charge\s*@\s*([\d.]+)\s*Rs", text),
        "fac": _value(r"FAC\s*@\s*([\d.]+)\s*Ps", text),
        "tax_on_sale": _value(r"Tax on Sale\s*@\s*([\d.]+)\s*Ps", text),
    }
    if rates["energy"] is None and charges.get("energy") and kvah:
        rates["energy"] = round(charges["energy"] / kvah, 2)
        warn.append("energy rate derived from energy charges / kVAh")
    duty_m = _first(r"ELECTRICITY DUTY DETAILS[\s\S]*?(\d[\d,]*\.\d{2})\s+(\d{1,2}\.\d{2})\b", text)
    duty_base, duty_pct = (_num(duty_m.group(1)), _num(duty_m.group(2))) if duty_m else (None, None)
    _fix_ocr_bars(charges, raw, warn)

    # ---- billing demand
    bd_in = {
        "md_counted_kva": _value(r"Recorded MD \(except\s+[A-D]\b[^\n]*?(\d[\d,.]*)\s*$", text, re.I | re.M),
        "ratchet_kva": None, "ratchet_month": None,
        "cd_floor_kva": _value(r"\d+% of CD\s+([\d,.]+)", text),
    }
    m = _first(r"(\d[\d,.]*)\s*\((JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\)", text)
    if m:
        bd_in["ratchet_kva"], bd_in["ratchet_month"] = _num(m.group(1)), m.group(2).title()
    bd = None
    m = _first(r"Billed Demand \(KVA\)(.*?)\(Max of above\)", text, re.I | re.S)
    if m:
        nums = re.findall(r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)(?![\d.%])", m.group(1))
        bd = _num(nums[-1]) if nums else None
    if charges.get("demand") and rates["demand"]:
        from_charge = charges["demand"] / rates["demand"]
        if bd is None or abs(bd - from_charge) > 0.01:
            if bd is not None:
                warn.append(f"billed demand read as {bd}, demand charge says {from_charge:.2f}; using the charge")
            bd = round(from_charge, 2)
            src["billing_demand_kva"] = "demand charges / demand rate"
        else:
            src["billing_demand_kva"] = "printed, agrees with demand charges / rate"
    elif bd is not None:
        src["billing_demand_kva"] = "printed"

    # ---- ToD: units and charges per zone
    zone_units, tod_rs, zsrc, zwarn = _zones(text, t, month, kvah, rates["energy"])
    warn += zwarn
    src.update(zsrc)

    # ---- zone MD from the bar chart
    zone_md = dict.fromkeys(sorted(set(tariffs.zones(t, int(month[5:])) if t else "ABCD")))
    if words:
        for z, v in _zone_md_bars(words).items():
            if z in zone_md:
                zone_md[z] = v
                src[f"zone_md_kva.{z}"] = "printed: Recorded MD bar chart (word positions)"
        counted = [v for z, v in zone_md.items()
                   if v is not None and z not in (t["billing_demand"].get("md_excluded_zones", []) if t else [])]
        if bd_in["md_counted_kva"] is not None and counted and max(counted) > bd_in["md_counted_kva"] + 0.5:
            warn.append("a zone MD bar is above the printed 'MD except zone A'; check the bars")
    if kva_md is not None and all(v is not None for v in zone_md.values()) and \
            abs(max(zone_md.values()) - kva_md) > 1:
        warn.append(f"largest zone MD {max(zone_md.values())} differs from the recorded MD {kva_md}")

    pf = _value(r"Billed PF\s*:\s*([\d.]+)", text)
    b = {
        "month": month, "tariff_id": tariff_id, "tariff_code": code, "category": category,
        "billing_unit": t["billing_unit"] if t else "kVAh",
        "kwh": kwh, "kvah": kvah, "rkvah_lag": rk_lag, "rkvah_lead": rk_lead,
        "zone_units": zone_units, "zone_md_kva": zone_md, "md_kva": kva_md, "md_kw": kw_md,
        "billing_demand_kva": bd, "billing_demand_inputs": bd_in,
        "contract_demand_kva": cd, "pf": pf if pf else (kwh / kvah if kvah else None),
        "area": "non_city" if area and area.group(1).lower() == "rural" else None,
        "rates": rates, "duty": {"base_rs": duty_base, "pct": duty_pct},
        "charges": charges, "tod_rs": tod_rs, "days": days,
        "tonnage": None, "operating_days": None, "synthetic": False,
        "source": src, "warnings": warn, "missing": [],
    }
    src["pf"] = "printed: Billed PF" if pf else "kWh / kVAh"
    b["missing"] = [k for k in ("kwh", "kvah", "billing_demand_kva", "contract_demand_kva") if b[k] is None]
    b["missing"] += [f"zone_units.{z}" for z, v in zone_units.items() if v is None]
    b["missing"] += [f"zone_md_kva.{z}" for z, v in zone_md.items() if v is None]
    b["missing"] += ["tonnage", "operating_days"]
    return b


# ---------------------------------------------------------------- open-access bill layout
OA_LINES = {   # printed label -> key, in the "Bill for MSEDCL consumption" and "Bill for Open Access" blocks
    "demand": r"Demand Charges", "energy": r"Energy Charges", "tod": r"TOD Tariff EC", "fac": r"FAC Charges",
    "duty": r"Electricity Duty", "tax_on_sale": r"Tax on Sale", "wheeling": r"Wheeling Charges",
    "transmission": r"Transmission Charges", "operating": r"Operating Charges",
    "additional_surcharge": r"Additional Surcharge", "cross_subsidy_surcharge": r"Cross Subsidy Surcharge",
    "green_tariff": r"Green Tariff Amount", "solar_rooftop_credit": r"Solar Rooftop Credit",
    "bulk_rebate": r"Bulk Consumption Rebate", "incremental_rebate": r"Incremental Consumption Rebate",
    "demand_penalty": r"Demand Penalty", "debit_adjustment": r"Debit Bill Adjustment",
}


def _oa_block(block: str) -> tuple[dict[str, float], dict[str, str]]:
    """Each line's amount (the last money figure on it) and the line text."""
    out, txt = {}, {}
    for line in block.splitlines():
        for key, label in OA_LINES.items():
            if key in out or not re.match(r"\s*" + label, line, re.I):
                continue
            amounts = re.findall(r"-?\s?\d[\d,]*\.\d{2}", line)
            if amounts:
                out[key] = _num(amounts[-1])
                txt[key] = re.sub(r"\s+", " ", line.strip())
    return out, txt


def _parse_oa(text: str) -> dict:
    """The MSEDCL open-access bill (typed layout: 'Bill for MSEDCL consumption'
    then 'Bill for Open Access'). Part A becomes the Bill record; part B goes
    to `open_access`, each line with its printed text."""
    src: dict[str, str] = {}
    warn: list[str] = []
    m = _first(r"Bill Month\s+([A-Z]{3})-(\d{4})", text)
    if not m:
        raise ValueError("open-access bill: no bill month found")
    month = f"{int(m.group(2)):04d}-{MONTHS[m.group(1).upper()]:02d}"
    m = _first(r"Tariff\s+\**\s*(\d+)\s+(HT-I\s?A|HT-I\(A\)|HT-IA)\b", text)
    code, category = (m.group(1), "HT-IA") if m else (None, None)
    tariff_id = tariff_for("msedcl/ht-ia", month) if category else None
    t = tariffs.load(tariff_id) if tariff_id else None
    cd = _value(r"MSEDCL CD \(KVA\)\s+([\d,.]+)", text)
    total_cd = _value(r"Total Contract Demand \(KVA\)\s+([\d,.]+)", text)
    per = _first(r"(\d{2})-([A-Z]{3})-(\d{4})\s+TO\s+(\d{2})-([A-Z]{3})-(\d{4})", text)
    days = None
    if per:
        d0 = dt.date(int(per.group(3)), MONTHS[per.group(2)], int(per.group(1)))
        d1 = dt.date(int(per.group(6)), MONTHS[per.group(5)], int(per.group(4)))
        days = (d1 - d0).days + 1
        src["days"] = "printed billing period"
    a0, a1 = text.find("Bill for MSEDCL consumption"), text.find("Total Bill for MSEDCL consumption")
    b0, b1 = text.find("Bill for Open Access"), text.find("Total Bill for Open Access")
    part_a, txt_a = _oa_block(text[a0:a1])
    part_b, txt_b = _oa_block(text[b0:b1])
    total_a = _value(r"Total Bill for MSEDCL consumption \(A\)\s+([\d,.]+)", text)
    total_b = _value(r"Total Bill for Open Access \(B\)\s+([\d,.]+)", text)
    total = _value(r"TOTAL CURRENT BILL \(A \+ B\)\s+([\d,.]+)", text)

    # part A: duty line carries tax collection at source; ToD line lists the zone kVAh
    duty_m = _first(r"Electricity Duty\s*\((\d[\d,]*\.\d{2})@([\d.]+)%\)\s*\+\s*Tax Collection at Source\s*\((\d[\d,]*\.\d{2})\)",
                    text[a0:a1])
    if duty_m:
        part_a["duty"], part_a["tcs"] = _num(duty_m.group(1)), _num(duty_m.group(3))
        src["charges.duty"] = "printed: duty part of the 'Electricity Duty ... + Tax Collection at Source' line"
    zm = _first(r"TOD Tariff EC\s+KVAH Units:\s*([\d+\s]+)", text[a0:a1])
    zone_units = {}
    if zm and t:
        vals = [float(v) for v in re.findall(r"\d+", zm.group(1))]
        labels = sorted(set(tariffs.zones(t, int(month[5:]))))
        if len(vals) == len(labels):
            zone_units = dict(zip(labels, vals))
            src["zone_units"] = "printed: ToD line 'KVAH Units: A+B+C+D', zones in MSEDCL's bill order"
    kvah = _value(r"Energy Charges\s+KVAH Units:\s*([\d,]+)", text[a0:a1])
    rates = {
        "energy": _value(r"Energy Charges\s+KVAH Units:\s*[\d,]+\s+([\d.]+)", text[a0:a1]),
        "demand": _value(r"Demand Charges\s+([\d.]+)\s+[\d,]+\.\d{2}", text[a0:a1]),
        "wheeling": None,
        "fac": None, "tax_on_sale": None,
    }
    fm = _first(r"FAC Charges\s*@\s*([\d.]+)", text[a0:a1])
    if fm:
        rates["fac"] = round(float(fm.group(1)) * 100, 4)             # printed in Rs/unit; stored in paise
    tm = _first(r"Tax on Sale\s+([\d.]+)\s+[\d,]+\.\d{2}", text[a0:a1])
    if tm:
        rates["tax_on_sale"] = round(float(tm.group(1)) * 100, 4)
    if part_a.get("wheeling") and kvah:
        rates["wheeling"] = round(part_a["wheeling"] / kvah, 4)
        src["rates.wheeling"] = "wheeling charges / kVAh (the line prints no rate)"
    bd = _value(r"Billed Demand\s+([\d,.]+)", text)
    kwh = _value(r"Units @\s*MSEDCL\s*Tariff[\s\S]*?\n[^\n]*?\d{2}-[A-Z]{3}-\d{4}[^\n]*", text)
    row = _first(r"\d{2}-[A-Z]{3}-\d{4}\s+TO\s+\d{2}-[A-Z]{3}-\d{4}\s+([\d,\s]+)$", text, re.M)
    summary = [_num(x) for x in re.findall(r"\d[\d,]*", row.group(1))] if row else []
    # columns: drawal, injection, units @ MSEDCL tariff, units @ temp tariff, offset current month, offset banked, over-injected
    drawal, injection, kwh = (summary + [None] * 3)[:3]
    hr = _first(r"Highest Recorded Demand\s+([\d,.]+)\s+([\d,]+)\s+([\d.]+)\s+(\d+)", text)
    md, pf = (_num(hr.group(1)), float(hr.group(3))) if hr else (None, None)
    src["pf"] = "printed: P.F. in the 'Highest Recorded Demand' row" if hr else "not read"
    md_msedcl = _value(r"Highest Recorded\s+MSEDCL Demand\s+([\d,.]+)", text) or \
        _value(r"MSEDCL Demand\s+([\d,.]+)", text)
    charges = {k: v for k, v in part_a.items()}
    charges["total"] = total_a
    lines_a = sum(v for k, v in part_a.items())
    if total_a is not None and abs(lines_a - total_a) > 0.005:
        warn.append(f"part A lines add up to {lines_a:,.2f}, the bill prints {total_a:,.2f}")
    oa = {"lines": part_b, "text": txt_b, "total": total_b, "kvah": None}
    wm = _first(r"Wheeling Charges\s*\((\d[\d,]*)@([\d.]+)\)", text[b0:b1])
    if wm:
        oa["kvah"], oa["wheeling_rate"] = _num(wm.group(1)), float(wm.group(2))
    oa["permissions"] = [{"term": m.group(1), "type": m.group(2), "oa_cd": _num(m.group(3))} for m in
                         re.finditer(r"(Short|Medium|Long)\s+Term\s+([A-Z]+)\s+(\d[\d,]*)\s+(?:Captive|IPP|CPP|Third)",
                                     text, re.I)]
    b = {
        "month": month, "tariff_id": tariff_id, "tariff_code": code, "category": category,
        "billing_unit": "kVAh", "kwh": kwh, "kvah": kvah, "rkvah_lag": None, "rkvah_lead": None,
        "zone_units": zone_units, "zone_md_kva": {z: None for z in zone_units}, "md_kva": md_msedcl,
        "md_kva_all_drawal": md, "billing_demand_kva": bd, "billing_demand_inputs": {},
        "contract_demand_kva": cd, "total_contract_demand_kva": total_cd, "pf": pf,
        "area": "city" if re.search(r"Area Type\s+Municipal Corporation", text) else None,
        "rates": rates, "charges": charges, "tod_rs": {}, "days": days,
        "drawal_kwh": drawal, "injection_kwh": injection, "open_access": oa, "total_a_plus_b": total,
        "layout": "open_access",
        "tonnage": None, "operating_days": None, "synthetic": False,
        "source": src, "warnings": warn, "missing": ["tonnage", "operating_days"],
    }
    return b


def _value(pattern: str, text: str, flags=re.I) -> float | None:
    m = re.search(pattern, text, flags)
    if not m:
        return None
    try:
        return _num(m.group(1).rstrip("."))
    except ValueError:
        return None


def _consumption(text: str) -> tuple[float | None, ...] | None:
    """Total Consumption: KWH, KVAH, RKVAH lag, RKVAH lead, KW MD, KVA MD (in the header's order)."""
    head = _first(r"Reading Details([^\n]*)", text)
    order = ["kwh", "kvah", "rkvah_lag", "rkvah_lead", "kw_md", "kva_md"]
    if head:
        h = head.group(1).upper().replace(" ", "")
        found = [(h.find(lbl), key) for key, lbl in (("kwh", "KWH"), ("kvah", "KVAH"), ("rkvah_lag", "RKVAH(LAG)"),
                                                     ("rkvah_lead", "RKVAH(LEAD)"), ("kw_md", "KW(MD)"),
                                                     ("kva_md", "KVA(MD)"))]
        if all(i >= 0 for i, _ in found):
            order = [k for _, k in sorted(found)]
    m = _first(r"^\s*Total Consumption\s+([\d.,\s]+)$", text, re.I | re.M)
    if not m:
        return None
    row = re.sub(r"(\d)\s+\.(\d)", r"\1.\2", m.group(1))          # OCR: "4691 .000" (solar sample)
    nums = [_num(x) for x in row.split()]
    if len(nums) != 6:
        return None
    v = dict(zip(order, nums))
    return tuple(v[k] for k in ("kwh", "kvah", "rkvah_lag", "rkvah_lead", "kw_md", "kva_md"))


def _charges(text: str) -> tuple[dict[str, float], dict[str, str]]:
    """Each printed charge line: the last amount after its label, within its
    column (columns are split at '|')."""
    out, raw = {}, {}
    for line in text.splitlines():
        for part in line.split("|"):
            for key, label in CHARGE_LINES.items():
                if key in out:
                    continue
                m = re.search(label, part, re.I)
                if not m:
                    continue
                rest = part[m.end():]
                amounts = re.findall(MONEY, rest)
                if key in ("ppd", "lf_incentive"):
                    amounts = amounts[:1]            # before / after PPD: take before
                if amounts:
                    raw[key] = amounts[-1].replace(" ", "")
                    out[key] = _num(amounts[-1])
    return out, raw


def _fix_ocr_bars(charges: dict, raw: dict, warn: list[str]) -> None:
    """On the scanned sample a table border before '0.00' is read as '1'
    ('10.00'). Lines in the total are fixed only if dropping that '1' makes
    them add up to the printed total, to the paisa."""
    if "total" not in charges:
        warn.append("total current bill not read; charge lines unchecked")
        return
    lines = [k for k in IN_TOTAL if k in charges]
    diff = sum(charges[k] for k in lines) - charges["total"]
    if abs(diff) < 0.005:
        return
    suspects = [k for k in lines if raw[k].lstrip("-").startswith("1")]
    for n in range(1, len(suspects) + 1):
        for combo in itertools.combinations(suspects, n):
            fixed = {k: _num(raw[k].replace("1", "", 1)) for k in combo}
            if abs(diff - sum(charges[k] - v for k, v in fixed.items())) < 0.005:
                charges.update(fixed)
                warn.append(f"OCR: read {', '.join(raw[k] for k in combo)} as 0.00 on "
                            f"{', '.join(combo)} so the lines add up to the printed total")
                for k in ("lf_incentive", "ppd"):    # same border, credit column
                    if k in raw and raw[k] == "10.00":
                        charges[k] = 0.0
                return
    warn.append(f"charge lines add up to {sum(charges[k] for k in lines):,.2f}, the bill prints "
                f"{charges['total']:,.2f}")


def _zones(text: str, t: dict | None, month: str, kvah: float | None, ec: float | None):
    """Units per ToD zone, from three printed figures per zone: the units
    (often cut short by OCR), the share in % and the ToD charge."""
    warn: list[str] = []
    src: dict[str, str] = {}
    labels = sorted(set(tariffs.zones(t, int(month[5:])))) if t else list("ABCD")
    units: dict[str, float | None] = dict.fromkeys(labels)
    tod_rs: dict[str, float | None] = dict.fromkeys(labels)
    m = _first(r"TOD Consumption Breakup(.*?)(Power Factor Trend|$)", text, re.I | re.S)
    block = m.group(1) if m else ""

    # ToD charges: rows "<zone> HH:MM Hrs-HH:MM Hrs ... <Rs>"; the zone comes from the hours
    adders = {}
    if t:
        bands = tariffs.season(t, int(month[5:]))["bands"]
        adders = {b["zone"]: b for b in bands}
        for mm in re.finditer(r"(\d\d):(\d\d)\s*Hrs\s*-\s*(\d\d):(\d\d)\s*Hrs([^\n]*)", block):
            h0 = int(mm.group(1)) + int(mm.group(2)) / 60
            z = tariffs.band_at(bands, h0)["zone"]
            amt = re.findall(r"(?<![\d.])(-?\d[\d,]*\.\d{2})(?![\d%])", mm.group(5))
            tod_rs[z] = _num(amt[-1]) if amt else None

    # pie labels: "<zone> -", then units, then "(xx.xx%)", in reading order
    tok = re.compile(r"(?P<lbl>(?<![\w:])[A-D8]\s?-(?!\s?\d))|(?P<pct>\((\d{1,3}\.\d{1,2})%\))|"
                     r"(?P<num>(?<![\d.,:\-])\d{1,3}(?:,\d{1,3})+(?![\d.]))")
    lbl = num = None
    pct: dict[str, float] = {}
    printed: dict[str, str] = {}
    for mm in tok.finditer(block):
        if mm.group("lbl"):
            lbl, num = ZONE_OCR[mm.group("lbl")[0]], None
        elif mm.group("num"):
            num = mm.group("num")
        elif lbl:
            pct[lbl] = float(mm.group(3))
            if num:
                printed[lbl] = num
            lbl = num = None

    # a zone printed as "<zone>-0" carries no units (the solar sample: A-0, B read "8-0", C read "९-0");
    # only a printed zero is taken this way, other values must match their share or ToD charge below
    for mm in re.finditer(r"(?<![\w:])([A-D8९])\s?-\s?(\d[\d,]*)(?![\d:,.])", block):
        z = ZONE_OCR.get(mm.group(1), "C" if mm.group(1) == "९" else None)
        if z in units and units[z] is None and _num(mm.group(2)) == 0:
            units[z] = 0.0
            src[f"zone_units.{z}"] = "printed 0"

    if not kvah:
        warn.append("total units not read; zone units not derived")
        return units, tod_rs, src, warn
    total = kvah if (not t or t["billing_unit"] == "kVAh") else None
    if total is None:
        return units, tod_rs, src, warn

    def fits_pct(z, u):
        return z in pct and abs(u - pct[z] * total / 100) <= 0.005 * total / 100 + 0.5

    for z in labels:
        if units[z] is not None:
            continue
        p = printed.get(z)
        if p and fits_pct(z, _num(p)):
            units[z] = _num(p)
            src[f"zone_units.{z}"] = "printed"
            continue
        b = adders.get(z)
        if tod_rs[z] is not None and b and b["value"] and ec:
            u = tod_rs[z] / tariffs.tod_adder(t, b, ec)
            if abs(u - round(u)) < 0.02 and (z not in pct or fits_pct(z, round(u))):
                units[z] = float(round(u))
                src[f"zone_units.{z}"] = f"ToD charge {tod_rs[z]:,.2f} / ({ec} x {b['value']:+.0%})"
    rest = [z for z in labels if units[z] is None]
    left = total - sum(u for u in units.values() if u is not None)
    if rest and all(z in pct for z in rest):
        est = {z: pct[z] * total / 100 for z in rest}
        if abs(sum(est.values()) - left) > len(rest) * (0.005 * total / 100 + 0.5):
            warn.append(f"zone shares do not add up to the units left ({left:.0f}); zones {rest} not derived")
        else:
            base = {z: int(est[z]) for z in rest}            # largest remainder, so the zones sum to the total
            short = round(left) - sum(base.values())
            for z in sorted(rest, key=lambda z: est[z] - base[z], reverse=True)[:max(0, short)]:
                base[z] += 1
            for z in rest:
                units[z] = float(base[z])
                src[f"zone_units.{z}"] = (f"share {pct[z]}% of {total:,.0f}, rounded so the zones add up "
                                          f"(+/-1 unit)")
    for z in labels:
        p = printed.get(z)
        if units[z] is not None and p and src.get(f"zone_units.{z}") != "printed":
            digits = p.replace(",", "")
            if not str(int(units[z])).startswith(digits):
                warn.append(f"zone {z}: derived {units[z]:.0f} units, the cut-short print reads {p}")
    if any(src.get(f"zone_units.{z}", "").startswith("share") for z in labels):
        warn.append("zone units for " + ", ".join(z for z in labels if src.get(f"zone_units.{z}", "").startswith("share"))
                    + " derived from printed shares (the text layer cuts the printed units short)")
    return units, tod_rs, src, warn


def _zone_md_bars(words: list[dict]) -> dict[str, float]:
    """Zone MD from the 'Recorded MD' bar chart: the zone letters sit in a row
    under the bars and each bar's value above it; a value belongs to the
    letter nearest in x. Letters the OCR missed are placed by the spacing."""
    title = next((w for w in words if w["text"] == "Recorded" and
                  any(v["text"] == "MD" and v["page"] == w["page"] and abs(v["y0"] - w["y0"]) < 2 and 0 < v["x0"] - w["x1"] < 8
                      for v in words) and
                  any(v["text"].upper().startswith("MOD") or v["text"].upper().startswith("ZONE")
                      for v in words if v["page"] == w["page"] and abs(v["y0"] - w["y0"]) < 2 and v["x1"] <= w["x0"])), None)
    if title is None:
        return {}
    page = [w for w in words if w["page"] == title["page"]]
    rows: dict[int, list[dict]] = {}
    for w in page:
        if w["text"] in "ABCD" and len(w["text"]) == 1 and w["y0"] > title["y1"]:
            rows.setdefault(round(w["y0"]), []).append(w)
    row = next((sorted(r, key=lambda w: w["x0"]) for y, r in sorted(rows.items())
                if len(r) >= 3 and [w["text"] for w in sorted(r, key=lambda w: w["x0"])] == sorted(w["text"] for w in r)),
               None)
    if row is None:
        return {}
    xs = {w["text"]: (w["x0"] + w["x1"]) / 2 for w in row}
    known = sorted(xs.items(), key=lambda kv: kv[0])
    step = (known[-1][1] - known[0][1]) / (ord(known[-1][0]) - ord(known[0][0]))
    for z in "ABCD":
        xs.setdefault(z, known[0][1] + (ord(z) - ord(known[0][0])) * step)
    y_row = row[0]["y0"]
    out = {}
    for w in page:
        if re.fullmatch(r"\d{1,5}(\.\d+)?", w["text"]) and title["y1"] < w["y0"] < y_row:
            cx = (w["x0"] + w["x1"]) / 2
            z = min(xs, key=lambda k: abs(xs[k] - cx))
            if abs(xs[z] - cx) < step / 2:
                out[z] = float(w["text"])
    return out


# ---------------------------------------------------------------- checks
def bill_tariff(b: dict) -> dict:
    """The bill's library tariff, with the printed per-unit rates (FAC changes
    month to month) and the tax-on-sale option that matches the print."""
    if not b.get("tariff_id"):
        raise ValueError("bill has no tariff_id")
    opts = {}
    t = tariffs.load(b["tariff_id"])
    tax = (b.get("rates") or {}).get("tax_on_sale")
    for name, opt in t.get("options", {}).items():
        for choice, lines in opt["choices"].items():
            if tax is not None and abs(lines.get("tax_on_sale", -1) * 100 - tax) < 0.005:
                opts[name] = choice
    t = tariffs.load(b["tariff_id"], **opts)
    r = b.get("rates") or {}
    for line, key, scale in (("wheeling", "wheeling", 1), ("fac", "fac", 100), ("tax_on_sale", "tax_on_sale", 100)):
        if r.get(key) is not None:
            for ln in t["per_unit_lines"]:
                if ln["line"] == line:
                    ln["rs"] = r[key] / scale
    if r.get("demand") is not None and not isinstance(t["demand_charge"], list):
        t["demand_charge"] = r["demand"]
    return t


def reconcile(b: dict, t: dict | None = None) -> dict:
    """Rebuild the bill with tariff.bill() from the bill's own units, demand and
    rates, and compare line by line with the print. ok = every line within a paisa.

    The model gets the bill's total units (energy, wheeling and FAC use them;
    the ToD line uses the zone units), its recorded MD (any excess over contract
    demand) and its printed PF (per-kWh lines, where the tariff says so).
    Printed lines the tariff does not make (tax collection at source, debit
    adjustments) enter the total as printed and are listed as such. A model
    line of zero that the bill does not print is not a difference."""
    t = t or bill_tariff(b)
    month = int(b["month"][5:])
    ec = (b.get("rates") or {}).get("energy")
    total_units = b.get("kvah") if t["billing_unit"] == "kVAh" else b.get("kwh")
    model = tariffs.bill(t, month, b["zone_units"], kwh=b["kwh"], billing_demand_kva=b["billing_demand_kva"],
                         energy_charge=ec, contract_demand_kva=b.get("contract_demand_kva"),
                         hours=24 * b["days"] if b.get("days") else None, md_kva=b.get("md_kva"),
                         units_total=total_units, billed_pf=b.get("pf"),
                         round_kwh_lines=b.get("layout") != "open_access")
    passthrough = {k: b["charges"][k] for k in ("tcs", "debit_adjustment") if b["charges"].get(k)}
    model["total"] += sum(passthrough.values())
    lines = {}
    for k, v in model.items():
        printed = b["charges"].get(k)
        if printed is None and (k == "lf_incentive" or abs(v) < 0.005):
            continue
        if k == "ppd" and printed is None:
            continue
        lines[k] = {"printed": printed, "model": round(v, 2),
                    "diff": None if printed is None else round(v - printed, 2)}
    for k, v in passthrough.items():
        lines[k] = {"printed": v, "model": v, "diff": 0.0, "as_printed": True}
    ok = all(x["diff"] is not None and abs(x["diff"]) <= 0.01 for x in lines.values())
    out = {"tariff_id": t["id"], "ok": ok, "lines": lines}
    if b.get("open_access"):
        out["open_access"] = reconcile_open_access(b, t)
    return out


def reconcile_open_access(b: dict, t: dict) -> dict:
    """The open-access lines (part B), each reproduced from a sourced rate,
    reproduced only as printed rate x units, or not reproduced, with why."""
    oa, r = b["open_access"], t.get("open_access") or {}
    kvah = oa.get("kvah")
    printed = oa["lines"]
    lines: dict[str, dict] = {}

    def put(key, model, status, why):
        p = printed.get(key)
        lines[key] = {"printed": p, "model": None if model is None else round(model, 2),
                      "diff": None if model is None or p is None else round(model - p, 2), "status": status, "why": why}

    if kvah and r.get("wheeling_rs_per_kvah") is not None:
        put("wheeling", kvah * r["wheeling_rs_per_kvah"], "reproduced",
            f"{kvah:,.0f} OA kVAh x {r['wheeling_rs_per_kvah']} Rs/kVAh (tariff open_access.wheeling, sourced)")
    if oa.get("permissions") and r.get("operating_rs_per_permission"):
        rate = r["operating_rs_per_permission"]
        each = [rate["up_to_5_mw"] if p["oa_cd"] <= 5000 else rate["above_5_mw"] for p in oa["permissions"]]
        put("operating", sum(each), "reproduced",
            f"{len(each)} permissions x Rs {each[0]:,} (tariff open_access.operating, sourced)")
    if kvah and printed.get("transmission"):
        rate = printed["transmission"] / kvah
        put("transmission", round(rate, 4) * kvah, "rate as printed",
            f"{kvah:,.0f} OA kVAh x {rate:.2f} Rs/kVAh; the rate's source is NOT FOUND (sheet: short-term "
            f"{r.get('transmission_short_term_rs_per_kvah')} Rs/kVAh, medium/long-term "
            f"Rs {r.get('transmission_medium_long_term_rs_per_kw_month')}/kW/month)")
    if printed.get("duty"):
        put("duty", None, "not reproduced",
            "electricity duty on open-access energy: no rate or base found (the printed base equals the amount)")
    nonzero = {k for k, v in printed.items() if v}
    for k in sorted(nonzero - set(lines)):
        put(k, None, "not reproduced", "no rule in the library")
    return {"lines": lines, "total": oa.get("total"),
            "reproduced_rs": sum(v["model"] for v in lines.values() if v["status"] == "reproduced" and v["model"]),
            "rate_as_printed_rs": sum(v["model"] for v in lines.values() if v["status"] == "rate as printed"),
            "not_reproduced_rs": sum(v["printed"] or 0 for v in lines.values() if v["status"] == "not reproduced")}

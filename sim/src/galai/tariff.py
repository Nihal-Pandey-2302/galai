"""Tariff library: versioned JSON tariffs and the prices and bills built from them.

Files live in `tariffs/<discom>/<category>/<effective_date>.json`; the id is
that path without the extension. Every value in a file carries its source in
`provenance`; values not read from a source are labelled ASSUMPTION there.

One slot is 15 minutes. A tariff prices a unit in up to three ways:
  - the energy charge, per billed unit (kVAh or kWh), moved by the ToD band;
  - flat per-unit lines (wheeling, FAC, tax on sale), each per billed unit or per kWh;
  - electricity duty, a percentage of named lines.
`bill()` builds a month's bill from zone units the way the DISCOM prints it;
`kwh_price()` gives the same rupees per kWh drawn in each slot, for the
scheduler and the day evaluator. A test checks the two agree.
"""

import json
from functools import cache
from pathlib import Path

SLOTS = 96
SLOT_H = 0.25
TARIFF_DIR = Path(__file__).parent / "tariffs"
MONTHS = range(1, 13)
LINES = ("demand", "energy", "tod", "wheeling", "fac", "tax_on_sale")


def slot_hour(i: int) -> float:
    return (i % SLOTS) * SLOT_H


# ---------------------------------------------------------------- loading
def library() -> list[str]:
    return sorted(str(p.relative_to(TARIFF_DIR).with_suffix("")) for p in TARIFF_DIR.rglob("*.json"))


@cache
def _load(tariff_id: str) -> str:
    return (TARIFF_DIR / f"{tariff_id}.json").read_text()


def load(tariff_id: str, **options: str) -> dict:
    """A fresh copy, so callers may override fields for a sweep.

    options pick a choice for each of the file's `options` (for MSEDCL,
    area="city" or "non_city" sets the tax-on-sale rate); unset ones take
    the file's default.
    """
    t = json.loads(_load(tariff_id))
    if t["id"] != tariff_id:
        raise ValueError(f"{tariff_id}: file id is {t['id']}")
    validate(t)
    return apply_options(t, **options)


def apply_options(t: dict, **options: str) -> dict:
    """Set per-unit line rates from the chosen option values."""
    avail = t.get("options", {})
    unknown = set(options) - set(avail)
    if unknown:
        raise ValueError(f"{t['id']}: no option {sorted(unknown)}")
    t["options_applied"] = {}
    for name, opt in avail.items():
        choice = options.get(name, opt["default"])
        for line, rs in opt["choices"][choice].items():
            next(ln for ln in t["per_unit_lines"] if ln["line"] == line)["rs"] = rs
        t["options_applied"][name] = choice
    return t


def from_file(path: str | Path) -> dict:
    """A tariff outside the library (test fixtures, a user's draft)."""
    t = json.loads(Path(path).read_text())
    validate(t)
    return t


def validate(t: dict) -> None:
    if t["billing_unit"] not in ("kVAh", "kWh"):
        raise ValueError(f"{t['id']}: billing_unit {t['billing_unit']}")
    if t["tod"]["kind"] not in ("pct", "rs"):
        raise ValueError(f"{t['id']}: tod kind {t['tod']['kind']}")
    months = sorted(m for s in t["tod"]["seasons"] for m in s["months"])
    if months != list(MONTHS):
        raise ValueError(f"{t['id']}: seasons must cover each month once, got {months}")
    for s in t["tod"]["seasons"]:
        edges = [(b["start_h"], b["end_h"]) for b in s["bands"]]
        if edges[0][0] != 0 or edges[-1][1] != 24 or any(a[1] != b[0] for a, b in zip(edges, edges[1:])):
            raise ValueError(f"{t['id']} {s['name']}: bands must tile 00-24 in order, got {edges}")
    for ln in t["per_unit_lines"]:
        if ln["line"] not in LINES or ln["per"] not in ("billed", "kwh"):
            raise ValueError(f"{t['id']}: bad per-unit line {ln}")
    if not set(t["duty"]["base"]) <= set(LINES):
        raise ValueError(f"{t['id']}: duty base {t['duty']['base']}")
    for key in ("energy_charge", "demand_charge", "billing_unit", "tod", "billing_demand"):
        if key not in t["provenance"]:
            raise ValueError(f"{t['id']}: no provenance for {key}")


def bills_kvah(t: dict) -> bool:
    return t["billing_unit"] == "kVAh"


def demand_rs(t: dict, kva: float) -> float:
    """Monthly demand charge before duty: flat Rs/kVA, or telescopic slabs
    [{"up_to_kva": 500, "rs": 150}, ..., {"up_to_kva": null, "rs": 475}]."""
    dc = t["demand_charge"]
    if not isinstance(dc, list):
        return kva * dc
    out, lo = 0.0, 0.0
    for slab in dc:
        hi = slab["up_to_kva"] if slab["up_to_kva"] is not None else float("inf")
        out += max(0.0, min(kva, hi) - lo) * slab["rs"]
        lo = hi
    return out


# ---------------------------------------------------------------- ToD
def season(t: dict, month: int) -> dict:
    return next(s for s in t["tod"]["seasons"] if month in s["months"])


def band_at(bands: list[dict], h: float) -> dict:
    for b in bands:
        if b["start_h"] <= h < b["end_h"]:
            return b
    raise ValueError(f"no ToD band covers hour {h}")


def zones(t: dict, month: int) -> list[str]:
    """Zone label of each slot in that month."""
    bands = season(t, month)["bands"]
    return [band_at(bands, slot_hour(i))["zone"] for i in range(SLOTS)]


def tod_adder(t: dict, band: dict, ec: float) -> float:
    """Rs per billed unit the band adds to (or takes off) the energy charge."""
    return ec * band["value"] if t["tod"]["kind"] == "pct" else band["value"]


def mean_band_value(t: dict, h: float) -> float:
    """Month-weighted ToD value at hour h (fraction or Rs, per `tod.kind`)."""
    return sum(band_at(season(t, m)["bands"], h)["value"] for m in MONTHS) / 12


# ---------------------------------------------------------------- bill
def _line_rs(t: dict, line: str, per: str) -> float:
    return sum(ln["rs"] for ln in t["per_unit_lines"] if ln["line"] == line and ln["per"] == per)


def load_factor_pct(units: float, contract_demand_kva: float, hours: float) -> float:
    """MSEDCL definition: consumption / (CD x unity PF x supply hours in the month)."""
    return 100 * units / (contract_demand_kva * hours)


def lf_incentive_frac(t: dict, lf_pct: float) -> float:
    """Load-factor incentive as a fraction of energy charges (0 if the tariff has none)."""
    r = t.get("lf_incentive")
    if not r:
        return 0.0
    lo, mid = r["from_pct"], r["step_pct"]
    pts1 = max(0.0, min(lf_pct, mid) - lo)
    pts2 = max(0.0, lf_pct - mid)
    return min(r["cap_pct"], pts1 * r["rate_below_step"] + pts2 * r["rate_above_step"]) / 100


def bill(t: dict, month: int, zone_units: dict[str, float], kwh: float,
         billing_demand_kva: float, energy_charge: float | None = None,
         contract_demand_kva: float | None = None, hours: float | None = None,
         prompt_payment: bool = True, cd_exceeded: bool = False) -> dict[str, float]:
    """A month's bill as the DISCOM prints it: one Rs amount per line, then duty and total.

    zone_units are billed units (kVAh or kWh per `billing_unit`) per ToD zone.
    The load-factor incentive is computed only when contract demand and supply
    hours are given; it needs prompt payment and no contract-demand overrun.
    """
    ec = t["energy_charge"] if energy_charge is None else energy_charge
    bands = {b["zone"]: b for b in season(t, month)["bands"]}
    units = sum(zone_units.values())
    out = {
        "demand": demand_rs(t, billing_demand_kva),
        "energy": units * ec,
        "tod": sum(u * tod_adder(t, bands[z], ec) for z, u in zone_units.items()),
    }
    for line in ("wheeling", "fac", "tax_on_sale"):
        out[line] = units * _line_rs(t, line, "billed") + kwh * _line_rs(t, line, "kwh")
    out["duty"] = t["duty"]["pct"] / 100 * sum(out[k] for k in t["duty"]["base"])
    out["lf_incentive"] = 0.0
    if contract_demand_kva and hours and prompt_payment and not cd_exceeded:
        lf = load_factor_pct(units, contract_demand_kva, hours)
        out["lf_incentive"] = -lf_incentive_frac(t, lf) * sum(out[k] for k in t["lf_incentive"]["base"]) \
            if t.get("lf_incentive") else 0.0
    out["total"] = sum(out.values())
    return out


def kwh_price(t: dict, pf: float, energy_charge: float | None = None, month: int | None = None) -> list[float]:
    """Rs per kWh drawn in each slot, every per-unit line and its duty included.

    Demand charges are left out (they depend on the month's peak, not the slot).
    With no month, seasons are weighted by their months, so one modelled day
    stands for the year.
    """
    months = MONTHS if month is None else [month]
    ec = t["energy_charge"] if energy_charge is None else energy_charge
    billed_per_kwh = 1 / pf if bills_kvah(t) else 1.0
    duty = t["duty"]["pct"] / 100
    in_base = lambda line: duty if line in t["duty"]["base"] else 0.0
    flat_billed = sum(_line_rs(t, ln, "billed") * (1 + in_base(ln)) for ln in ("wheeling", "fac", "tax_on_sale"))
    flat_kwh = sum(_line_rs(t, ln, "kwh") * (1 + in_base(ln)) for ln in ("wheeling", "fac", "tax_on_sale"))
    out = [0.0] * SLOTS
    for m in months:
        bands = season(t, m)["bands"]
        for i in range(SLOTS):
            b = band_at(bands, slot_hour(i))
            per_billed = ec * (1 + in_base("energy")) + tod_adder(t, b, ec) * (1 + in_base("tod")) + flat_billed
            out[i] += (per_billed * billed_per_kwh + flat_kwh) / len(months)
    return out


def price_vector(t: dict, energy_charge: float | None = None) -> list[float]:
    """Energy charge + ToD + wheeling per billed unit, year-weighted, before duty (what the band colours show)."""
    ec = t["energy_charge"] if energy_charge is None else energy_charge
    wheel = _line_rs(t, "wheeling", "billed")
    return [sum(ec + tod_adder(t, band_at(season(t, m)["bands"], slot_hour(i)), ec) for m in MONTHS) / 12 + wheel
            for i in range(SLOTS)]


def bands_summary(t: dict) -> list[dict]:
    """Year-weighted bands for the dashboard: (start_h, end_h, fraction of energy charge).

    Band edges are the union of every season's edges.
    """
    edges = sorted({e for s in t["tod"]["seasons"] for b in s["bands"] for e in (b["start_h"], b["end_h"])})
    out = []
    for a, b in zip(edges, edges[1:]):
        v = mean_band_value(t, a)
        frac = v if t["tod"]["kind"] == "pct" else v / t["energy_charge"]
        if out and abs(out[-1]["frac"] - frac) < 1e-12:
            out[-1]["end_h"] = b
        else:
            out.append({"start_h": a, "end_h": b, "frac": frac})
    return out


# ---------------------------------------------------------------- billing demand
def billing_demand(t: dict, md_kva_by_zone: dict[str, float], contract_demand_kva: float,
                   history: list[float] = ()) -> tuple[float, float]:
    """(billing demand, value this month adds to the ratchet history).

    Billing demand = max(recorded MD outside the excluded zones,
                         ratchet % of the highest basis value in the previous
                         `ratchet_months` months (capped at CD if `ratchet_cap_cd`),
                         floor % of contract demand, `min_kva`).
    `ratchet_basis` picks what the ratchet looks back at: "billing_demand"
    (MSEDCL order text), "counted_md" (MD outside excluded zones, as the
    Dec 2025 bill applies it) or "recorded_md" (all zones).
    history holds the earlier months' basis values, oldest first.
    """
    rule = t["billing_demand"]
    excluded = set(rule.get("md_excluded_zones", []))
    md_all = max(md_kva_by_zone.values())
    md_counted = max((v for z, v in md_kva_by_zone.items() if z not in excluded), default=0.0)
    n = rule.get("ratchet_months", 0)
    ratchet = rule.get("ratchet_pct", 0) / 100 * max(history[-n:], default=0.0) if n else 0.0
    if rule.get("ratchet_cap_cd"):
        ratchet = min(ratchet, contract_demand_kva)
    bd = max(md_counted, ratchet, rule["cd_floor_pct"] / 100 * contract_demand_kva, rule.get("min_kva", 0.0))
    basis = {"billing_demand": bd, "recorded_md": md_all, "counted_md": md_counted}[rule.get("ratchet_basis", "billing_demand")]
    return bd, basis


def annual_billing_demand(t: dict, load_kw: list[float], pf: float, contract_demand_kva: float) -> list[float]:
    """Billing demand for each month, Jan to Dec, when every day looks like load_kw.

    Runs two years so the ratchet reaches steady state, and returns the second.
    """
    history: list[float] = []
    out = []
    for m in list(MONTHS) * 2:
        md: dict[str, float] = {}
        for z, kw in zip(zones(t, m), load_kw):
            md[z] = max(md.get(z, 0.0), kw / pf)
        bd, basis = billing_demand(t, md, contract_demand_kva, history)
        history.append(basis)
        out.append(bd)
    return out[12:]

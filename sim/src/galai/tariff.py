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
import math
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


def excess_demand_rs(t: dict, md_kva: float | None, contract_demand_kva: float | None,
                     billing_demand_kva: float) -> float:
    """The charge for demand above contract demand (tariff `excess_demand`), before duty.

    "extra_multiple": `multiple` x the demand rate on the recorded MD above CD,
    on top of the normal demand charge (MSEDCL 1.5, UPPCL 2.0; TNERC and KERC
    1.0, i.e. the excess billed at twice the normal rate in all).
    "rate_above_cd": billing demand above CD at `rs_per_kva` in place of the
    slab rate (GERC Rs 555). Each tariff file cites its clause."""
    r = t.get("excess_demand")
    if not r or not contract_demand_kva or md_kva is None:
        return 0.0
    if r["kind"] == "extra_multiple":
        excess = max(0.0, md_kva - contract_demand_kva)
        if not excess:
            return 0.0
        rate = (demand_rs(t, billing_demand_kva) - demand_rs(t, max(0.0, billing_demand_kva - excess))) / excess \
            if billing_demand_kva >= excess else demand_rs(t, 1.0)
        return r["multiple"] * rate * excess
    if r["kind"] == "rate_above_cd":
        over = max(0.0, billing_demand_kva - contract_demand_kva)
        return r["rs_per_kva"] * over - (demand_rs(t, billing_demand_kva) - demand_rs(t, billing_demand_kva - over))
    raise ValueError(f"{t['id']}: excess_demand kind {r['kind']}")


def bill(t: dict, month: int, zone_units: dict[str, float], kwh: float,
         billing_demand_kva: float, energy_charge: float | None = None,
         contract_demand_kva: float | None = None, hours: float | None = None,
         prompt_payment: bool = True, cd_exceeded: bool = False, md_kva: float | None = None,
         units_total: float | None = None, billed_pf: float | None = None,
         round_kwh_lines: bool = True, pf: float | None = None) -> dict[str, float]:
    """A month's bill as the DISCOM prints it: one Rs amount per line, then duty and total.

    zone_units are billed units (kVAh or kWh per `billing_unit`) per ToD zone;
    the ToD line uses them. Energy, wheeling and FAC use `units_total` when
    given (a printed bill's total can differ from its zone units' sum by a
    unit of rounding), else the zones' sum.
    md_kva: the month's recorded MD (all hours); above contract demand it
    adds `excess_demand` and stops the load-factor incentive.
    billed_pf: a real bill's printed PF; with it, per-kWh lines use
    billed units x PF when the tariff says so (`kwh_lines_units`), rounded to
    whole units unless round_kwh_lines is False (the open-access layout).
    pf: the month's average PF; with it, a tariff's power-factor clause adds
    `pf_adjustment` (penalty +, rebate -), outside the duty base (ASSUMPTION).
    The load-factor incentive is computed only when contract demand and supply
    hours are given; it needs prompt payment and no contract-demand overrun.
    `ppd` (prompt payment discount, a credit) is reported after the total,
    not in it, as the bill prints it."""
    ec = t["energy_charge"] if energy_charge is None else energy_charge
    bands = {b["zone"]: b for b in season(t, month)["bands"]}
    units = sum(zone_units.values()) if units_total is None else units_total
    kwh_lines = kwh
    rule = t.get("kwh_lines_units")
    if rule == "billed_units_x_pf_rounded" and billed_pf and bills_kvah(t):
        kwh_lines = float(round(units * billed_pf)) if round_kwh_lines else units * billed_pf
    out = {
        "demand": demand_rs(t, billing_demand_kva),
        "energy": units * ec,
        "tod": sum(u * tod_adder(t, bands[z], ec) for z, u in zone_units.items()),
    }
    for line in ("wheeling", "fac", "tax_on_sale"):
        out[line] = units * _line_rs(t, line, "billed") + kwh_lines * _line_rs(t, line, "kwh")
    out["excess_demand"] = excess_demand_rs(t, md_kva, contract_demand_kva, billing_demand_kva)
    if pf is not None and t.get("pf_adjustment"):      # only when the caller gives the month's PF
        share, per_kwh = pf_adjustment(t, pf)
        out["pf_adjustment"] = share * sum(out[k] for k in t["pf_adjustment"].get("base", [])) + per_kwh * kwh
    if out["excess_demand"] > 0:
        cd_exceeded = True
    out["duty"] = t["duty"]["pct"] / 100 * sum(out[k] for k in t["duty"]["base"])
    out["lf_incentive"] = 0.0
    if contract_demand_kva and hours and prompt_payment and not cd_exceeded:
        lf = load_factor_pct(units, contract_demand_kva, hours)
        out["lf_incentive"] = -lf_incentive_frac(t, lf) * sum(out[k] for k in t["lf_incentive"]["base"]) \
            if t.get("lf_incentive") else 0.0
    out["total"] = sum(out.values())
    ppd = t.get("prompt_payment_discount")
    if ppd:
        out["ppd"] = -float(math.floor(ppd["pct"] / 100 * sum(out[k] for k in ppd["base"]) + 0.5))
    return out


def pf_adjustment(t: dict, pf: float | None) -> tuple[float, float]:
    """The tariff's power-factor clause (`pf_adjustment`) for a month's average PF: (share of its base lines,
    + penalty / - rebate; Rs per kWh). (0, 0) with no clause or no PF. Kinds:
    slab_rate_on_whole_drop (TNERC: the slab's rate times the drop from `from`), steps (GERC: per step below
    each threshold, a rebate per step above one), ps_per_kwh (KERC: paise per kWh per step below)."""
    a = t.get("pf_adjustment")
    if not a or not pf:
        return 0.0, 0.0
    from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal
    if a.get("pf_rounding") == "cut3_round2":      # KERC: 0.8949 -> 0.89, 0.8951 -> 0.895 -> 0.90
        pf = float(Decimal(repr(pf)).quantize(Decimal("0.001"), ROUND_DOWN).quantize(Decimal("0.01"), ROUND_HALF_UP))
    elif a.get("pf_rounding") == "round2":
        pf = float(Decimal(repr(pf)).quantize(Decimal("0.01"), ROUND_HALF_UP))
    per = a.get("per", 0.01)
    steps = (lambda d: math.ceil(d / per - 1e-9)) if a.get("count") == "part" else (lambda d: math.floor(d / per + 1e-9))
    kind = a["kind"]
    if kind == "slab_rate_on_whole_drop":
        if pf >= a["from"]:
            return 0.0, 0.0
        rate = next(r for lo, r in a["slabs"] if pf >= lo)
        return rate * steps(a["from"] - pf) / 100, 0.0
    if kind == "steps":
        pct = sum(s["pct_per_step"] * steps(s["below"] - max(pf, s["floor"])) for s in a.get("penalty", [])
                  if pf < s["below"])
        r = a.get("rebate")
        if r and pf > r["above"]:
            pct -= r["pct_per_step"] * steps(pf - r["above"])
        return pct / 100, 0.0
    if kind == "ps_per_kwh":
        return 0.0, (a["ps_per_step"] * steps(a["below"] - pf) / 100 if pf < a["below"] else 0.0)
    raise ValueError(f"{t['id']}: unknown pf_adjustment kind {kind}")


def cd_revision_risk(t: dict, months_md: dict[str, float], contract_demand_kva: float) -> dict | None:
    """How close a unit is to the DISCOM raising its contract demand for repeated
    overruns (tariff `excess_demand.revision`): overruns counted per calendar or
    financial year from {"YYYY-MM": recorded MD}, an overrun being an MD above
    contract demand by more than `min_over_pct` (GERC: 5% or more; else any).
    `revised_to` says what the contract demand would become in the worst year:
    the year's highest MD (MSEDCL), the lowest overrun MD (UPPCL), the mean of
    `mean_of.n` overrun MDs (GERC: four; the four highest when there are more,
    ASSUMPTION, `mean_of.text`). `period` says which year the rule reads
    (GERC: the last financial year). None if the tariff has no rule."""
    r = (t.get("excess_demand") or {}).get("revision")
    if not r:
        return None
    over_at = contract_demand_kva * (1 + r.get("min_over_pct", 0) / 100)
    by_year: dict[str, int] = {}
    mds_by_year: dict[str, list[float]] = {}
    over_by_year: dict[str, list[float]] = {}
    for month, md in sorted(months_md.items()):
        y, m = (int(x) for x in month.split("-"))
        key = str(y) if r["year"] == "calendar" else f"FY{y if m >= 4 else y - 1}-{(y + 1 if m >= 4 else y) % 100:02d}"
        by_year.setdefault(key, 0)
        mds_by_year.setdefault(key, []).append(md)
        is_over = md >= over_at if r.get("min_over_pct") else md > contract_demand_kva
        if is_over:
            by_year[key] += 1
            over_by_year.setdefault(key, []).append(md)
    worst = max(by_year.items(), key=lambda kv: kv[1], default=(None, 0))
    trigger = r["more_than"] + 1 if "more_than" in r else r["at_least"]
    over = over_by_year.get(worst[0], [])
    to = r.get("revised_to")
    revised = (None if worst[1] < trigger or not to else
               max(mds_by_year[worst[0]]) if to == "highest" else min(over) if to == "lowest" else
               _mean_of(over, r.get("mean_of") or {}, trigger) if to == "mean_of_overruns" else None)
    return {"year": r["year"], "trigger_overruns": trigger, "overruns_by_year": by_year,
            "worst_year": worst[0], "worst_overruns": worst[1],
            "triggered": worst[1] >= trigger, "one_more_triggers": worst[1] == trigger - 1,
            "min_over_pct": r.get("min_over_pct", 0), "revised_to": to, "revised_kva": revised,
            "period": r.get("period", r["year"]), "mean_of": r.get("mean_of"),
            "rule": r["text"], "source": r["source"]}


def _mean_of(over: list[float], mean_of: dict, trigger: int) -> float:
    """The mean of `n` overrun MDs: the highest ones when the year has more (ASSUMPTION, the tariff says)."""
    n = int(mean_of.get("n", trigger))
    pick = sorted(over, reverse=mean_of.get("pick", "highest") == "highest")[:n]
    return sum(pick) / len(pick)


def net_meter(t: dict, month: int, import_by_zone: dict[str, float], export_by_zone: dict[str, float],
              credit_in: dict[str, float] | None = None) -> dict:
    """Net metering of rooftop generation per ToD zone (tariff `net_metering`).

    Within each zone, consumption is first offset by that zone's injection
    (and by credit banked in that zone earlier); what is left of a zone's
    surplus may offset consumption only in the zones `banking_moves` allows
    (MSEDCL: MERC Case 75 of 2025 para 18.21-18.22, p.79). Across allowed
    zones the dearest is offset first (ASSUMPTION, the consumer-favourable
    order). Returns the billed units per zone, the surplus carried as credit
    per zone, and every transfer as (from_zone, to_zone, units)."""
    nm = t.get("net_metering")
    if not nm:
        raise ValueError(f"{t['id']}: no net_metering rules")
    bands = {b["zone"]: b for b in season(t, month)["bands"]}
    labels = sorted(set(import_by_zone) | set(export_by_zone) | set(credit_in or {}) | set(bands))
    need = {z: float(import_by_zone.get(z, 0.0)) for z in labels}
    have = {z: float(export_by_zone.get(z, 0.0)) + float((credit_in or {}).get(z, 0.0)) for z in labels}
    applied = []
    for z in labels:                                   # same zone first
        u = min(need[z], have[z])
        if u > 0:
            need[z] -= u
            have[z] -= u
            applied.append((z, z, u))
    moves = nm["banking_moves"]
    for src in labels:
        targets = sorted((z for z in moves.get(src, [src]) if z != src and z in need),
                         key=lambda z: -bands[z]["value"] if z in bands else 0.0)
        for z in targets:
            u = min(need[z], have[src])
            if u > 0:
                need[z] -= u
                have[src] -= u
                applied.append((src, z, u))
    return {"billed_units": need, "credit_out": {z: v for z, v in have.items() if v > 0}, "applied": applied}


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
def bill_kva(t: dict, kva: float) -> float:
    """Billing demand as a printed bill states it: whole kVA, 0.5 and above up, when the
    tariff's `round_kva` says so (KERC 1(D); MSEDCL INFERRED from three public bills)."""
    if t["billing_demand"].get("round_kva") == "half_up":
        return float(math.floor(kva + 0.5))
    return kva


def billing_demand(t: dict, md_kva_by_zone: dict[str, float], contract_demand_kva: float,
                   history: list[float] = (), whole_kva: bool = False) -> tuple[float, float]:
    """(billing demand, value this month adds to the ratchet history).

    Billing demand = max(recorded MD outside the excluded zones,
                         ratchet % of the highest basis value in the previous
                         `ratchet_months` months (capped at CD if `ratchet_cap_cd`),
                         floor % of contract demand, `min_kva`).
    `ratchet_basis` picks what the ratchet looks back at: "billing_demand"
    (MSEDCL order text), "counted_md" (MD outside excluded zones, as the
    Dec 2025 bill applies it) or "recorded_md" (all zones).
    history holds the earlier months' basis values, oldest first.
    whole_kva rounds as a printed bill does (the tariff's `round_kva`), for monthly bills.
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
    # the model's year of identical days (annual_billing_demand, the scheduler's demand price) stays continuous
    if whole_kva:
        bd = bill_kva(t, bd)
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

"""APFC raised to PF 0.99 (P12): what holding a better power factor would have saved on the unit's own bills.

The fleet already runs APFC at about 0.95 (params pf_baseline), so the row is the capacitor kVAr added to
raise the target from the unit's own PF to 0.99, not a panel installed from scratch (a unit with no APFC
reads the same way from its own, lower PF).

The unit's months are re-billed with `tariff.bill` twice: at each month's own PF (kWh / kVAh) and at the
target. A better PF draws the same kWh with fewer kVAh and a lower kVA peak, so:
- on kVAh-billed tariffs (MSEDCL HT since 1 Apr 2020, MERC_M para 7.16.7, p.585; UPPCL HV-2) the billed units
  fall by PF / target, and neither adds a PF clause on top (MERC_M para 7.16.11, p.586; UPERC_26 General
  Provisions 8(i), p.412);
- on kWh-billed tariffs (TNERC, GERC, KERC) the units stay and the tariff's PF clause applies
  (`tariff.pf_adjustment`: TNERC and KERC penalties below 0.90, GERC also a rebate above 0.95);
- on every tariff the month's kVA demand falls by the same ratio, down to the contract-demand floor
  (billing demand recomputed as in contract.year_at).
It is a cost lever, not an energy saving: kWh does not change (capacitor losses, 0.2-6 W per kVAr, BEE Guide
Book 3 ch. 1, are left out), so the row is outside the retrofit package and ADEETIE's 10% energy test.

Target PF 0.99 (ASSUMPTION: the "desired" PF in the SIDBI foundry guide 2009, Table 11, p.15, and the UNIDO
Faridabad foundry compendium 2022, Tech No. 19, Table 28; no measured foundry result found), swept 0.97-0.99.
Size: added kVAr = the year's peak kW x (tan(acos PF) - tan(acos target)), the textbook rule (BEE Guide Book 3
ch. 1). Price Rs 1,691-1,948 per kVAr: LT 415 V APFC panels, 100-500 kVAr, ex-GST (Delhi Jal Board Schedule of
Rates (E&M) 2022, ch. 14, printed p.213-216); an HT or detuned panel's price was NOT FOUND and may be higher.
UNIDO_CBE p.17's cluster figure (invest Rs 4-8 lakh, save Rs 6-10 lakh a year) is shown beside it.
"""

from __future__ import annotations

import math

from . import params
from . import tariff as tariffs
from .contract import _days, _recorded_md, _tariff_of, _zone_md

TARGET_PF = 0.99                      # ASSUMPTION (SIDBI 2009 Table 11; UNIDO Faridabad 2022 Table 28)
TARGET_SWEEP = (0.97, 0.99)
RS_PER_KVAR = (1691.0, 1948.0)        # DJB SoR (E&M) 2022 ch. 14, LT APFC panels 500 and 100 kVAr, ex-GST
PAYBACK_FLAG_YR = 3.0                 # ASSUMPTION: the workbench flags a lever that pays back within 3 years
SOURCES = {
    "target": "ASSUMPTION 0.99, swept 0.97-0.99: SIDBI/Winrock 'Energy conservation measures in the foundry "
              "sector' (2009) Table 11, p.15 ('desired power factor 0.99'); UNIDO/BEE Faridabad foundry "
              "compendium (2022) Tech No. 19, Table 28 (0.95 -> 0.99)",
    "price": "Delhi Jal Board Schedule of Rates (E&M) 2022, ch. 14, printed p.213-216: LT 415 V APFC panels, "
             "100 kVAr Rs 1,94,750 (Rs 1,948/kVAr) to 500 kVAr Rs 8,45,500 (Rs 1,691/kVAr), ex-GST. HT or "
             "detuned panel price NOT FOUND",
    "sizing": "kVAr = peak kW x (tan(acos PF) - tan(acos target)), BEE Guide Book 3 ch. 1",
    "cluster": "UNIDO_CBE p.17: APFC invest Rs 4-8 lakh, saving Rs 6-10 lakh a year, payback < 1 year",
}


def _pf(b: dict) -> float:
    if b.get("pf"):
        return float(b["pf"])
    if b.get("kvah"):
        return float(b["kwh"]) / float(b["kvah"])
    raise ValueError(f"bill {b['month']}: no PF (kWh / kVAh)")


def _year(bills: list[dict], target: float | None, cache: dict) -> dict:
    """The year re-billed at each month's own PF (target None) or at max(own PF, target)."""
    history: list[float] = []
    months = []
    for final in (False, True):
        for b in bills:
            t = _tariff_of(b, cache)
            pf0 = _pf(b)
            pf1 = pf0 if target is None else max(pf0, target)
            k = pf0 / pf1                                          # kVA and kVAh scale by this
            cd = b.get("contract_demand_kva")
            zmd = {z: v * k for z, v in _zone_md(b).items()}
            bd, basis = tariffs.billing_demand(t, zmd, cd, history, whole_kva=True)
            history.append(basis)
            if not final:
                continue
            units = {z: u * (k if tariffs.bills_kvah(t) else 1.0) for z, u in b["zone_units"].items()}
            r = tariffs.bill(t, int(b["month"][5:]), units, kwh=b["kwh"], billing_demand_kva=bd,
                             energy_charge=(b.get("rates") or {}).get("energy"), contract_demand_kva=cd,
                             hours=24 * _days(b), md_kva=_recorded_md(b) * k, pf=pf1)
            months.append({"month": b["month"], "pf": pf1, "total": r["total"], "demand": r["demand"],
                           "pf_adjustment": r.get("pf_adjustment", 0.0), "billing_demand_kva": bd})
    return {"year_rs": sum(m["total"] for m in months), "demand_rs": sum(m["demand"] for m in months),
            "pf_adjustment_rs": sum(m["pf_adjustment"] for m in months), "months": months}


def kvar(peak_kw: float, pf: float, target: float) -> float:
    """Capacitor kVAr to add to lift `pf` to `target` at `peak_kw` (0 if already there)."""
    if pf >= target:
        return 0.0
    return peak_kw * (math.tan(math.acos(pf)) - math.tan(math.acos(target)))


def pf_source(bills: list[dict], pf_mean: float, profile=None) -> str:
    """Where the PF the row starts from comes from: printed bills, or synthetic bills drawn around an assumed PF."""
    if not any(b.get("synthetic") for b in bills):
        return f"the bills' own PF (kWh / kVAh): {pf_mean:.3f} over the year"
    pf = profile.pf if profile is not None else params.ARCHETYPE["pf_baseline"]
    src = (getattr(profile, "sources", None) or {}).get("pf") or (
        "ASSUMPTION: HT units run APFC at 0.95 or better; a 12-pulse furnace case reached 0.955 (BEE_MAP p.107)")
    return (f"synthetic bills: each month's PF drawn around the profile's {pf:.2f} ({src}), N(PF, 0.01) per month "
            f"(simulator); {pf_mean:.3f} over the year. A unit's printed bills replace it")


def row(bills: list[dict], target: float = TARGET_PF, sweep: tuple = TARGET_SWEEP, profile=None) -> dict:
    """The APFC row for these bills (a year is best: demand and the PF clause are monthly). Plain dict."""
    if not bills:
        raise ValueError("no bills")
    bills = sorted(bills, key=lambda b: b["month"])
    cache: dict = {}
    t = _tariff_of(bills[-1], cache)
    kwh = sum(b["kwh"] for b in bills)
    pf_mean = kwh / sum(b["kwh"] / _pf(b) for b in bills)          # the year's kWh / kVAh
    peak_kw = max(_recorded_md(b) * _pf(b) for b in bills)
    cur = _year(bills, None, cache)

    def at(tg: float) -> dict:
        y = _year(bills, tg, cache)
        size = kvar(peak_kw, pf_mean, tg)
        saving = cur["year_rs"] - y["year_rs"]
        cap = [size * p / 1e5 for p in RS_PER_KVAR]                 # lakh
        return {"target_pf": tg, "added_kvar": size, "capex_lakh": sum(cap) / 2, "capex_lakh_range": cap,
                "saving_lakh_yr": saving / 1e5, "year_rs": y["year_rs"],
                "demand_cut_rs": cur["demand_rs"] - y["demand_rs"],
                "pf_adjustment_cut_rs": cur["pf_adjustment_rs"] - y["pf_adjustment_rs"],
                "payback_yr": (sum(cap) / 2) / (saving / 1e5) if saving > 0 else None}

    main = at(target)
    swept = [at(tg) if tg != target else main for tg in sweep]
    s_lo, s_hi = min(s["saving_lakh_yr"] for s in swept), max(s["saving_lakh_yr"] for s in swept)
    c_lo, c_hi = main["capex_lakh_range"]
    return {
        "name": "APFC raised to PF 0.99 (added kVAr)", "tariff_id": t["id"], "billing_unit": t["billing_unit"],
        "months": len(bills), "pf_mean": pf_mean, "pf_source": pf_source(bills, pf_mean, profile),
        # for the UI's own wording: where the PF comes from, and the PF assumed when the bills are synthetic
        "pf_source_code": "synthetic" if any(b.get("synthetic") for b in bills) else "bills",
        "pf_assumed": ((profile.pf if profile is not None else params.ARCHETYPE["pf_baseline"])
                       if any(b.get("synthetic") for b in bills) else None),
        "peak_kw": peak_kw, **main,
        "saving_lakh_yr_range": [s_lo, s_hi],
        "payback_yr_range": [c_lo / s_hi, c_hi / s_lo] if s_lo > 0 else None,
        "kwh_t_cut_pct": 0.0, "in_package": False,
        "current_year_rs": cur["year_rs"], "current_pf_adjustment_rs": cur["pf_adjustment_rs"],
        "sweep": [{k: s[k] for k in ("target_pf", "added_kvar", "saving_lakh_yr", "capex_lakh", "payback_yr")} for s in swept],
        "flag": bool(main["payback_yr"] is not None and main["payback_yr"] <= PAYBACK_FLAG_YR),
        "basis": "the unit's bills re-billed with tariff.bill at each month's own PF and at the target: kVAh and "
                 "kVA scale by PF / target; the tariff's PF clause applies on kWh-billed tariffs",
        "pf_clause": (t.get("pf_adjustment") or {}).get("source")
                     or ("none on top of kVAh billing" if tariffs.bills_kvah(t) else "NOT FOUND"),
        "sources": SOURCES,
    }

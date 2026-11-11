"""Contract demand optimiser (P11): the contract demand that would have cost least on the unit's own bills.

Every candidate contract demand re-bills each of the unit's months with `tariff.bill`, the bill engine: the
billing demand is recomputed (the floor on contract demand, the ratchet, whole kVA where the tariff rounds),
then the demand charge, the charge for demand above contract demand, the load-factor incentive, duty and the
total. The per-unit lines do not depend on contract demand, so the difference between two candidates is
the demand side alone.

The recommendation never puts contract demand below what the unit's own peak reaches: on all five tariffs a
demand above contract demand is penal (MSEDCL "Penalty for exceeding Contract Demand", MERC_M p.785; TNERC
double rate, TNSC23 Reg 5(2)(i); UPPCL 200% extra, UPERC_26 7(ii)(b); KERC deterrent charges under Section
126(6), KERC_A2 1(B); GERC: paying the penal charge gives no right to exceed, GERC_TS26 general note 13), and
two of them let the licensee raise it after repeated overruns. So a candidate is allowed only if every month's
recorded MD, raised by a margin, stays within it. The margin is the planning headroom (ASSUMPTION: 2.6%, the
PF spread and the meter's accuracy class; swept 0-4%): next year's highest MD may pass this year's by that
much. Among the allowed candidates the cheapest year on the bill engine is recommended (with costs that only
grow with contract demand, the lowest allowed one; the curve is evaluated, not assumed).

A year of bills is billed twice through, so the ratchet starts from the same year's history (a steady year
at that contract demand). Not modelled: the one-time charges and lock-in periods for changing contract
demand, and how Galai's plans would use more room under a higher contract demand.
"""

from __future__ import annotations

import math

from . import tariff as tariffs
from .bill import bill_tariff

STEP_KVA = 10                       # ASSUMPTION: contract demand asked for in round 10 kVA
HEADROOM = 0.026                    # ASSUMPTION: as the planning headroom (PF spread + meter class)
HEADROOM_SWEEP = (0.0, 0.026, 0.04)


def safe_cd(mds: list[float], headroom: float = HEADROOM, step: float = STEP_KVA) -> float:
    """The lowest contract demand on the step that keeps every MD, raised by the margin, inside it."""
    return math.ceil(max(mds) * (1 + headroom) / step - 1e-9) * step


def _recorded_md(b: dict) -> float:
    zmd = [v for v in (b.get("zone_md_kva") or {}).values() if v is not None]
    return float(b.get("md_kva") or (max(zmd) if zmd else None)
                 or (b.get("billing_demand_inputs") or {}).get("md_counted_kva") or b["billing_demand_kva"])


def _zone_md(b: dict) -> dict:
    zmd = {z: float(v) for z, v in (b.get("zone_md_kva") or {}).items() if v is not None}
    if zmd:
        return zmd
    counted = (b.get("billing_demand_inputs") or {}).get("md_counted_kva") or _recorded_md(b)
    return {"_": float(counted)}             # no zone split printed: the counted MD stands for every zone


def _tariff_of(b: dict, cache: dict) -> dict:
    key = (b["tariff_id"], tuple(sorted((b.get("rates") or {}).items())))
    if key not in cache:
        cache[key] = bill_tariff(b) if b.get("rates") else tariffs.load(b["tariff_id"])
    return cache[key]


def _days(b: dict) -> float:
    import calendar
    if b.get("days"):
        return float(b["days"])
    y, m = (int(x) for x in b["month"].split("-"))
    return float(calendar.monthrange(y, m)[1])


def year_at(bills: list[dict], cd: float, scale: float = 1.0, _cache: dict | None = None) -> dict:
    """The year's bills re-billed at contract demand `cd`, every MD multiplied by `scale`."""
    cache = {} if _cache is None else _cache
    bills = sorted(bills, key=lambda b: b["month"])
    history: list[float] = []
    months = []
    for final in (False, True):
        for b in bills:
            t = _tariff_of(b, cache)
            zmd = {z: v * scale for z, v in _zone_md(b).items()}
            bd, basis = tariffs.billing_demand(t, zmd, cd, history, whole_kva=True)
            history.append(basis)
            if not final:
                continue
            md = _recorded_md(b) * scale
            r = tariffs.bill(t, int(b["month"][5:]), b["zone_units"], kwh=b["kwh"], billing_demand_kva=bd,
                             energy_charge=(b.get("rates") or {}).get("energy"), contract_demand_kva=cd,
                             hours=24 * _days(b), md_kva=md)
            months.append({"month": b["month"], "md_kva": md, "billing_demand_kva": bd, "over": md > cd,
                           "at_floor": bd <= t["billing_demand"]["cd_floor_pct"] / 100 * cd + 0.5 and md < bd,
                           "total": r["total"], "demand": r["demand"], "excess_demand": r.get("excess_demand", 0.0),
                           "lf_incentive": r.get("lf_incentive", 0.0), "duty": r.get("duty", 0.0)})
    t0 = _tariff_of(bills[-1], cache)
    risk = tariffs.cd_revision_risk(t0, {m["month"]: m["md_kva"] for m in months}, cd)
    tot = lambda k: sum(m[k] for m in months)
    return {"cd_kva": cd, "year_rs": tot("total"), "demand_rs": tot("demand"), "excess_rs": tot("excess_demand"),
            "lf_incentive_rs": tot("lf_incentive"), "duty_rs": tot("duty"),
            "months_over": sum(m["over"] for m in months), "months_at_floor": sum(m["at_floor"] for m in months),
            "revision_triggered": bool(risk and risk["triggered"]), "revision": risk, "months": months}


def recommend(bills: list[dict], current_cd: float | None = None, headroom: float = HEADROOM,
              step: float = STEP_KVA, sweep: tuple = HEADROOM_SWEEP) -> dict:
    """The recommended contract demand for these bills (a year is best: the floor and the ratchet are monthly).
    Plain dict: current and recommended kVA, what the year would have cost at each, the cost curve, the
    margin sweep, the rule and its sources."""
    if not bills:
        raise ValueError("no bills")
    bills = sorted(bills, key=lambda b: b["month"])
    cd0 = float(current_cd or bills[-1].get("contract_demand_kva") or 0)
    if cd0 <= 0:
        raise ValueError("the contract demand is needed (bill or profile)")
    cache: dict = {}
    mds = [_recorded_md(b) for b in bills]
    peak_month = bills[mds.index(max(mds))]["month"]

    def best(h: float) -> tuple[float, list[dict]]:
        lo = safe_cd(mds, h, step)
        hi = max(lo, math.ceil(cd0 / step) * step) + 5 * step
        grid = sorted({c for c in _grid(lo - 5 * step, hi, step)} | {cd0})
        curve = []
        for c in grid:
            y = year_at(bills, c, _cache=cache)
            stressed = year_at(bills, c, scale=1 + h, _cache=cache)
            curve.append({"cd_kva": c, "year_rs": y["year_rs"], "months_over": y["months_over"],
                          "months_at_floor": y["months_at_floor"], "months_over_with_margin": stressed["months_over"],
                          "revision_triggered": y["revision_triggered"], "allowed": stressed["months_over"] == 0})
        allowed = [r for r in curve if r["allowed"] and (r["cd_kva"] % step == 0 or r["cd_kva"] == cd0)]
        # the cheapest year to the rupee; on a tie the current contract demand (no request for nothing), then the lowest
        rec = min(allowed, key=lambda r: (round(r["year_rs"]), r["cd_kva"] != cd0, r["cd_kva"]))["cd_kva"]
        return rec, curve

    rec, curve = best(headroom)
    cur, new = year_at(bills, cd0, _cache=cache), year_at(bills, rec, _cache=cache)
    cur_stress = year_at(bills, cd0, scale=1 + headroom, _cache=cache)
    swept = []
    for h in sweep:
        r_h = rec if h == headroom else best(h)[0]
        swept.append({"headroom_pct": 100 * h, "recommended_kva": r_h,
                      "saving_rs_year": cur["year_rs"] - year_at(bills, r_h, _cache=cache)["year_rs"]})
    t = _tariff_of(bills[-1], cache)
    direction = "keep" if rec == cd0 else ("lower" if rec < cd0 else "raise")
    line = lambda k: {"current": cur[k], "recommended": new[k]}
    return {
        "tariff_id": t["id"], "months": len(bills), "first_month": bills[0]["month"], "last_month": bills[-1]["month"],
        "current_kva": cd0, "recommended_kva": rec, "direction": direction,
        "headroom_pct": 100 * headroom, "step_kva": step,
        "max_md_kva": max(mds), "max_md_month": peak_month,
        "floor_pct": t["billing_demand"]["cd_floor_pct"],
        "year_rs": line("year_rs"), "saving_rs_year": cur["year_rs"] - new["year_rs"],
        "lines_rs_year": {k: line(k) for k in ("demand_rs", "excess_rs", "lf_incentive_rs", "duty_rs")},
        "current": {"months_over": cur["months_over"], "months_at_floor": cur["months_at_floor"],
                    "excess_rs_year": cur["excess_rs"], "revision": cur["revision"],
                    "months_over_with_margin": cur_stress["months_over"],
                    "revision_triggered_with_margin": cur_stress["revision_triggered"]},
        "recommended": {"months_over": new["months_over"], "months_at_floor": new["months_at_floor"]},
        "sweep": swept, "curve": curve,
        "rule": (f"the lowest contract demand, in {step:.0f} kVA steps, that keeps every month's recorded MD raised by "
                 f"{100 * headroom:.1f}% inside it (ASSUMPTION: the planning headroom, swept "
                 f"{100 * min(sweep):.0f}-{100 * max(sweep):.0f}%), chosen as the cheapest year when each month is "
                 f"re-billed with tariff.bill: an MD above contract demand is penal on this tariff"),
        "sources": {"billing_demand": t["provenance"].get("billing_demand", ""),
                    "excess_demand": t["provenance"].get("excess_demand", ""),
                    "revision": ((t.get("excess_demand") or {}).get("revision") or {}).get("source", "")},
        "not_modelled": ["one-time charges and lock-in periods for changing contract demand",
                         "how Galai's plans would use more room under a higher contract demand"],
    }


def _grid(lo: float, hi: float, step: float) -> list[float]:
    lo = max(step, math.floor(lo / step) * step)
    return [lo + i * step for i in range(int(round((hi - lo) / step)) + 1)]

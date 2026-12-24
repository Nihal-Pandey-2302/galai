"""How much of the saving is left if MERC narrows the time-of-day spread: data/tod_spread.json.

    uv run galai tod-spread            # every case; heavy (Kolhapur medium's 1,000 disturbed days per case)

ASSUMPTION (SPREAD_RULE): a narrower spread scales every ToD band of the MSEDCL HT-IA FY2026-27 order by
one factor. That covers the zone C rebate (-15% Apr-Sep, -25% Oct-Mar) and the zone D surcharge (+25%).
Zones A and B carry no adder. The energy charge, the demand charge and every other line stay as ordered.
The factors are 1 (the order), 0.75, 0.5, 0.25 and 0 (no ToD). This is a sweep, not a forecast: MERC has
not said it will narrow the spread.

Two readings, each priced by the evaluator, the same way as the published figures:
- the archetype (results.json's sweep row, scenarios._sensitivity_row): I1, the plan alone, is the
  headline "lower energy charges per tonne"; I2 and I3 beside it;
- Kolhapur medium (fleet.json's run, fleet.build's settings): the three policies over the same 1,000
  disturbed days, both readings (guard, no guard), against the usual day.
"""

import copy

SCALES = (1.0, 0.75, 0.5, 0.25, 0.0)
UNIT = "kolhapur_medium"
SPREAD_RULE = ("ASSUMPTION: every ToD band of MSEDCL HT-IA FY2026-27 (zone C rebate, zone D surcharge) times one "
               "factor; energy charge, demand charge and every other line as ordered. A sweep, not a forecast.")


def scale_tod(t: dict, f: float) -> dict:
    """The tariff with every ToD band's value times f (f = 1: unchanged, f = 0: no ToD)."""
    out = copy.deepcopy(t)
    for s in out["tod"]["seasons"]:
        for b in s["bands"]:
            b["value"] = b["value"] * f
    out["id"] = f"{t['id']}+tod_x{f:g}"
    return out


def bands(t: dict) -> dict:
    """{season: {zone: value}} of a tariff's ToD, for the file."""
    return {s["name"]: {b["zone"]: round(b["value"], 6) for b in s["bands"]} for s in t["tod"]["seasons"]}


def archetype_case(f: float) -> dict:
    """results.json's sweep row for the archetype on the scaled MSEDCL tariff."""
    from .scenarios import TARIFFS, _sensitivity_row
    row = _sensitivity_row((f"ToD spread x{f:g}", {"tariff": scale_tod(TARIFFS["msedcl"], f)}))
    return {"scale": f, **row}


def unit_case(f: float, guard: bool, key: str = UNIT, n_days: int = 1000, seed: int = 0) -> dict:
    """One reading of a fleet unit on the scaled tariff, with fleet.build's calendar, seeds and node limits:
    standing plans per ToD season, then the disturbed days month by month (simulator.summarise)."""
    import datetime as dt
    from . import fleet as F
    from .planning import plan_day
    from .simulator import disturbed_days, operating_dates, summarise
    from .tariff import load
    u = F.unit(key)
    p, t = u["profile"], scale_tod(load(u["tariff_id"]), f)
    start = dt.date.fromisoformat(F.DISTURBED_START)
    days_pm = round(p.operating_days / 12)
    cal = [d for m in operating_dates(start, n_days // 20 + 2, days_pm) for d in m][:n_days]
    seasons = F._seasons(t, p.pf, [d.month for d in cal])
    standing = {m: plan_day(p, t, None, {}, time_limit=300.0, why=False, month=m, node_limit=F.STANDING_NODE_LIMIT)
                for m in set(seasons.values())}
    plans = {m: standing[s] for m, s in seasons.items()}
    by_month: dict[str, list] = {}
    for d in cal:
        by_month.setdefault(d.isoformat()[:7], []).append(d)
    rows = [r for _m, ds in sorted(by_month.items())
            for r in disturbed_days(p, t, ds, plans, seed=seed, dist=u["disturbances"], standby_kw=u["standby_kw"],
                                    live_limit=3.0, guard=guard, replan_node_limit=F.REPLAN_NODE_LIMIT)]
    s = summarise(rows, p, t)
    pol = {}
    for name, v in s["policies"].items():
        pol[name] = {"energy_rs_t_saving_pct": v["energy_rs_t_saving_pct"]["mean"],
                     "bill_rs_t_saving_pct": v["bill_rs_t_saving_pct"]["mean"],
                     "kwh_t_saving_pct": v["kwh_t_saving_pct"]["mean"],
                     "heats_short_per_day": v["heats_short_per_day"],
                     "billing_demand_kva": v["billing_demand_kva"]}
    return {"scale": f, "reading": "guard" if guard else "no_guard", "days": s["days"], "policies": pol}


def assemble(arch: list[dict], unit_rows: list[dict], code: str) -> dict:
    """The file: cases in scale order, each archetype figure also as the share of the order's figure left."""
    from .scenarios import TARIFFS
    base = next(a for a in arch if a["scale"] == 1.0)
    keep = ("I1_cost_pct", "I2_cost_pct", "I3_cost_pct", "R1_cost_pct", "I1_kwh_pct", "B2_cost_t", "feasible")
    a_rows = []
    for a in sorted(arch, key=lambda r: -r["scale"]):
        row = {"scale": a["scale"], "tod_bands": bands(scale_tod(TARIFFS["msedcl"], a["scale"])),
               **{k: a.get(k) for k in keep}}
        row["I1_share_of_order_pct"] = (100 * a["I1_cost_pct"] / base["I1_cost_pct"]
                                        if a.get("feasible") and base["I1_cost_pct"] else None)
        a_rows.append(row)
    by = {}
    for r in unit_rows:
        by.setdefault(r["scale"], {})[r["reading"]] = {"days": r["days"], "policies": r["policies"]}
    u_rows = [{"scale": f, **by[f]} for f in sorted(by, key=lambda x: -x)]
    src = TARIFFS["msedcl"]["sources"]
    return {
        "what": "How much of Galai's saving is left if MERC narrows the time-of-day spread (qa Q52). Every "
                "figure is the evaluator's, computed the way results.json's sweep and fleet.json's disturbed "
                "days are; synthetic archetype and fleet unit.",
        "assumption": SPREAD_RULE,
        "base_tariff": TARIFFS["msedcl"]["id"],
        "scales": list(SCALES),
        "sources": {"MERC_F": src["MERC_F"], "MERC_M": src["MERC_M"],
                    "results.json": "the archetype's sweep (galai simulate), base case = scale 1",
                    "fleet.json": "Kolhapur medium's disturbed days (galai fleet), scale 1 = its published run"},
        "generator": "galai tod-spread (sim/src/galai/tod_spread.py)",
        "code": code,
        "archetype": a_rows,
        "unit": {"key": UNIT, "headline_reading": "guard", "against": "the usual day, same disturbed days",
                 "cases": u_rows},
    }


def run(workers: int = 2) -> dict:
    """Every case in local processes (heavy: use few workers, or run the cases elsewhere and assemble)."""
    from concurrent.futures import ProcessPoolExecutor
    from .report import _code_hash
    with ProcessPoolExecutor(max_workers=workers) as ex:
        a = [ex.submit(archetype_case, f) for f in SCALES]
        u = [ex.submit(unit_case, f, g) for f in SCALES for g in (True, False)]
        return assemble([j.result() for j in a], [j.result() for j in u], _code_hash())

"""CO2 by time of day, a sensitivity: data/co2_hourly.json.

    uv run galai co2-hourly            # light: no solving, a few seconds

The archetype's plans in results.json (the usual day B2, the naive rule R1, and Galai's I1, I1p, I2 and I3, MSEDCL)
are re-priced by the evaluator (evaluate.score_load on each plan's stored 15-minute load) under three public hourly
grid CO2 shapes, each an ASSUMPTION (co2_shapes.json, built by scripts/build_co2_shapes.py), and under the Ember-based
shape the model used before (params.HOURLY_ANCHORS). Every shape is rescaled by evaluate.hourly_ci so its
demand-weighted mean is CEA v22's 0.675 t/MWh: only the timing of the load can move the figure. CEA's flat factor
stays the claim; under it, timing alone moves nothing.

Average intensities by hour, not marginal factors; Maharashtra's 2025 demand peak came in solar hours, where the plans
add load. Both caveats travel with the file.
"""

import hashlib
import json
from pathlib import Path

SHAPES_FILE = Path(__file__).with_name("co2_shapes.json")
PLANS = ("B2", "R1", "I1", "I1p", "I2", "I3")
SWEPT = ("A", "B", "C")


def shapes() -> dict:
    return json.loads(SHAPES_FILE.read_text())


def build(results: dict) -> dict:
    """The file, from results.json's MSEDCL plans and co2_shapes.json. Deterministic: the same inputs give the same
    bytes (tests/test_co2_hourly.py)."""
    from . import params
    from .evaluate import FLAT_CI, hourly_ci, score_load
    from .grid import STATE_PEAK
    from .profile import archetype
    from .scenarios import TARIFFS
    sh = shapes()
    pf, tariff = archetype().pf, TARIFFS["msedcl"]
    ci = {k: hourly_ci(sh["shapes"][k]) for k in SWEPT} | {"before": hourly_ci()}
    rows = {x["code"]: x for x in results["msedcl"]}
    plans = {}
    for code in PLANS:
        x = rows[code]
        good_t = x["kwh"] / x["kwh_t"]
        kg_t = {k: score_load(x["load_kw"], pf, tariff, good_t, ci=c).co2_t for k, c in ci.items()}
        if abs(kg_t["before"] - x["co2_t"]) > 1e-6:
            raise RuntimeError(f"{code}: the Ember shape no longer reproduces results.json's co2_t")
        plans[code] = {"kwh_t": round(x["kwh_t"], 4), "kg_t_flat": round(x["kwh_t"] * FLAT_CI, 4),
                       **{f"kg_t_{k}": round(v, 4) for k, v in kg_t.items()}}
    b2 = plans["B2"]
    change = {}
    for code in PLANS:
        if code == "B2":
            continue
        p = plans[code]
        c = {k: round(100 * (p[f"kg_t_{k}"] / b2[f"kg_t_{k}"] - 1), 4) for k in ("flat", *SWEPT, "before")}
        sw = [c[k] for k in SWEPT]
        change[code] = {**c, "swept_low": min(sw), "swept_high": max(sw)}

    def rel(k):     # the rescaled shape at hh:00, over CEA's mean
        return [round(ci[k][h * 4] / params.CEA["weighted_avg_tco2_mwh"], 4) for h in range(24)]
    return {
        "what": "CO2 per good tonne of the archetype's plans (results.json msedcl) under three public hourly grid CO2 "
                "shapes, each an ASSUMPTION, re-priced by the evaluator with no new solve. A sensitivity: the claim is "
                "CEA's flat factor.",
        "sign": "change_pct is the plan against the usual day B2 on the same shape: a minus sign means less CO2 per "
                "good tonne",
        "level": f"every shape rescaled so its demand-weighted mean is CEA v22's {params.CEA['weighted_avg_tco2_mwh']} "
                 "t/MWh (evaluate.hourly_ci); only the timing of the load moves the figure",
        "caveats": {
            "average_not_marginal": "Average intensities by hour, not marginal factors. No official hourly or "
                                    "marginal factor is published for India (CEA gives annual factors only).",
            "state_peak": {**STATE_PEAK, "text": "Maharashtra's 2025 demand peak came in solar hours; load moved into "
                                                 "midday lowers average-mix CO2 but adds load near the state's peak, "
                                                 "so this is no peak benefit."},
            "sldc_solar": "MSLDC's solar column counts solar reporting to the load despatch centre; rooftop solar "
                          "shows only as lower demand, which likely makes B and C shallower than the true mix.",
            "months": "Each shape is one month's weekdays.",
        },
        "shapes": {k: {"label": sh["shapes"][k]["label"], "days": len(sh["shapes"][k]["days"]),
                       "assumption": sh["shapes"][k]["assumption"], "rel_at_hour": rel(k)} for k in SWEPT}
                  | {"before": {"label": "Ember H1-2026 hourly fossil generation via Down To Earth (params.EMBER_26), "
                                         "the shape results.json's hourly column uses", "rel_at_hour": rel("before")}},
        "sources": {"co2_shapes.json": "sim/src/galai/co2_shapes.json, sha256 "
                                       + hashlib.sha256(SHAPES_FILE.read_bytes()).hexdigest(),
                    "attribution": sh["attribution"], "CEA_V22": params.SOURCES["CEA_V22"],
                    "results.json": "msedcl[B2|R1|I1|I1p|I2|I3].load_kw, kwh, kwh_t (galai simulate)"},
        "generator": "galai co2-hourly (sim/src/galai/co2_hourly.py)",
        "plans": plans,
        "change_pct": change,
    }

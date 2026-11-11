"""Validation of learning from the floor (P9) against the simulator's hidden truth.

The only module that reads both sides: losses.run_day (through heats_validate.month) makes weeks of
heats with hidden per-unit loss rates; heats.analyse reads the meter and the log only; learn.update
learns from analyse's records only; this module compares the learned estimates with the truth.

Truth target, per furnace and grade: the long-run mean of each quantity over TARGET_WEEKS of the same
unit and seed (the population the weeks are drawn from), from the hidden truth records:
    time_factor      melt_min / nominal melt minutes
    hold_extra_min   hold_min - the plan's holding minutes
    cold_factor      cold_start kWh / (cold_start_frac x nominal warm kWh), cold heats
    melt_kwh_factor  (total - cold_start kWh - holding draw) / nominal warm kWh, the holding draw being
                     hold_min x (nominal holding kW + the open bath's radiation when the lid was open)
Learning runs week by week on the first LEARN_WEEKS. Reported per week: the estimate, its 90% interval,
the target, the error, and whether the interval holds the target. Holdout seeds only.
"""

from __future__ import annotations

import statistics as st

from . import heats as H
from . import heats_validate as V
from . import learn as LN
from . import losses as L

OP_DAYS_WEEK = 6
TARGET_WEEKS = 16
LEARN_WEEKS = 8
UNITS = ("kolhapur_medium", "kolhapur_small", "rajkot_shared3")
SEEDS = V.HOLDOUT["seeds"]


def _targets(profile, state: dict, truth: list[dict], log: list[dict]) -> dict:
    planned = {h["heat_id"]: float(h.get("hold_planned_min") or 0) for h in log}
    grade = {h["heat_id"]: h.get("grade") for h in log}
    by: dict[tuple, list[float]] = {}
    fur = {f.id: f for f in profile.furnaces}
    for t in truth:
        key = LN._key(t["furnace"], grade.get(t["heat_id"]) or profile.grades[0].name)
        k = state["keys"].get(key)
        if k is None or t.get("status", "tapped") not in (None, "tapped") or not t.get("melt_min"):
            continue
        nom = k["nominal"]
        c = t["causes"]
        rad = L.radiation_kw(fur[t["furnace"]].capacity_t) if t.get("lid_open") else 0.0
        hold_kw = profile.holding_frac * fur[t["furnace"]].rated_kw
        by.setdefault((key, "time_factor"), []).append(t["melt_min"] / nom["melt_minutes"])
        by.setdefault((key, "hold_extra_min"), []).append(t["hold_min"] - planned.get(t["heat_id"], 0.0))
        melt = t["total_kwh"] - c.get("cold_start", 0.0) - t["hold_min"] / 60 * (hold_kw + rad)
        by.setdefault((key, "melt_kwh_factor"), []).append(melt / nom["kwh_warm"])
        if t.get("cold") and nom["cold_kwh"] > 0:
            by.setdefault((key, "cold_factor"), []).append(c.get("cold_start", 0.0) / nom["cold_kwh"])
    return {k: st.mean(v) for k, v in by.items()}


def run_unit(unit_key: str, seed, step: int = 1) -> dict:
    """Learn week by week from one unit's analysed heats; compare with the hidden long-run truth."""
    days = OP_DAYS_WEEK * TARGET_WEEKS
    p, meter, log, truth, _rates = V.month(unit_key, seed, days=days)
    state = LN.init(p)
    targets = _targets(p, state, truth, log)
    m = V.coarse(meter, step) if step > 1 else meter
    recs = H.analyse(p, m, log)["heats"]
    dates = sorted({r["date"] for r in recs})
    weeks = [dates[i:i + OP_DAYS_WEEK] for i in range(0, OP_DAYS_WEEK * LEARN_WEEKS, OP_DAYS_WEEK)]
    rows = []
    for w, wk in enumerate(weeks, 1):
        state = LN.update(state, [r for r in recs if r["date"] in wk])
        s = LN.summary(state)
        for (key, q), target in targets.items():
            e = s[key][q]
            rows.append({"unit": unit_key, "seed": seed, "step": step, "week": w, "key": key, "quantity": q,
                         "estimate": e["mean"], "low": e["low"], "high": e["high"], "target": target,
                         "error": e["mean"] - target, "covered": e["low"] <= target <= e["high"],
                         "n_eff": e["n_eff"]})
    return {"rows": rows, "state": state, "targets": targets}


def report(units=UNITS, seeds=SEEDS, steps=(1, 15)) -> dict:
    """Convergence table: per quantity, meter step and week, the mean absolute error (relative to the
    prior's error at week 0) and the share of 90% intervals that hold the target, over units, seeds and
    furnaces."""
    rows = []
    for u in units:
        for s in seeds:
            for step in steps:
                rows += run_unit(u, s, step)["rows"]
    out = {}
    for step in steps:
        for q in LN.QUANTITIES:
            sel = [r for r in rows if r["step"] == step and r["quantity"] == q]
            if not sel:
                continue
            prior = LN.PRIOR[q][0]
            by_week = {}
            for w in range(1, LEARN_WEEKS + 1):
                ww = [r for r in sel if r["week"] == w]
                by_week[w] = {"mae": st.mean(abs(r["error"]) for r in ww),
                              "covered": sum(r["covered"] for r in ww) / len(ww), "cases": len(ww)}
            out[f"{q}@{step}min"] = {"prior_mae": st.mean(abs(prior - r["target"]) for r in sel if r["week"] == 1),
                                     "weeks": by_week}
    return {"table": out, "rows": rows}

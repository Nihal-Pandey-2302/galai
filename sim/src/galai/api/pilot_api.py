"""The simulated pilot's results (P17) for the screens: data/pilot.json (`galai pilot`) reshaped, nothing
recomputed.

    GET /pilot          design, and per unit: the standing plan, results by follow-through level, the headline
                        (status "ok"; "not_computed" with no units before `galai pilot` has run)
    GET /pilot/{key}    the same for one unit, with the full record (both guard waits, the rigid plan,
                        the low and high effect runs)

results[level][metric] = {before, after, change_pct, ci95_low_pct, ci95_high_pct, excludes_zero} for
metric in rs_t, kwh_t, tco2_t, with throughput {before_t_day, after_t_day, change_pct, ...}. Levels are
follow-through shares as strings: "0" is Level 0 (Galai's plan and live re-plans, no prompts; the same
draws as prompts never followed), "0.4", "0.6", "0.8" are Level 1 at the mid effect. All at the guard
wait the prompt runs use. The headline is chosen by a rule fixed before the run (HEADLINE), never by
the size of the number. A field the pilot file does not carry is null, not derived.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import FastAPI, HTTPException

from . import routes

PILOT_JSON = routes.REPO / "data" / "pilot.json"
LEVELS = ("0", "0.4", "0.6", "0.8")
EFFECT = "mid"
HEADLINE = {"level": "0.6", "metric": "rs_t",
            "rule": "fixed before the run: Level 1 at 60% follow-through (the middle of 40/60/80%), mid effect, "
                    "Rs per good tonne (the whole bill)"}
METRICS = ("rs_t", "kwh_t", "tco2_t")


def _load() -> dict:
    try:
        return json.loads(PILOT_JSON.read_text())
    except FileNotFoundError:
        raise HTTPException(404, "pilot results not computed yet (galai pilot writes data/pilot.json)") from None


def _metric(m: dict) -> dict:
    lo, hi = (m.get("pct_ci95") or [None, None])[:2]
    return {"before": m.get("before"), "after": m.get("after"), "change_pct": m.get("pct"),
            "ci95_low_pct": lo, "ci95_high_pct": hi,
            "excludes_zero": m["excludes_zero"] if "excludes_zero" in m
            else None if lo is None or hi is None else bool(lo > 0 or hi < 0)}


def _arm(e: dict) -> dict:
    th = e.get("throughput", {})
    return {**{k: _metric(e[k]) for k in METRICS},
            "throughput": {"before_t_day": th.get("observe_good_t_day"), "after_t_day": th.get("good_t_day"),
                           "change_pct": th.get("change_pct"), "heats_tapped": th.get("tapped"),
                           "heats_planned": th.get("planned"), "observe_heats_tapped": th.get("observe_tapped"),
                           "observe_heats_planned": th.get("observe_planned")},
            "replans_per_day": e.get("replans_per_day"), "replans_ok_share": e.get("replans_ok_share")}


def unit_view(u: dict) -> dict:
    """One unit's record as the owner card reads it."""
    l1 = u["level1_prompts"]
    g = str(l1["guard_wait"])
    arms = {"0": u["by_guard_wait"][g]["level0_plan_and_replan"],
            **{lv: l1[f"{EFFECT}|{lv}"] for lv in LEVELS[1:] if f"{EFFECT}|{lv}" in l1}}
    results = {lv: _arm(e) for lv, e in arms.items()}
    h = results.get(HEADLINE["level"], {}).get(HEADLINE["metric"])
    head = {"level": HEADLINE["level"], "metric": HEADLINE["metric"],
            **({k: h[k] for k in ("change_pct", "ci95_low_pct", "ci95_high_pct", "excludes_zero")} if h else {})}
    split = arms.get(HEADLINE["level"], {}).get("split_kwh_t")
    return {"unit": u["unit"], "tariff_id": u.get("tariff_id"), "standing_plan": u.get("standing_plan"),
            "guard_wait_min": int(g), "observe_kwh_t": u["by_guard_wait"][g]["observe"].get("kwh_t"),
            "prompted": l1.get("prompted"), "results": results, "headline": head, "split_kwh_t": split}


def design(f: dict) -> dict:
    d = f.get("design", {})
    return {"observe_days": d.get("days_per_period"), "galai_days": d.get("days_per_period"),
            "levels": [lv for lv in LEVELS], "effect": EFFECT, "seeds": d.get("seeds"),
            "guard_wait_min": d.get("prompt_guard_min"), "headline_rule": HEADLINE["rule"], "synthetic": True,
            "pilot": d}


def summary(f: dict) -> dict:
    return {"status": "ok", "synthetic": True, "design": design(f), "units": {k: unit_view(u) for k, u in f["units"].items()}}


def unit_full(f: dict, key: str) -> dict:
    if key not in f["units"]:
        raise HTTPException(404, f"no pilot unit {key}")
    return {"status": "ok", "synthetic": True, "design": design(f), **unit_view(f["units"][key]),
            "full": f["units"][key]}


def get_pilot() -> dict[str, Any]:
    """The simulated pilot (P17): per unit, results by follow-through level and the headline. Before
    `galai pilot` has run: 200 {"status": "not_computed", "synthetic": true, "units": {}}."""
    if not PILOT_JSON.exists():
        return {"status": "not_computed", "synthetic": True, "units": {}}
    return summary(_load())


def get_pilot_unit(key: str) -> dict[str, Any]:
    """One unit of the simulated pilot, with the full record."""
    return unit_full(_load(), key)


def register(app: FastAPI) -> None:
    app.get("/pilot", response_model=dict, tags=["fleet"])(get_pilot)
    app.get("/pilot/{key}", response_model=dict, tags=["fleet"])(get_pilot_unit)

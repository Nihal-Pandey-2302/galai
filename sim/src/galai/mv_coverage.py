"""How often the savings report's interval holds the true saving, over many simulated years: data/mv_coverage.json.

    uv run galai mv-coverage             # SEEDS x 5 units; heavy (about 1.5 h on one core)

One savings report is one draw: whether its interval holds the truth on one seed says little about the method.
This file runs the report on SEEDS simulated years per fleet unit:
- the year before Galai, simulator.year at that seed (fleet.json's pre-year at seed 0);
- the reporting months (demo_data.MV_START, MV_MONTHS) run the usual way, views.galai_month(policy="usual") at that
  seed: the generator of the demo's truth, so the true saving is zero.
The report's error on a year on Galai is the same quantity: reported minus true saving is the baseline minus the
usual-way bill of the same months (the Galai months' tonnage differs from the usual way's only by heats short).
Seed 0 is the demo's own year.

Per unit and over all units, for rupees (what the invoice rests on) and kWh:
- coverage: the share of years whose interval (mv.CONFIDENCE, two-sided) holds the truth;
- lower_above_truth: the share whose lower bound is above the truth, the years in which an invoice on the lower
  bound charges for more saving than there was;
- median_bias: the median of reported minus true saving;
- se: the binomial standard error of a coverage share at the nominal confidence c, sqrt(c (1 - c) / n);
- low_md_month_share: the share of reporting months whose recorded MD is below LOW_MD of the baseline's median
  counted MD (a month with no day on which two furnaces overlap).
The rule the documents print: the method holds if the overall rupee coverage is within two standard errors of the
nominal confidence (within_two_se).
"""

import math
import statistics as st

SEEDS = 100
LOW_MD = 0.9            # a month's MD below 90% of the baseline median: no overlap day (a reading, not a parameter)


def unit_seed(key: str, seed: int) -> dict:
    """One simulated year: the report on the usual-way reporting months against the pre-year, at one seed."""
    from . import mv
    from .demo_data import MV_MONTHS, MV_START
    from .fleet import _year_job
    from .mv import _counted_md, _recorded_md
    from .views import galai_month
    pre = _year_job(key, seed)["bills"]
    y0, m0 = (int(v) for v in MV_START.split("-"))
    post = []
    for i in range(MV_MONTHS):
        y, m = y0 + (m0 - 1 + i) // 12, (m0 - 1 + i) % 12 + 1
        post.append(galai_month(key, f"{y:04d}-{m:02d}", seed=seed, baseline_bills=pre + post, policy="usual")["bill"])
    t = mv.report(pre, post, invoice_on="lower_bound")["total"]
    md = st.median(_counted_md(b) for b in pre)
    return {"key": key, "seed": seed, "confidence": t["confidence"],
            **{k: round(t[k], 1) for k in ("avoided_rs", "avoided_rs_low", "avoided_rs_high",
                                           "avoided_kwh", "avoided_kwh_low", "avoided_kwh_high")},
            "low_md_months": sum(_recorded_md(b) < LOW_MD * md for b in post), "months": len(post)}


def summary(rows: list[dict], c: float) -> dict:
    """Coverage, one-sided rate, median bias and the binomial standard error over a set of simulated years."""
    n = len(rows)
    se = math.sqrt(c * (1 - c) / n)
    out = {"n": n, "se": se}
    for q in ("rs", "kwh"):
        out[f"coverage_{q}"] = round(sum(r[f"avoided_{q}_low"] <= 0 <= r[f"avoided_{q}_high"] for r in rows) / n, 4)
        out[f"lower_above_truth_{q}"] = round(sum(r[f"avoided_{q}_low"] > 0 for r in rows) / n, 4)
        out[f"median_bias_{q}"] = round(st.median(r[f"avoided_{q}"] for r in rows), 1)
        out[f"mean_half_width_{q}"] = round(st.mean((r[f"avoided_{q}_high"] - r[f"avoided_{q}_low"]) / 2 for r in rows), 1)
    out["within_two_se"] = abs(out["coverage_rs"] - c) <= 2 * se
    out["low_md_month_share"] = round(sum(r["low_md_months"] for r in rows) / sum(r["months"] for r in rows), 4)
    return out


def assemble(rows: list[dict], code: str) -> dict:
    """data/mv_coverage.json from the per-seed rows (any order)."""
    from .demo_data import MV_MONTHS, MV_START
    rows = sorted(rows, key=lambda r: (r["key"], r["seed"]))
    conf = {r["confidence"] for r in rows}
    if len(conf) != 1:
        raise ValueError("the reports differ in confidence")
    c = conf.pop()
    keys = list(dict.fromkeys(r["key"] for r in rows))
    return {
        "what": "How often the savings report's interval holds the true saving, over simulated years per fleet "
                "unit (synthetic bills; model output, not a measured result).",
        "how": "Per unit and seed: the year before Galai (simulator.year) and the reporting months run the usual "
               "way (views.galai_month, policy usual), so the true saving is zero; reported minus true saving on a "
               "year on Galai is the same quantity. Seed 0 is the demo's year.",
        "rule": "The method holds if the overall rupee coverage is within two binomial standard errors "
                "(sqrt(c (1 - c) / n)) of the nominal confidence c.",
        "generator": "galai mv-coverage (sim/src/galai/mv_coverage.py)",
        "code": code, "synthetic": True,
        "confidence": c, "seeds": sorted({r["seed"] for r in rows}), "reporting_start": MV_START,
        "reporting_months": MV_MONTHS, "low_md": LOW_MD,
        "overall": summary(rows, c),
        "units": {k: summary([r for r in rows if r["key"] == k], c) for k in keys},
        "rows": rows,
    }


def run(keys: list[str] | None = None, seeds: int = SEEDS, workers: int = 2) -> dict:
    """Every unit and seed in local processes (heavy: run the jobs elsewhere and assemble for the full set)."""
    from concurrent.futures import ProcessPoolExecutor
    from .fleet import FORMS
    from .report import _code_hash
    keys = keys or list(FORMS)
    with ProcessPoolExecutor(max_workers=workers) as ex:
        jobs = [ex.submit(unit_seed, k, s) for k in keys for s in range(seeds)]
        return assemble([j.result() for j in jobs], _code_hash())

"""The savings report over simulated years (mv_coverage.py, data/mv_coverage.json)."""
import json
import math
from pathlib import Path

from galai import mv_coverage as mc

ROOT = Path(__file__).resolve().parents[2]


def _row(key, seed, low, mid, high, lowmd=0):
    return {"key": key, "seed": seed, "confidence": 0.9, "avoided_rs": mid, "avoided_rs_low": low,
            "avoided_rs_high": high, "avoided_kwh": mid, "avoided_kwh_low": low, "avoided_kwh_high": high,
            "low_md_months": lowmd, "months": 12}


def test_coverage_counts_the_years_whose_interval_holds_zero_and_the_one_sided_rate():
    rows = [_row("a", s, -1, 0, 1) for s in range(8)] + [_row("a", 8, 1, 2, 3, lowmd=3), _row("a", 9, -3, -2, -1)]
    o = mc.summary(rows, 0.9)
    assert o["coverage_rs"] == 0.8 and o["coverage_kwh"] == 0.8
    assert o["lower_above_truth_rs"] == 0.1                  # only the year whose lower bound is above the truth
    assert o["se"] == math.sqrt(0.9 * (1 - 0.9) / 10)
    assert o["within_two_se"] == (abs(0.8 - 0.9) <= 2 * o["se"])
    assert o["low_md_month_share"] == 3 / 120


def test_a_usual_way_year_reads_no_saving_on_the_shared_supply_unit():
    """The reporting months draw their tonnage like the year before Galai: with every month at the mean, Rajkot's
    curved kWh-tonnes line read as a saving of about 27,000 kWh with an interval clear of zero."""
    r = mc.unit_seed("rajkot_shared3", 0)
    assert r["avoided_kwh_low"] <= 0 <= r["avoided_kwh_high"]
    assert r["avoided_rs_low"] <= 0 <= r["avoided_rs_high"]


def test_the_published_file_is_every_unit_at_every_seed_with_its_rule():
    cov = json.loads((ROOT / "data" / "mv_coverage.json").read_text())
    o, c = cov["overall"], cov["confidence"]
    assert o["n"] == len(cov["rows"]) == len(cov["units"]) * len(cov["seeds"]) == 5 * mc.SEEDS
    assert o["se"] == math.sqrt(c * (1 - c) / o["n"])
    assert o["within_two_se"] == (abs(o["coverage_rs"] - c) <= 2 * o["se"])
    assert mc.summary(cov["rows"], c) == o

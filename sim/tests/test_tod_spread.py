"""The ToD-spread sweep (qa Q52): the scaling rule, and the committed file against the runs it restates."""
import json
from pathlib import Path

import pytest

from galai.tariff import load, kwh_price
from galai.tod_spread import SCALES, SPREAD_RULE, bands, scale_tod

ROOT = Path(__file__).resolve().parents[2]
T = load("msedcl/ht-ia/2026-04-01")


def test_scale_one_is_the_order_and_zero_is_flat():
    assert bands(scale_tod(T, 1.0)) == bands(T)
    assert kwh_price(scale_tod(T, 1.0), 0.99, None, 1) == kwh_price(T, 0.99, None, 1)
    for m in (1, 7):
        flat = kwh_price(scale_tod(T, 0.0), 0.99, None, m)
        assert max(flat) == pytest.approx(min(flat))


def test_scaling_moves_only_the_tod_bands():
    h = scale_tod(T, 0.5)
    assert {k: v for k, v in h.items() if k not in ("tod", "id")} == {k: v for k, v in T.items() if k not in ("tod", "id")}
    for s0, s1 in zip(T["tod"]["seasons"], h["tod"]["seasons"]):
        for b0, b1 in zip(s0["bands"], s1["bands"]):
            assert b1["value"] == pytest.approx(b0["value"] / 2)
            assert (b1["start_h"], b1["end_h"], b1["zone"]) == (b0["start_h"], b0["end_h"], b0["zone"])
    assert T["tod"]["seasons"][1]["bands"][2]["value"] == -0.25        # the order itself is untouched


def test_spread_narrows_with_the_factor():
    def spread(f):
        p = kwh_price(scale_tod(T, f), 0.99, None, 1)
        return max(p) - min(p)
    s = [spread(f) for f in SCALES]
    assert s == sorted(s, reverse=True) and s[0] > 0 and s[-1] == pytest.approx(0)
    assert spread(0.5) == pytest.approx(spread(1.0) / 2)


FILE = ROOT / "data" / "tod_spread.json"


@pytest.mark.skipif(not FILE.exists(), reason="data/tod_spread.json not generated")
def test_file_scale_one_restates_the_published_runs():
    d = json.loads(FILE.read_text())
    assert d["assumption"] == SPREAD_RULE and d["assumption"].startswith("ASSUMPTION")
    assert [a["scale"] for a in d["archetype"]] == list(SCALES)
    base = json.loads((ROOT / "data" / "results.json").read_text())["sensitivity"][0]
    a1 = d["archetype"][0]
    for k in ("I1_cost_pct", "I2_cost_pct", "I3_cost_pct", "R1_cost_pct", "I1_kwh_pct", "B2_cost_t"):
        assert a1[k] == pytest.approx(base[k], abs=1e-9), k
    fleet = json.loads((ROOT / "data" / "fleet.json").read_text())["units"][d["unit"]["key"]]["disturbed_days"]
    u1 = d["unit"]["cases"][0]
    assert u1["scale"] == 1.0
    for g in ("guard", "no_guard"):
        for pol, v in u1[g]["policies"].items():
            ref = fleet[g]["policies"][pol]
            assert v["bill_rs_t_saving_pct"] == pytest.approx(ref["bill_rs_t_saving_pct"]["mean"], abs=1e-9)
            assert v["energy_rs_t_saving_pct"] == pytest.approx(ref["energy_rs_t_saving_pct"]["mean"], abs=1e-9)
            assert v["heats_short_per_day"] == pytest.approx(ref["heats_short_per_day"], abs=1e-12)

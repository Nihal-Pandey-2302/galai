"""The hourly CO2 sweep (data/co2_hourly.json): it rebuilds byte for byte, the shapes keep CEA's level, the signs hold."""

import json
import re
from pathlib import Path

import pytest

from galai import params
from galai.co2_hourly import PLANS, SWEPT, build, shapes
from galai.evaluate import hourly_ci
from galai.tariff import SLOT_H, SLOTS

ROOT = Path(__file__).resolve().parents[2]
RESULTS = json.loads((ROOT / "data" / "results.json").read_text())
FILE = ROOT / "data" / "co2_hourly.json"


def test_file_rebuilds_byte_for_byte():
    assert FILE.read_text() == json.dumps(build(RESULTS), indent=1) + "\n", \
        "data/co2_hourly.json is stale: run `uv run galai co2-hourly`"


@pytest.mark.parametrize("key", SWEPT)
def test_shape_rescales_to_ceas_demand_weighted_mean(key):
    s = shapes()["shapes"][key]
    ci = hourly_ci(s)
    assert s["hours"] == list(range(24))
    dm = s["demand_mw"] + [s["demand_mw"][0]]           # the day wraps
    w = []
    for i in range(SLOTS):          # the shape's demand at each slot, interpolated here independently
        t = i * SLOT_H
        j = int(t)
        w.append(dm[j] + (dm[j + 1] - dm[j]) * (t - j))
    mean = sum(c * x for c, x in zip(ci, w)) / sum(w)
    assert mean == pytest.approx(params.CEA["weighted_avg_tco2_mwh"], rel=1e-12)
    rel_noon = ci[48] / params.CEA["weighted_avg_tco2_mwh"]
    assert 0.6 < rel_noon < 0.9, "midday sits below the mean on every public shape"


def test_shapes_name_their_files_and_label_the_assumption():
    sh = shapes()
    assert "Grid-India" in sh["attribution"] and "MSLDC" in sh["attribution"]
    for key in SWEPT:
        s = sh["shapes"][key]
        assert s["assumption"].startswith("ASSUMPTION")
        assert len(s["g_per_kwh"]) == len(s["demand_mw"]) == len(s["hours"]) == 24
        assert s["files"] and all(re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) and f["url"] for f in s["files"])
        assert len(s["days"]) >= 15


def test_ember_shape_reproduces_results_and_signs_hold():
    data = json.loads(FILE.read_text())
    rows = {x["code"]: x for x in RESULTS["msedcl"]}
    for code in PLANS:
        assert data["plans"][code]["kg_t_before"] == pytest.approx(rows[code]["co2_t"], abs=1e-4)
    for code, c in data["change_pct"].items():
        sw = [c[k] for k in SWEPT]
        assert c["swept_low"] == min(sw) and c["swept_high"] == max(sw)
        # the flat factor moves only with kWh per tonne: the plan's own kWh change, no timing in it
        assert c["flat"] == pytest.approx(100 * (rows[code]["kwh_t"] / rows["B2"]["kwh_t"] - 1), abs=1e-3)
    # the plan on existing shifts adds no kWh, so flat is 0, and moving heats to midday lowers CO2 on every shape
    assert data["change_pct"]["I1"]["flat"] == pytest.approx(0, abs=1e-9)
    assert all(data["change_pct"]["I1"][k] < 0 for k in SWEPT)

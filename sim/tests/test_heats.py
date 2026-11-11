"""P10: per-heat energy analytics from meter data, against the simulator's hidden causes."""

import ast
import datetime as dt
from pathlib import Path

import pytest

from galai import heats as H
from galai import heats_validate as V
from galai import losses as L
from galai.fleet import unit


def test_analytics_never_reads_the_truth():
    """heats.py may read the profile, the meter and the log only: no import of the generator or the
    simulator, and no truth fields."""
    src = Path(H.__file__).read_text()
    names = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.ImportFrom):
            names.add(node.module or "")
            names.update(a.name for a in node.names)
        elif isinstance(node, ast.Import):
            names.update(a.name for a in node.names)
    assert not names & {"losses", "simulator", "heats_validate", "galai.losses", "galai.simulator"}, names
    used = {n.id for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Name)} | \
           {n.attr for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Attribute)}
    assert not used & {"truth", "Rates", "draw_rates", "run_day", "radiation_kw", "SLOW_ENERGY", "ELASTICITY"}


def test_generator_adds_up_and_matches_sources():
    p = unit("kolhapur_medium")["profile"]
    assert L.radiation_kw(1.0) == pytest.approx(56.5, abs=1)            # DERIVED, Stefan-Boltzmann
    assert L.SLOW_LEVEL == pytest.approx((723 / 70) / (652 / 50))      # BEE_MAP p.137
    d = L.run_day(p, dt.date(2026, 11, 12), L.usual_heats(p), L.draw_rates(1, "kolhapur_medium"), seed=1)
    for t in d["truth"]:
        assert t["total_kwh"] == pytest.approx(t["expected_kwh"] + t["natural_kwh"] + sum(t["causes"].values()), abs=0.5)
    lid = [t for t in d["truth"] if t["lid_open"] and not t["hold_min"]]
    if lid:                                                           # TERI14: a lid saves 20-30 kWh/t
        assert 15 < lid[0]["causes"]["lid_open"] / lid[0]["tonnes"] < 35
    assert set(d["log"][0]) >= {"heat_id", "furnace", "switch_on", "tap", "tonnes"}
    assert "causes" not in d["log"][0] and "causes" not in d["meter"]


@pytest.fixture(scope="module")
def dev():
    return V.month("kolhapur_medium", 1, days=8)


def test_attribution_recovers_the_causes_at_one_minute(dev):
    """Development unit-month: with a 1-min furnace meter and the log fields, each cause's estimate
    tracks the truth heat by heat, and the coefficients learned from the data land near the sourced
    relations the generator used (which the analytics never sees)."""
    rows, res = V.pairs("kolhapur_medium", 1, V.MODES["1min_log"], days=8)
    s = V.score(rows)
    for c in ("cold_start", "holding", "slow_charge", "lid_open", "overshoot"):
        assert s["causes"][c]["r"] > 0.9, (c, s["causes"][c])
    b = res["coefficients"]
    assert b["slow_charge"] == pytest.approx(L.SLOW_ENERGY * 600, rel=0.25)
    assert b["overshoot"] == pytest.approx(L.OVERSHOOT_KWH_T_C, rel=0.4)
    assert s["kwh_per_t_error_pct"] < 0.5


def test_without_log_fields_overshoot_is_unexplained(dev):
    """From kW alone an overshoot is just more full-power minutes: it is left unexplained, not guessed."""
    rows, _res = V.pairs("kolhapur_medium", 1, V.MODES["1min_nolog"], days=8)
    s = V.score(rows)
    assert s["monthly_avoidable"]["overshoot"]["est"] == 0
    assert s["unexplained_kwh_t"] > 0


def test_heats_inferred_without_a_log(dev):
    p, meter, log, truth, _r = dev
    res = H.analyse(p, meter, None)
    assert len(res["heats"]) == len(log)
    assert all(h["quality"] == "low" and h["inputs"]["inferred_times"] for h in res["heats"])


def test_record_shape_and_flags(dev):
    p, meter, log, _truth, _r = dev
    res = H.analyse(p, V.coarse(meter, 15), log)
    h = res["heats"][0]
    for k in ("unit", "date", "heat_id", "plan_heat_id", "furnace", "grade", "tonnes", "status", "cold", "times",
              "minutes", "hold_planned_min", "kwh", "nominal", "profile_rev", "expected_kwh", "excess_kwh",
              "kwh_per_t", "causes", "unexplained_kwh", "inputs", "quality"):
        assert k in h, k
    assert set(h["nominal"]) == {"melt_minutes", "kwh_warm", "rated_kw", "hold_kw"}
    assert h["quality"] == "medium" and h["inputs"]["meter_min"] == 15
    H.flag(res["heats"], 30, {"holding": 5})
    assert all("flags" in x for x in res["heats"])
    mo = H.monthly(res["heats"])
    assert mo["heats"] == len(log) and mo["kwh_per_t"] > mo["expected_kwh_per_t"]


def test_month_to_month_trend():
    """Two months of the same unit, the second with half the holding: the trend shows holding fall."""
    import dataclasses
    p = unit("kolhapur_medium")["profile"]
    r1 = L.draw_rates(7, "kolhapur_medium")
    r2 = dataclasses.replace(r1, p_hold=r1.p_hold / 2)
    months = []
    for i, r in enumerate((r1, r2)):
        meter = {"interval_min": 1, "furnace_kw": {f.id: [] for f in p.furnaces}}
        log = []
        for d in range(6):
            day = dt.date(2026, 10 + i, 5 + d)
            out = L.run_day(p, day, [dict(h, id=f"{day:%m%d}-{h['id']}") for h in L.usual_heats(p)], r, seed=7)
            meter.setdefault("start", out["meter"]["start"])
            for fid, v in out["meter"]["furnace_kw"].items():
                meter["furnace_kw"][fid] += v
            log += out["log"]
        months.append(H.monthly(H.analyse(p, meter, log)["heats"]))
    tr = H.trend(*months)
    assert tr["avoidable_kwh_per_t"]["holding"]["change"] < 0
    assert set(tr["kwh_per_t"]) == {"previous", "current", "change"}


def test_site_meter_split_with_the_log(dev):
    """The incomer's meter (furnaces + the works) split into heats with the log: the furnaces' energy is
    conserved within a few percent, the works' load comes out near the profile's base load, and each
    heat's kWh/t is close at one minute. Without a log a site meter cannot be split."""
    p, meter, log, _truth, _r = dev
    site = {"start": meter["start"], "interval_min": 1, "site_kw": meter["site_kw"]}
    d = H.disaggregate(p, site, log)
    true_kwh = sum(sum(v) for v in meter["furnace_kw"].values()) / 60
    got = sum(sum(v) for v in d["furnace_kw"].values()) / 60
    assert got == pytest.approx(true_kwh, rel=0.03)
    in_shift = [w for w in d["works_kw"] if w > 50]
    assert sum(in_shift) / len(in_shift) == pytest.approx(138, rel=0.1)       # the archetype's 138 kW
    rows, res = V.pairs("kolhapur_medium", 1, V.MODES["site_1min_log"], days=8)
    s = V.score(rows)
    assert res["meter"] == "site" and rows[0][0]["inputs"]["meter"] == "site" and rows[0][0]["quality"] == "medium"
    assert s["kwh_per_t_error_pct"] < 3
    for c in ("cold_start", "holding", "slow_charge"):
        assert s["causes"][c]["r"] > 0.9, c
    with pytest.raises(ValueError):
        H.analyse(p, site, None)


def test_day_summary(dev):
    p, meter, log, _t, _r = dev
    res = H.analyse(p, meter, log)
    H.flag(res["heats"], 30, {})
    day = [h for h in res["heats"] if h["date"] == res["heats"][0]["date"]]
    s = H.day_summary(day)
    assert s["heats"] == len(day)
    assert s["avoidable_kwh"] == pytest.approx(sum(s["avoidable_kwh_by_cause"].values()))
    assert s["avoidable_kwh"] == pytest.approx(sum(c["kwh"] for h in day for c in h["causes"]))


def test_demo_heats_day_is_the_api_shape_and_repeats():
    """`galai demo-data`'s measured-heats day: the GET /share/{token}/heats shape, today's heats under the
    plan's heat ids, flagged, labelled precomputed and synthetic, and the same bytes on a rerun."""
    import json
    from galai import demo_data as D
    from galai.planning import plan_day
    u = unit("kolhapur_small")
    plan = plan_day(u["profile"], u["tariff_id"], D.DEMO_DATE, {}, time_limit=30)
    a, b = D.heats_file("kolhapur_small", D.DEMO_DATE, plan), D.heats_file("kolhapur_small", D.DEMO_DATE, plan)
    assert json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)
    assert a["precomputed"] and a["synthetic"] and a["meter"] == "site"
    assert {h["heat_id"] for h in a["heats"]} == {h["id"] for h in plan["heats"]}
    assert all(h["date"] == D.DEMO_DATE and "flags" in h for h in a["heats"])
    assert a["heats_day"]["heats"] == len(plan["heats"])
    # the owner's workbench: the month so far and the thresholds with their source, as GET /units/{id}/heats
    assert a["month"] == D.DEMO_DATE[:7] and a["month_summary"]["heats"] >= a["heats_day"]["heats"]
    assert a["thresholds"]["mode"] == "site_1min_log" and "ASSUMPTION" in a["thresholds"]["source"]

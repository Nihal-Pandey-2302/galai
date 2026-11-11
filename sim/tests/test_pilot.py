"""P17: the simulated pilot (observe 30 days, then Galai), small configurations."""

import ast
import json
from pathlib import Path

import pytest

from galai import losses as L
from galai import pilot as P


def test_estimation_never_reads_the_truth():
    """Only arm() carries the simulator's truth (for checks); nothing in the pilot reads it."""
    tree = ast.parse(Path(P.__file__).read_text())
    for fn in (n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name != "arm"):
        reads = [n for n in ast.walk(fn) if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant)
                 and n.slice.value == "truth"]
        assert reads == [], fn.name


def test_prompts_cut_the_causes_on_the_same_days():
    """Days with and without prompts share every hidden draw: the prompted causes' true kWh fall, the rest
    of the heat is the same, and an unprompted cause does not move."""
    P.DAYS = 4
    try:
        b = P.arm("kolhapur_medium", 301, "plan", None, P.GALAI_START, 60)
        c = P.arm("kolhapur_medium", 301, "plan", {"overshoot": (1.0, 1.0), "holding": (1.0, 0.5)}, P.GALAI_START, 60)
    finally:
        P.DAYS = 30
    tb = [t for d in b for t in d["truth"]]
    tc = [t for d in c for t in d["truth"]]
    assert [t["heat_id"] for t in tb] == [t["heat_id"] for t in tc]          # the rigid plan: same heats
    assert sum(t["causes"]["overshoot"] for t in tc) == 0 < sum(t["causes"]["overshoot"] for t in tb)
    assert sum(t["causes"]["holding"] for t in tc) < sum(t["causes"]["holding"] for t in tb)
    assert [t["slow"] for t in tb] == [t["slow"] for t in tc]                  # not prompted: untouched
    assert all(t["natural_kwh"] == u["natural_kwh"] for t, u in zip(tb, tc))


def test_pilot_output_repeats_byte_for_byte_and_has_the_split():
    """Re-plans stop on work, not time, so the whole pilot repeats byte for byte."""
    P.DAYS, waits, configs = 6, P.GUARD_WAITS, P.CONFIGS
    P.GUARD_WAITS, P.CONFIGS = (60,), (("mid", 0.6),)
    try:
        a = json.dumps(P.run(("kolhapur_small",), (301,), boot=50), sort_keys=True, default=str)
        b = json.dumps(P.run(("kolhapur_small",), (301,), boot=50), sort_keys=True, default=str)
    finally:
        P.DAYS, P.GUARD_WAITS, P.CONFIGS = 30, waits, configs
    assert a == b
    u = json.loads(a)["units"]["kolhapur_small"]
    l0 = u["by_guard_wait"]["60"]["level0_plan_and_replan"]
    for k in ("kwh_t", "rs_t", "tco2_t"):
        assert l0[k]["ci95"][0] <= l0[k]["effect"] <= l0[k]["ci95"][1]
        assert abs(l0[k]["after"] - l0[k]["before"] - l0[k]["effect"]) < 1e-3 * max(1, abs(l0[k]["before"]))
        assert l0[k]["excludes_zero"] == (l0[k]["ci95"][0] > 0 or l0[k]["ci95"][1] < 0)
    assert {"good_t_day", "observe_good_t_day", "change_pct"} <= set(l0["throughput"])
    assert l0["throughput"]["planned"] > 0 and "replans_per_day" in l0
    m = u["level1_prompts"]["mid|0.6"]
    sw = m["split_kwh_t"]["switchback"]
    assert sw["days_with_prompts"] + sw["days_without"] == 6
    assert set(m["split_kwh_t"]) >= {"switchback", "simulator", "analytics_view_prompted_causes"}



def test_live_replanning_reacts_to_events_not_drift():
    """Galai re-plans on events (a trip, a power cut, a moulding stop), not on drift (a heat late or running
    long: the floor starts each heat when its furnace is free; 7.10); the rigid plan does not re-plan."""
    P.DAYS = 3
    try:
        r = P.arm("kolhapur_medium", 301, "replan", None, P.GALAI_START, 60)
        g = P.arm("kolhapur_medium", 301, "plan", None, P.GALAI_START, 60)
    finally:
        P.DAYS = 30
    reps = [x for d in r for x in d["replans"]]
    assert reps and all(x["ok"] for x in reps[:3])
    assert all(set(x["cause"].split("+")) <= {"power_cut", "furnace_trip", "mould_line_stop"} for x in reps)
    assert all(not d["replans"] for d in g)


# Galai must never melt less than the shop's usual day on the same disturbances. The first pilot run
# found it did: the floor dropped heats the re-plan could not fit (fixed: melted late, as in row 5's
# simulator), drift re-plans pushed the day's last heats past the overtime hour, and the guard held
# heats that had to start to tap in time (fixed: re-plans on events only, the guard's exception; 7.10).
# Dev seeds only: holdout seeds 201-220 are never used.
THROUGHPUT_SHORT_TODAY: set[str] = set()


@pytest.mark.parametrize("key", [pytest.param(k, marks=pytest.mark.xfail(
    strict=True, reason="late heats miss the overtime hour: no end slack in the plan (pilot 7.10, open)"))
    if k in THROUGHPUT_SHORT_TODAY else k for k in P.UNITS])
def test_galai_never_taps_fewer_heats_than_the_usual_day(key):
    """Same unit, seeds, dates and disturbances: the live re-planned arm taps at least as many heats."""
    usual = replan = 0
    for seed in P.DEV_SEEDS:
        for d in P._dates(P.GALAI_START, 4):
            usual += P.replay_day(key, seed, d.isoformat(), "usual", P.PROMPT_GUARD)["tapped"]
            replan += P.replay_day(key, seed, d.isoformat(), "replan", P.PROMPT_GUARD)["tapped"]
    assert replan >= usual, f"{key}: re-planned {replan} heats tapped vs usual {usual}"


def test_arm_diff_shows_the_same_disturbances_and_both_arms():
    x = P.arm_diff("agra_night", 301, "2027-01-11")
    assert x["arms"] == ["usual", "replan"]
    assert any(e["kind"] == "furnace_trip" for e in x["disturbances"])
    assert set(x["totals"]) == {"planned", "tapped", "kwh", "good_t", "peak_kva"}
    assert all(len(v) == 2 for v in x["totals"].values())
    assert x["replans"]["usual"] == [] and x["replans"]["replan"]

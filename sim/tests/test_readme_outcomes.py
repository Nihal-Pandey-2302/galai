"""docs/readme_numbers.py prints what the data says under either moulding-stop rule and any swept cold-start gap:
re-planning losing more heats than the usual day somewhere, a pilot level tapping no more heats than the observed
period, a savings report's interval missing the true saving, a prompts' interval clearing zero, and the two sweeps
present or not yet run. Every case is patched data in memory; no data file is read for writing or changed."""

import copy
import importlib.util
from pathlib import Path

import pytest

from galai.fleet import sweep_figures

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("readme_numbers", ROOT / "docs" / "readme_numbers.py")
rn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rn)


@pytest.fixture(scope="module")
def data():
    return rn.D()


def text(lines):
    return "\n".join(lines)


def fleet_copy(d, rule="catch_up"):
    """fleet.json without the sweeps, every unit built with one moulding-stop rule."""
    e = copy.copy(d)
    e.f = copy.deepcopy(d.f)
    for u in e.f["units"].values():
        u.pop("cold_gap_sweep", None)
        u.pop("mould_stop_sweep", None)
        u["disturbances"]["usual_on_mould_stop"] = rule
    return e


def results_copy(d):
    e = copy.copy(d)
    e.r = copy.deepcopy(d.r)
    e.r["sensitivity"] = [s for s in e.r["sensitivity"] if not s["case"].startswith("Cold start after")]
    return e


def with_sweeps(d, rule="catch_up"):
    """Both sweeps, as a regenerated fleet.json and results.json carry them, with made-up figures."""
    other_rule = "push_all" if rule == "catch_up" else "catch_up"
    e = results_copy(fleet_copy(d, rule))
    for u in e.f["units"].values():
        fig = sweep_figures(u["disturbed_days"]["guard"])
        later = copy.deepcopy(fig)
        later["policies"]["replan"]["energy_rs_t_saving_pct"]["mean"] -= 0.5
        u["cold_gap_sweep"] = {"basis": "", "by_gap_h": {"2": fig, "2.5": later, "3": later}}
        other = copy.deepcopy(fig)
        other["policies"]["replan"]["bill_rs_t_saving_pct"]["mean"] -= 1.0
        u["mould_stop_sweep"] = {"rule": rule, "other_rule": other_rule, "basis": "", "other": other}
    base = next(s for s in e.r["sensitivity"] if s["case"].startswith("Base case"))
    base["B1_cost_pct"] = -4.2
    for h, b1 in ((2.5, -3.0), (3, -3.0)):
        e.r["sensitivity"].append({**base, "case": f"Cold start after {h:g} h idle", "B1_cost_pct": b1})
    return e


def test_before_the_sweeps_run_the_blocks_state_only_the_assumptions(data):
    e = results_copy(fleet_copy(data))
    gap, stop = rn.cold_gap_lines(e), rn.mould_stop_lines(e)
    assert len(gap) == 1 and "idle 2 h or more restarts cold" in gap[0] and "Swept" not in gap[0]
    assert len(stop) == 1 and "follow one rule here: no heat is moved by a rule; each goes when the floor's moulding line" in stop[0]
    assert "`catch_up`" in stop[0] and "Under `push_all`" not in stop[0]


def test_with_the_sweeps_the_blocks_print_them(data):
    e = with_sweeps(data)
    gap = text(rn.cold_gap_lines(e))
    assert "Swept at 2, 2.5 and 3 h" in gap and "costs 4.2%, 3.0% and 3.0% more than the two-shift day" in gap
    km = e.f["units"]["kolhapur_medium"]["cold_gap_sweep"]["by_gap_h"]
    m = [km[h]["policies"]["replan"]["energy_rs_t_saving_pct"]["mean"] for h in ("2", "2.5", "3")]
    assert f"Kolhapur medium {m[0]:.1f}%, {m[1]:.1f}% and {m[2]:.1f}%" in gap
    stop = text(rn.mould_stop_lines(e))
    assert "Under `push_all`, re-planned against the usual day" in stop and "under `catch_up`" in stop


def test_the_other_rule_as_default_names_its_counterpart(data):
    stop = rn.mould_stop_lines(fleet_copy(data, "push_all"))[0]
    assert "follow one rule here: every heat due to pour at or after" in stop
    assert "The other rule: no heat is moved by a rule" in stop and "no faster than the line makes them" in stop
    stop = text(rn.mould_stop_lines(with_sweeps(data, "push_all")))
    assert "Under `catch_up`, re-planned against the usual day" in stop and "under `push_all`" in stop


def test_sweeps_on_one_file_only_stop_the_build(data):
    e = with_sweeps(data)
    e.r["sensitivity"] = [s for s in e.r["sensitivity"] if not s["case"].startswith("Cold start after")]
    with pytest.raises(SystemExit):
        rn.cold_gap_lines(e)


def test_replanning_losing_heats_somewhere_is_said_not_refused(data):
    e = fleet_copy(data)
    for k, u in e.f["units"].items():         # every unit re-planned below its usual day, then Agra above it
        a = u["disturbed_days"]["guard"]["policies"]
        a["usual"]["heats_short_per_day"] = a["replan"]["heats_short_per_day"] + 0.01
    a = e.f["units"]["agra_night"]["disturbed_days"]["guard"]["policies"]
    a["replan"]["heats_short_per_day"] = a["usual"]["heats_short_per_day"] + 0.03     # past the README's 0.01
    v7 = text(rn.fleet_days(e))
    assert "re-planning loses fewer heats on Kolhapur medium, Kolhapur small, Rajkot shared and Belagavi " \
           "changeover and more on Agra night." in v7
    assert "melts fewer heats than the usual day on Agra night (0.03 more a day not melted)" in text(rn.evidence(e))
    a["replan"]["heats_short_per_day"] = a["usual"]["heats_short_per_day"] + 0.007    # within it: one bound
    assert "and more on Agra night." in text(rn.fleet_days(e))
    assert "on no unit does re-planning melt more than 0.01 heats a day fewer than the usual day" in text(rn.evidence(e))
    real = text(rn.evidence(data))
    assert "no unit melts fewer heats" in real or "heats a day fewer than the usual day" in real or \
           "more a day not melted" in real


def test_a_pilot_level_tapping_no_more_heats_is_said_not_refused(data):
    e = copy.copy(data)
    e.raw_pilot = copy.deepcopy(data.raw_pilot)
    for u in e.raw_pilot["units"].values():   # every level ahead of the observed period, then Agra's Level 0 not
        for t in (u["level1_prompts"]["mid|0.6"]["throughput"], u["by_guard_wait"]["60"]["level0_plan_and_replan"]["throughput"]):
            t["tapped"] = t["observe_tapped"] + 10
    t = e.raw_pilot["units"]["agra_night"]["by_guard_wait"]["60"]["level0_plan_and_replan"]["throughput"]
    t["tapped"] = t["observe_tapped"] - 6
    lines = text(rn.pilot_results(e))
    assert "Level 1 taps more heats than the observed period on every unit." in lines
    assert f"Level 0 taps more heats than the observed period on Kolhapur medium, Kolhapur small, Rajkot shared and " \
           f"Belagavi changeover and no more on Agra night ({t['tapped']:,} against {t['observe_tapped']:,})." in lines


def test_a_true_saving_outside_its_interval_is_said_not_refused(data, monkeypatch):
    real = rn.load

    def load(path):
        x = real(path)
        if Path(path).name.endswith(".mv.json"):           # every truth inside but Rajkot's, whatever the data
            x = copy.deepcopy(x)
            t = x["total"]
            x["truth"]["avoided_rs"] = (t["avoided_rs_high"] + 1e5 if Path(path).name == "rajkot_shared3.mv.json"
                                        else (t["avoided_rs_low"] + t["avoided_rs_high"]) / 2)
        return x
    monkeypatch.setattr(rn, "load", load)
    lines = text(rn.mv_results(data))
    assert "inside the 90% interval on four of five units and outside it on Rajkot shared (true Rs" in lines
    km = copy.deepcopy(data.mv)
    km["truth"]["avoided_rs"] = km["total"]["avoided_rs_low"] - 1
    assert rn.truth_side(km) == "outside"
    km["truth"]["avoided_rs"] = (km["total"]["avoided_rs_low"] + km["total"]["avoided_rs_high"]) / 2
    assert rn.truth_side(km) == "inside"


def test_prompts_interval_wording_follows_the_switchback(data):
    e = copy.copy(data)
    e.raw_pilot = copy.deepcopy(data.raw_pilot)
    for u in e.raw_pilot["units"].values():
        sb = u["level1_prompts"][rn.PROMPTS_AT]["split_kwh_t"]["switchback"]
        sb["prompts_ci95"] = [sb["prompts_ci95"][0], min(sb["prompts_ci95"][1], -0.1)]
    assert "on every unit the switchback interval stays clear of zero" in rn.prompts_kwh_row(e)["claim"]
    e.raw_pilot["units"]["agra_night"]["level1_prompts"][rn.PROMPTS_AT]["split_kwh_t"]["switchback"]["prompts_ci95"][1] = 0.5
    assert "on Agra night the interval reaches zero" in rn.prompts_kwh_row(e)["claim"]


def test_replanning_against_the_plan_as_written_names_its_units_from_the_data():
    U = ["kolhapur_medium", "kolhapur_small", "rajkot_shared3", "belagavi_changeover", "agra_night"]
    cell = lambda pct: {"rs_t": {"pct": pct}}
    rg = {k: cell(-2.0) for k in U}
    l0 = dict(zip(U, map(cell, (-1.5, -1.8, -2.2, -4.0, -2.05))))
    line = rn.replan_vs_rigid(U, l0, rg)
    assert "bills less on Rajkot shared and Belagavi changeover, more on Kolhapur medium and Kolhapur small, and the " \
           "same within 0.1 point on Agra night." in line and "a slot's margin between heats" in line
    ahead = rn.replan_vs_rigid(U, {k: cell(-3.0) for k in U}, rg)
    assert "bills less on Kolhapur medium, Kolhapur small, Rajkot shared, Belagavi changeover and Agra night." in ahead
    assert "margin" not in ahead and "mould count" not in line + ahead
    behind = rn.replan_vs_rigid(U, {k: cell(-1.0) for k in U}, rg)
    assert "bills more on Kolhapur medium, Kolhapur small, Rajkot shared, Belagavi changeover and Agra night." in behind
    two = rn.replan_vs_rigid(U, dict(zip(U, map(cell, (-1.5, -1.8, -2.2, -2.5, -2.6)))), rg)
    assert "bills less on Rajkot shared, Belagavi changeover and Agra night, and more on Kolhapur medium and " \
           "Kolhapur small." in two

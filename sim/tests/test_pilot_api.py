"""The simulated pilot's results for the screens (GET /pilot, /pilot/{key}, the static demo's copy): the pilot
file reshaped, nothing recomputed, the headline by a fixed rule, a missing field null rather than derived."""

import json

import pytest
from fastapi.testclient import TestClient

from galai.api import pilot_api as P
from galai.api.app import create_app


def _e(rs_pct=(-3.1, -5.0, -1.2), kwh_pct=(-2.0, -3.0, -1.0), before=True):
    def m(pct, base, k):
        x = {"effect": base * pct[0] / 100, "ci95": [base * pct[1] / 100, base * pct[2] / 100], "pct": pct[0],
             "pct_ci95": [pct[1], pct[2]]}
        if before:
            x.update(before=base, after=round(base * (1 + pct[0] / 100), k))
        return x
    th = {"tapped": 700, "planned": 720, "observe_tapped": 698, "observe_planned": 720}
    if before:
        th.update(good_t_day=11.9, observe_good_t_day=11.8, change_pct=0.85)
    return {"rs_t": m(rs_pct, 9000.0, 1), "kwh_t": m(kwh_pct, 820.0, 3), "tco2_t": m(kwh_pct, 0.59, 5),
            "throughput": th, "replans_per_day": 5.9, "replans_ok_share": 0.94}


def _pilot(before=True):
    l1 = {"guard_wait": 60, "prompted": {"201": ["holding"]}}
    for lv, rs in (("0.4", (-3.0, -4.0, -2.0)), ("0.6", (-4.0, -5.5, -2.5)), ("0.8", (-5.0, -6.0, -4.0))):
        l1[f"mid|{lv}"] = {**_e(rs, before=before), "split_kwh_t": {"switchback": {"prompts": -4.0}}}
    l1["high|0.6"] = _e((-9.0, -10.0, -8.0), before=before)            # better looking, not the headline
    u = {"unit": "kolhapur_medium", "tariff_id": "msedcl", "seeds": [201], "days_per_period": 30,
         "standing_plan": {"proven": True, "gap": 0.0, "heats": 15},
         "by_guard_wait": {g: {"observe": {"kwh_t": 820.0}, "rigid_plan": _e((1.0, -0.5, 2.0), before=before),
                               "level0_plan_and_replan": _e((-2.0, -3.0, 0.5), before=before)} for g in ("30", "60")},
         "level1_prompts": l1}
    return {"design": {"days_per_period": 30, "seeds": [201], "prompt_guard_min": 60}, "units": {"kolhapur_medium": u}}


def test_results_by_level_and_the_fixed_headline():
    s = P.summary(_pilot())
    u = s["units"]["kolhapur_medium"]
    assert set(u["results"]) == {"0", "0.4", "0.6", "0.8"} and s["design"]["levels"] == ["0", "0.4", "0.6", "0.8"]
    r = u["results"]["0.6"]["rs_t"]
    assert r == {"before": 9000.0, "after": 8640.0, "change_pct": -4.0, "ci95_low_pct": -5.5, "ci95_high_pct": -2.5,
                 "excludes_zero": True}
    assert u["results"]["0"]["rs_t"]["excludes_zero"] is False                  # Level 0's interval holds zero
    assert u["headline"] == {"level": "0.6", "metric": "rs_t", "change_pct": -4.0, "ci95_low_pct": -5.5,
                             "ci95_high_pct": -2.5, "excludes_zero": True}  # not high|0.6's -9%
    t = u["results"]["0.6"]["throughput"]
    assert t["before_t_day"] == 11.8 and t["after_t_day"] == 11.9 and t["change_pct"] == 0.85
    assert s["synthetic"] and s["design"]["synthetic"] and s["design"]["observe_days"] == 30


def test_missing_fields_are_null_not_derived():
    u = P.summary(_pilot(before=False))["units"]["kolhapur_medium"]
    r = u["results"]["0.6"]
    assert r["rs_t"]["before"] is None and r["rs_t"]["after"] is None and r["rs_t"]["change_pct"] == -4.0
    assert r["throughput"]["before_t_day"] is None and r["throughput"]["heats_tapped"] == 700


def test_endpoints(monkeypatch, tmp_path):
    c = TestClient(create_app("sqlite://", seed=False))
    monkeypatch.setattr(P, "PILOT_JSON", tmp_path / "pilot.json")
    r = c.get("/pilot")
    assert r.status_code == 200 and r.json() == {"status": "not_computed", "synthetic": True, "units": {}}
    assert c.get("/pilot/kolhapur_medium").status_code == 404                  # only keys /pilot lists
    (tmp_path / "pilot.json").write_text(json.dumps(_pilot()))
    got = c.get("/pilot").json()
    assert got["status"] == "ok" and got["units"]["kolhapur_medium"]["headline"]["level"] == "0.6"
    one = c.get("/pilot/kolhapur_medium").json()
    assert one["full"]["level1_prompts"]["high|0.6"] and one["results"]["0.8"]["kwh_t"]["change_pct"] == -2.0
    assert c.get("/pilot/nowhere").status_code == 404


def test_demo_copies_the_pilot(monkeypatch, tmp_path):
    from galai import demo_data as D
    monkeypatch.setattr(P, "PILOT_JSON", tmp_path / "pilot.json")
    assert D.pilot_files(tmp_path / "out") is None
    (tmp_path / "pilot.json").write_text(json.dumps(_pilot()))
    (tmp_path / "out").mkdir()
    assert D.pilot_files(tmp_path / "out") == "pilot.json"
    s = json.loads((tmp_path / "out" / "pilot.json").read_text())
    assert s["precomputed"] and s["status"] == "ok" and s["units"]["kolhapur_medium"]["headline"]["change_pct"] == pytest.approx(-4.0)
    assert json.loads((tmp_path / "out" / "pilot" / "kolhapur_medium.json").read_text())["full"]


def test_units_carry_their_fleet_key():
    """The owner card finds its unit in /pilot by fleet_key; a real unit has none."""
    c = TestClient(create_app("sqlite://", seed=True))
    h = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "auditor@demo", "password": "galai-demo"}
                                             ).json()["token"]}
    rows = c.get("/units", headers=h).json()
    keys = {r["fleet_key"] for r in rows}
    assert "kolhapur_medium" in keys and None not in keys
    one = c.get(f"/units/{rows[0]['id']}", headers=h).json()
    assert one["fleet_key"] == rows[0]["fleet_key"]

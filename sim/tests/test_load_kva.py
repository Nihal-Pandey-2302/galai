"""Planned kVA per 15-min slot (numbers.load_kva): every plan the web receives carries it next to load_kw, on the
evaluator's own division, so the web never divides. Its max over the slots the bill counts is the plan's
counted_md_kva and its max over the day is peak_kva, exactly, on all five fleet units: in the static demo files
and from the live API (plans, re-plans, the what-if and the seeded standing plan)."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galai import tariff as tariffs
from galai.api import routes
from galai.api.app import create_app
from galai.api.db import Job
from galai.profile import ShopProfile

DEMO = Path(__file__).resolve().parents[2] / "web" / "public" / "demo" / "units"
UNITS = ("agra_night", "belagavi_changeover", "kolhapur_medium", "kolhapur_small", "rajkot_shared3")
DATE = "2026-11-12"


def counted(plan: dict) -> list[bool]:
    """Per clock slot: does the billing demand count it (outside the tariff's excluded zones)?"""
    t = tariffs.load(plan["tariff_id"])
    excluded = set(t["billing_demand"].get("md_excluded_zones", []))
    return [z not in excluded for z in tariffs.zones(t, plan.get("month") or 1)]


def check(plan: dict, pf: float | None = None) -> None:
    n = plan["numbers"]
    pf = pf if pf is not None else ShopProfile.from_dict(plan["profile"]).pf
    kva, kw = n["load_kva"], n["load_kw"]
    assert len(kva) == len(kw) == 96
    assert kva == [v / pf for v in kw]
    assert max(kva) == n["peak_kva"]
    assert max(v for v, c in zip(kva, counted(plan)) if c) == n["counted_md_kva"]


def demo_plans(f: Path):
    d = json.loads(f.read_text())
    for name in ("today", "tomorrow"):
        yield name, d[name]["plan"]
    for r in d["replans"]:
        if r["plan"] is not None:
            yield r["fault"], r["plan"]["plan"]


@pytest.mark.parametrize("key", UNITS)
def test_static_demo_plans_carry_the_evaluators_kva(key):
    files = [DEMO / f"{key}.json"] + ([DEMO / f"{key}.solar.json"] if (DEMO / f"{key}.solar.json").exists() else [])
    seen = 0
    for f in files:
        for _name, plan in demo_plans(f):
            check(plan)
            seen += 1
    assert seen >= 3


@pytest.fixture(scope="module")
def api():
    c = TestClient(create_app("sqlite://", seed=True))
    r = c.post("/auth/login", json={"username": "auditor@demo", "password": "galai-demo"})
    return c, {"Authorization": f"Bearer {r.json()['token']}"}


def test_live_plans_carry_the_evaluators_kva(api):
    c, A = api
    units = {u["fleet_key"]: u["id"] for u in c.get("/units", headers=A).json() if u.get("fleet_key")}
    assert set(UNITS) <= set(units)
    for key in UNITS:
        r = c.post(f"/units/{units[key]}/plans", json={"date": DATE}, headers=A)
        assert r.status_code == 201, r.text
        p = r.json()
        check(p["plan"])
        assert c.get(f"/plans/{p['id']}", headers=A).json()["plan"]["numbers"]["load_kva"] == \
            p["plan"]["numbers"]["load_kva"]
    q = c.post(f"/plans/{p['id']}/replan", json={"now": "11:00", "changes": [{"kind": "power_cut", "from": "11:00",
                                                                              "until": "11:30"}]}, headers=A)
    assert q.status_code == 201, q.text
    check(q.json()["plan"])


def test_whatif_and_standing_carry_the_evaluators_kva(api):
    c, A = api
    units = {u["fleet_key"]: u["id"] for u in c.get("/units", headers=A).json() if u.get("fleet_key")}
    uid = units["kolhapur_small"]
    w = c.post("/whatif", json={"unit_id": uid, "overrides": {"pf": 0.9}}, headers=A).json()
    for n in (w["usual"], w["plan"]):
        assert n["load_kva"] == [v / 0.9 for v in n["load_kw"]] and max(n["load_kva"]) == n["peak_kva"]
    # the seeded standing jobs are fleet.json summaries with no per-slot load; a plan_week result's patterns
    # are day plans and gain load_kva as served
    p = c.post(f"/units/{uid}/plans", json={"date": DATE}, headers=A).json()["plan"]
    body = {**p, "numbers": {k: v for k, v in p["numbers"].items() if k != "load_kva"}}
    out = routes._job_out(Job(id=1, unit_id=uid, kind="standing", status="done",               # noqa: SLF001
                              result={"kind": "week", "patterns": {"weekday": body}}))
    check(out["result"]["patterns"]["weekday"])
    assert "load_kva" not in body["numbers"]

"""The hosted live solver (row X1, galai.live; deploy/modal_app.py serves it on Modal).

Answers come from the same planner as the local API and the static demo: a proven live answer has the
demo's own cost. Bad requests stop before any solve; callers are rate limited.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galai import live

ROOT = Path(__file__).resolve().parents[2]
SMALL = "kolhapur_small"           # one furnace: proves in well under a second


def _demo(key: str) -> dict:
    return json.loads((live.DEMO_DIR / "units" / f"{key}.json").read_text())


@pytest.fixture
def client():
    return TestClient(live.make_app(live.RateLimit([(1000, 60.0)], [(1000, 60.0)])))


def test_live_plan_is_the_demos_plan_when_proven():
    out = live.plan(SMALL, "tomorrow")
    demo = _demo(SMALL)["tomorrow"]
    assert out["live"]["solved_live"] is True
    assert out["date"] == demo["date"] and out["unit_id"] == SMALL
    assert set(out) >= {"id", "unit_id", "date", "kind", "synthetic", "wall_s", "tod", "plan"}
    assert len(out["plan"]["numbers"]["load_kva"]) == len(out["plan"]["numbers"]["load_kw"])
    assert out["live"]["wall_ms"] >= 0 and out["live"]["time_limit_s"] is not None
    if out["live"]["proven_optimal"]:
        assert out["plan"]["numbers"]["total_rs"] == pytest.approx(demo["plan"]["numbers"]["total_rs"], abs=0.5)


def test_live_replan_of_a_scripted_fault_is_the_demos_replan_when_proven():
    demo = _demo(SMALL)
    r = next(x for x in demo["replans"] if x["fault"] == "furnace_trip")
    out = live.replan(SMALL, r["now"], [r["change"]])
    assert out["parent_id"] == demo["today"]["id"]
    assert out["plan"]["changes"][-1] == r["change"]
    if out["live"]["proven_optimal"]:
        assert out["plan"]["numbers"]["total_rs"] == pytest.approx(r["plan"]["plan"]["numbers"]["total_rs"], abs=0.5)
        assert out["plan"]["vs_previous"]["change_rs"] == pytest.approx(
            r["plan"]["plan"]["vs_previous"]["change_rs"], abs=0.5)


def test_a_trip_at_a_chosen_time_replans(client):
    f = _demo(SMALL)["unit"]["profile"]["furnaces"][0]["id"]
    r = client.post("/replan", json={"unit": SMALL, "now": "13:00",
                                     "changes": [{"kind": "furnace_down", "furnace": f, "from": "13:00", "until": "14:00"}]})
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["now"] == "13:00" and "vs_previous" in r.json()["plan"]


MEDIUM = "kolhapur_medium"         # the unit the static demo opens on, its clock pinned at 11:15


def _slot(hhmm: str) -> int:
    h, m = map(int, hhmm.split(":"))
    return (h * 60 + m) // 15


def test_a_change_that_starts_later_freezes_only_what_has_begun_by_now():
    # "B will be down 13:00 to 14:00", said at 11:15: the plan runs from 11:15, the 11:30 heat on B is still
    # the planner's to move, and nothing on B draws power in the window
    now, a, b = "11:15", "13:00", "14:00"
    p = live.replan(MEDIUM, now, [{"kind": "furnace_down", "furnace": "B", "from": a, "until": b}])["plan"]
    assert p["now"] == now and p["lost"] == []
    begun = [h for h in p["heats"] if h["status"] != "planned"]
    assert begun and all(h["first_slot"] < _slot(now) for h in begun)
    demo = _demo(MEDIUM)["today"]["plan"]["heats"]
    assert {(h["furnace"], h["start"]) for h in begun} == \
        {(h["furnace"], h["start"]) for h in demo if h["first_slot"] < _slot(now)}
    assert not any(h["furnace"] == "B" and h["start"] == "11:30" and h["status"] != "planned" for h in p["heats"])
    assert not any(h["furnace"] == "B" and h["first_slot"] < _slot(b) and h["tap_slot"] > _slot(a) for h in p["heats"])


def test_a_change_already_under_way_cuts_the_running_heat():
    # "B went down at 13:45", said at 14:00: the 13:30 heat on B (13:15 before the energy guard) stops at 13:45 and is listed as lost
    now, a, b = "14:00", "13:45", "15:00"
    p = live.replan(MEDIUM, now, [{"kind": "furnace_down", "furnace": "B", "from": a, "until": b}])["plan"]
    assert p["now"] == now
    assert [(x["furnace"], x["start"], x["stopped"]) for x in p["lost"]] == [("B", "13:30", "13:45")]
    assert all(h["first_slot"] < _slot(now) for h in p["heats"] if h["status"] != "planned")
    assert not any(h["furnace"] == "B" and h["status"] == "planned" and h["first_slot"] < _slot(b) for h in p["heats"])


@pytest.mark.parametrize("body, says", [
    ({"unit": "nowhere", "now": "12:00", "changes": [{"kind": "power_cut", "from": "12:00", "until": "12:30"}]}, "unknown unit"),
    ({"unit": SMALL, "now": "25:00", "changes": [{"kind": "power_cut", "from": "12:00", "until": "12:30"}]}, "now is HH:MM"),
    ({"unit": SMALL, "now": "03:00", "changes": [{"kind": "power_cut", "from": "12:00", "until": "12:30"}]}, "outside the day"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "power_cut", "from": "12:00", "until": "23:30"}]}, "outside the day"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "power_cut", "from": "13:00", "until": "12:30"}]}, "until is after from"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "power_cut", "from": "12:00"}]}, "needs from and until"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "furnace_down", "furnace": "Z"}]}, "furnace is one of"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "extra_heats", "n": 50}]}, "n is 1 to"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "heats", "heats": "x"}]}, "change kinds"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "actual"}]}, "change kinds"),
    ({"unit": SMALL, "now": "12:00", "changes": []}, "changes"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "extra_heats"}] * 4}, "changes"),
    ({"unit": SMALL, "now": "12:00", "changes": [{"kind": "extra_heats"}], "tariff": "x"}, "tariff"),
])
def test_bad_replans_are_400_before_any_solve(client, monkeypatch, body, says):
    monkeypatch.setattr(live.planning, "replan", lambda *a, **k: pytest.fail("solved a bad request"))
    r = client.post("/replan", json=body)
    assert r.status_code == 400, r.text
    assert says in r.json()["detail"]


def test_bad_plans_and_big_bodies_are_400(client, monkeypatch):
    monkeypatch.setattr(live.planning, "plan_day", lambda *a, **k: pytest.fail("solved a bad request"))
    assert client.post("/plan", json={"unit": "nowhere"}).status_code == 400
    assert client.post("/plan", json={"unit": SMALL, "day": "yesterday"}).status_code == 400
    assert client.post("/plan", json={"unit": SMALL, "profile": {}}).status_code == 400
    r = client.post("/plan", content=json.dumps({"unit": SMALL, "pad": "x" * 5000}),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and "at most" in r.json()["detail"]


def test_rate_limit_per_caller_and_in_total():
    t = [0.0]
    lim = live.RateLimit([(2, 60.0)], [(3, 60.0)], clock=lambda: t[0])
    assert lim.check("a") is None and lim.check("a") is None
    assert lim.check("a") == pytest.approx(60.0)          # a's third inside the minute
    assert lim.check("b") is None                          # b has its own count
    assert lim.check("c") is not None                      # but the process has had its three
    t[0] = 61.0
    assert lim.check("a") is None


def test_rate_limited_requests_get_429_with_retry_after(monkeypatch):
    c = TestClient(live.make_app(live.RateLimit([(1, 60.0)], [(100, 60.0)])))
    monkeypatch.setattr(live, "plan", lambda *a, **k: {"ok": True})
    assert c.post("/plan", json={"unit": SMALL}, headers={"X-Forwarded-For": "1.2.3.4, 5.6.7.8"}).status_code == 200
    r = c.post("/plan", json={"unit": SMALL}, headers={"X-Forwarded-For": "9.9.9.9, 5.6.7.8"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1    # the proxy's hop counts, not the claimed one
    assert c.post("/plan", json={"unit": SMALL}, headers={"X-Forwarded-For": "5.6.7.9"}).status_code == 200


def test_cors_allows_the_pages_origin_only(client):
    ok = client.options("/plan", headers={"Origin": "https://nihal-pandey-2302.github.io",
                                          "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "https://nihal-pandey-2302.github.io"
    no = client.options("/plan", headers={"Origin": "https://example.com", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in no.headers


def test_health_lists_the_five_demo_units(client):
    h = client.get("/health").json()
    assert h["ok"] and h["units"] == list(json.loads((live.DEMO_DIR / "index.json").read_text())["units"])
    assert len(h["units"]) == 5


@pytest.mark.skipif(shutil.which("uv") is None, reason="uv not installed")
def test_modal_requirements_match_the_lock():
    want = subprocess.run(["uv", "export", "--frozen", "--no-dev", "--no-hashes", "--no-emit-project", "--no-header"],
                          cwd=ROOT / "sim", capture_output=True, text=True, check=True).stdout
    have = (ROOT / "deploy" / "modal_requirements.txt").read_text()
    assert have.endswith(want)

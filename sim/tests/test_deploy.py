"""Row 10a: the static demo's precomputed data (galai demo-data) and the one-container site."""

import json

from fastapi.testclient import TestClient

from galai.api import routes
from galai.api.site import create_site
from galai.demo_data import FAULTS, TIMING, build


def test_demo_data_one_unit(tmp_path):
    idx = build(tmp_path, keys=["kolhapur_small"])
    assert idx["precomputed"] and idx["date_today"] == "2026-11-12" and idx["date_tomorrow"] == "2026-11-13"
    u = json.loads((tmp_path / "units" / "kolhapur_small.json").read_text())
    assert u["precomputed"] and u["synthetic"] and u["generated_by"] == "galai demo-data"
    for name in ("today", "tomorrow"):
        p = u[name]
        assert p["plan"]["heats"] and all("why" in h for h in p["plan"]["heats"])
        assert p["tod"]["month"] == 11 and p["wall_s"] is None and p["plan"]["solver"]["seconds"] is None
    assert [r["fault"] for r in u["replans"]] == [f for f, _o, _m in FAULTS]
    for r in u["replans"]:            # the planner starts the rest of the day at the next quarter hour
        assert r["plan"]["parent_id"] == "kolhapur_small-today"
        mins = lambda t: int(t[:2]) * 60 + int(t[3:])
        assert 0 <= mins(r["plan"]["plan"]["now"]) - mins(r["now"]) < 15
    rig = json.loads((tmp_path / "rig" / "kolhapur_small.json").read_text())
    assert rig["label"].startswith("Simulated meter") and len(rig["frames"]) > 80
    n_plans, n_regs = len(rig["plans"]), len(rig["register_table"])
    for f in rig["frames"]:
        assert 0 <= f["state"]["plan_original"] < n_plans and 0 <= f["state"]["plan_current"] < n_plans
        assert len(f["registers"]) == n_regs
    assert u["md_alerts"] == rig["md_alerts"]
    text = (tmp_path / "rig" / "kolhapur_small.json").read_text()
    assert not any(f'"{k}":0.' in text or f'"{k}":1.' in text for k in TIMING)       # timings nulled


def test_site_serves_web_and_api(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_text("<!doctype html><div id=root></div>")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "app.js").write_text("console.log(1)")
    keep = routes._state["engine"]                                     # noqa: SLF001
    try:
        c = TestClient(create_site("sqlite://", reset=True, web_dist=str(tmp_path)))
        assert "id=root" in c.get("/").text
        assert c.get("/assets/app.js").status_code == 200
        assert c.get("/api/health").json()["ok"]
        assert c.post("/api/auth/login", json={"username": "auditor@demo", "password": "galai-demo"}).status_code == 200
        monkeypatch.setattr(routes, "TRUST_PROXY", True)
        monkeypatch.setattr(routes, "TRUSTED_HOPS", 1)
        info = c.get("/api/health/client", headers={"X-Forwarded-For": "9.9.9.9, 203.0.113.5"}).json()
        assert info["x_forwarded_for"] == ["9.9.9.9", "203.0.113.5"] and info["rate_limit_key"] == "203.0.113.5"
        assert c.get("/api/rig/state").status_code == 503                 # no rig in the test
    finally:
        routes._state["engine"] = keep                                 # noqa: SLF001


def test_static_demo_cue_follows_the_rigs_rule():
    """The static demo places its scripted overrun by the live rig's rule (rig.driver.demo_cue): the first
    overlap whose demand alert can wait within the shop-floor rules, else the first whose alert fires,
    labelled with why waiting was not possible."""
    from galai.demo_data import DEMO_DATE
    from galai.fleet import unit
    from galai.planning import plan_day
    from galai.rig.driver import DEMO_WAIT_LABEL, demo_cue
    u = unit("kolhapur_medium")
    plan = plan_day(u["profile"], u["tariff_id"], DEMO_DATE, {}, time_limit=60)
    cue = demo_cue(u["profile"], u["tariff_id"], DEMO_DATE, plan, unit="kolhapur_medium", dist=u["disturbances"],
                   standby_kw=u["standby_kw"])
    assert cue["due"] is not None and cue["tried"]
    if cue["wait_possible"]:
        assert cue["label"] == DEMO_WAIT_LABEL and "can wait" in cue["reason"]
    else:
        assert cue["label"].startswith("no overlap today") and cue["reason"].startswith("no alert could wait")

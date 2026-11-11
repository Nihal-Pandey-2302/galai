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


def test_demo_solar_what_if():
    """Kolhapur medium with the recommended rooftop PV (P7: the roof's size, behind the meter, zero export), as a
    labelled what-if beside the fleet unit, which stays without PV."""
    from galai.demo_data import DEMO_DATE, SOLAR_UNIT, solar_file, solar_what_if
    from galai.fleet import unit
    w = solar_what_if(SOLAR_UNIT)
    assert w["file"] == "units/kolhapur_medium.solar.json" and w["kwp"] == 288 and w["site"] == "kolhapur"
    assert w["arrangement"] == "btm_zero_export" and w["label"] == "what-if: recommended rooftop solar installed"
    f = solar_file(SOLAR_UNIT, DEMO_DATE, 60.0)
    assert f["precomputed"] and f["synthetic"] and f["what_if"]["kwp"] == 288 and "file" not in f["what_if"]
    assert f["unit"]["profile"]["solar"]["kwp"] == 288 and f["replans"] == [] and f["md_alerts"] == []
    for name in ("today", "tomorrow"):
        pv = f[name]["plan"]["numbers"]["pv"]
        assert pv["kwp"] == 288 and pv["planned_on"] == "p10" and pv["priced_on"] == "mean" and pv["self_kwh"] > 0
    assert f["unit"]["grid_kwh_t"] < f["unit"]["kwh_t"]                   # the panels cover part of the day
    assert unit(SOLAR_UNIT)["profile"].solar is None                      # the fleet unit is unchanged


def test_demo_bill_check():
    """The public bills as the tests read them: every printed line against the engine's, to the paisa."""
    from galai.demo_data import bill_check_file
    f = bill_check_file()
    assert f["public"] and f["synthetic"] is False and f["bills"][0]["id"] == "msedcl_ht-ia_2025-12"
    for b in f["bills"]:
        assert b["ok"] and b["source_url"].startswith("https://") and b["inferred"]
        assert all(x["verdict"] in ("match", "as printed") for x in b["lines"] if x["printed"] is not None)
    dec = f["bills"][0]
    assert {x["line"]: x["printed"] for x in dec["lines"]}["total"] == 354798.96
    assert dec["billing_demand"]["billed_kva"] == 210 and any(w.startswith("OCR:") for w in dec["warnings"])


def test_demo_mv_report():
    """The savings report on a fleet unit's synthetic year and months on Galai, as GET /units/{id}/mv answers,
    with the saving the simulation knows; the first Galai month is the bill the owner card shows."""
    import pytest

    from galai.demo_data import MV_LABEL, mv_file
    if not routes.FLEET_JSON.exists():
        pytest.skip("no data/fleet.json")
    fleet = json.loads(routes.FLEET_JSON.read_text())["units"]
    r = mv_file("kolhapur_small", fleet["kolhapur_small"], months=3)
    assert r["unit_id"] == "kolhapur_small" and r["synthetic"] and r["label"] == MV_LABEL
    assert [m["month"] for m in r["months"]] == ["2026-04", "2026-05", "2026-06"]
    assert r["invoice"]["invoice_on"] == "lower_bound" and r["total"]["months"] == 3
    assert r["truth"]["avoided_rs"] > 0 and r["truth"]["how"]
    views = routes.REPO / "data" / "views.json"
    if views.exists():
        v = json.loads(views.read_text())
        if v["month"] == "2026-04":
            card = v["units"]["kolhapur_small"]["owner"]["bill"]
            assert r["months"][0]["actual"]["rs"] == pytest.approx(card["charges"]["total"])

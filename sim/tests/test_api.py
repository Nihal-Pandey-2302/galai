"""The HTTP API (row 6): every endpoint through FastAPI's TestClient, and the
end-to-end path on the public MSEDCL bill PDF: upload -> calibrate -> plan
tomorrow -> re-plan after a furnace trip -> tap log -> savings.

The database is in-memory SQLite, seeded with the demo data (five synthetic
fleet units, auditor@demo, owner@demo, share links demo-<unit>).
"""

import json
import os
import shutil
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galai.api import jobs, routes
from galai.api.app import create_app

PDF = Path(__file__).parent / "fixtures" / "bills" / "msedcl_ht-ia_2025-12.pdf"
# Load-proof: no test here asserts on wall-clock time except the speed claims, which are measured only on an
# idle machine (as in test_planning.py). The live budget itself is tested with a fake clock.
IDLE = os.getloadavg()[0] < (os.cpu_count() or 1) / 4
PW = "galai-demo"
DATE = "2026-11-12"


@pytest.fixture(scope="module")
def c():
    return TestClient(create_app("sqlite://", seed=True))


def login(c, who="auditor@demo"):
    r = c.post("/auth/login", json={"username": who, "password": PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def A(c):
    return login(c)


@pytest.fixture(scope="module")
def O(c):
    return login(c, "owner@demo")


def unit_id(c, A, key):
    return next(u["id"] for u in c.get("/units", headers=A).json() if key.split("_")[0] in u["name"].lower()
                and (key != "kolhapur_small" or "small" in u["name"].lower())
                and (key != "kolhapur_medium" or "medium" in u["name"].lower()))


# ---------------------------------------------------------------- auth, health
def test_health(c):
    assert c.get("/health").json() == {"ok": True, "version": "0.6.0", "db": "sqlite", "highs_threads": 1}


def test_login_and_me(c, A, O):
    assert c.get("/auth/me", headers=A).json()["role"] == "auditor"
    assert c.get("/auth/me", headers=O).json()["role"] == "owner"
    assert c.post("/auth/login", json={"username": "auditor@demo", "password": "x"}).status_code == 401
    assert c.get("/units").status_code == 401
    assert c.get("/units", headers={"Authorization": "Bearer nope"}).status_code == 401


# ---------------------------------------------------------------- units
def test_portfolio_and_owner_view(c, A, O):
    units = c.get("/units", headers=A).json()
    assert len(units) == 5 and all(u["synthetic"] for u in units)
    assert all(u["calibration_confidence"] in ("high", "medium", "low") for u in units)
    assert all(u["bills"] == 12 and u["rs_t"] > 0 and 0 < u["melt_utilisation_pct"] < 100 for u in units)
    mine = c.get("/units", headers=O).json()
    assert [u["name"] for u in mine] == [next(u["name"] for u in units if "medium" in u["name"].lower())]
    other = next(u["id"] for u in units if u["id"] != mine[0]["id"])
    assert c.get(f"/units/{other}", headers=O).status_code == 404


def test_onboard_unit_from_the_wizard_form(c, A):
    form = {"unit": {"name": "Test unit", "cluster": "Kolhapur", "tariff_id": "msedcl/ht-ia/2026-04-01"},
            "furnaces": {"count": 2, "capacity_t": 1.0, "rated_kw": 700, "type": "thyristor"},
            "output": {"good_t_month": 200, "operating_days": "unknown"}}
    r = c.post("/units", json=form, headers=A)
    assert r.status_code == 201, r.text
    u = r.json()
    assert u["profile"]["operating_days"] == 300
    assert u["provenance"]["output.operating_days"].startswith("default")
    assert u["share_token"] and u["status"] == "needs bills"
    bad = dict(form, unit={"name": "x", "cluster": "", "tariff_id": "nope/x"})
    assert c.post("/units", json=bad, headers=A).status_code == 404


def test_profile_share_and_month_state(c, A):
    uid = unit_id(c, A, "belagavi_changeover")
    u = c.get(f"/units/{uid}", headers=A).json()
    p = dict(u["profile"], pf=0.97)
    assert c.put(f"/units/{uid}/profile", json={"profile": p}, headers=A).json()["profile"]["pf"] == 0.97
    assert c.put(f"/units/{uid}/profile", json={"profile": dict(p, pf=2)}, headers=A).status_code == 422
    old = u["share_token"]
    new = c.post(f"/units/{uid}/share", headers=A).json()["share_token"]
    assert new != old and c.get(f"/share/{old}").status_code == 404 and c.get(f"/share/{new}").status_code == 200
    assert c.get(f"/units/{uid}/month/2026-11", headers=A).json()["md_so_far_kva"] == 0
    r = c.put(f"/units/{uid}/month/2026-11", json={"md_so_far_kva": 812, "source": "meter"}, headers=A).json()
    assert r == {"unit_id": uid, "month": "2026-11", "md_so_far_kva": 812, "source": "meter"}


# ---------------------------------------------------------------- tariffs
def test_tariffs(c):
    ts = c.get("/tariffs").json()
    assert {"msedcl/ht-ia/2026-04-01", "gerc/htp-i/2026-04-01", "kerc/ht-2a/2026-04-01"} <= {t["id"] for t in ts}
    t = c.get("/tariffs/msedcl/ht-ia/2026-04-01").json()
    assert t["energy_charge"] == 8.44 and t["provenance"] and t["bands"]
    assert c.get("/tariffs/nope/x").status_code == 404


# ---------------------------------------------------------------- bills
@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="poppler-utils not installed")
def test_read_only_pdf(c):
    with PDF.open("rb") as f:
        r = c.post("/bills/read", files={"file": ("b.pdf", f, "application/pdf")})
    assert r.status_code == 200 and r.json()["reconcile"]["ok"]
    assert c.post("/bills/read", files={"file": ("x.pdf", b"hello", "application/pdf")}).status_code == 422


def test_manual_bill_and_patch(c, A):
    uid = unit_id(c, A, "kolhapur_small")
    b = {"month": "2025-12", "kwh": 20128, "zone_units": {"A": 3874, "B": 2634, "C": 7825, "D": 6788},
         "billing_demand_kva": 210, "contract_demand_kva": 280,
         "rates": {"energy": 8.68, "tax_on_sale": 27.9},
         "charges": {"demand": 126000.00, "wheeling": 15629.54, "energy": 183330.28, "tod": -2250.29,
                     "fac": 2112.10, "duty": 24361.62, "tax_on_sale": 5615.71, "total": 354798.96}}
    r = c.post(f"/units/{uid}/bills", json=b, headers=A)
    assert r.status_code == 201, r.text
    out = r.json()
    assert out["record"]["tariff_id"] == "msedcl/ht-ia/2025-07-01"      # the tariff in force that month
    assert out["reconcile"]["ok"] and "tonnage" in out["missing"]
    r = c.patch(f"/units/{uid}/bills/{out['id']}", json={"tonnage": 9, "zone_md_kva": {"A": 67}}, headers=A).json()
    assert r["record"]["tonnage"] == 9 and "tonnage" not in r["missing"] and r["record"]["zone_md_kva"]["A"] == 67
    bad = dict(b, zone_units={"A": 1, "B": 1, "C": 1, "D": 1}, kvah=21121)
    assert c.post(f"/units/{uid}/bills", json=bad, headers=A).status_code == 422
    assert len(c.get(f"/units/{uid}/bills", headers=A).json()) == 13


# ---------------------------------------------------------------- calibration, savings, audit
def test_calibration_savings_audit_dpr(c, A):
    uid = unit_id(c, A, "rajkot_shared3")
    cal = c.get(f"/units/{uid}/calibration", headers=A).json()
    assert cal["confidence"] in ("high", "medium", "low") and len(cal["bills"]) == 12
    f = cal["fitted"]["melt_kwh_per_good_t"]
    assert f["low"] <= f["value"] <= f["high"]
    r = c.post(f"/units/{uid}/calibrate", json={"tonnage_tolerance": 0.05}, headers=A)
    assert r.status_code == 200 and r.json()["id"] > cal["id"]
    s = c.get(f"/units/{uid}/savings", params={"month": "2026-03"}, headers=A).json()
    assert s["synthetic"] and not s["measured"]
    assert s["saving_range_rs"][0] - 1 <= s["saving_rs"] <= s["saving_range_rs"][1] + 1
    assert s["action"]["code"] in ("peak", "move_heats", "contract_demand", "keep")
    assert c.get(f"/units/{uid}/savings", params={"month": "2030-01"}, headers=A).status_code == 404
    a = c.get(f"/units/{uid}/audit", headers=A).json()
    assert a["synthetic"] and a["benchmark"]["model"] and len(a["ecm"]) == 3
    paybacks = [e["payback_yr"] for e in a["ecm"] if e["payback_yr"] is not None]
    assert paybacks == sorted(paybacks)
    d = c.get(f"/units/{uid}/dpr", headers=A).json()
    assert d["title"] == "pre-DPR for the auditor" and len(d["bills"]) == 12 and d["calibration"]


# ---------------------------------------------------------------- plans
def honest(sol: dict) -> None:
    """A plan says how good it is: proven within HiGHS's 0.01% gap, or not proven with its gap or a status
    saying what came back instead (row 3d: the usual day or the current plan when nothing better was found)."""
    from galai.milp import MIP_GAP
    assert isinstance(sol["proven_optimal"], bool) and sol["time_limit_s"] > 0
    if sol["proven_optimal"]:
        assert sol["mip_gap"] is not None and sol["mip_gap"] <= MIP_GAP + 1e-9
    else:
        assert sol["mip_gap"] is not None or sol.get("status")


def test_plan_replan_taps(c, A):
    uid = unit_id(c, A, "kolhapur_medium")
    r = c.post(f"/units/{uid}/plans", json={"date": DATE}, headers=A)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["wall_s"] > 0 and p["plan"]["solver"]["time_limit_s"] <= routes.LIVE_BUDGET_S
    assert p["tod"]["month"] == 11 and {b["zone"] for b in p["tod"]["bands"]} == {"A", "B", "C", "D"}
    assert next(b for b in p["tod"]["bands"] if b["zone"] == "C")["adder_rs"] == pytest.approx(-0.25 * 8.44)
    honest(p["plan"]["solver"])
    heats = p["plan"]["heats"]
    assert heats and all("why" in h for h in heats)
    r = c.post(f"/plans/{p['id']}/replan", json={"now": "11:00", "changes": [
        {"kind": "furnace_down", "furnace": "B", "until": "13:00"}]}, headers=A)
    assert r.status_code == 201, r.text
    q = r.json()
    assert q["parent_id"] == p["id"] and q["plan"]["now"] == "11:00" and "vs_previous" in q["plan"]
    honest(q["plan"]["solver"])
    h = heats[0]
    t = c.post(f"/plans/{p['id']}/taps", json={"heat_id": h["id"], "start": "07:30"}, headers=A).json()
    assert t["planned_start"] == h["start"] and t["late_min"] == 30 - (int(h["start"][:2]) * 60 + int(h["start"][3:])
                                                                     - 7 * 60)
    assert len(c.get(f"/plans/{p['id']}/taps", headers=A).json()) == 1
    assert c.post(f"/plans/{p['id']}/taps", json={"heat_id": "H99", "start": "07:30"}, headers=A).status_code == 404
    assert [x["id"] for x in c.get(f"/units/{uid}/plans", params={"date": DATE}, headers=A).json()] == [p["id"], q["id"]]
    assert c.get(f"/plans/{q['id']}", headers=A).json()["plan"]["now"] == "11:00"


def test_live_budget_accounting(monkeypatch):
    """The live deadline covers the whole call: the solver gets the budget minus the unit's margin minus what
    the call already spent (at least MIN_SOLVE_S), and the margin moves with each call's wall time: up by
    0.9 x the overrun, down by 0.2 x the time to spare, kept in [0.2, 2.5]. On a fake clock, so load cannot
    change the answer."""
    import types
    now = [100.0]
    monkeypatch.setattr(routes, "time", types.SimpleNamespace(perf_counter=lambda: now[0]))
    monkeypatch.setattr(routes, "_margin", {})
    B, uid = routes.LIVE_BUDGET_S, 99
    given = []

    def solve(took):
        def call(limit):
            given.append(limit)
            now[0] += took
            return {"solver": {}}
        return call

    t_call = now[0]
    now[0] += 0.1                                              # request parsing before the solve
    routes._live(uid, t_call, solve(1.9))                      # noqa: SLF001
    assert given[-1] == pytest.approx(B - routes.MARGIN_START_S - 0.1)
    m1 = routes.MARGIN_START_S - 0.2 * (B - 2.0)
    assert routes._margin[uid] == pytest.approx(m1)            # noqa: SLF001   finished 0.8 s early: margin down
    t_call = now[0]
    routes._live(uid, t_call, solve(B + 0.7))                  # noqa: SLF001   a loaded machine: 0.7 s over
    assert given[-1] == pytest.approx(B - m1)
    m2 = m1 + 0.9 * 0.7
    assert routes._margin[uid] == pytest.approx(m2)            # noqa: SLF001
    t_call = now[0]
    now[0] += 5.0                                              # the call is already late before the solve
    routes._live(uid, t_call, solve(0.5))                      # noqa: SLF001
    assert given[-1] == routes.MIN_SOLVE_S                     # never less than the floor
    assert routes._margin[uid] == 2.5                          # noqa: SLF001   capped
    for _ in range(20):
        t_call = now[0]
        routes._live(uid, t_call, solve(0.1))                  # noqa: SLF001
    assert routes._margin[uid] == 0.2                          # noqa: SLF001   floored


@pytest.mark.skipif(not IDLE, reason="a speed claim: measured only on an idle machine")
def test_live_plan_answers_inside_the_budget(c, A):
    """Spec 8: a live plan answers inside the budget (archetype, this laptop, idle)."""
    uid = unit_id(c, A, "kolhapur_medium")
    t0 = time.perf_counter()
    r = c.post(f"/units/{uid}/plans", json={"date": "2026-11-20"}, headers=A)
    wall = time.perf_counter() - t0
    assert r.status_code == 201, r.text
    assert r.json()["wall_s"] <= routes.LIVE_BUDGET_S + 0.4 and wall < 3.5


def test_whatif(c, A):
    uid = unit_id(c, A, "kolhapur_small")
    r = c.post("/whatif", json={"unit_id": uid, "overrides": {"shifts": [["07:00", "19:00"]]}}, headers=A)
    assert r.status_code == 200, r.text
    w = r.json()
    assert w["usual"]["total_rs"] > 0 and w["saving_rs_day"] == pytest.approx(w["usual"]["total_rs"] -
                                                                             w["plan"]["total_rs"])
    assert c.post("/whatif", json={"unit_id": uid, "overrides": {"colour": 1}}, headers=A).status_code == 422


def test_standing_plan_is_proven_offline(c, A, monkeypatch):
    uid = unit_id(c, A, "kolhapur_small")
    seeded = c.get(f"/units/{uid}/standing", headers=A).json()
    assert seeded["status"] == "done" and seeded["result"]["solver"]["proven_optimal"]
    # Load-proof: a pattern small enough that HiGHS proves it at the root, a limit that never binds, and a
    # deadline that only bounds a hang; load can make it slower, not unproven.
    monkeypatch.setattr(jobs, "STANDING_LIMIT_S", 600.0)
    r = c.post(f"/units/{uid}/standing", json={"patterns": {"weekday": {"heats": 4}}, "days": {
        "Mon": "weekday", "Tue": "weekday", "Wed": "weekday", "Thu": "weekday", "Fri": "weekday", "Sat": "weekday",
        "Sun": None}, "month": 11}, headers=A)
    assert r.status_code == 202
    jid = r.json()["id"]
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        j = c.get(f"/jobs/{jid}", headers=A).json()
        if j["status"] in ("done", "failed"):
            break
        time.sleep(0.5)
    assert j["status"] == "done", j["error"]
    wk = j["result"]["patterns"]["weekday"]
    assert j["result"]["kind"] == "week" and wk["solver"]["proven_optimal"] and len(wk["heats"]) == 4


# ---------------------------------------------------------------- share (supervisor)
def test_supervisor_link(c):
    tok = "demo-agra_night"
    v = c.get(f"/share/{tok}").json()
    assert v["unit"]["synthetic"] and v["tariff_bands"]
    p = c.post(f"/share/{tok}/plans", json={"date": DATE})
    assert p.status_code == 201, p.text
    p = p.json()
    r = c.post(f"/share/{tok}/plans/{p['id']}/replan", json={"now": "23:30", "changes": [
        {"kind": "power_cut", "from": "23:30", "until": "00:30"}]})
    assert r.status_code == 201, r.text
    h = p["plan"]["heats"][0]
    assert c.post(f"/share/{tok}/plans/{p['id']}/taps", json={"heat_id": h["id"], "start": h["start"]}).json()[
        "late_min"] == 0
    assert c.post(f"/share/demo-kolhapur_small/plans/{p['id']}/taps",
                  json={"heat_id": h["id"], "start": "07:00"}).status_code == 404
    assert c.get("/share/not-a-token").status_code == 404


# ---------------------------------------------------------------- fleet, cluster, rig
def test_fleet_and_cluster(c):
    f = c.get("/fleet").json()
    assert f["synthetic"] and set(f["units"]) >= {"kolhapur_medium", "agra_night"}
    assert "year" not in f["units"]["kolhapur_medium"]
    assert c.get("/fleet/rajkot_shared3").json()["synthetic"]
    assert c.get("/fleet/nope").status_code == 404
    assert c.get("/cluster").json()["synthetic"]


def test_rig_proxy(c, monkeypatch):
    monkeypatch.setattr(routes, "RIG_URL", "http://127.0.0.1:9")          # nothing listens
    assert c.get("/rig/state").status_code == 503

    class H(BaseHTTPRequestHandler):
        def _send(self, obj):
            body = json.dumps(obj).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):                   # noqa: N802
            self._send({"label": "Simulated meter", "path": self.path})

        def do_POST(self):                  # noqa: N802
            self._send({"injected": json.loads(self.rfile.read(int(self.headers["Content-Length"])))})

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(routes, "RIG_URL", f"http://127.0.0.1:{srv.server_port}")
        assert c.get("/rig/state").json() == {"label": "Simulated meter", "path": "/state", "md_alert": None}
        assert c.get("/rig/registers").json()["path"] == "/registers"
        assert c.post("/rig/fault", json={"kind": "power_cut", "minutes": 20}).json() == {
            "injected": {"kind": "power_cut", "minutes": 20}}
    finally:
        srv.shutdown()


def test_rig_fault_waits_for_a_live_replan_and_says_busy_apart_from_absent(c, monkeypatch):
    """A fault makes the rig re-plan before it answers (seconds); the proxy waits RIG_FAULT_TIMEOUT_S for it,
    and a rig that is there but too slow is "busy" (504), not "no rig running" (503)."""
    class Slow(BaseHTTPRequestHandler):
        def do_POST(self):                  # noqa: N802
            time.sleep(1.5)                 # a live re-plan
            body = json.dumps({"replanned": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), Slow)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setattr(routes, "RIG_URL", f"http://127.0.0.1:{srv.server_port}")
        assert routes.RIG_FAULT_TIMEOUT_S >= 10 > routes.RIG_READ_TIMEOUT_S
        r = c.post("/rig/fault", json={"kind": "furnace_trip", "furnace": "A", "minutes": 30})
        assert r.status_code == 200 and r.json() == {"replanned": True}
        monkeypatch.setattr(routes, "RIG_FAULT_TIMEOUT_S", 0.3)
        r = c.post("/rig/fault", json={"kind": "power_cut", "minutes": 20})
        assert r.status_code == 504 and r.json()["detail"].startswith("rig busy")
    finally:
        srv.shutdown()
    monkeypatch.setattr(routes, "RIG_URL", "http://127.0.0.1:9")
    r = c.post("/rig/fault", json={"kind": "power_cut", "minutes": 20})
    assert r.status_code == 503 and r.json()["detail"].startswith("no rig running")


# ---------------------------------------------------------------- end to end on the public bill
@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="poppler-utils not installed")
def test_end_to_end_public_bill(c, A):
    """Onboard a unit sized to the public MSEDCL bill (contract demand 280 kVA, peak 123 kVA; the bill is
    not a foundry's, so the unit is synthetic), upload the PDF, calibrate, plan tomorrow, re-plan after a
    furnace trip, log taps, check savings for the bill's month."""
    form = {"unit": {"name": "Unit sized to the public MSEDCL bill (synthetic)", "cluster": "Kolhapur",
                     "tariff_id": "msedcl/ht-ia/2026-04-01"},
            "furnaces": {"count": 1, "capacity_t": 0.15, "rated_kw": 90, "type": "thyristor"},
            "supplies": [{"id": "S1", "kind": "changeover"}],
            "shop_floor": {"shifts": [["08:00", "20:00"]], "mould_rate_t_h": 0.1},
            "output": {"good_t_month": 9, "operating_days": 300},
            "bill": {"pf": 0.953, "contract_demand_kva": 280}, "priors": {"off_shift_kw": 20}}
    uid = c.post("/units", json=form, headers=A).json()["id"]
    with PDF.open("rb") as f:
        b = c.post(f"/units/{uid}/bills/pdf", files={"file": ("bill.pdf", f, "application/pdf")},
                   data={"tonnage": "9", "operating_days": "26"}, headers=A)
    assert b.status_code == 201, b.text
    b = b.json()
    assert b["reconcile"]["ok"] and b["record"]["zone_units"] == {"A": 3874, "B": 2634, "C": 7825, "D": 6788}
    assert b["missing"] == ["zone_md_kva.A", "zone_md_kva.D"]
    c.patch(f"/units/{uid}/bills/{b['id']}", json={"zone_md_kva": {"A": 67, "D": 67}}, headers=A)
    cal = c.post(f"/units/{uid}/calibrate", json={}, headers=A)
    assert cal.status_code == 200, cal.text
    assert cal.json()["confidence"] == "low"                       # one bill: says so
    p = c.post(f"/units/{uid}/plans", json={"date": DATE}, headers=A)
    assert p.status_code == 201, p.text
    p = p.json()
    assert p["plan"]["heats"] and p["wall_s"] < 3.2
    r = c.post(f"/plans/{p['id']}/replan", json={"now": "10:00", "changes": [
        {"kind": "furnace_down", "furnace": "A", "from": "10:00", "until": "11:00"}]}, headers=A)
    assert r.status_code == 201, r.text
    first = r.json()["plan"]["heats"][0]
    t = c.post(f"/plans/{r.json()['id']}/taps", json={"heat_id": first["id"], "start": first["start"]}, headers=A)
    assert t.status_code == 201 and t.json()["late_min"] == 0
    s = c.get(f"/units/{uid}/savings", params={"month": "2025-12"}, headers=A)
    assert s.status_code == 200, s.text
    s = s.json()
    lo, hi = s["saving_range_rs"]
    assert lo <= 0 <= hi                                          # the calibration month itself: no saving
    assert s["actual_rs"] == pytest.approx(354798.96, abs=0.01)


# ---------------------------------------------------------------- demo hardening
def test_token_expires(c, monkeypatch):
    import datetime as dt

    from sqlmodel import Session

    from galai.api.db import AuthToken
    h = login(c)
    tok = h["Authorization"].split()[1]
    with Session(routes._state["engine"]) as s:                     # noqa: SLF001
        t = s.get(AuthToken, tok)
        t.created = t.created - dt.timedelta(days=routes.TOKEN_DAYS, minutes=1)
        s.add(t)
        s.commit()
    r = c.get("/auth/me", headers=h)
    assert r.status_code == 401 and "expired" in r.json()["detail"]
    assert c.get("/auth/me", headers=h).status_code == 401              # deleted, not just refused


def test_rate_limit_on_solver_calls(c, A, monkeypatch):
    monkeypatch.setattr(routes, "RATE_PER_MIN", 2)
    routes._rate.clear()                                                # noqa: SLF001
    uid = unit_id(c, A, "kolhapur_small")
    assert c.post(f"/units/{uid}/plans", json={"date": DATE}, headers=A).status_code == 201
    assert c.post(f"/units/{uid}/plans", json={"date": DATE}, headers=A).status_code == 201
    r = c.post(f"/units/{uid}/plans", json={"date": DATE}, headers=A)
    assert r.status_code == 429 and int(r.headers["Retry-After"]) > 0
    assert c.post("/share/demo-kolhapur_small/plans", json={"date": DATE}).status_code == 429
    assert c.get("/units", headers=A).status_code == 200               # reads are not limited
    routes._rate.clear()                                                # noqa: SLF001


def test_reset_demo():
    keep = routes._state["engine"]                                     # noqa: SLF001
    try:
        _reset_demo()
    finally:
        routes._state["engine"] = keep                                 # noqa: SLF001 (the module's client)


def _reset_demo():
    app = create_app("sqlite://", seed=True)
    c2 = TestClient(app)
    h = login(c2)
    c2.post("/units", json={"unit": {"name": "scratch", "cluster": "", "tariff_id": "msedcl/ht-ia/2026-04-01"},
                            "furnaces": {"count": 1, "capacity_t": 1, "rated_kw": 700},
                            "output": {"good_t_month": 100}}, headers=h)
    assert len(c2.get("/units", headers=h).json()) == 6
    routes.reset_demo(routes._state["engine"])                          # noqa: SLF001
    assert c2.get("/units", headers=h).status_code == 401              # old tokens are gone with the tables
    h = login(c2)
    assert [u["synthetic"] for u in c2.get("/units", headers=h).json()] == [True] * 5


def test_rate_limit_ignores_forged_forwarded_for(c, A, monkeypatch):
    """Behind one trusted proxy the client's address is the rightmost X-Forwarded-For entry; the leading
    entries are the client's own and cannot buy more calls."""
    monkeypatch.setattr(routes, "RATE_PER_MIN", 2)
    monkeypatch.setattr(routes, "TRUST_PROXY", True)
    monkeypatch.setattr(routes, "TRUSTED_HOPS", 1)
    routes._rate.clear()                                                # noqa: SLF001
    uid = unit_id(c, A, "kolhapur_small")
    plan = lambda xff: c.post(f"/units/{uid}/plans", json={"date": DATE},
                              headers={**A, "X-Forwarded-For": xff}).status_code
    assert plan("1.1.1.1, 203.0.113.7") == 201
    assert plan("2.2.2.2, 203.0.113.7") == 201
    assert plan("3.3.3.3, 203.0.113.7") == 429          # forged leading values, same real client
    assert plan("203.0.113.8") == 201                    # another client
    monkeypatch.setattr(routes, "TRUSTED_HOPS", 2)       # two proxies: the real client is second from the right
    routes._rate.clear()                                                # noqa: SLF001
    assert plan("6.6.6.6, 198.51.100.1, 10.0.0.1") == 201
    assert plan("7.7.7.7, 198.51.100.1, 10.0.0.2") == 201
    assert plan("8.8.8.8, 198.51.100.1, 10.0.0.3") == 429
    routes._rate.clear()                                                # noqa: SLF001


# ---------------------------------------------------------------- month so far, meter, moulds ready, MD alert (row 3b)
def test_month_md_reaches_the_planner(c, A, monkeypatch):
    from galai import planning
    seen = {}
    real_day, real_re = planning.plan_day, planning.replan

    def spy_day(*a, **kw):
        seen["plan_day"] = kw.get("md_so_far_kva")
        return real_day(*a, **kw)

    def spy_re(*a, **kw):
        seen["replan"] = kw.get("md_so_far_kva")
        seen["changes"] = a[2]
        return real_re(*a, **kw)

    monkeypatch.setattr(planning, "plan_day", spy_day)
    monkeypatch.setattr(planning, "replan", spy_re)
    uid = unit_id(c, A, "kolhapur_small")
    c.put(f"/units/{uid}/month/2026-12", json={"md_so_far_kva": 333, "source": "manual"}, headers=A)
    p = c.post(f"/units/{uid}/plans", json={"date": "2026-12-03"}, headers=A).json()
    assert seen["plan_day"] == 333 and p["plan"]["md_so_far_kva"] == 333
    r = c.post(f"/plans/{p['id']}/replan", json={"now": "10:00", "changes": [], "moulds_ready": 0.5}, headers=A)
    assert r.status_code == 201, r.text
    assert seen["replan"] == 333 and {"kind": "moulds_ready", "tonnes": 0.5} in seen["changes"]
    assert r.json()["plan"]["md_so_far_kva"] == 333


def test_meter_series_sets_the_month_md(c, A):
    """A meter export covering the month wins over the stored month state."""
    uid = unit_id(c, A, "kolhapur_small")
    c.put(f"/units/{uid}/month/2027-01", json={"md_so_far_kva": 999, "source": "manual"}, headers=A)
    rows = ["timestamp,kwh,kvah"]
    import datetime as dt
    t = dt.datetime(2027, 1, 1, 0, 15)
    for i in range(96 * 2):                                   # two days, end-stamped
        kwh = 100.0 if (t.hour == 10 and t.minute == 0 and t.day == 1) else 10.0
        rows.append(f"{t:%Y-%m-%d %H:%M},{kwh},{kwh / 0.95:.4f}")
        t += dt.timedelta(minutes=15)
    r = c.post(f"/units/{uid}/meter", files={"file": ("m.csv", "\n".join(rows) + "\n", "text/csv")}, headers=A)
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["slots"] == 192 and m["has_kvah"]
    jan = next(x for x in m["months"] if x["month"] == "2027-01")
    assert jan["md_counted_kva"] == pytest.approx(4 * 100 / 0.95, rel=1e-3)     # the 09:45-10:00 interval, zone C
    p = c.post(f"/units/{uid}/plans", json={"date": "2027-01-03"}, headers=A).json()
    assert p["plan"]["md_so_far_kva"] == pytest.approx(jan["md_counted_kva"], rel=1e-3)
    bad = c.post(f"/units/{uid}/meter", files={"file": ("m.csv", "x\n", "text/csv")}, headers=A)
    assert bad.status_code == 422


def test_todays_plan_carries_the_md_alert(c, A, monkeypatch):
    from galai import planning
    monkeypatch.setattr(routes, "today", lambda: __import__("datetime").date(2026, 11, 12))
    got = {}

    def fake(plan, now, meter_kva=None, md_so_far_kva=None, **kw):
        got.update(now=now, meter=meter_kva, md=md_so_far_kva)
        return {"heat_id": "H1", "furnace": "A", "planned_start": "10:00", "now_kva": 100.0,
                "md_so_far_kva": md_so_far_kva, "floor_kva": 300.0, "start_now_kva": 500.0, "rs_month": 1234.0,
                "wait_min": 15, "start_at": "10:15", "wait_rs": 12.0, "wait_blocked": None}

    monkeypatch.setattr(planning, "md_alert", fake)
    uid = unit_id(c, A, "kolhapur_small")
    c.put(f"/units/{uid}/month/2026-11", json={"md_so_far_kva": 250, "source": "manual"}, headers=A)
    p = c.post(f"/units/{uid}/plans", json={"date": "2026-11-12"}, headers=A).json()
    assert p["md_alert"]["rs_month"] == 1234.0 and got["md"] == 250 and got["meter"] is None
    other = c.post(f"/units/{uid}/plans", json={"date": "2026-11-13"}, headers=A).json()
    assert other["md_alert"] is None                                    # not today


def test_owner_card_gets_the_fleet_benefit(c, A, monkeypatch):
    """With row 9's views.owner_card, savings returns its card; a fleet unit's benefit block is passed."""
    import types
    got = {}

    def owner_card(profile, tariff_id, baseline_bills, bill, calibration=None, benefit=None):
        got.update(benefit=benefit, n=len(baseline_bills), cal=calibration is not None)
        from galai.calibrate import savings
        return {"savings": savings(calibration, bill), "benefit": benefit, "marker": "synthetic"}

    monkeypatch.setattr(routes, "_views", lambda: types.SimpleNamespace(owner_card=owner_card))
    routes._fleet.cache_clear()                                         # noqa: SLF001
    real = routes._fleet()                                              # noqa: SLF001
    fake = {**real, "units": {k: {**u, "benefit": {"level": "clear", "reasons": []}} for k, u in real["units"].items()}}
    monkeypatch.setattr(routes, "_fleet", lambda: fake)
    uid = unit_id(c, A, "rajkot_shared3")
    s = c.get(f"/units/{uid}/savings", params={"month": "2026-03"}, headers=A).json()
    assert got == {"benefit": {"level": "clear", "reasons": []}, "n": 12, "cal": True}
    assert s["card"]["benefit"]["level"] == "clear" and s["saving_rs"] == s["card"]["savings"]["saving_rs"]

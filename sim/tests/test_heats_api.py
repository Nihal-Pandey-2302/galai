"""Measured heats over HTTP (P10): a unit's meter series and heat log in; the day's heats, the day line,
the month's avoidable kWh/t by cause and the trend out, every figure from heats.py."""

import pytest
from fastapi.testclient import TestClient
from galai import heats as H
from galai import heats_validate as V
from galai.api import heats_api as HA
from galai.api.app import create_app

PW = "galai-demo"


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    with pytest.MonkeyPatch.context() as m:              # these tests upload their own data: no demo day
        m.setattr(HA, "DEMO_DIR", tmp_path_factory.mktemp("no-demo"))
        yield TestClient(create_app("sqlite://", seed=True))


@pytest.fixture(scope="module")
def A(c):
    r = c.post("/auth/login", json={"username": "auditor@demo", "password": PW})
    return {"Authorization": f"Bearer {r.json()['token']}"}


@pytest.fixture(scope="module")
def months():
    """Two months of one simulated unit: the incomer's 1-minute series and the heat log (no truth)."""
    out = []
    for start in ("2026-10-01", "2026-11-02"):
        p, meter, log, _truth, _r = V.month("kolhapur_medium", 101, days=20, start=start)
        out.append((p, {"start": meter["start"], "interval_min": 1, "site_kw": meter["site_kw"]}, log))
    return out


@pytest.fixture(scope="module")
def uid(c, A, months):
    u = next(u["id"] for u in c.get("/units", headers=A).json() if "medium" in u["name"].lower())
    assert c.put(f"/units/{u}/profile", json={"profile": months[0][0].to_dict()}, headers=A).status_code == 200
    return u


def test_no_data_is_an_empty_answer_not_an_error(c, A, uid):
    r = c.get(f"/units/{uid}/heats", headers=A)
    assert r.status_code == 200
    e = r.json()
    assert e["status"] == "no_heat_data" and e["heats"] == [] and e["heats_day"] is None and e["trend"] is None
    assert e["sources"]["expected_kwh_per_t"] and e["reason"]


def test_upload_checks_the_data(c, A, uid, months):
    _p, meter, log = months[0]
    bad = [dict(log[0], furnace="Z")] + log[1:]
    assert c.post(f"/units/{uid}/heats/data", json={"meter": meter, "log": bad}, headers=A).status_code == 422
    late = [dict(log[0], switch_on="2027-03-01 07:00", tap="2027-03-01 08:00")] + log[1:]
    assert c.post(f"/units/{uid}/heats/data", json={"meter": meter, "log": late}, headers=A).status_code == 422
    assert c.post(f"/units/{uid}/heats/data", json={"meter": {"start": meter["start"]}, "log": log},
                  headers=A).status_code == 422
    # no meter and no billing export stored: nothing to read the heats from
    assert c.post(f"/units/{uid}/heats/data", json={"log": log}, headers=A).status_code == 422


def test_heats_day_month_and_trend(c, A, uid, months):
    for _p, meter, log in months:
        r = c.post(f"/units/{uid}/heats/data", json={"meter": meter, "log": log}, headers=A)
        assert r.status_code == 201, r.text
        assert r.json()["meter"] == "site" and r.json()["meter_min"] == 1 and r.json()["heats_logged"] == len(log)
        assert r.json()["days"] == -(-len(meter["site_kw"]) // 1440)        # calendar days the series spans
    _p, meter, log = months[1]
    again = c.post(f"/units/{uid}/heats/data", json={"meter": meter, "log": log}, headers=A)
    assert again.status_code == 409
    again = c.post(f"/units/{uid}/heats/data", json={"meter": meter, "log": log, "replace": True}, headers=A)
    assert again.status_code == 201 and again.json()["replaced"] == 1

    g = c.get(f"/units/{uid}/heats", headers=A).json()
    last = max(h["switch_on"][:10] for h in log if h.get("status", "tapped") == "tapped")
    assert g["date"] == last and g["month"] == last[:7]
    assert g["meter"] == "site" and g["meter_min"] == 1 and "heat log" in g["level"]
    assert g["thresholds"]["mode"] == "site_1min_log" and "ASSUMPTION" in g["thresholds"]["source"]
    assert set(g["sources"]["expected_kwh_per_t"]) == {h["grade"] for h in log} and g["sources"]["coefficients"]
    assert g["heats"] and all(h["date"] == last and "flags" in h for h in g["heats"])
    assert g["heats_day"] == H.day_summary(g["heats"])                       # served sums, nothing added in the UI
    assert g["month_summary"]["heats"] > g["heats_day"]["heats"] and g["month_summary"]["avoidable_kwh_per_t"]
    t = g["trend"]
    assert t["heats"]["current"] == g["month_summary"]["heats"] and t["heats"]["previous"] > 0
    assert t["kwh_per_t"]["current"] == pytest.approx(g["month_summary"]["kwh_per_t"])
    assert g["fitted_on"]["from"] < "2026-11" <= g["fitted_on"]["to"]       # both months pooled for the fit

    oct_ = c.get(f"/units/{uid}/heats", params={"month": "2026-10"}, headers=A).json()
    assert oct_["date"].startswith("2026-10") and oct_["trend"] is None      # no September heats
    first = min(h["switch_on"][:10] for h in log)
    d = c.get(f"/units/{uid}/heats", params={"date": first}, headers=A).json()
    assert d["date"] == first and all(h["date"] == first for h in d["heats"])
    assert c.get(f"/units/{uid}/heats", params={"date": "2026-13-01"}, headers=A).status_code == 422

    tok = c.post(f"/units/{uid}/share", headers=A).json()["share_token"]
    s = c.get(f"/share/{tok}/heats", params={"date": first}).json()
    assert s["heats"] == d["heats"] and s["heats_day"] == d["heats_day"]
    assert c.get("/share/nope/heats").status_code == 404
    gone = c.get(f"/units/{uid}/heats", params={"date": "2026-08-03"}, headers=A).json()   # before any data
    assert gone["status"] == "no_heat_data" and gone["heats"] == []


def test_billing_meter_stands_in_for_the_incomer(c, A, uid, months):
    """No meter sent: the stored 15-minute billing export is read as the incomer, and the response says so."""
    import datetime as dt
    _p, meter, log = months[1]
    days = sorted({h["switch_on"][:10] for h in log})[:3]
    log3 = [h for h in log if h["switch_on"][:10] in days]
    t0 = dt.datetime.fromisoformat(meter["start"])
    n = 1440 * 3
    rows, t = ["timestamp,kwh"], t0
    for i in range(0, n, 15):
        t += dt.timedelta(minutes=15)                                      # end-stamped
        rows.append(f"{t:%Y-%m-%d %H:%M},{sum(meter['site_kw'][i:i + 15]) / 60:.4f}")
    assert c.post(f"/units/{uid}/meter", files={"file": ("m.csv", "\n".join(rows) + "\n", "text/csv")},
                  headers=A).status_code == 201
    r = c.post(f"/units/{uid}/heats/data", json={"log": log3, "replace": True}, headers=A)
    assert r.status_code == 201, r.text
    assert r.json()["source"] == "billing meter" and r.json()["meter_min"] == 15
    g = c.get(f"/units/{uid}/heats", params={"date": days[1]}, headers=A).json()
    assert g["meter_min"] == 15 and g["thresholds"]["mode"] == "site_15min_log" and g["heats"]


def test_seeded_demo_unit_shows_the_static_demo_day(monkeypatch):
    """A seeded fleet unit's first ask stores demo_data's simulated meter and log: the live day is the static
    demo's day (web/public/demo/heats/<key>.json comes from the same data), labelled synthetic."""
    import json
    from pathlib import Path

    from galai import demo_data as D
    monkeypatch.setattr(HA, "DEMO_DIR", HA.routes.REPO / "web" / "public" / "demo")
    if not (HA.DEMO_DIR / "units" / "kolhapur_small.json").exists():
        pytest.skip("no static demo files")
    c = TestClient(create_app("sqlite://", seed=True))
    h = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "auditor@demo", "password": PW}
                                             ).json()["token"]}
    g = c.get("/share/demo-kolhapur_small/heats").json()
    assert g["status"] == "ok" and g["synthetic"] and g["date"] == D.DEMO_DATE and g["heats"]
    plan = json.loads((Path(HA.DEMO_DIR) / "units" / "kolhapur_small.json").read_text())["today"]["plan"]
    static = D.heats_file("kolhapur_small", D.DEMO_DATE, plan)
    assert g["heats_day"] == static["heats_day"] and g["month_summary"] == static["month_summary"]
    # measured against the form's nominal heat, not the bill-calibrated kWh/t that takes in the habits
    assert "habitual losses" in next(iter(g["sources"]["expected_kwh_per_t"].values()))
    uid = next(u["id"] for u in c.get("/units", headers=h).json() if "small" in u["name"].lower())
    assert c.get(f"/units/{uid}/heats", headers=h).json()["heats_day"] == g["heats_day"]     # stored once


def test_analytics_profile_is_the_onboarded_one():
    """Measured against the onboarded profile, not the calibrated one; with furnaces changed since onboarding,
    the current profile with the onboarded kWh/t. Either way the source says why."""
    from dataclasses import replace
    from types import SimpleNamespace

    from galai.fleet import FORMS, onboard
    form = FORMS["kolhapur_small"]
    on, _ = onboard(form)
    cal = replace(on, grades=tuple(replace(g, kwh_per_t=g.kwh_per_t * 1.03) for g in on.grades), base_load_kw=99.0)
    q = HA.nominal(SimpleNamespace(form=form), cal)
    assert q.grades == on.grades and q.base_load_kw == on.base_load_kw
    assert "not the bill-calibrated" in q.sources[f"grades[{on.grades[0].name}].kwh_per_t"]
    moved = replace(cal, furnaces=tuple(replace(f, id=f.id + "x") for f in cal.furnaces))
    r = HA.nominal(SimpleNamespace(form=form), moved)
    assert [g.kwh_per_t for g in r.grades] == [g.kwh_per_t for g in on.grades] and r.base_load_kw == 99.0
    assert HA.nominal(SimpleNamespace(form=None), cal) is cal

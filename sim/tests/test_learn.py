"""Learning from the floor (P9): learn.py reads only the analytics' records, converges to the hidden truth
on holdout seeds, leaves what a coarse meter cannot see at the nominal value, and feeds the profile,
planning's slack and the disturbance margins. The API endpoints are tested at the end."""

import ast
import copy
from pathlib import Path

import pytest

from galai import heats as H
from galai import heats_validate as V
from galai import learn as LN
from galai import learn_validate as LV
from galai import planning
from galai.shop import from_profile

SRC = Path(LN.__file__)


def test_learning_never_reads_the_truth():
    """learn.py imports neither the simulator nor the loss generator nor the validation that reads truth."""
    tree = ast.parse(SRC.read_text())
    mods = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not {m for m in mods if any(x in m for x in ("losses", "simulator", "heats_validate", "learn_validate"))}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | \
            {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert not names & {"truth", "draw_rates", "Rates", "run_day"}


@pytest.fixture(scope="module")
def runs():
    """Holdout unit-seeds, learned week by week from the analytics of a 1-minute and a 15-minute meter."""
    return {(u, s, step): LV.run_unit(u, s, step)
            for u in ("kolhapur_medium", "rajkot_shared3") for s in (101, 102) for step in (1, 15)}


def _rows(runs, step, q, week):
    return [r for (u, s, st), v in runs.items() if st == step for r in v["rows"]
            if r["quantity"] == q and r["week"] == week]


@pytest.mark.parametrize("q, tol8", [("time_factor", 0.02), ("melt_kwh_factor", 0.008), ("hold_extra_min", 1.0)])
def test_converges_to_the_hidden_truth_at_one_minute(runs, q, tol8):
    w1, w8 = _rows(runs, 1, q, 1), _rows(runs, 1, q, 8)
    mae = lambda rows: sum(abs(r["error"]) for r in rows) / len(rows)
    prior = sum(abs(LN.PRIOR[q][0] - r["target"]) for r in w1) / len(w1)
    assert mae(w8) < mae(w1) < prior and mae(w8) < tol8
    assert sum(r["covered"] for r in w8) >= 0.8 * len(w8)          # 90% intervals hold the truth
    assert all(r["high"] - r["low"] < (s["high"] - s["low"]) for r, s in zip(w8, w1))   # and narrow with data


def test_a_15_minute_meter_leaves_the_phases_at_the_nominal(runs):
    """A 15-minute series cannot place melt end and holding: those stay at the prior, said so by n_eff."""
    for q in ("time_factor", "melt_kwh_factor", "hold_extra_min"):
        for r in _rows(runs, 15, q, 8):
            assert r["estimate"] == LN.PRIOR[q][0] and r["n_eff"] == LN.PRIOR_N


def test_apply_feeds_the_profile_and_never_compounds(runs):
    v = runs[("kolhapur_medium", 101, 1)]
    p, *_ = V.month("kolhapur_medium", 101, days=LV.OP_DAYS_WEEK * LV.TARGET_WEEKS)
    q, changes = LN.apply(p, v["state"])
    by = {c["field"]: c for c in changes}
    f = by["grades[Grey iron].kwh_per_t"]["factor"]
    assert q.grades[0].kwh_per_t == pytest.approx(p.grades[0].kwh_per_t * f) and 1.05 < f < 1.15
    assert "learned from" in q.sources["grades[Grey iron].kwh_per_t"]
    q2, _ = LN.apply(p, v["state"])
    assert q2.grades[0].kwh_per_t == q.grades[0].kwh_per_t            # from the base profile, every time
    fresh, none = LN.apply(p, LN.init(p))
    assert none == [] and fresh.grades == p.grades                     # nothing learned: nothing changes


def test_margins_set_planning_slack(runs):
    v = runs[("kolhapur_medium", 101, 1)]
    m = LN.margins(v["state"])
    assert m["informed"] and m["heat_time_range"][0] < 1.2 < m["heat_time_range"][1] and m["heat_time_p90"] > 1.2
    shop = from_profile(V.month("kolhapur_medium", 101, days=96)[0])
    assert planning.busy_margin(shop, m["heat_time_p90"]) != planning.busy_margin(shop, 1.0)
    assert planning.busy_margin(shop) == planning.busy_margin(shop, None)
    assert LN.margins(LN.init(shop and V.month("kolhapur_medium", 101, days=96)[0]))["informed"] is False


def test_resent_days_and_cut_heats_are_not_counted():
    p, meter, log, _truth, _r = V.month("kolhapur_medium", 101, days=6)
    recs = H.analyse(p, meter, log)["heats"]
    s1 = LN.update(LN.init(p), recs)
    s2 = LN.update(s1, recs)                                             # the same days again
    assert LN.summary(s1) == LN.summary(s2)
    cut = [dict(r, cut_short=True, heat_id=r["heat_id"] + "x") for r in recs[:5]]
    assert LN.summary(LN.update(s1, cut)) == LN.summary(s1)


def test_tracks_a_drift():
    """A furnace relined or a new scrap supplier: melt kWh moves by 8%; the estimate follows within the
    forgetting half-life, where an unforgetting mean would lag."""
    p, meter, log, _truth, _r = V.month("kolhapur_medium", 101, days=6)
    recs = [r for r in H.analyse(p, meter, log)["heats"] if r["furnace"] == "A"]
    state = LN.init(p)
    day = 0
    for rnd in range(30):                                                # 30 rounds of the same heats, days apart
        batch = []
        for r in recs:
            r2 = copy.deepcopy(r)
            r2["date"] = f"2027-{1 + day // 28:02d}-{1 + day % 28:02d}"
            r2["heat_id"] = f"{r['heat_id']}-{rnd}"
            if rnd >= 15:
                r2["kwh"]["melt"] *= 1.08
            batch.append(r2)
        day += 6
        state = LN.update(state, batch)
    s = LN.summary(state)["A|Grey iron"]["melt_kwh_factor"]["mean"]
    before = sum(r["kwh"]["melt"] for r in recs) / len(recs) / LN.init(p)["keys"]["A|Grey iron"]["nominal"]["kwh_warm"]
    assert s > before * 1.06                                             # most of the 8% step is in


def test_api_learn_endpoints():
    from fastapi.testclient import TestClient

    from galai.api import routes
    from galai.api.app import create_app
    keep = routes._state.get("engine")
    try:
        c = TestClient(create_app("sqlite://", seed=True))
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "auditor@demo",
                                                                     "password": "galai-demo"}).json()["token"]}
        uid = next(u["id"] for u in c.get("/units", headers=h).json() if "medium" in u["name"].lower())
        g = c.get(f"/units/{uid}/learn", headers=h).json()
        assert g["heats_total"] == 0 and g["proposed"] == [] and g["margins"]["informed"] is False
        assert c.post(f"/units/{uid}/learn/apply", headers=h).status_code == 409
        p, meter, log, _t, _r = V.month("kolhapur_medium", 101, days=12)
        recs = H.analyse(p, meter, log)["heats"]
        r = c.post(f"/units/{uid}/learn", json={"records": recs}, headers=h).json()
        assert r["heats_added"] == len(recs) and r["margins"]["informed"] and r["proposed"]
        again = c.post(f"/units/{uid}/learn", json={"records": recs}, headers=h).json()
        assert again["heats_added"] == 0
        before = c.get(f"/units/{uid}", headers=h).json()["profile"]["grades"][0]["kwh_per_t"]
        a = c.post(f"/units/{uid}/learn/apply", headers=h).json()
        after = c.get(f"/units/{uid}", headers=h).json()["profile"]["grades"][0]["kwh_per_t"]
        assert a["applied"] and after != before
        assert c.post(f"/units/{uid}/learn", json={}, headers=h).status_code == 422
    finally:
        if keep is not None:
            routes._state["engine"] = keep


def test_demo_learning_curves():
    """`galai demo-data`'s learning curves: one unit, 8 weeks, each quantity with its unit, the interval
    closing on the hidden value; the same bytes on a rerun."""
    import json

    from galai import demo_data as D
    a, b = D.learn_file(), D.learn_file()
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert a["precomputed"] and a["synthetic"] and a["weeks"] == 8
    c = a["curves"]["A|Grey iron"]
    assert {q: c[q]["unit"] for q in c} == {q: LN.UNITS[q] for q in c}
    w = c["melt_kwh_factor"]["weeks"]
    assert len(w) == 8 and w[-1]["high"] - w[-1]["low"] < w[0]["high"] - w[0]["low"]
    assert a["learn"]["margins"]["informed"] and {p["code"] for p in a["learn"]["proposed"]} <= set(LN.CHANGE_CODES)

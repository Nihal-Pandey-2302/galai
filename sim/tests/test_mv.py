"""Savings verification report (mv.py): the statistics, recovery of a known saving from synthetic bills,
the tariff change as a routine adjustment, the invoice, and the API endpoint.

Synthetic bills come from tests/billsynth.py: the shop's usual day (pre-Galai) or Galai's plan (reporting
months), 1% noise on each zone. The true saving of a reporting month is the same month run the usual way
with the same noise draw, so only the plan differs.
"""

import random
import sys
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent))
from billsynth import synth_bill  # noqa: E402

from galai import tariff as tariffs  # noqa: E402
from galai.milp import solve  # noqa: E402
from galai.mv import SHARE, fit, report, t_ppf, uncertainty  # noqa: E402
from galai.profile import archetype  # noqa: E402

TID = "msedcl/ht-ia/2026-04-01"
OLD = "msedcl/ht-ia/2025-07-01"
SHOP = replace(archetype(casting_yield=0.62, base_kwh_per_good_t=260), off_shift_kw=20.0)
PRE_MONTHS = [f"{2025 + (3 + k) // 12}-{(3 + k) % 12 + 1:02d}" for k in range(12)]     # 2025-04 .. 2026-03
POST_MONTHS = ["2026-04", "2026-05", "2026-06"]


@pytest.mark.parametrize("q, df, ref", [(0.95, 10, 1.812), (0.975, 10, 2.228), (0.975, 1, 12.706),
                                        (0.84, 1000, 0.995), (0.95, 2, 2.920)])
def test_t_quantiles(q, df, ref):
    assert t_ppf(q, df) == pytest.approx(ref, abs=1e-3)


def test_fit_exact_data_and_uncertainty_shape():
    X = np.array([[25.0, 200 + 10 * k] for k in range(12)])
    y = X @ np.array([150.0, 1000.0])
    m = fit(X, y)
    assert m["beta"] == pytest.approx([150.0, 1000.0]) and m["r2"] == pytest.approx(1.0)
    assert m["cv_rmse_pct"] == pytest.approx(0.0, abs=1e-9) and m["dof"] == 10
    noisy = fit(X, y * (1 + 0.01 * np.sin(np.arange(12))))
    one, four = (uncertainty(noisy, noisy["mean"] * k, k, 0.9) for k in (1, 4))
    assert four == pytest.approx(2 * one, rel=1e-9)                     # sqrt(m) in the total over m months


def _pre(tid=TID, seed=7):
    rng = random.Random(seed)
    return [synth_bill(SHOP, tid, mo, SHOP.good_t_month * rng.uniform(0.9, 1.08), noise=0.01, seed=1000 * seed + k)[0]
            for k, mo in enumerate(PRE_MONTHS)]


def _post(galai: bool, seed=7):
    t = tariffs.load(TID)
    rng = random.Random(seed + 1)
    plan = lambda month: (lambda shop, w: solve(shop, w, t, month=month, time_limit=10).schedule)
    out, truth = [], []
    for k, mo in enumerate(POST_MONTHS):
        tonnes = SHOP.good_t_month * rng.uniform(0.9, 1.05)
        noise_seed = 1000 * seed + 100 + k          # the same draw for the month run both ways
        usual, _ = synth_bill(SHOP, TID, mo, tonnes, noise=0.01, seed=noise_seed)
        if galai:
            on, _ = synth_bill(SHOP, TID, mo, tonnes, noise=0.01, seed=noise_seed, schedule_fn=plan(int(mo[5:])))
        else:
            on = usual
        out.append(on)
        truth.append(usual["charges"]["total"] - on["charges"]["total"])
    return out, truth


@pytest.fixture(scope="module")
def galai_months():
    return _post(galai=True)


def test_recovers_a_known_saving(galai_months):
    post, truth = galai_months
    r = report(_pre(), post)
    t = r["total"]
    assert sum(truth) > 0
    assert t["avoided_rs_low"] <= sum(truth) <= t["avoided_rs_high"]     # the truth inside the 90% interval
    assert t["tod_shift_rs_low"] < t["tod_shift_rs_high"] and t["tod_shift_rs"] > 0
    tod_width = t["tod_shift_rs_high"] - t["tod_shift_rs_low"]
    assert tod_width < (t["avoided_rs_high"] - t["avoided_rs_low"]) / 3  # the ToD part is known far more tightly
    fit_rs = r["method"]["fit"]["rs"]
    assert fit_rs["n"] == 12 and fit_rs["cv_rmse_pct"] < 25 and abs(fit_rs["nmbe_pct"]) < 0.5
    codes = {c["code"]: c for c in r["compliance"]}
    assert codes["baseline_months"]["ok"] and not codes["reporting_months"]["ok"]   # 12 baseline, 3 reporting
    assert all(c["rule"] for c in r["compliance"]) and r["synthetic"]


def test_tariff_change_is_not_a_saving():
    """Routine adjustment: every baseline bill is repriced at the reporting month's tariff, so the report does
    not depend on which tariff the baseline bills were printed under, and with no plan change the report finds
    no saving (zero inside its interval). Baseline on FY2025-26 (8.68 Rs/kVAh, Rs 600/kVA) or FY2026-27."""
    post, truth = _post(galai=False)
    assert truth == [0, 0, 0]
    old, new = report(_pre(tid=OLD), post), report(_pre(tid=TID), post)
    assert old["total"]["avoided_rs"] == pytest.approx(new["total"]["avoided_rs"], abs=0.01)
    assert old["total"]["avoided_rs_low"] <= 0 <= old["total"]["avoided_rs_high"]
    # without repricing, a baseline fitted on the old tariff's printed totals differs: the tariff change leaks in
    pre = _pre(tid=OLD)
    X = np.array([[b["operating_days"], b["tonnage"]] for b in pre])
    naive = fit(X, np.array([b["charges"]["total"] for b in pre]))
    naive_avoided = sum(float(np.array([b["operating_days"], b["tonnage"]]) @ np.array(naive["beta"]))
                        - b["charges"]["total"] for b in post)
    assert abs(naive_avoided - new["total"]["avoided_rs"]) > 1e5


def test_invoice_at_any_share(galai_months):
    post, _ = galai_months
    pre = _pre()
    r20, r35 = report(pre, post), report(pre, post, share=0.35)
    i20, i35 = r20["invoice"], r35["invoice"]
    assert i20["share"] == SHARE == 0.20 and "Phase 1 deck" in i20["share_basis"]
    assert i20["on_point_estimate_rs"] == pytest.approx(0.20 * r20["total"]["avoided_rs"])
    assert i35["on_point_estimate_rs"] == pytest.approx(i20["on_point_estimate_rs"] * 0.35 / 0.20)
    assert 0 <= i20["on_lower_bound_rs"] <= i20["on_point_estimate_rs"]
    assert i20["invoice_on"] == "lower_bound" and i20["amount_due_rs"] == i20["on_lower_bound_rs"]   # conservative
    on_point = report(pre, post, invoice_on="point")["invoice"]
    assert on_point["amount_due_rs"] == pytest.approx(i20["on_point_estimate_rs"])
    with pytest.raises(ValueError):
        report(pre, post, invoice_on="mean")
    assert sum(x["share_rs"] for x in i20["lines"]) >= i20["on_point_estimate_rs"] - 1e-6


def test_an_overrun_month_does_not_overstate_the_saving():
    """The charge for demand above contract demand (MERC_M p.785: a further 150% of the demand rate on the
    excess) is in both sides: a reporting month over CD pays it, a baseline whose months ran over CD carries it,
    and with a printed total it sits in the demand part, not in volume and other."""
    t = tariffs.load(TID)
    pre = _pre()
    usual, _ = synth_bill(SHOP, TID, "2026-04", SHOP.good_t_month, noise=0.01, seed=4242)
    cd = usual["contract_demand_kva"]
    no_total = {k: v for k, v in usual["charges"].items() if k != "total"}
    month = lambda md, charges=no_total: dict(usual, md_kva=md, charges=charges)
    excess = tariffs.excess_demand_rs(t, cd + 40, cd, usual["billing_demand_kva"])
    assert excess == pytest.approx(1.5 * 650 * 40)
    within = report(pre, [month(cd - 10)])["months"][0]
    over = report(pre, [month(cd + 40)])["months"][0]
    extra = over["actual"]["rs"] - within["actual"]["rs"]
    assert extra >= excess - 1e-6                     # the excess, and the load-factor incentive it stops
    assert over["avoided"]["rs"] == pytest.approx(within["avoided"]["rs"] - extra)
    # printed totals: the overrun lands in the demand part of the decomposition
    within_p = report(pre, [month(cd - 10, dict(no_total, total=within["actual"]["rs"]))])["months"][0]
    over_p = report(pre, [month(cd + 40, dict(no_total, total=over["actual"]["rs"]))])["months"][0]
    assert over_p["decomposition"]["demand_rs"] == pytest.approx(within_p["decomposition"]["demand_rs"] - extra)
    assert over_p["decomposition"]["volume_and_other_rs"] == pytest.approx(
        within_p["decomposition"]["volume_and_other_rs"])
    # a baseline whose months ran over contract demand carries the charge too
    base_over = report([dict(b, md_kva=cd + 40) for b in pre], [month(cd - 10)])["months"][0]
    assert base_over["baseline"]["rs"] - within["baseline"]["rs"] >= excess - 1e-6


def test_needs_tonnage_and_enough_baseline():
    pre = _pre()
    with pytest.raises(ValueError):
        report(pre[:2], pre[2:4])
    bad = [dict(b, tonnage=None) for b in pre]
    with pytest.raises(ValueError):
        report(bad, pre[:1])


def test_api_mv_endpoint(galai_months):
    from fastapi.testclient import TestClient

    from galai.api import routes
    from galai.api.app import create_app
    keep = routes._state.get("engine")                                  # noqa: SLF001
    try:
        c = TestClient(create_app("sqlite://", seed=False))
        from galai.api.db import User
        from sqlmodel import Session
        with Session(routes._state["engine"]) as s:                      # noqa: SLF001
            s.add(User(username="a@t", name="a", role="auditor", password_hash=routes.hash_password("pw")))
            s.commit()
        h = {"Authorization": "Bearer " + c.post("/auth/login", json={"username": "a@t", "password": "pw"}).json()["token"]}
        form = {"unit": {"name": "M&V test unit (synthetic)", "cluster": "Kolhapur", "tariff_id": TID},
                "furnaces": {"count": 2, "capacity_t": 1.0, "rated_kw": 700, "type": "thyristor"},
                "supplies": [{"id": "S1", "kind": "shared", "kw": 1400}], "output": {"good_t_month": 240}}
        uid = c.post("/units", json=form, headers=h).json()["id"]
        post, truth = galai_months
        for b in _pre() + post:
            f = {k: b[k] for k in ("month", "kwh", "zone_units", "billing_demand_kva", "contract_demand_kva",
                                   "kvah", "tariff_id", "zone_md_kva", "tonnage", "operating_days", "charges")}
            assert c.post(f"/units/{uid}/bills", json=f, headers=h).status_code == 201
        assert c.get(f"/units/{uid}/mv", headers=h).status_code == 422          # no calibration: no baseline period
        r = c.get(f"/units/{uid}/mv", params={"baseline_to": "2026-03", "share": 0.25}, headers=h)
        assert r.status_code == 200, r.text
        j = r.json()
        assert j["method"]["baseline_period"] == ["2025-04", "2026-03"] and len(j["months"]) == 3
        assert j["invoice"]["share"] == 0.25 and j["total"]["avoided_rs_low"] <= sum(truth) <= j["total"]["avoided_rs_high"]
        assert j["invoice"]["invoice_on"] == "lower_bound"
        assert c.get(f"/units/{uid}/mv", params={"baseline_to": "2026-03", "invoice_on": "x"}, headers=h).status_code == 422
        assert c.get(f"/units/{uid}/mv", params={"baseline_to": "2026-06"}, headers=h).status_code == 404
    finally:
        if keep is not None:
            routes._state["engine"] = keep                               # noqa: SLF001

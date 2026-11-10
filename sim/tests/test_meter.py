"""Meter CSV import: interval or cumulative readings, any common interval, to
15-minute kWh, monthly bill records and what the load shows about the shop."""

import datetime as dt

import pytest

from galai import meter
from galai.profile import archetype
from galai.scenarios import TARIFFS
from galai.shop import from_profile
from galai.simulator import year

MSEDCL = TARIFFS["msedcl"]
P = archetype()


@pytest.fixture(scope="module")
def yr():
    return year(P, MSEDCL, start="2025-04", months=3, seed=5, standby_kw=12)


def test_round_trip_and_bills(yr):
    s = meter.read_csv(meter.write_csv(yr["series"]))
    assert s["warnings"] == []
    assert s["kwh"] == pytest.approx(yr["series"]["kwh"], abs=1e-3)
    bills = meter.monthly_bills(s, MSEDCL, P.contract_demand_kva)
    assert [b["month"] for b in bills] == [b["month"] for b in yr["bills"]]
    for a, b in zip(bills, yr["bills"]):
        assert a["charges"]["total"] == pytest.approx(b["charges"]["total"], rel=1e-6)
        assert a["pf"] == pytest.approx(b["pf"], rel=1e-5)
        assert a["billing_demand_kva"] == pytest.approx(b["billing_demand_kva"], rel=1e-6)


def test_cumulative_wh_five_minute():
    """An EM6400-style export: cumulative Wh and VAh registers every 5 min, other column names."""
    t0 = dt.datetime(2026, 1, 5)
    lines = ["Date Time,Active Energy (Wh),Apparent Energy (VAh)"]
    wh = vah = 12_345_678.0
    kw = [100.0 if (i // 3) % 2 else 400.0 for i in range(96 * 3)]   # 15-min blocks alternating
    lines.append(f"{t0.strftime('%d-%m-%Y %H:%M')},{wh:.1f},{vah:.1f}")   # the registers at the start
    for i, k in enumerate(kw):
        wh += k * 1000 / 12
        vah += k * 1000 / 12 / 0.9
        lines.append(f"{(t0 + dt.timedelta(minutes=5 * (i + 1))).strftime('%d-%m-%Y %H:%M')},{wh:.1f},{vah:.1f}")
    s = meter.read_csv("\n".join(lines))
    assert any("cumulative" in w for w in s["warnings"])
    assert s["start"] == "2026-01-05T00:00"
    assert s["kwh"][0] == pytest.approx(400 * 0.25, rel=1e-6)
    assert s["kwh"][1] == pytest.approx(100 * 0.25, rel=1e-6)
    assert s["kvah"][1] == pytest.approx(100 * 0.25 / 0.9, rel=1e-6)


def test_coarse_and_gappy():
    t0 = dt.datetime(2026, 2, 1)
    lines = ["timestamp,kwh"] + [f"{(t0 + dt.timedelta(minutes=30 * (i + 1))).isoformat()},{50.0}"
                                 for i in range(48 * 2) if i != 7]
    s = meter.read_csv("\n".join(lines))
    assert any("30-min" in w for w in s["warnings"])
    assert any("missing" in w for w in s["warnings"])
    assert s["kwh"][0] == pytest.approx(25.0)


def test_bad_csv():
    with pytest.raises(ValueError):
        meter.read_csv("a,b\n1,2\n")
    with pytest.raises(ValueError):
        meter.read_csv("timestamp,kwh\n2026-01-01 00:15,1\n2026-01-01 00:22,1\n2026-01-01 00:29,1\n")


def test_profile_hints(yr):
    h = meter.profile_hints(yr["series"], P, MSEDCL)
    shop = from_profile(P)
    assert h["base_kw"] == pytest.approx(P.base_load_kw, rel=0.1)
    assert h["off_shift_kw"] == pytest.approx(12, rel=0.05)
    assert 0.6 * shop.heats <= h["heats_per_day_min"] <= shop.heats + 1      # a lower bound (docstring)
    assert sum(h["start_hist"]) == pytest.approx(1.0)
    truth = yr["truth"]["months"][0]["pattern"]
    for z, v in h["pattern"].items():
        assert v == pytest.approx(truth.get(z, 0.0), abs=0.03)

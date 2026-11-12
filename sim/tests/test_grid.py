"""Value to the grid (P13): prices per band, the unpriced-hour sweep, the reserve window, cluster scaling."""

import json
import re

import pytest

from galai import grid, params


def _day(kw=100.0):
    return [kw] * 96


def _move(load, kwh, frm, to):
    """Move kwh evenly out of hours [frm) into hours [to) (each a (start_h, end_h) pair)."""
    out = list(load)
    for (a, b), sign in ((frm, -1), (to, 1)):
        n = int((b - a) * 4)
        for i in range(int(a * 4), int(b * 4)):
            out[i] += sign * kwh / (n / 4)
    return out


def test_evening_to_solar_hours_is_priced_at_each_sets_spread():
    usual = _day()
    plan = _move(usual, 700.0, (17, 24), (9, 17))
    v = grid.unit_value(usual, plan, good_t_day=10.0, operating_days=300)
    assert v["rs_day"]["mcp"]["low"] == pytest.approx(700 * (6.36 - 2.84))
    assert v["rs_day"]["mcp"]["high"] == pytest.approx(700 * (6.36 - 2.84))
    assert v["rs_day"]["allowed"]["low"] == pytest.approx(700 * (5.50 - 4.50))
    assert v["rs_per_good_t"]["mcp"]["low"] == pytest.approx(700 * (6.36 - 2.84) / 10)
    assert v["evening_kwh_cut_per_good_t"] == pytest.approx(70.0)
    # 700 kWh over 7 h = 100 kW less across the evening, so 100 kW less in 18:30-20:15 too
    assert v["reserve_window_kw"]["usual"] - v["reserve_window_kw"]["plan"] == pytest.approx(100.0)
    assert v["reserve_window_mw_per_mt_yr"] == pytest.approx(0.1 / 3000 * 1e6)
    assert v["unpriced_kwh_cut"]["mcp"] == 0


def test_an_unpriced_hour_is_swept_between_the_sets_lowest_and_highest_price():
    usual = _day()
    plan = _move(usual, 90.0, (6, 9), (9, 17))       # out of 06-09, which the exchange set does not price
    v = grid.unit_value(usual, plan, good_t_day=1.0, operating_days=300)
    assert v["unpriced_kwh_cut"]["mcp"] == pytest.approx(90.0)
    assert v["rs_day"]["mcp"]["low"] == pytest.approx(90 * (2.84 - 2.84))
    assert v["rs_day"]["mcp"]["high"] == pytest.approx(90 * (6.36 - 2.84))
    assert v["rs_day"]["allowed"]["low"] == pytest.approx(0.0)    # 4.50 both sides of 17:00
    # load added in an unpriced hour takes the other end of the sweep for each bound
    back = grid.unit_value(plan, usual, good_t_day=1.0, operating_days=300)
    assert back["rs_day"]["mcp"]["high"] == pytest.approx(-v["rs_day"]["mcp"]["low"])
    assert back["rs_day"]["mcp"]["low"] == pytest.approx(-v["rs_day"]["mcp"]["high"])


def test_the_same_load_is_worth_nothing():
    v = grid.unit_value(_day(), _day(), good_t_day=1.0, operating_days=300)
    assert all(e == 0 for s in v["rs_day"].values() for e in s.values())


def test_profiles_must_be_96_slots():
    with pytest.raises(ValueError):
        grid.unit_value([1.0] * 24, [1.0] * 24, 1.0, 300)


def test_price_sets_cover_the_day_and_tariffs_map_to_them():
    for sets in grid.PRICE_SETS.values():
        for s in sets.values():
            spans = [(a, b) for a, b, _ in s["rs_kwh"]]
            assert spans[0][0] == 0 and spans[-1][1] == 24
            assert all(b == c for (_, b), (c, _) in zip(spans, spans[1:]))
    assert grid.prices_for("msedcl/ht-ia/2026-04-01") == "msedcl"
    assert grid.prices_for("gerc/htp-i/2026-04-01") is None


def test_cluster_scales_the_less_favourable_end_by_low_tonnage():
    usual = _day()
    a = grid.unit_value(usual, _move(usual, 700.0, (17, 24), (9, 17)), 10.0, 300)
    b = grid.unit_value(usual, _move(usual, 350.0, (17, 24), (9, 17)), 10.0, 300)
    c = grid.cluster_value({"a": a, "b": b}, ind_lo=100_000, ind_hi=200_000)
    assert c["headline_set"] == "allowed" and "rs_cr_yr" not in c       # two labelled ranges, never one merged
    assert c["rs_cr_yr_by_price_set"]["allowed"]["low"] == pytest.approx(35 * (5.50 - 4.50) * 100_000 / 1e7)
    assert c["rs_cr_yr_by_price_set"]["allowed"]["high"] == pytest.approx(70 * (5.50 - 4.50) * 200_000 / 1e7)
    assert c["rs_cr_yr_by_price_set"]["mcp"]["high"] == pytest.approx(70 * (6.36 - 2.84) * 200_000 / 1e7)
    rw = c["reserve_window_mw"]
    # 100 kW usual in the window per 3,000 t/yr; unit a moves all of it, b half
    assert rw["usual_high"] == pytest.approx(0.1 / 3000 * 200_000)
    assert rw["share_of_usual_pct"] == {"low": pytest.approx(50.0), "high": pytest.approx(100.0)}
    assert rw["high"] <= rw["usual_high"] and rw["capacity_bound"] is None
    assert c["evening_mwh_yr"] == {"low": pytest.approx(35 * 100), "high": pytest.approx(70 * 200),
                                   "start_h": 17.0, "end_h": 24.0}
    assert c["co2_by_time"] is None
    assert c["proxy"]["exchange_share_fy27_pct"] == pytest.approx(0.972, abs=1e-3)
    with pytest.raises(ValueError):
        grid.cluster_value({}, 1, 2)


def test_every_source_key_resolves_and_the_text_follows_the_writing_rules():
    c = grid.cluster_value({"a": grid.unit_value(_day(), _day(), 1.0, 300)}, 1, 2)
    text = json.dumps(c, ensure_ascii=False)
    for key in re.findall(r"\b(MERC_[A-Z]+|MSLDC_[A-Z]+|CEA_V\d+)\b", text):
        assert key in params.SOURCES, key
    assert "—" not in text
    banned = ["leverage", "seamless", "robust", "holistic", "empower", "cutting-edge", "revolutionise",
              "ecosystem", "platform", "ai-powered", "blockchain"]
    assert not [w for w in banned if w in text.lower()]
    assert {n["code"] for n in c["not_claimed"]} == {"state_peak", "dfpo", "net_to_msedcl", "co2_by_time"}


def test_each_price_set_has_a_code_and_the_figures_its_label_names():
    sets = grid.PRICE_SETS["msedcl"]
    codes = [s["code"] for s in sets.values()]
    assert len(set(codes)) == len(codes) and all(s["label"] for s in sets.values())
    allowed = sets["allowed"]
    peak = next(v for a, b, v in allowed["rs_kwh"] if (a, b) == grid.EVENING)
    other = next(v for a, b, v in allowed["rs_kwh"] if (a, b) != grid.EVENING)
    assert allowed["params"] == {"peak_rs_kwh": peak, "other_rs_kwh": other}
    assert f"Rs {peak:.2f}/kWh" in allowed["label"] and f"Rs {other:.2f}/kWh" in allowed["label"]
    mcp = sets["mcp"]["params"]
    assert mcp["from_fy"] in sets["mcp"]["label"] and mcp["to"] in sets["mcp"]["label"]

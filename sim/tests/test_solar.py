"""On-site solar (P7, docs/PRODUCT.md 7.8): PV profiles, flows, net-metering
settlement, the planner melting into own solar, and the sizing case."""

from dataclasses import replace

import pytest

from galai import params, solar
from galai.baselines import as_moulds_come
from galai.evaluate import score
from galai.milp import objective_value, solve
from galai.planning import plan_day
from galai.profile import ShopProfile, Solar, archetype
from galai.rules import violations
from galai.scenarios import TARIFFS
from galai.shop import WINDOWS, Day, from_profile
from galai.tariff import load, net_meter

MSEDCL = TARIFFS["msedcl"]
WIN = WINDOWS["day_07_23"]


def pv_profile(kwp, arrangement="btm_zero_export", site="kolhapur"):
    return replace(archetype(), solar=Solar(kwp=kwp, arrangement=arrangement, site=site))


# ---------------------------------------------------------------- profiles
def test_kolhapur_profile_matches_the_research():
    """PVGIS-ERA5 2005-2023, 10 degrees south, 14% loss: about 1,432 kWh/kWp a year, 89.5% in 09-17."""
    p = solar.load_profile("kolhapur")
    assert p["kwh_per_kwp_year"] == pytest.approx(1432, abs=10)
    day = sum(sum(p["months"][str(m)]["mean"][36:68]) for m in range(1, 13))
    assert 100 * day / sum(sum(p["months"][str(m)]["mean"]) for m in range(1, 13)) == pytest.approx(89.5, abs=1.0)
    for m in range(1, 13):
        mo = p["months"][str(m)]
        assert sum(mo["mean"]) * 0.25 == pytest.approx(mo["kwh_per_kwp_day"], rel=1e-3)
        assert all(a <= b + 1e-9 for a, b in zip(mo["p10"], mo["mean"]))
    assert p["source"].startswith("https://re.jrc.ec.europa.eu/api/v5_3/seriescalc")


def test_utc_hours_land_on_ist_quarter_hours():
    """An hour stamped 06:30 UTC (06:00-07:00 UTC) is 11:30-12:30 IST: slots 46-49."""
    rows = []
    for d in range(1, 3):
        for h in range(24):
            rows.append({"time": f"202301{d:02d}:{h:02d}30", "P": 1000.0 if h == 6 else 0.0})
    series = {"outputs": {"hourly": rows}, "inputs": {
        "location": {"latitude": 16.7, "longitude": 74.2}, "meteo_data": {"radiation_db": "PVGIS-ERA5"},
        "pv_module": {"system_loss": 14.0, "technology": "c-Si"},
        "mounting_system": {"fixed": {"slope": {"value": 10}, "azimuth": {"value": 0}}}}}
    prof = solar.derive_profiles(series, "test")
    jan = prof["months"]["1"]["mean"]
    assert [i for i, v in enumerate(jan) if v > 0] == [46, 47, 48, 49] and jan[46] == pytest.approx(1.0)


# ---------------------------------------------------------------- flows and pricing
def test_no_pv_is_exactly_as_before():
    shop = from_profile(archetype())
    b2 = as_moulds_come(shop, WIN)
    a = score(b2, shop, WIN, MSEDCL, month=11)
    assert a.grid_kwh == a.kwh and a.pv_kwh == 0 and a.site_load_kw == a.load_kw
    assert "solar" not in archetype().to_dict()
    p = pv_profile(500).to_dict()
    assert ShopProfile.from_dict(p).solar == Solar(kwp=500)


@pytest.mark.parametrize("arrangement", ["btm_zero_export", "net_metering"])
def test_pv_lowers_grid_kwh_and_co2_not_total_kwh(arrangement):
    shop0, shop = from_profile(archetype()), from_profile(pv_profile(1000, arrangement))
    b2 = as_moulds_come(shop0, WIN)
    a, b = score(b2, shop0, WIN, MSEDCL, month=11), score(b2, shop, WIN, MSEDCL, month=11)
    assert b.kwh == pytest.approx(a.kwh)                                  # Challenge 4's SEC: unchanged
    assert b.grid_kwh == pytest.approx(a.kwh - b.self_kwh)
    assert b.co2_flat == pytest.approx(b.grid_kwh * params.CEA["weighted_avg_tco2_mwh"])               # grid import x CEA; own solar is zero
    assert b.self_kwh + b.export_kwh + b.curtailed_kwh == pytest.approx(b.pv_kwh)
    if arrangement == "net_metering":
        assert b.curtailed_kwh == 0 and b.export_kwh > 0 and b.gsc_rs == pytest.approx(1.42 * b.pv_kwh)
    else:
        assert b.export_kwh == 0 and b.curtailed_kwh > 0 and b.gsc_rs == 0
    assert b.peak_kva <= a.peak_kva + 1e-9


def test_settlement_reads_the_tariffs_net_metering_block():
    """Net metering is settled by tariff.net_meter on the tariff's own block (slot moves: C75 para 18.21);
    the grid support charge is the tariff's financial year's (C75 Table 9), the payout and the banking
    charge before GSC come from the same block."""
    assert solar.nm_rules(MSEDCL) == {"gsc_rs_kwh": 1.42, "surplus_rs_kwh": 2.82, "banking_pct": 7.5}
    assert solar.nm_rules(load("msedcl/ht-ia/2025-07-01"))["gsc_rs_kwh"] == 1.40
    with pytest.raises(ValueError):
        solar.nm_rules(TARIFFS["tnerc"])
    # peak (D) credit: own zone first, then the dearest allowed zone (ASSUMPTION), solar hours last
    r = net_meter(MSEDCL, 11, {"A": 4, "B": 0, "C": 10, "D": 3}, {"D": 20})
    assert r["applied"][0] == ("D", "D", 3) and [d for _s, d, _u in r["applied"]][-1] == "C"
    assert r["credit_out"] == {"D": 3}


# ---------------------------------------------------------------- the planner
def test_zero_export_objective_is_the_evaluators():
    shop = from_profile(pv_profile(500))
    p = solve(shop, WIN, MSEDCL, month=11, time_limit=120)
    assert p.proven_optimal
    terms = {"demand": "year", "targets": [(None, 15)], "objective": "cost", "month": 11}
    assert objective_value(p.schedule, shop, WIN, MSEDCL, Day(), terms) == pytest.approx(p.objective, rel=1e-6)
    assert violations(p.schedule, shop, WIN) == []


def test_the_plan_melts_into_own_solar_where_the_tariff_does_not():
    """TNERC's cheap hours are at night; with 1,500 kWp behind the meter the plan moves melting into
    the sun: more PV used, less curtailed, a cheaper day than the plan made without PV."""
    t = TARIFFS["tnerc"]
    plain = solve(from_profile(archetype()), WIN, t, month=1, time_limit=300)
    shop = from_profile(pv_profile(1500, site="coimbatore"))
    aware = solve(shop, WIN, t, month=1, time_limit=300, day=Day(pv="p10"))
    assert aware.proven_optimal
    a, b = score(plain.schedule, shop, WIN, t, month=1), score(aware.schedule, shop, WIN, t, month=1)
    assert b.self_kwh > a.self_kwh and b.curtailed_kwh < a.curtailed_kwh and b.cost < a.cost


def test_plan_day_with_pv_serves_the_per_slot_split():
    prof = pv_profile(1000)
    p = plan_day(prof, "msedcl/ht-ia/2026-04-01", "2026-11-11", time_limit=120, why=False)
    pv = p["numbers"]["pv"]
    assert pv["planned_on"] == "p10" and pv["priced_on"] == "mean" and len(pv["pv_kw"]) == 96
    for s in range(96):
        assert pv["self_kw"][s] + pv["export_kw"][s] + pv["curtailed_kw"][s] == pytest.approx(pv["pv_kw"][s])
        assert p["numbers"]["load_kw"][s] == pytest.approx(pv["site_load_kw"][s] - pv["self_kw"][s], abs=1e-6)
    assert p["vs_usual"]["saving_rs"] >= -1e-6


# ---------------------------------------------------------------- the year and the investment
def test_a_year_with_pv():
    """The year's case: grid kWh/t and tCO2/t fall, total kWh/t stays, days off are counted."""
    shop = from_profile(archetype())
    sched = {m: solve(shop, WIN, MSEDCL, month=m, time_limit=120).schedule for m in (1,)}
    sched = {m: sched[1] for m in range(1, 13)}
    a = solar.year_case(archetype(), MSEDCL, sched)
    b = solar.year_case(pv_profile(500), MSEDCL, sched)
    assert b["kwh_t"] == pytest.approx(a["kwh_t"]) and b["grid_kwh_t"] < a["grid_kwh_t"]
    assert b["tco2_t"] == pytest.approx(b["grid_kwh_t"] * params.CEA["weighted_avg_tco2_mwh"] / 1e3)
    assert b["pv_mwh"] == pytest.approx(500 * solar.load_profile("kolhapur")["kwh_per_kwp_year"] / 1e3, rel=0.01)
    assert b["curtailed_mwh"] > 0                       # Sundays: the archetype draws no standby, so PV is lost
    assert b["annual_rs"] < a["annual_rs"]


def test_investment_arithmetic():
    r = solar.invest(500, 54e5, capex_rs_kwp=40000, om_rs_kwp=600, degradation_pct_yr=0.0, discount=0.0, life=25)
    assert r["capex_lakh"] == 200 and r["om_lakh_yr"] == 3 and r["payback_yr"] == pytest.approx(200 / 51)
    assert r["npv_lakh"] == pytest.approx(25 * 51 - 200)
    assert solar.invest(500, 2e5)["payback_yr"] is None              # saving below O&M: never pays back


def test_roof_caps_rooftop_size():
    """10 m2 per kWp (MNRE Phase-II guidelines para 1.2) over the usable roof; never above the contract demand."""
    p = archetype()
    assert solar.roof_kwp(p) == pytest.approx(solar.ROOF_M2_PER_TPA * p.good_t_month * 12 / 10)
    assert solar.roof_kwp(replace(p, solar=Solar(kwp=100, roof_m2=50000))) == p.contract_demand_kva


def test_attribution_adds_up_and_credits_the_sun():
    """Rooftop PV on today's usual day is the ECM (the sun's share); Galai's increment on top splits into its
    usual scheduling and melting into own solar, and the parts add up to the whole."""
    st = solar.study("msedcl", "kolhapur", sizes=(250,), arrangements=("btm_zero_export",))
    u = st["base"]["usual"]["annual_rs"]
    assert st["recommended_kwp"]["btm_zero_export"] <= solar.roof_kwp(archetype()) + 0.5
    for r in st["rows"]:
        a = r["attribution_lakh"]
        assert a["rooftop_pv"] + a["galai_increment"] == pytest.approx((u - r["pv_aware"]["annual_rs"]) / 1e5)
        assert a["galai_scheduling"] + a["galai_melts_into_sun"] == pytest.approx(a["galai_increment"])
        assert r["invest"]["saving_lakh_yr1"] == pytest.approx(a["rooftop_pv"])

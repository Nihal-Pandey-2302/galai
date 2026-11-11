"""Contract demand as a cap with headroom (params.CD_HEADROOM_PCT): plans keep the load below
CD x (1 - h) unless that would cost a heat; the contract demand itself is never crossed; the
usual day is built as shops run it."""

import pytest

from galai import fleet, params
from galai.baselines import as_moulds_come
from galai.milp import solve
from galai.planning import plan_day
from galai.profile import archetype
from galai.rules import cd_limit_kva, over_cap_kva, violations
from galai.scenarios import TARIFFS
from galai.shop import WINDOWS, Day, Heat, from_profile

MSEDCL = TARIFFS["msedcl"]
TID = "msedcl/ht-ia/2026-04-01"
W = WINDOWS["day_07_23"]


def test_cap_is_the_contract_demand_less_its_headroom():
    shop = from_profile(archetype())
    assert shop.cd_headroom_pct == params.CD_HEADROOM_PCT == 2.6
    assert shop.cd_cap_kva == pytest.approx(1650 * 0.974)
    assert from_profile(archetype(cd_headroom_pct=0)).cd_cap_kva == 1650
    assert "cd_headroom_pct" not in archetype().to_dict()


def test_agra_plans_keep_the_headroom_with_every_heat():
    """Agra: both crucibles at full power with the base load is 1,625 kVA, above its 1,607 kVA cap;
    its day plan keeps the cap and every heat."""
    u = fleet.unit("agra_night")
    p = plan_day(u["profile"], u["tariff_id"], "2026-11-11", time_limit=120, why=False)
    assert p["cd"] == {"contract_demand_kva": 1650, "headroom_pct": 2.6, "cap_kva": pytest.approx(1607.1),
                       "over_cap_kva": 0.0, "reason": None}
    assert p["shortfall"] == 0
    assert max(p["numbers"]["load_kw"]) / 0.95 <= 1607.1 + 1e-6


def test_heats_come_before_the_headroom_never_before_the_contract_demand():
    """24 heats in 16 h (72 slots at full power in 64) need both crucibles at full power together: the plan melts them all, rises
    above the cap (reason cd_headroom) and stays within the contract demand."""
    prof = archetype(good_castings_tpa=2880 * 24 / 15)
    shop = from_profile(prof)
    p = solve(shop, W, MSEDCL, month=11, time_limit=120)
    assert len(p.schedule) == 24
    over = over_cap_kva(p.schedule, shop, W)
    assert 0 < over <= shop.contract_demand_kva - shop.cd_cap_kva + 1e-6
    assert violations(p.schedule, shop, W) == []
    assert [v.code for v in violations(p.schedule, shop, W, cd_cap=True)][:1] == ["cd_headroom"]
    # without headroom the same shop plans the same heats under the contract demand
    q = solve(from_profile(archetype(good_castings_tpa=2880 * 24 / 15, cd_headroom_pct=0)), W, MSEDCL, month=11,
              time_limit=120)
    assert len(q.schedule) == 24


def test_plan_reports_cd_headroom_where_one_furnace_already_fills_it():
    """One supply on changeover: CD 900 kVA, base plus one furnace 882 kVA, cap 877: the plan keeps
    every heat and says so."""
    p = plan_day(archetype(supply="changeover", supply_kw=None), TID, "2026-11-11", time_limit=120, why=False)
    assert p["shortfall"] == 0 and p["cd"]["reason"] == "cd_headroom"
    assert 0 < p["cd"]["over_cap_kva"] <= 900 - 877 + 1


def test_a_replan_is_never_made_infeasible_by_what_is_already_running():
    """Both crucibles started at 10:00: their load is above the cap until they tap; the re-plan
    takes that as given (cd_limit_kva) and plans the rest."""
    shop = from_profile(archetype())
    t = 40
    day = Day(fixed=(Heat(0, t, 0, 0), Heat(1, t, 0, 0)), now=t + 1)
    lim = cd_limit_kva(shop, W, day)
    assert lim[t + 1] > shop.cd_cap_kva and lim[t + 8] == pytest.approx(shop.cd_cap_kva)
    p = solve(shop, W, MSEDCL, month=11, day=day, time_limit=120)
    assert len(p.schedule) == shop.heats and over_cap_kva(p.schedule, shop, W, day) == pytest.approx(0, abs=1e-6)


def test_the_usual_day_is_built_without_headroom():
    a = as_moulds_come(from_profile(archetype()), W)
    b = as_moulds_come(from_profile(archetype(cd_headroom_pct=0)), W)
    assert a == b

"""The v1 archetype's plans must respect the v1 shop floor (one furnace draws at a time), and beat the baseline."""

import pytest

from galai.baselines import as_moulds_come
from galai.evaluate import score
from galai.milp import solve
from galai.scenarios import TARIFFS
from galai.shop import WINDOWS, shifted_window, v1_shop
from galai.tariff import SLOTS

SHOP = v1_shop()


@pytest.fixture(scope="module", params=[("I1", WINDOWS["day_07_23"]), ("I2", shifted_window(-1))])
def plan(request):
    _code, win = request.param
    return win, solve(SHOP, win, TARIFFS["msedcl"])


def test_throughput_preserved(plan):
    _win, p = plan
    assert len(p.schedule) == SHOP.heats


def test_one_furnace_draws_at_a_time(plan):
    _win, p = plan
    drawing = [0] * SLOTS
    for _f, s, *_ in p.schedule:
        for k in range(SHOP.power_slots):
            drawing[(s + k) % SLOTS] += 1
    assert max(drawing) == 1
    assert score(p.schedule, SHOP, _win, TARIFFS["msedcl"]).peak_kva <= SHOP.contract_demand_kva


def test_furnace_cycles_do_not_overlap(plan):
    _win, p = plan
    for f in range(SHOP.n_furnaces):
        starts = sorted(s for g, s, *_ in p.schedule if g == f)
        assert all(b - a >= SHOP.cycle_slots for a, b in zip(starts, starts[1:]))


def test_heats_balanced_across_furnaces(plan):
    _win, p = plan
    counts = [sum(1 for g, *_ in p.schedule if g == f) for f in range(SHOP.n_furnaces)]
    assert max(counts) - min(counts) <= 1


def test_taps_inside_shift(plan):
    win, p = plan
    a, b = win[0]
    for _f, s, *_ in p.schedule:
        assert a <= s and s + SHOP.power_slots <= b


def test_scheduler_beats_baseline():
    win = WINDOWS["day_07_23"]
    b2 = score(as_moulds_come(SHOP, win, legacy=True), SHOP, win, TARIFFS["msedcl"])   # the v1 record
    i1 = score(solve(SHOP, win, TARIFFS["msedcl"]).schedule, SHOP, win, TARIFFS["msedcl"])
    saving = 100 * (1 - i1.cost / b2.cost)
    assert 5 < saving < 14.5          # between the rigid line and the unconstrained naive rule

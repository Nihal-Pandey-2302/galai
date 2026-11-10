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


# ---------------------------------------------------------------- the thread rule (row 3b, row 4 finding 1)
def test_every_solve_runs_on_one_thread():
    from galai.milp import THREADS, highs
    assert THREADS == 1 and highs().threads == 1
    with pytest.raises(ValueError, match="one thread"):
        highs(threads=4)
    with pytest.raises(ValueError, match="one thread"):
        solve(SHOP, WINDOWS["day_07_23"], TARIFFS["msedcl"], threads=2)


def test_no_solver_is_built_outside_milp_highs():
    """Every HiGHS in the package comes from milp.highs (or milp's own _HiGHS)."""
    from pathlib import Path

    import galai
    for f in Path(galai.__file__).parent.rglob("*.py"):
        if f.name == "milp.py":
            continue
        text = f.read_text()
        assert "pulp.HiGHS(" not in text and "HiGHS_CMD" not in text and "threads=" not in text, f.name


def test_a_multithread_solve_breaks_later_solves_until_reset():
    """The trap the rule guards against, in a fresh process (it would poison
    this one): after one HiGHS solve on default threads, a one-thread solve
    stops with no plan; milp.reset_highs_threads() recovers."""
    import subprocess
    import sys
    code = """
import pulp
from galai.milp import NoPlanInTime, reset_highs_threads, solve
from galai.scenarios import TARIFFS
from galai.shop import WINDOWS, v1_shop
m = pulp.LpProblem("x", pulp.LpMinimize); x = pulp.LpVariable("x", 0, 1, cat="Binary"); m += x; m += x >= 0
m.solve(pulp.HiGHS(msg=False))
try:
    solve(v1_shop(), WINDOWS["day_07_23"], TARIFFS["msedcl"], time_limit=20); print("solved")
except NoPlanInTime:
    print("no plan")
reset_highs_threads()
print("after reset", solve(v1_shop(), WINDOWS["day_07_23"], TARIFFS["msedcl"], time_limit=20).proven_optimal)
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120).stdout.split("\n")
    assert out[0] == "no plan", out             # HiGHS 1.15's behaviour; if this changes, the rule is still kept
    assert out[1] == "after reset True"

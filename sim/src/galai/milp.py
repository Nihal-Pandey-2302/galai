"""The heat scheduler: a mixed integer program at 15-minute resolution.

Decision: which furnace starts a heat in which slot. Constraints are the
shop floor's, not the optimiser's:

  - heat count is fixed (throughput is preserved)
  - only one furnace draws power in any slot (contract demand)
  - a furnace holds one heat at a time (cycle = draw + tap/recharge)
  - every heat taps into a ready mould, inside the moulding shift
  - the moulding line runs at most `mould_cap_factor` x its uniform rate
  - a finished mould waits at most `mould_buffer_slots` before it is poured
  - a heat on a furnace idle >= 2 h pays the cold-start lining re-heat
  - (default) the two furnaces of the tandem pair take half the heats each

The objective is energy cost (Rs) or CO2 (kg) for the day. The schedule is
then scored by evaluate.score, so the solver never reports its own numbers.
"""

from dataclasses import dataclass

import pulp

from .evaluate import hourly_ci
from .shop import Shop, window_slots
from .tariff import SLOT_H, SLOTS, bills_kvah, price_vector


@dataclass
class Plan:
    schedule: list[tuple[int, int]]       # (furnace, start_slot)
    moulds: list[float]                   # moulds finished per slot, window order
    status: str
    objective: float


def solve(shop: Shop, window, tariff: dict, objective: str = "cost",
          energy_charge: float | None = None, time_limit: float = 60, threads: int = 1) -> Plan:
    if len(window) != 1:
        raise ValueError("scheduler handles one contiguous shift window")
    slots = window_slots(window)          # shift slots in time order
    n = len(slots)
    P, C = shop.power_slots, shop.cycle_slots
    F = range(shop.n_furnaces)

    if objective == "cost":
        price = price_vector(tariff, energy_charge)
        w = [p / shop.pf for p in price] if bills_kvah(tariff) else price
    elif objective == "co2":
        w = hourly_ci()
    else:
        raise ValueError(objective)

    # A heat taps when its power draw ends (i + P); it must tap by shift end.
    starts = [i for i in range(n) if i + P <= n]

    def draw_cost(i, kwh_per_slot):
        return sum(w[(slots[0] + i + k) % SLOTS] * kwh_per_slot for k in range(P))

    m = pulp.LpProblem("galai_heats", pulp.LpMinimize)
    x = {(f, i): pulp.LpVariable(f"x_{f}_{i}", cat="Binary") for f in F for i in starts}
    cold = {(f, i): pulp.LpVariable(f"c_{f}_{i}", lowBound=0, upBound=1) for f in F for i in starts}
    rate = shop.heats / n                 # uniform moulding rate, moulds per slot
    mould = [pulp.LpVariable(f"m_{i}", lowBound=shop.mould_min_factor * rate,
                             upBound=shop.mould_cap_factor * rate) for i in range(n)]

    heat_kwh_slot = shop.heat_kw * SLOT_H
    cold_kwh_slot = shop.cold_start_kwh / P
    m += pulp.lpSum(draw_cost(i, heat_kwh_slot) * x[f, i] + draw_cost(i, cold_kwh_slot) * cold[f, i]
                    for f in F for i in starts)

    m += pulp.lpSum(x.values()) == shop.heats
    if shop.balance_furnaces:
        lo, hi = shop.heats // shop.n_furnaces, -(-shop.heats // shop.n_furnaces)
        for f in F:
            m += pulp.lpSum(x[f, i] for i in starts) >= lo
            m += pulp.lpSum(x[f, i] for i in starts) <= hi

    # The furnaces are identical: furnace 0 takes the day's first heat, which
    # halves the search without excluding any schedule.
    if shop.n_furnaces > 1:
        for i in starts:
            m += x[1, i] <= pulp.lpSum(x[0, j] for j in starts if j < i)

    # One furnace drawing at a time, and one heat per furnace per cycle.
    for t in range(n):
        m += pulp.lpSum(x[f, i] for f in F for i in starts if i <= t < i + P) <= 1
        for f in F:
            m += pulp.lpSum(x[f, i] for i in starts if i <= t < i + C) <= 1

    # Cold start: a heat is warm only if the same furnace started a heat whose
    # cycle ended less than cold_gap_slots earlier. The first heat of the
    # shift is always cold (the furnace sat idle overnight).
    gap = shop.cold_gap_slots
    for f in F:
        for i in starts:
            prev = [j for j in starts if i - C - gap < j <= i - C]
            m += cold[f, i] >= x[f, i] - pulp.lpSum(x[f, j] for j in prev)

    # Moulds: a heat started at i taps at i + P and needs a mould finished by
    # then; a mould finished at t must be poured by t + buffer.
    m += pulp.lpSum(mould) == shop.heats
    buf = shop.mould_buffer_slots
    for t in range(n + 1):
        poured = pulp.lpSum(x[f, i] for f in F for i in starts if i + P <= t)
        m += poured <= pulp.lpSum(mould[: t])
        if t - buf >= 0:
            m += poured >= pulp.lpSum(mould[: t - buf])

    m.solve(pulp.HiGHS(msg=False, timeLimit=time_limit, threads=threads))
    status = pulp.LpStatus[m.status]
    if status != "Optimal":
        raise RuntimeError(f"scheduler: {status}")

    schedule = sorted(((f, (slots[0] + i) % SLOTS) for (f, i), v in x.items() if v.value() > 0.5),
                      key=lambda fs: (fs[1], fs[0]))
    return Plan(schedule=schedule, moulds=[v.value() for v in mould], status=status,
                objective=pulp.value(m.objective))

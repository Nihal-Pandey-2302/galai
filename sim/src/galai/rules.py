"""Check a schedule against the shop floor, from the schedule alone.

The MILP builds these rules into its rows; this is a second, independent
reading of them, so a plan is never trusted because the solver made it.
"Why this time" uses it to say whether a heat could move, and the tests run it
on every plan.

Each violation is a short code (for the UI to translate) with the heat and
slot it concerns:

    past             a new heat (or its lining re-heat) starts before `now`
    outside_shift    a heat re-heats, melts, waits or taps outside one shift
    hold             metal waits longer than the grade allows
    furnace_busy     two heats on one furnace overlap (draw, wait, tap, recharge)
    furnace_down     a heat uses a furnace while it is down
    power_cut        a heat draws during a power cut
    supply           a changeover supply feeds two crucibles, or a shared supply is over its kW
    contract_demand  load above the contract demand
    moulds           no pace of the moulding line has moulds ready for every tap, fresh
                     (poured within the buffer) and within the floor space

Slots are on the plan's timeline (shop.Day): clock slots from midnight before
the first shift, past 96 after the next midnight.
"""

from dataclasses import dataclass

from .evaluate import cold_starts, load_kw
from .shop import Day, Heat, Shop, as_heat, window_slots
from .tariff import SLOTS

TOL = 1e-6


@dataclass(frozen=True)
class Violation:
    code: str
    heat: Heat | None = None
    slot: int | None = None


def on_timeline(h: Heat, window) -> Heat:
    """The heat with its start on the window's timeline (>= the first shift's start)."""
    s = h.start % SLOTS
    return h._replace(start=s + SLOTS if s < window[0][0] else s)


def span(h: Heat, shop: Shop, cold: bool) -> tuple[int, int, int, int]:
    """(first busy slot, draw start, tap instant, furnace free again) on the timeline."""
    k = shop.kind(h)
    first = h.start - (k.cold_extra if cold else 0)
    tap = h.start + k.power_slots + h.hold
    return first, h.start, tap, tap + k.recharge_slots


def heat_load(h: Heat, shop: Shop, cold: bool) -> dict[int, float]:
    """Slot -> kW for one heat: lining re-heat if cold, draw, holding."""
    k = shop.kind(h)
    out = {}
    if cold:
        for i, v in enumerate(k.cold_pre_kw):
            out[h.start - k.cold_extra + i] = v
    for i, v in enumerate(k.kw_slots):
        out[h.start + i] = v
    for i in range(h.hold):
        out[h.start + k.power_slots + i] = k.hold_kw
    return out


def violations(schedule, shop: Shop, window, day: Day | None = None, first_only: bool = False) -> list[Violation]:
    """Every rule the schedule breaks. Heats in day.fixed (already started) are
    taken as they ran: they are not checked against shifts, now or downtime."""
    day = day or Day()
    window = sorted(tuple(w) for w in window)
    o = window[0][0]
    heats = [on_timeline(as_heat(h), window) for h in schedule]
    fixed = {on_timeline(as_heat(h), window) for h in day.fixed}
    cold = {on_timeline(h, window) for h in cold_starts(heats, shop)}
    out: list[Violation] = []

    def bad(code, h=None, t=None):
        out.append(Violation(code, h, t))
        return first_only

    # ---- per heat: shift, now, hold, downtime, power cut
    for h in heats:
        if h in fixed:
            continue
        k = shop.kind(h)
        first, _s, tap, _free = span(h, shop, h in cold)
        if day.now is not None and first < day.now and bad("past", h, first):
            return out
        if not any(a <= first and tap <= b for a, b in window) and bad("outside_shift", h, first):
            return out
        if not 0 <= h.hold <= k.max_hold and bad("hold", h, h.start):
            return out
        busy = range(first, tap + k.recharge_slots)
        down = day.off(h.furnace)
        if any(t in down for t in busy) and bad("furnace_down", h, next(t for t in busy if t in down)):
            return out
        drawing = heat_load(h, shop, h in cold)
        if any(t in day.no_power for t in drawing) and bad("power_cut", h, min(t for t in drawing if t in day.no_power)):
            return out

    # ---- furnaces: one heat at a time, lining re-heat and recharge included
    for f in range(shop.n_furnaces):
        mine = sorted((span(h, shop, h in cold), h) for h in heats if h.furnace == f)
        for (a, _ha), (b, hb) in zip(mine, mine[1:]):
            if b[0] < a[3] and bad("furnace_busy", hb, b[0]):
                return out

    # ---- supplies and contract demand
    for s, (kind, cap) in enumerate(shop.supplies):
        use: dict[int, list] = {}
        kw: dict[int, float] = {}
        for h in heats:
            if shop.supply_of[h.furnace] != s:
                continue
            for t, v in heat_load(h, shop, h in cold).items():
                use.setdefault(t, []).append(h)
                kw[t] = kw.get(t, 0.0) + v
        for t in sorted(use):
            if t < (day.now or 0):
                continue
            if kind == "changeover" and len(use[t]) > 1 and bad("supply", use[t][-1], t):
                return out
            if kind == "shared" and kw[t] > cap + TOL and bad("supply", use[t][-1], t):
                return out
    kva = [v / shop.pf for v in load_kw(heats, shop, window, day=day)]
    for t in range(SLOTS):
        if kva[t] > shop.contract_demand_kva + TOL:
            slot = t if t >= o % SLOTS else t + SLOTS
            if day.now is not None and slot < day.now:
                continue
            if bad("contract_demand", None, slot):
                return out

    # ---- moulds
    t_bad = mould_infeasible(heats, shop, window, day)
    if t_bad is not None:
        bad("moulds", None, o + t_bad)
    return out


def mould_bounds(shop: Shop, window, day: Day) -> list[tuple[float, float]]:
    """(least, most) tonnes of moulds the line can finish in each slot of the window's span."""
    o, L = window[0][0], window[-1][1] - window[0][0]
    in_shift = [any(a - o <= t < b - o for a, b in window) for t in range(L)]
    n = len(window_slots(window))
    nominal_t = sum(shop.kinds[f][g].t for f, g in shop.heat_list)
    rate = shop.mould_rate_t_slot if shop.mould_rate_t_slot is not None else nominal_t / n
    stopped = {s - o for s in day.mould_off | day.no_power}
    out = []
    for t in range(L):
        hi = shop.mould_cap_factor * rate if in_shift[t] and t not in stopped else 0.0
        lo = min(hi, shop.mould_min_factor * rate) if in_shift[t] else 0.0
        out.append((lo, hi))
    return out


def mould_infeasible(heats, shop: Shop, window, day: Day | None = None) -> int | None:
    """First slot (from the window's start) where no pace of the moulding line
    fits the taps, or None if one does. The same rows as the MILP: moulds
    finished before t cover what is poured by t, a mould finished before t - buf
    is poured by t, at most max_waiting_t wait, and every mould made is poured.
    Before `now` moulds are not tracked. The reachable "moulds finished by t" is
    an interval, so one forward pass decides it."""
    day = day or Day()
    o, L = window[0][0], window[-1][1] - window[0][0]
    now = 0 if day.now is None else min(max(day.now - o, 0), L)
    poured = [0.0] * (L + 1)
    for h in heats:
        k = shop.kind(h)
        tap = min(h.start + k.power_slots + h.hold - o, L)
        for t in range(max(tap, 0), L + 1):
            poured[t] += k.t
    total = poured[L]
    buf, floor = shop.mould_buffer_slots, shop.mould_max_waiting_t
    bounds = mould_bounds(shop, window, day)

    def box(t):
        lo, hi = 0.0, total
        if t >= now:
            lo = poured[t]
            if floor is not None:
                hi = min(hi, poured[t] + floor)
            if t + buf <= L:
                hi = min(hi, poured[t + buf])
        return lo, hi

    lo, hi = 0.0, 0.0
    for t in range(L + 1):
        if t > 0:
            lo, hi = lo + bounds[t - 1][0], hi + bounds[t - 1][1]
        blo, bhi = box(t)
        lo, hi = max(lo, blo), min(hi, bhi)
        if lo > hi + TOL:
            return t
    if not lo - TOL <= total <= hi + TOL:
        return L
    return None

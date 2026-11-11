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
    cd_headroom      load above the contract demand less its headroom (plans only: cd_cap=True)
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


def cd_limit_kva(shop: Shop, window, day: Day | None = None, headroom: bool = True) -> list[float]:
    """Per slot of the day, the most kVA a plan should draw: the contract demand less its headroom
    (shop.cd_cap_kva; headroom=False: the contract demand itself), or what the heats already running
    (day.fixed) and a heat cut short draw there with the base load, if more: a re-plan cannot undo
    what is already on."""
    cap = shop.cd_cap_kva if headroom else shop.contract_demand_kva
    day = day or Day()
    if not day.fixed and not day.lost_kw:
        return [cap] * SLOTS
    kw = load_kw([on_timeline(as_heat(h), window) for h in day.fixed], shop, window, day=day)
    return [max(cap, v / shop.pf) for v in kw]


def over_cap_kva(schedule, shop: Shop, window, day: Day | None = None) -> float:
    """kVA by which a plan's load rises above the contract demand less its headroom (cd_limit_kva)
    from now on; 0 when it keeps the headroom."""
    day = day or Day()
    lim = cd_limit_kva(shop, window, day)
    kw = load_kw([on_timeline(as_heat(h), window) for h in schedule], shop, window, day=day)
    o = sorted(tuple(w) for w in window)[0][0]
    future = lambda t: day.now is None or (t if t >= o % SLOTS else t + SLOTS) >= day.now
    return max([kw[t] / shop.pf - lim[t] for t in range(SLOTS) if future(t)] + [0.0])


def violations(schedule, shop: Shop, window, day: Day | None = None, first_only: bool = False,
               cd_cap: bool = False) -> list[Violation]:
    """Every rule the schedule breaks. Heats in day.fixed (already started) are
    taken as they ran: they are not checked against shifts, now or downtime.
    cd_cap: also hold the load to the contract demand less its headroom
    (shop.cd_cap_kva, code cd_headroom), as every plan Galai hands out must;
    the usual day is built without it."""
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
        ends = [(a, b + (day.overtime_slots if b == window[-1][1] else 0)) for a, b in window]
        if not any(a <= first and tap <= b for a, b in ends) and bad("outside_shift", h, first):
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
    lim = cd_limit_kva(shop, window, day) if cd_cap else None
    for t in range(SLOTS):
        over_cd = kva[t] > shop.contract_demand_kva + TOL
        if over_cd or (cd_cap and kva[t] > lim[t] + TOL):
            slot = t if t >= o % SLOTS else t + SLOTS
            if day.now is not None and slot < day.now:
                continue
            if bad("contract_demand" if over_cd else "cd_headroom", None, slot):
                return out

    # ---- moulds
    t_bad = mould_infeasible(heats, shop, window, day)
    if t_bad is not None:
        bad("moulds", None, o + t_bad)
    return out


def mould_span(window, day: Day | None = None) -> tuple[int, list[bool]]:
    """Slots of the moulding line's day from the window's start, and whether the line may run in each:
    the shifts, and in a re-plan that may run into overtime (day.overtime_slots) the overtime after
    the last shift too, so a stop delays the day's later pours rather than losing them (the shop
    simulator's rule without a re-plan, row 5's ASSUMPTION)."""
    window = sorted(tuple(w) for w in window)
    o, L = window[0][0], window[-1][1] - window[0][0]
    ot = (day.overtime_slots if day is not None else 0) or 0
    return L + ot, [any(a - o <= t < b - o for a, b in window) or t >= L for t in range(L + ot)]


def mould_bounds(shop: Shop, window, day: Day) -> list[tuple[float, float]]:
    """(least, most) tonnes of moulds the line can finish in each slot of its day (mould_span)."""
    o, L = window[0][0], window[-1][1] - window[0][0]
    Lm, in_line = mould_span(window, day)
    in_shift = [t < L and any(a - o <= t < b - o for a, b in window) for t in range(Lm)]
    n = len(window_slots(window))
    nominal_t = sum(shop.kinds[f][g].t for f, g in shop.heat_list)
    rate = shop.mould_rate_t_slot if shop.mould_rate_t_slot is not None else nominal_t / n
    stopped = {s - o for s in day.mould_off | day.no_power}
    out = []
    for t in range(Lm):
        hi = shop.mould_cap_factor * rate if in_line[t] and t not in stopped else 0.0
        lo = min(hi, shop.mould_min_factor * rate) if in_shift[t] else 0.0
        out.append((lo, hi))
    return out


def moulds_waiting(shop: Shop, window, day: Day) -> float:
    """Tonnes of finished moulds on the floor at `now` when re-planning:
    day.moulds_ready if the supervisor gave it, else the started heats that
    have not tapped (their moulds were made before now)."""
    if day.moulds_ready is not None:
        return max(0.0, float(day.moulds_ready))
    o = window[0][0]
    now = day.now if day.now is not None else o
    out = 0.0
    for h in day.fixed:
        h = on_timeline(as_heat(h), window)
        k = shop.kind(h)
        if h.start + k.power_slots + h.hold >= now:
            out += k.t
    return out


def _mould_pass(heats, shop: Shop, window, day: Day | None):
    """The moulding line's rows, as one forward pass over "moulds finished by t".

    A plan's day (day.now None): moulds finished before t cover what is poured
    by t, a mould finished before t - buf is poured by t, at most
    max_waiting_t wait, and every mould made is poured.

    A re-plan (day.now set): the past is not re-made. At now, R tonnes of
    moulds wait (moulds_waiting). Those of the heats still melting are kept
    for them until they tap; the rest count as finished at now (ASSUMPTION:
    their real age is not known, so the wait limit runs from now) and must be
    poured within the wait, or are scrapped. From now on the same rows hold
    for the taps still to come, with the floor cap raised to R if more than
    the cap already waits.

    The reachable "moulds finished by t" is an interval, so one pass decides
    it. Returns (first bad slot or None, the intervals, the slot bounds,
    poured, start slot, end interval)."""
    day = day or Day()
    o, L = window[0][0], window[-1][1] - window[0][0]
    state = day.now is not None
    now = 0 if not state else min(max(day.now - o, 0), L)
    L = mould_span(window, day)[0]              # the line's day: overtime after the last shift in a re-plan
    R = moulds_waiting(shop, window, day) if state else 0.0
    poured = [0.0] * (L + 1)
    melting = [0.0] * (L + 2)          # tonnes of heats started before now not yet tapped by t
    fixed = {on_timeline(as_heat(h), window) for h in day.fixed}
    for h in heats:
        k = shop.kind(h)
        tap = min(h.start + k.power_slots + h.hold - o, L)
        if state and tap < now:
            continue                                  # poured before now: history
        for t in range(max(tap, 0), L + 1):
            poured[t] += k.t
        if state and h in fixed:
            for t in range(now, tap):
                melting[t] += k.t
    total = poured[L]
    keep = sum(shop.kind(h).t for h in heats if state and h in fixed
               and min(h.start + shop.kind(h).power_slots + h.hold - o, L) >= now)
    buf, floor = shop.mould_buffer_slots, shop.mould_max_waiting_t
    if floor is not None and state:
        floor = max(floor, R)
    bounds = mould_bounds(shop, window, day)

    def box(t):
        lo, hi = 0.0, total
        if t >= now:
            lo = poured[t]
            if floor is not None:
                hi = min(hi, poured[t] + floor)
            if t + buf <= L:
                hi = min(hi, poured[t + buf] + melting[t + buf])
        return lo, hi

    first = now if state else 0
    ivs: list[tuple[float, float]] = [(0.0, 0.0)] * (L + 1)
    lo, hi = (min(R, keep), R) if state else (0.0, 0.0)
    for t in range(first, L + 1):
        if t > first:
            lo, hi = lo + bounds[t - 1][0], hi + bounds[t - 1][1]
        blo, bhi = box(t)
        lo, hi = max(lo, blo), min(hi, bhi)
        ivs[t] = (lo, hi)
        if lo > hi + TOL:
            return t, ivs, bounds, poured, first, None
    end = (max(lo, total), min(hi, total))
    if end[0] > end[1] + TOL:
        return L, ivs, bounds, poured, first, None
    return None, ivs, bounds, poured, first, end


def mould_infeasible(heats, shop: Shop, window, day: Day | None = None) -> int | None:
    """First slot (from the window's start) where no pace of the moulding line
    fits the taps, or None if one does. Same rows as the MILP (_mould_pass)."""
    return _mould_pass(heats, shop, window, day)[0]


def mould_schedule(heats, shop: Shop, window, day: Day | None = None) -> list[float] | None:
    """A pace of the moulding line that fits the taps: tonnes of moulds
    finished in each slot from the window's start (none before now when
    re-planning), or None if no pace does. Walks the forward intervals back
    from the end, near the line's even pace."""
    bad, ivs, bounds, _poured, first, end = _mould_pass(heats, shop, window, day)
    if bad is not None:
        return None
    L = len(bounds)
    out = [0.0] * L
    m = end[0]
    for t in range(L, first, -1):
        blo, bhi = bounds[t - 1]
        lo, hi = max(ivs[t - 1][0], m - bhi), min(ivs[t - 1][1], m - blo)
        prev = min(max(m - (blo + bhi) / 2, lo), hi)
        out[t - 1] = m - prev
        m = prev
    return out

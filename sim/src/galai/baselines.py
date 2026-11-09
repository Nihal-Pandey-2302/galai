"""Rule-based schedules: what the shop does today, and the naive rule.

B1  legacy night pattern, tuned for the pre-2025 tariff
B2  two-shift day, melt as moulds come (the baseline every saving is against)
R1  naive rule: melt back-to-back from 09:00, ignores the moulding line

Both walk the shop's heat list (furnaces in turn, grades by tonnes left).
"""

from .shop import Heat, Shop
from .tariff import SLOTS


def as_moulds_come(shop: Shop, window, legacy: bool = False) -> list[Heat]:
    """Heats spaced evenly through the moulding window, furnaces in turn,
    starting once the first heat's lining re-heat fits inside the shift; each
    heat then moved to the first slot at or after its even slot where every
    shop-floor rule the scheduler obeys still holds (rules.violations): moulds
    ready and fresh, supply and contract demand, without lifting the peak. So
    every saving is measured against a day the shop can run.

    The window can be split (12-20h + 22-06h); heats are spread over its
    joined length, and the last heat finishes at the window's end.

    legacy=True gives the even spacing alone (rows 1-2 and the v1 regression
    fixture), which can break those rules: its first heat re-heats its lining
    before the shift opens, and on fast furnaces taps before the line has made
    its moulds.
    """
    if legacy:
        return _even(shop, window)
    # The first heat of the day is cold: start the spacing once its lining
    # re-heat fits inside the shift, so the heats stay evenly spaced.
    f0, g0 = shop.heat_list[0]
    return _comply(shop, window, _even(shop, window, lead=shop.kinds[f0][g0].cold_extra))


def _comply(shop: Shop, window, even: list[Heat]) -> list[Heat]:
    """Each heat at the first slot, at or after its even slot, where every rule
    holds. A move never lifts the peak above the even spacing's own (which
    would raise the baseline's demand charge and flatter every saving), unless
    no slot avoids it."""
    from .evaluate import load_kw
    from .rules import on_timeline, violations
    window = sorted(tuple(w) for w in window)
    end = window[-1][1]
    peak = max(load_kw(even, shop, window)) + 1e-6
    out: list[Heat] = []
    for h in (on_timeline(h, window) for h in even):
        others = [f for f in range(shop.n_furnaces) if f != h.furnace and shop.kinds[f][h.grade] is not None]
        # at or after its even slot; failing that, anywhere after the previous heat's start
        prev = out[-1].start if out else window[0][0]
        slots = list(range(h.start, end)) + list(range(prev, h.start))
        tries = [h._replace(furnace=f, start=t) for t in slots for f in [h.furnace] + others]
        ok = lambda c: not violations(out + [c], shop, window, first_only=True)
        placed = (next((c for c in tries if max(load_kw(out + [c], shop, window)) <= peak and ok(c)), None)
                  or next((c for c in tries if ok(c)), None))
        if placed is None:
            raise RuntimeError(f"baseline: no rule-compliant slot for heat {len(out) + 1} at or after {h.start}")
        out.append(placed)
    return [h._replace(start=h.start % SLOTS) for h in out]


def _even(shop: Shop, window, lead: int = 0) -> list[Heat]:
    """Evenly spaced from `lead` slots into the window to the last heat ending at its end."""
    segments = [(a, b) for a, b in window]
    length = sum(b - a for a, b in segments)
    heats = shop.heat_list
    f_last, g_last = heats[-1]
    span = length - shop.kinds[f_last][g_last].cycle_slots
    out = []
    for k, (f, g) in enumerate(heats):
        v = lead + round(k * (span - lead) / (len(heats) - 1)) if len(heats) > 1 else lead
        for a, b in segments:
            if v < b - a:
                out.append(Heat(f, (a + v) % SLOTS, g))
                break
            v -= b - a
    return out


def back_to_back(shop: Shop, start_slot: int) -> list[Heat]:
    """The naive rule's block: each heat starts as soon as its furnace is free
    (tapped and recharged) and, on a changeover supply, as soon as the supply
    stops drawing. Two crucibles on a shared supply melt side by side."""
    furnace_free = [start_slot] * shop.n_furnaces
    supply_free = [start_slot] * len(shop.supplies)
    out = []
    for f, g in shop.heat_list:
        k = shop.kinds[f][g]
        s = shop.supply_of[f]
        changeover = shop.supplies[s][0] == "changeover"
        t = max(furnace_free[f], supply_free[s] if changeover else start_slot)
        out.append(Heat(f, t % SLOTS, g))
        furnace_free[f] = t + k.cycle_slots
        if changeover:
            supply_free[s] = t + k.power_slots
    return out


def block_slots(shop: Shop) -> int:
    """Slots from the block's first draw to its last tap."""
    heats = back_to_back(shop, 0)
    return max(h.start + shop.kind(h).power_slots for h in heats)

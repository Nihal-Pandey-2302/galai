"""Rule-based schedules: what the shop does today, and the naive rule.

B1  legacy night pattern, tuned for the pre-2025 tariff
B2  two-shift day, melt as moulds come (the baseline every saving is against)
R1  naive rule: melt back-to-back from 09:00, ignores the moulding line

Both walk the shop's heat list (furnaces in turn, grades by tonnes left).
"""

from .shop import Heat, Shop
from .tariff import SLOTS


def as_moulds_come(shop: Shop, window) -> list[Heat]:
    """Heats spaced evenly through the moulding window, furnaces in turn.

    The window can be split (12-20h + 22-06h); heats are spread over its
    joined length, and the last heat finishes at the window's end.
    """
    segments = [(a, b) for a, b in window]
    length = sum(b - a for a, b in segments)
    heats = shop.heat_list
    f_last, g_last = heats[-1]
    span = length - shop.kinds[f_last][g_last].cycle_slots
    out = []
    for k, (f, g) in enumerate(heats):
        v = round(k * span / (len(heats) - 1)) if len(heats) > 1 else 0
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

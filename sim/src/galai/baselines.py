"""Rule-based schedules: what the shop does today, and the naive rule.

B1  legacy night pattern, tuned for the pre-2025 tariff
B2  two-shift day, melt as moulds come (the baseline every saving is against)
R1  naive rule: melt back-to-back from 09:00, ignores the moulding line
"""

from .shop import Shop
from .tariff import SLOTS


def as_moulds_come(shop: Shop, window) -> list[tuple[int, int]]:
    """Heats spaced evenly through the moulding window, alternating furnaces.

    The window can be split (12-20h + 22-06h); heats are spread over its
    joined length, and the last heat finishes at the window's end.
    """
    segments = [(a, b) for a, b in window]
    length = sum(b - a for a, b in segments)
    span = length - shop.cycle_slots
    out = []
    for k in range(shop.heats):
        v = round(k * span / (shop.heats - 1))
        for a, b in segments:
            if v < b - a:
                out.append((k % shop.n_furnaces, (a + v) % SLOTS))
                break
            v -= b - a
    return out


def back_to_back(shop: Shop, start_slot: int) -> list[tuple[int, int]]:
    """Furnaces alternate, each heat starting as the previous one stops drawing."""
    return [(k % shop.n_furnaces, (start_slot + k * shop.power_slots) % SLOTS) for k in range(shop.heats)]

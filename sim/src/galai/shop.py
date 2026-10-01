"""The foundry archetype, derived from params.FOUNDRY.

Everything the scheduler and the evaluator need about the shop floor:
heats per day, furnace draw, base load during the moulding shift, and the
effect of the retrofit (ECM) package.
"""

import math
from dataclasses import dataclass, replace

from . import params
from .tariff import SLOT_H, SLOTS


def hhmm_to_slot(s: str) -> int:
    h, m = s.split(":")
    return (int(h) * 60 + int(m)) // 15


@dataclass(frozen=True)
class Shop:
    good_t_day: float
    heats: int
    heat_kwh: float           # energy drawn per heat, after any ECM
    power_slots: int          # slots of furnace draw per heat
    cycle_slots: int          # slots the furnace is occupied per heat
    base_kw: float            # moulding, sand plant, compressors etc. over the standard shift
    shift_slots: int          # length of the standard moulding shift
    n_furnaces: int
    cold_start_kwh: float
    cold_gap_slots: int       # idle slots after which a furnace restart is cold
    pf: float
    contract_demand_kva: float
    operating_days: int
    mould_buffer_slots: int
    mould_cap_factor: float
    mould_min_factor: float = 0.0  # floor on moulding pace; 0 lets the line pause (params.py documents only the cap)
    balance_furnaces: bool = True  # tandem pair: each furnace takes half the heats (lining wear, crew routine)
    ecm_capex_lakh: float = 0.0

    @property
    def heat_kw(self) -> float:
        return self.heat_kwh / (self.power_slots * SLOT_H)


# Windows are lists of (start_slot, end_slot) with end exclusive; an end past
# 96 wraps into the next morning (night shift 22:00-06:00 is (88, 120)).
WINDOWS = {
    "day_07_23": [(28, 92)],
    "day_06_22": [(24, 88)],
    "legacy_night": [(48, 80), (88, 120)],   # 12-20h and 22-06h
}


def window_slots(window) -> list[int]:
    return [s % SLOTS for a, b in window for s in range(a, b)]


def shifted_window(hours: int, base=(28, 92)) -> list[tuple[int, int]]:
    """The standard 16 h shift moved by whole hours (negative = earlier)."""
    return [(base[0] + 4 * hours, base[1] + 4 * hours)]


def base_kw_in(shop: Shop, window) -> float:
    """Base load spread over the window so its daily energy stays constant."""
    return shop.base_kw * shop.shift_slots / len(window_slots(window))


def build_shop(f: dict | None = None, ecm: bool | tuple[str, ...] = False) -> Shop:
    """ecm=True applies the whole package; a tuple of names applies just those measures."""
    f = dict(params.FOUNDRY if f is None else f)
    good_t_day = f["good_castings_tpa"] / f["operating_days"]
    heats = math.ceil(round(f["sec_melt_kwh_t"] * good_t_day / f["heat_kwh"], 6))
    shift_h = (hhmm_to_slot(f["moulding_shift"][1]) - hhmm_to_slot(f["moulding_shift"][0])) * SLOT_H
    base_kw = (f["sec_total_kwh_t"] - f["sec_melt_kwh_t"]) * good_t_day / shift_h
    heat_kwh = f["heat_kwh"]
    capex = 0.0
    if ecm:
        for name, lakh, eff in params.ECM:
            if ecm is not True and name not in ecm:
                continue
            heat_kwh *= eff.get("melt_sec_factor", 1.0)
            base_kw *= eff.get("base_factor", 1.0)
            capex += lakh
    return Shop(
        good_t_day=good_t_day,
        heats=heats,
        heat_kwh=heat_kwh,
        power_slots=f["heat_power_slots"],
        cycle_slots=f["heat_cycle_slots"],
        base_kw=base_kw,
        shift_slots=int(shift_h * 4),
        n_furnaces=f["n_furnaces"],
        cold_start_kwh=f["cold_start_kwh"],
        cold_gap_slots=8,
        pf=f["pf_baseline"],
        contract_demand_kva=f["contract_demand_kva"],
        operating_days=f["operating_days"],
        mould_buffer_slots=int(f["mould_buffer_h"] * 4),
        mould_cap_factor=f["mould_cap_factor"],
        ecm_capex_lakh=capex,
    )


def with_overrides(shop: Shop, **kw) -> Shop:
    return replace(shop, **kw)

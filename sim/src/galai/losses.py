"""Operational loss causes, minute by minute: the hidden truth for the per-heat analytics (P10).

The shop simulator (simulator.py) works in 15-minute slots and knows nothing of why
a heat takes the energy it takes. This module runs a day's heats furnace by furnace
at one-minute resolution, with six causes that make a heat use more than its
nominal energy, each a hidden per-unit rate drawn once per unit from the ranges
below (seeded, never tuned to the analytics):

  cause         what happens on the floor                         energy, source
  cold_start    lining re-heat when the furnace sat idle           +20% of the warm heat at part power
                                                                   [TERI14; params.cold_start_frac]
  holding       metal waits for moulds or spectro beyond the plan  holding kW x extra minutes
                                                                   [BEE_MAP p.136 Fig 59, p.42; IFC13 p.8;
                                                                   params.holding_frac]
  part_power    power left on at part load while charging          dE = 0.27 x E0 x (extra minutes / T0)
                                                                   [BEE_MAP p.136, p.93 "metal charging
                                                                   time"; elasticity DERIVED from p.137]
  slow_charge   loose borings: the bath couples poorly, the whole  +9.8% energy, drawn at 79% of rated (+39%
                melt draws below rated                              time) [BEE_MAP p.137 case: 60:40 vs 95:5,
                                                                   723 vs 652 kWh/t, 70 vs 50 min]
  overshoot     tapped hotter than the grade needs                 0.5 kWh/t per degree C [TERI14: >25 kWh/t
                                                                   per 50 C]
  lid_open      top open while the bath is liquid                  radiation kW over the second half of the
                                                                   melt and all holding [BEE_MAP p.108: 5-10%;
                                                                   p.52, p.105: 5%; TERI14: 20-30 kWh/t]

Radiation from an open bath is DERIVED (Stefan-Boltzmann at 1,450 C, emissivity 0.4,
ASSUMPTION) on a bath area scaled from a 1 t crucible's 0.6 m diameter (ASSUMPTION):
about 54 kW for 1 t, about 4-5% of a 600 kWh heat, inside BEE_MAP's 5-10%.

What leaves this module is split in two on purpose: `meter` (per-furnace and site
kW per minute, with meter noise) and `log` (what a supervisor writes: switch-on and
tap times, optionally tap temperature, lid and charge), which are all the analytics
may read; and `truth` (per heat, kWh by cause), which only the validation reads.
"""

import datetime as dt
import math
import random
from dataclasses import asdict, dataclass

from .profile import ShopProfile
from .shop import from_profile, window_of

SIGMA = 5.670e-8                        # W/m2K4
BATH_T_K = 1450 + 273.15                # ASSUMPTION: grey iron bath, 1,450 C
EMISSIVITY = 0.4                        # ASSUMPTION: liquid iron with slag cover, 0.3-0.5
SLOW_LEVEL = (723 / 70) / (652 / 50)    # BEE_MAP p.137: kWh/t per minute, slow over normal = 0.79
SLOW_ENERGY = 723 / 652 - 1             # BEE_MAP p.137: +10.9% per tonne liquid; ~9% "energy saving" on 723
ELASTICITY = 0.27                       # DERIVED from BEE_MAP p.137 (as simulator.Disturbances)
OVERSHOOT_KWH_T_C = 0.5                 # TERI14: >25 kWh/t per 50 C of extra superheat
TAP_SPEC_C = 1450                       # ASSUMPTION: grey iron tapping temperature the shop aims at
METER_NOISE = 0.005                     # ASSUMPTION: 0.5% per minute (class 0.5S meter, CT and ripple)
BASE_SD = 0.05                          # ASSUMPTION: the works' load around its mean, sd 5%
HEAT_SPREAD = 0.03                      # ASSUMPTION: heat-to-heat spread of the base melt energy (charge weight,
                                        # chemistry, scrap mix: BEE_MAP p.93), sd 3%, owed to no cause


def radiation_kw(capacity_t: float) -> float:
    """Radiation from an open bath: DERIVED, sigma * eps * T^4 * area, area scaled as capacity^(2/3)
    from a 0.6 m diameter for 1 t (ASSUMPTION)."""
    area = math.pi * 0.3 ** 2 * capacity_t ** (2 / 3)
    return SIGMA * EMISSIVITY * BATH_T_K ** 4 * area / 1e3


@dataclass(frozen=True)
class Rates:
    """One unit's hidden habits: the share of heats each cause hits, and how hard. Drawn by
    draw_rates() from the ranges in RANGES; nothing here is fitted to the analytics."""
    p_hold: float                 # share of heats that wait beyond the plan
    hold_min: tuple[float, float]  # extra minutes when they do
    p_part: float                 # share of heats charged with power on at part load
    part_min: tuple[float, float]
    part_level: tuple[float, float]
    p_slow: float                 # share of heats on a loose (boring-heavy) charge
    p_over: float                 # share of heats tapped too hot
    over_c: tuple[float, float]   # degrees above the target when they are
    p_lid_open: float             # share of heats with the top open (1.0 for a furnace without a lid)


# ASSUMPTION ranges (the sources give that these happen and what each costs, not how often):
RANGES = {
    "p_hold": (0.2, 0.6), "hold_min": ((5, 10), (15, 30)),
    "p_part": (0.1, 0.5), "part_min": ((4, 8), (10, 16)), "part_level": ((0.35, 0.5), (0.6, 0.75)),
    "p_slow": (0.05, 0.3),
    "p_over": (0.2, 0.6), "over_c": ((10, 20), (35, 60)),
    "p_lid_open": (0.2, 0.7),     # a furnace with a lid; without one every heat is open (BEE_MAP p.40)
}


def draw_rates(seed, unit_key: str) -> Rates:
    rng = random.Random(f"rates|{seed}|{unit_key}")
    u = lambda lo_hi: rng.uniform(*lo_hi)                                   # noqa: E731
    pair = lambda r: (u(r[0]), u(r[1]))                                     # noqa: E731
    R = RANGES
    return Rates(p_hold=u(R["p_hold"]), hold_min=pair(R["hold_min"]), p_part=u(R["p_part"]),
                 part_min=pair(R["part_min"]), part_level=pair(R["part_level"]), p_slow=u(R["p_slow"]),
                 p_over=u(R["p_over"]), over_c=pair(R["over_c"]), p_lid_open=u(R["p_lid_open"]))


CAUSES = ("cold_start", "holding", "part_power", "slow_charge", "overshoot", "lid_open")


def run_day(profile: ShopProfile, date: dt.date, heats: list[dict], rates: Rates, seed, recharge_min: int = 15) -> dict:
    """One day. `heats`: [{"id", "furnace" (index), "grade" (index), "first_min" (planned switch-on,
    minutes from midnight of `date`, may pass 1440), "hold_planned_min"}], in planned order.
    Returns {"meter", "log", "truth"} (see the module docstring)."""
    shop = from_profile(profile)
    window = [tuple(w) for w in window_of(profile.shifts)]
    o = window[0][0] * 15                                    # minutes from midnight
    span = 24 * 60
    nf = shop.n_furnaces
    kw = [[0.0] * span for _ in range(nf)]
    rng = random.Random(f"day|{seed}|{date}")
    free = [None] * nf                                       # minute the furnace is free again
    cold_gap = shop.cold_gap_slots * 15
    log, truth = [], []
    for h in sorted(heats, key=lambda h: (h["first_min"], h["furnace"])):
        f, g = h["furnace"], h["grade"]
        k = shop.kinds[f][g]
        if k is None:
            continue
        fur = profile.furnaces[f]
        P, E_nom, t = max(k.kw_slots), k.kwh, k.t
        E0 = E_nom * (1 + rng.gauss(0, HEAT_SPREAD))           # this heat's base energy: natural spread, no cause
        T0 = E_nom / P * 60
        first = max(h["first_min"], free[f] if free[f] is not None else -10**9)
        cold = free[f] is None or first - free[f] >= cold_gap
        lid_open = (not fur.has_lid) or rng.random() < rates.p_lid_open
        rad = radiation_kw(fur.capacity_t) if lid_open else 0.0
        part = rng.random() < rates.p_part
        slow = rng.random() < rates.p_slow
        over_c = rng.uniform(*rates.over_c) if rng.random() < rates.p_over else 0.0
        extra_hold = rng.uniform(*rates.hold_min) if rng.random() < rates.p_hold else 0.0
        part_min = rng.uniform(*rates.part_min) if part else 0.0
        part_level = rng.uniform(*rates.part_level) if part else 1.0
        level = SLOW_LEVEL if slow else 1.0
        # energy the melt needs, by cause (the lid's melt share depends on the melt minutes: two passes)
        dE = {"part_power": ELASTICITY * E_nom * part_min * (1 - part_level) / T0 if part else 0.0,
              "slow_charge": SLOW_ENERGY * E_nom if slow else 0.0,
              "overshoot": OVERSHOOT_KWH_T_C * over_c * t, "lid_open": 0.0}
        melt_min = T0
        for _ in range(2):
            E = E0 + sum(dE.values())
            melt_min = part_min + max(0.0, E - P * part_level * part_min / 60) / (P * level) * 60
            dE["lid_open"] = rad * (melt_min / 2) / 60
        E = E0 + sum(dE.values())
        # draw it minute by minute
        m = first - o
        start_kw = []
        if cold:
            for v in k.cold_pre_kw:
                start_kw += [v] * 15
        cold_kwh = sum(start_kw) / 60
        melt_kw, got, i = [], 0.0, 0
        while got < E - 1e-9:
            p = P * (part_level if i < part_min else level)
            p = min(p, (E - got) * 60)                       # the last minute draws what is left
            melt_kw.append(p)
            got += p / 60
            i += 1
        hold_min = h["hold_planned_min"] + extra_hold
        hold_kw = k.hold_kw + rad
        n_hold = int(round(hold_min))
        prof = start_kw + melt_kw + [hold_kw] * n_hold
        for j, v in enumerate(prof):
            if 0 <= m + j < span:
                kw[f][m + j] += v
        tap = first + len(prof)
        free[f] = tap + recharge_min
        planned_hold_kwh = k.hold_kw * h["hold_planned_min"] / 60
        causes = {"cold_start": cold_kwh, "holding": k.hold_kw * (n_hold - h["hold_planned_min"]) / 60
                  if n_hold > h["hold_planned_min"] else 0.0,
                  "part_power": dE["part_power"], "slow_charge": dE["slow_charge"], "overshoot": dE["overshoot"],
                  "lid_open": dE["lid_open"] + rad * n_hold / 60}
        total = sum(prof) / 60
        truth.append({"heat_id": h["id"], "furnace": fur.id, "cold": cold, "total_kwh": total,
                      "expected_kwh": E_nom + planned_hold_kwh, "natural_kwh": E0 - E_nom, "causes": causes, "tonnes": t,
                      "melt_min": len(melt_kw), "hold_min": n_hold, "over_c": over_c, "lid_open": lid_open,
                      "slow": slow, "part": part})
        clock = lambda x: (dt.datetime.combine(date, dt.time()) + dt.timedelta(minutes=x)).strftime("%Y-%m-%d %H:%M")  # noqa: E731
        log.append({"heat_id": h["id"], "furnace": fur.id, "grade": profile.grades[g].name, "tonnes": t,
                    "switch_on": clock(first), "tap": clock(tap), "plan_heat_id": h.get("plan_heat_id", h["id"]),
                    "hold_planned_min": h["hold_planned_min"], "status": "tapped",
                    # optional fields a supervisor may write; the validation runs with and without them
                    "tap_temp_c": round(TAP_SPEC_C + over_c + rng.gauss(0, 5)),
                    "lid": "open" if lid_open else "closed",
                    "charge": "loose" if slow else "normal"})
    noise = random.Random(f"meter|{seed}|{date}")
    furnace_kw = [[max(0.0, v * (1 + noise.gauss(0, METER_NOISE))) if v else 0.0 for v in row] for row in kw]
    base = shop.base_kw * shop.shift_slots / sum(b - a for a, b in window)
    in_shift = set()
    for a, b in window:
        in_shift.update(range(a * 15 - o, b * 15 - o))
    # the rest of the works (moulding line, sand plant, compressors cycling): ASSUMPTION, 5% sd around the
    # base load with minute-to-minute persistence (AR(1), 0.9); the site meter sees it, the furnace meters do not
    works, x = [], 0.0
    for i in range(span):
        x = 0.9 * x + noise.gauss(0, BASE_SD * math.sqrt(1 - 0.81))
        lvl = base if i in in_shift else profile.off_shift_kw
        works.append(max(0.0, lvl * (1 + x)))
    site = [sum(furnace_kw[f][i] for f in range(nf)) + works[i] for i in range(span)]
    start = dt.datetime.combine(date, dt.time()) + dt.timedelta(minutes=o)
    return {"meter": {"start": start.isoformat(timespec="minutes"), "interval_min": 1,
                      "furnace_kw": {profile.furnaces[f].id: furnace_kw[f] for f in range(nf)}, "site_kw": site},
            "log": log, "truth": truth, "rates": asdict(rates)}


def usual_heats(profile: ShopProfile) -> list[dict]:
    """The shop's usual day (B2, heats spaced as moulds come) as heats for run_day."""
    from .baselines import as_moulds_come
    from .evaluate import cold_starts
    from .rules import on_timeline
    shop = from_profile(profile)
    window = [tuple(w) for w in window_of(profile.shifts)]
    sched = [on_timeline(h, window) for h in as_moulds_come(shop, window)]
    cold = set(cold_starts(sched, shop))
    out = []
    for i, h in enumerate(sorted(sched, key=lambda h: (h.start, h.furnace))):
        lead = shop.kind(h).cold_extra if h in cold else 0
        out.append({"id": f"U{i + 1}", "furnace": h.furnace, "grade": h.grade, "first_min": (h.start - lead) * 15,
                    "hold_planned_min": h.hold * 15})
    return out


def plan_heats(plan: dict, profile: ShopProfile) -> list[dict]:
    """A planning.plan_day plan's heats for run_day."""
    fi = {f.id: i for i, f in enumerate(profile.furnaces)}
    gi = {g.name: i for i, g in enumerate(profile.grades)}
    return [{"id": h["id"], "furnace": fi[h["furnace"]], "grade": gi[h["grade"]], "first_min": h["first_slot"] * 15,
             "hold_planned_min": h["hold_min"], "plan_heat_id": h["id"]} for h in plan["heats"]]

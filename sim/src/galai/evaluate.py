"""Score a day's heat schedule: energy, bill, CO2, peak demand.

A schedule is a list of (furnace, start_slot). The evaluator is the single
source of truth for every number; baselines and the MILP both go through it.
"""

from dataclasses import dataclass

from . import params
from .shop import Shop, base_kw_in, window_slots
from .tariff import SLOT_H, SLOTS, annual_billing_demand, bills_kvah, demand_rs, kwh_price, lf_incentive_frac, load_factor_pct


# ---------------------------------------------------------------- grid carbon
def hourly_ci() -> list[float]:
    """tCO2/MWh per slot. Shape from Ember fossil/demand anchors, level from CEA.

    The curve is rescaled so its demand-weighted mean equals the CEA weighted
    average, so only the shape is assumed.
    """
    anchors = params.HOURLY_ANCHORS
    hours = sorted(anchors)

    def interp(t, idx):
        for a, b in zip(hours, hours[1:]):
            if a <= t <= b:
                return anchors[a][idx] + (anchors[b][idx] - anchors[a][idx]) * (t - a) / (b - a)
        raise ValueError(t)

    ts = [i * SLOT_H for i in range(SLOTS)]
    demand = [interp(t, 0) for t in ts]
    raw = [interp(t, 1) / d for t, d in zip(ts, demand)]
    mean = sum(r * d for r, d in zip(raw, demand)) / sum(demand)
    avg = params.CEA["weighted_avg_tco2_mwh"]
    return [avg * r / mean for r in raw]


FLAT_CI = params.CEA["weighted_avg_tco2_mwh"]


# ---------------------------------------------------------------- schedule -> load
def cold_starts(schedule, shop: Shop) -> list[tuple[int, int]]:
    """Heats that start on a furnace idle for >= cold_gap_slots (day wraps)."""
    by_f: dict[int, list[int]] = {}
    for f, s in schedule:
        by_f.setdefault(f, []).append(s % SLOTS)
    cold = []
    for f, starts in by_f.items():
        starts.sort()
        for j, s in enumerate(starts):
            prev_end = starts[j - 1] + shop.cycle_slots - (SLOTS if j == 0 else 0)
            if s - prev_end >= shop.cold_gap_slots:
                cold.append((f, s))
    return cold


def energy_profile(schedule, shop: Shop, window) -> list[float]:
    """kWh drawn in each slot. Cold-start lining re-heat is spread over the heat's power slots."""
    kwh = [0.0] * SLOTS
    base = base_kw_in(shop, window)
    for s in window_slots(window):
        kwh[s] += base * SLOT_H
    for _f, s in schedule:
        for k in range(shop.power_slots):
            kwh[(s + k) % SLOTS] += shop.heat_kw * SLOT_H
    for _f, s in cold_starts(schedule, shop):
        for k in range(shop.power_slots):
            kwh[(s + k) % SLOTS] += shop.cold_start_kwh / shop.power_slots
    return kwh


# ---------------------------------------------------------------- scoring
@dataclass
class Score:
    cost: float               # Rs/day: every per-unit bill line and its duty; demand charges are in annualise
    kwh: float
    co2: float                # kg/day, hourly grid factor
    co2_flat: float           # kg/day, CEA flat factor
    peak_kva: float
    cold_starts: int
    cost_t: float
    kwh_t: float
    co2_t: float
    co2_flat_t: float
    load_kw: list[float]


def score(schedule, shop: Shop, window, tariff: dict, energy_charge: float | None = None) -> Score:
    kwh = energy_profile(schedule, shop, window)
    price = kwh_price(tariff, shop.pf, energy_charge)
    cost = sum(k * p for k, p in zip(kwh, price))
    ci = hourly_ci()
    co2 = sum(k * c for k, c in zip(kwh, ci))
    total = sum(kwh)
    co2_flat = total * FLAT_CI
    # demand is metered on the 15-min average excluding the cold-start top-up
    load_kw = [0.0] * SLOTS
    base = base_kw_in(shop, window)
    for s in window_slots(window):
        load_kw[s] += base
    for _f, s in schedule:
        for k in range(shop.power_slots):
            load_kw[(s + k) % SLOTS] += shop.heat_kw
    peak_kva = max(load_kw) / shop.pf
    t = shop.good_t_day
    return Score(
        cost=cost, kwh=total, co2=co2, co2_flat=co2_flat, peak_kva=peak_kva,
        cold_starts=len(cold_starts(schedule, shop)),
        cost_t=cost / t, kwh_t=total / t, co2_t=co2 / t, co2_flat_t=co2_flat / t,
        load_kw=load_kw,
    )


def annualise(sc: Score, shop: Shop, tariff: dict) -> dict:
    """A year of identical days: energy lines over operating days, demand from the tariff's billing-demand rule."""
    monthly_kva = annual_billing_demand(tariff, sc.load_kw, shop.pf, shop.contract_demand_kva)
    duty = 1 + tariff["duty"]["pct"] / 100 * ("demand" in tariff["duty"]["base"])
    demand_rs_month = sum(demand_rs(tariff, kva) for kva in monthly_kva) / 12 * duty
    energy_lakh = sc.cost * shop.operating_days / 1e5
    demand_lakh = demand_rs_month * 12 / 1e5
    # Load-factor incentive on energy charges (MSEDCL), assuming prompt payment;
    # it pays only above 75% LF, far above a two-shift foundry's.
    units_month = sc.kwh * (1 / shop.pf if bills_kvah(tariff) else 1) * shop.operating_days / 12
    lf = load_factor_pct(units_month, shop.contract_demand_kva, 8760 / 12)
    lf_lakh = lf_incentive_frac(tariff, lf) * units_month * tariff["energy_charge"] * 12 / 1e5
    return {
        "load_factor_pct": lf,
        "lf_incentive_lakh": lf_lakh,
        "billing_demand_kva": sum(monthly_kva) / 12,
        "demand_rs_month": demand_rs_month,
        "annual_energy_cost_lakh": energy_lakh,
        "annual_demand_cost_lakh": demand_lakh,
        "annual_cost_lakh": energy_lakh + demand_lakh - lf_lakh,
        "annual_mwh": sc.kwh * shop.operating_days / 1e3,
        "annual_tco2": sc.co2 * shop.operating_days / 1e3,
        "annual_tco2_flat": sc.co2_flat * shop.operating_days / 1e3,
    }

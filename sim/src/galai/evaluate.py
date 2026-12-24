"""Score a day's heat schedule: energy, bill, CO2, peak demand.

A schedule is a list of (furnace, start_slot). The evaluator is the single
source of truth for every number; baselines and the MILP both go through it.
"""

from dataclasses import dataclass

from . import params
from .shop import Day, Heat, Shop, as_heat, base_kw_in, window_slots
from .tariff import (SLOT_H, SLOTS, annual_billing_demand, bills_kvah, demand_rs, excess_demand_rs, kwh_price, lf_incentive_frac,
                     load_factor_pct, zones)


# ---------------------------------------------------------------- grid carbon
def hourly_ci(shape: dict | None = None) -> list[float]:
    """tCO2/MWh per slot. Shape from Ember fossil/demand anchors, level from CEA.

    The curve is rescaled so its demand-weighted mean equals the CEA weighted
    average, so only the shape is assumed. shape: one of co2_shapes.json's
    shapes (hourly g/kWh and demand MW at hh:00), swept by co2_hourly.py; the
    day wraps, so 24:00 is 00:00. None: the Ember anchors, the default.
    """
    if shape is not None:
        hs = list(shape["hours"]) + [24]
        ci = list(shape["g_per_kwh"]) + [shape["g_per_kwh"][0]]
        dm = list(shape["demand_mw"]) + [shape["demand_mw"][0]]

        def at(t, ys):
            for (a, b), (ya, yb) in zip(zip(hs, hs[1:]), zip(ys, ys[1:])):
                if a <= t <= b:
                    return ya + (yb - ya) * (t - a) / (b - a)
            raise ValueError(t)
        ts = [i * SLOT_H for i in range(SLOTS)]
        demand, raw = [at(t, dm) for t in ts], [at(t, ci) for t in ts]
        mean = sum(r * w for r, w in zip(raw, demand)) / sum(demand)
        return [params.CEA["weighted_avg_tco2_mwh"] * r / mean for r in raw]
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
# One rule, shared with the MILP: a heat is cold when its furnace has been idle
# for cold_gap_slots since the previous heat's end (start + draw + wait +
# recharge). A cold heat first re-heats the lining (cold_pre_kw, in the slots
# just before its start), then melts, waits and taps like any other.
def cold_starts(schedule, shop: Shop) -> list[Heat]:
    """Heats that start on a furnace idle for >= cold_gap_slots (the day repeats)."""
    by_f: dict[int, list[Heat]] = {}
    for h in map(as_heat, schedule):
        by_f.setdefault(h.furnace, []).append(h)
    cold = []
    for hs in by_f.values():
        hs.sort(key=lambda h: h.start)
        for j, h in enumerate(hs):
            p = hs[j - 1]
            k = shop.kind(p)
            prev_end = p.start + k.power_slots + p.hold + k.recharge_slots - (SLOTS if j == 0 else 0)
            if h.start - prev_end >= shop.cold_gap_slots:
                cold.append(h)
    return cold


def overtime_slots(schedule, shop: Shop, window, day: Day | None) -> list[int]:
    """Clock slots after the last shift's end that the base load runs in because
    a heat taps there (day.overtime_slots, re-plans only): up to the last tap."""
    if not day or not day.overtime_slots:
        return []
    o, end = min(a for a, _b in window), max(b for _a, b in window)
    last = end
    for h in map(as_heat, schedule):
        s = h.start % SLOTS
        s = s + SLOTS if s < o else s
        last = max(last, s + shop.kind(h).power_slots + h.hold)
    return [t % SLOTS for t in range(end, min(last, end + day.overtime_slots))]


def _base_slots(window, day: Day | None, extra=()) -> list[int]:
    """Clock slots the base load runs in: the shift (and any overtime used), less any power cut."""
    cut = {s % SLOTS for s in day.no_power} if day else set()
    return [s for s in list(window_slots(window)) + list(extra) if s not in cut]


def _off_shift_slots(window, day: Day | None, extra=()) -> list[int]:
    """Clock slots outside the shift and any overtime (standby load), less any power cut."""
    cut = {s % SLOTS for s in day.no_power} if day else set()
    inside = set(window_slots(window)) | set(extra)
    return [s for s in range(SLOTS) if s not in inside and s not in cut]


def load_kw(schedule, shop: Shop, window, cold=None, day: Day | None = None) -> list[float]:
    """Average kW in each slot: base load, furnace draw and holding, and what a
    heat cut short drew (day.lost_kw). Demand is metered on this; the flat (v1)
    cold-start top-up is left out."""
    cold = set(cold_starts(schedule, shop) if cold is None else cold)
    kw = [0.0] * SLOTS
    base = base_kw_in(shop, window)
    ot = overtime_slots(schedule, shop, window, day)
    for s in _base_slots(window, day, ot):
        kw[s] += base
    if shop.off_shift_kw:
        for s in _off_shift_slots(window, day, ot):
            kw[s] += shop.off_shift_kw
    for s, v in (day.lost_kw if day else ()):
        kw[s % SLOTS] += v
    for h in map(as_heat, schedule):
        k = shop.kind(h)
        if h in cold:
            for i, v in enumerate(k.cold_pre_kw):
                kw[(h.start - k.cold_extra + i) % SLOTS] += v
        for i, v in enumerate(k.kw_slots):
            kw[(h.start + i) % SLOTS] += v
        for i in range(h.hold):
            kw[(h.start + k.power_slots + i) % SLOTS] += k.hold_kw
    return kw


def energy_profile(schedule, shop: Shop, window, day: Day | None = None) -> list[float]:
    """kWh drawn in each slot. The flat cold-start re-heat is spread over the heat's draw slots."""
    cold = cold_starts(schedule, shop)
    kwh = [k * SLOT_H for k in load_kw(schedule, shop, window, cold, day)]
    for h in cold:
        p = shop.kind(h).power_slots
        for i in range(p):
            kwh[(h.start + i) % SLOTS] += shop.cold_start_kwh / p
    return kwh


def kwh_breakdown(schedule, shop: Shop, window, day: Day | None = None) -> dict[str, float]:
    """Daily kWh by cause, so scheduling's own kWh effect shows: cold starts and holding
    (and on a disturbed day, "lost": what a heat cut short drew)."""
    ot = overtime_slots(schedule, shop, window, day)
    out = {"melt": 0.0, "cold_start": 0.0, "holding": 0.0,
           "base": base_kw_in(shop, window) * len(_base_slots(window, day, ot)) * SLOT_H}
    if shop.off_shift_kw:
        out["off_shift"] = shop.off_shift_kw * len(_off_shift_slots(window, day, ot)) * SLOT_H
    if day and day.lost_kw:
        out["lost"] = sum(v for _s, v in day.lost_kw) * SLOT_H
    cold = set(cold_starts(schedule, shop))
    for h in map(as_heat, schedule):
        k = shop.kind(h)
        out["melt"] += k.kwh
        out["holding"] += h.hold * k.hold_kw * SLOT_H
        if h in cold:
            out["cold_start"] += sum(k.cold_pre_kw) * SLOT_H + shop.cold_start_kwh
    return out


def extra_kwh(schedule, shop: Shop, window, day: Day | None = None) -> float:
    """A plan's holding plus cold-start kWh: what the energy guard counts (row X13, planning)."""
    b = kwh_breakdown(schedule, shop, window, day)
    return b["holding"] + b["cold_start"]


def energy_cap_kwh(shop: Shop, window) -> float | None:
    """The energy guard's cap (row X13): the usual day's (B2, melt as moulds come) holding plus cold-start
    kWh in this window, for the shop's heats. None if the usual day cannot be made."""
    from .baselines import as_moulds_come
    try:
        usual = as_moulds_come(shop, window)
    except RuntimeError:
        return None
    return extra_kwh(usual, shop, window)


# ---------------------------------------------------------------- scoring
@dataclass
class Score:
    cost: float               # Rs/day: every per-unit bill line and its duty; demand charges are in annualise
    kwh: float
    co2: float                # kg/day, hourly grid factor
    co2_flat: float           # kg/day, CEA flat factor
    peak_kva: float
    cold_starts: int
    hold_slots: int
    kwh_cold_start: float     # extra kWh on cold heats
    kwh_holding: float
    cost_t: float
    kwh_t: float
    co2_t: float
    co2_flat_t: float
    load_kw: list[float]      # kW the grid meter sees per clock slot (the plant's load, less PV it uses)
    # P7 (solar.py). Without PV: grid = total, the rest 0, site_load_kw = load_kw
    grid_kwh: float = 0.0     # drawn from the grid (CO2 and the bill's units come from this)
    pv_kwh: float = 0.0       # generated
    self_kwh: float = 0.0     # generated and used on site
    export_kwh: float = 0.0   # sent to the grid (net metering)
    curtailed_kwh: float = 0.0   # generated but not used (zero export)
    gsc_rs: float = 0.0       # grid support charge on generation (net metering)
    surplus_rs: float = 0.0   # year-end payout for credit left over (net metering)
    site_load_kw: list[float] | None = None   # the plant's own load per slot
    pv_slots: dict | None = None    # per clock slot, kW: pv, self (used on site), export, curtailed


def score(schedule, shop: Shop, window, tariff: dict, energy_charge: float | None = None,
          month: int | None = None, day: Day | None = None) -> Score:
    """A day's numbers. `month` prices it in that month's ToD season (default:
    seasons weighted by months, the year's typical day). `day` adds a power cut
    (no base load) and the draw of a heat cut short. Per tonne is per
    shop.good_t_day."""
    kwh = energy_profile(schedule, shop, window, day)
    total = sum(kwh)
    kw = load_kw(schedule, shop, window, day=day)
    br = kwh_breakdown(schedule, shop, window, day)
    t = shop.good_t_day
    from .solar import day_cost, pv_day
    pv = pv_day(shop, month, day.pv if day else "mean")
    extra = {}
    if pv is None:
        price = kwh_price(tariff, shop.pf, energy_charge, month)
        cost = sum(k * p for k, p in zip(kwh, price))
        grid, grid_kw = kwh, kw
        extra["grid_kwh"] = total
    else:            # P7: the grid sees the load less the PV it uses; CO2 and the bill come from that
        dc = day_cost(shop, tariff, month, kwh, pv, energy_charge)
        cost, grid = dc["cost"], dc["flows"]["import"]
        grid_kw = [max(k - p, 0.0) for k, p in zip(kw, pv)]
        fl = dc["flows"]
        extra = {"grid_kwh": sum(grid), "pv_kwh": sum(fl["generation"]), "self_kwh": sum(fl["self"]),
                 "export_kwh": sum(fl["export"]), "curtailed_kwh": sum(fl["curtailed"]),
                 "gsc_rs": dc["gsc_rs"], "surplus_rs": dc["surplus_rs"],
                 "pv_slots": {k: [v * 4 for v in fl[src]] for k, src in
                              (("pv_kw", "generation"), ("self_kw", "self"), ("export_kw", "export"),
                               ("curtailed_kw", "curtailed"))}}
    ci = hourly_ci()
    co2 = sum(k * c for k, c in zip(grid, ci))
    co2_flat = sum(grid) * FLAT_CI
    peak_kva = max(grid_kw) / shop.pf
    return Score(
        cost=cost, kwh=total, co2=co2, co2_flat=co2_flat, peak_kva=peak_kva,
        cold_starts=len(cold_starts(schedule, shop)),
        hold_slots=sum(as_heat(h).hold for h in schedule),
        kwh_cold_start=br["cold_start"], kwh_holding=br["holding"],
        cost_t=cost / t, kwh_t=total / t, co2_t=co2 / t, co2_flat_t=co2_flat / t,
        load_kw=grid_kw, site_load_kw=kw, **extra,
    )


def annualise(sc: Score, shop: Shop, tariff: dict) -> dict:
    """A year of identical days: energy lines over operating days, demand from the tariff's billing-demand rule."""
    monthly_kva = annual_billing_demand(tariff, sc.load_kw, shop.pf, shop.contract_demand_kva)
    duty = 1 + tariff["duty"]["pct"] / 100 * ("demand" in tariff["duty"]["base"])
    demand_rs_month = sum(demand_rs(tariff, kva) for kva in monthly_kva) / 12 * duty
    # the tariff's charge for demand above contract demand (outside the duty base), any month the peak passes CD
    peak = max(sc.load_kw) / shop.pf
    excess_rs_month = sum(excess_demand_rs(tariff, peak, shop.contract_demand_kva, kva) for kva in monthly_kva) / 12
    energy_lakh = sc.cost * shop.operating_days / 1e5
    demand_lakh = (demand_rs_month + excess_rs_month) * 12 / 1e5
    # Load-factor incentive on energy charges (MSEDCL), assuming prompt payment;
    # it pays only above 75% LF, far above a two-shift foundry's (and not in a month CD is exceeded).
    units_month = sc.kwh * (1 / shop.pf if bills_kvah(tariff) else 1) * shop.operating_days / 12
    lf = load_factor_pct(units_month, shop.contract_demand_kva, 8760 / 12)
    lf_lakh = 0.0 if excess_rs_month else lf_incentive_frac(tariff, lf) * units_month * tariff["energy_charge"] * 12 / 1e5
    return {
        "load_factor_pct": lf,
        "lf_incentive_lakh": lf_lakh,
        "billing_demand_kva": sum(monthly_kva) / 12,
        "demand_rs_month": demand_rs_month,
        "excess_demand_rs_month": excess_rs_month,
        "annual_energy_cost_lakh": energy_lakh,
        "annual_demand_cost_lakh": demand_lakh,
        "annual_cost_lakh": energy_lakh + demand_lakh - lf_lakh,
        "annual_mwh": sc.kwh * shop.operating_days / 1e3,
        "annual_tco2": sc.co2 * shop.operating_days / 1e3,
        "annual_tco2_flat": sc.co2_flat * shop.operating_days / 1e3,
    }


# ---------------------------------------------------------------- the month so far
def counted_md_kva(tariff: dict, kw: list[float], pf: float, month: int | None) -> float:
    """A day's MD (kVA) in the slots the billing demand counts (outside the
    tariff's excluded zones, e.g. MSEDCL zone A), from 96 clock-slot kW."""
    excluded = set(tariff["billing_demand"].get("md_excluded_zones", []))
    z = zones(tariff, month or 1)
    return max((v / pf for v, zz in zip(kw, z) if zz not in excluded), default=0.0)


def demand_floor_kva(tariff: dict, contract_demand_kva: float, history: list[float] = ()) -> float:
    """The least billing demand this month whatever the load: floor % of the
    contract demand, the minimum, and the ratchet on earlier months' basis
    values (oldest first), as tariff.billing_demand applies them."""
    rule = tariff["billing_demand"]
    n = rule.get("ratchet_months", 0)
    ratchet = rule.get("ratchet_pct", 0) / 100 * max(list(history)[-n:], default=0.0) if n else 0.0
    if rule.get("ratchet_cap_cd"):
        ratchet = min(ratchet, contract_demand_kva)
    return max(rule["cd_floor_pct"] / 100 * contract_demand_kva, rule.get("min_kva", 0.0), ratchet)


def month_demand(tariff: dict, kw: list[float], pf: float, month: int | None, threshold_kva: float) -> dict:
    """What a day does to the month's demand charge: its counted MD, the kVA
    above `threshold_kva` (the month's MD so far, cap or floor, whichever is
    highest) and that rise at the monthly demand charge, duty included."""
    md = counted_md_kva(tariff, kw, pf, month)
    rise = max(0.0, md - threshold_kva)
    duty = 1 + tariff["duty"]["pct"] / 100 * ("demand" in tariff["duty"]["base"])
    return {"day_md_kva": md, "threshold_kva": threshold_kva, "rise_kva": rise,
            "rise_rs": (demand_rs(tariff, threshold_kva + rise) - demand_rs(tariff, threshold_kva)) * duty}


# ---------------------------------------------------------------- realised and metered loads
# The shop simulator (row 5) and the meter import price a load that was drawn,
# not planned: 15-minute kW, however it came about. These are the same prices
# and bill lines as above, so a realised day and a planned day compare like
# for like.
def score_load(kw: list[float], pf: float, tariff: dict, good_t: float, month: int | None = None,
               cold_starts: int = 0, hold_slots: int = 0, kwh_cold_start: float = 0.0,
               kwh_holding: float = 0.0, ci: list[float] | None = None) -> Score:
    """A day's numbers from its 96 average-kW slots (clock slots from midnight).
    Same energy pricing, CO2 and per-tonne basis as score(); the counts the
    load cannot show (cold starts, holding) come from the caller."""
    if len(kw) != SLOTS:
        raise ValueError(f"score_load wants {SLOTS} slots, got {len(kw)}")
    kwh = [k * SLOT_H for k in kw]
    price = kwh_price(tariff, pf, None, month)
    cost = sum(k * p for k, p in zip(kwh, price))
    co2 = sum(k * c for k, c in zip(kwh, ci or hourly_ci()))      # ci: another hourly shape (co2_hourly.py)
    total = sum(kwh)
    t = good_t or float("nan")
    return Score(
        cost=cost, kwh=total, co2=co2, co2_flat=total * FLAT_CI, peak_kva=max(kw) / pf,
        cold_starts=cold_starts, hold_slots=hold_slots, kwh_cold_start=kwh_cold_start, kwh_holding=kwh_holding,
        cost_t=cost / t, kwh_t=total / t, co2_t=co2 / t, co2_flat_t=total * FLAT_CI / t, load_kw=list(kw),
    )


def month_bill(tariff: dict, month: str, days_kw: list[list[float]], pf: float, contract_demand_kva: float,
               history: list[float] = (), tonnage: float | None = None, calendar_days: int | None = None,
               operating_days: int | None = None, synthetic: bool = True) -> tuple[dict, float]:
    """A month's bill record (row 4's Bill dict) from the 15-minute kW of each
    day the meter saw (96 slots each, clock slots; days off included, so the
standby load is billed). `month` is "YYYY-MM";
    history holds the earlier months' ratchet basis, oldest first. Returns the
    record and this month's ratchet basis, to append to history.

    Units per zone follow the tariff (kVAh or kWh); MD per zone is the
    highest 15-minute kVA in that zone (ASSUMPTION: the DISCOM's demand
    integration period is taken as one slot)."""
    from .tariff import bill as tariff_bill, billing_demand, zones
    m = int(month[5:7])
    zone = zones(tariff, m)
    kvah_unit = bills_kvah(tariff)
    kwh = sum(sum(d) for d in days_kw) * SLOT_H
    kvah = kwh / pf
    units: dict[str, float] = {}
    md: dict[str, float] = {}
    for d in days_kw:
        for z, k in zip(zone, d):
            units[z] = units.get(z, 0.0) + k * SLOT_H * (1 / pf if kvah_unit else 1.0)
            md[z] = max(md.get(z, 0.0), k / pf)
    rule = tariff["billing_demand"]
    bd, basis = billing_demand(tariff, md, contract_demand_kva, list(history), whole_kva=True)
    n = rule.get("ratchet_months", 0)
    ratchet = rule.get("ratchet_pct", 0) / 100 * max(list(history)[-n:], default=0.0) if n else 0.0
    excluded = set(rule.get("md_excluded_zones", []))
    if calendar_days is None:
        import calendar
        calendar_days = calendar.monthrange(int(month[:4]), m)[1]
    charges = tariff_bill(tariff, m, units, kwh, bd, contract_demand_kva=contract_demand_kva,
                          hours=24 * calendar_days, md_kva=max(md.values(), default=0.0))
    rec = {
        "month": month, "tariff_id": tariff.get("id"), "billing_unit": "kVAh" if kvah_unit else "kWh",
        "kwh": kwh, "kvah": kvah, "rkvah_lag": (kvah ** 2 - kwh ** 2) ** 0.5, "rkvah_lead": 0.0,
        "zone_units": units, "zone_md_kva": md, "md_kva": max(md.values(), default=0.0),
        "billing_demand_kva": bd,
        "billing_demand_inputs": {
            "md_counted_kva": max((v for z, v in md.items() if z not in excluded), default=0.0),
            "ratchet_kva": min(ratchet, contract_demand_kva) if rule.get("ratchet_cap_cd") else ratchet,
            "cd_floor_kva": rule["cd_floor_pct"] / 100 * contract_demand_kva},
        "contract_demand_kva": contract_demand_kva, "pf": pf, "charges": charges,
        "tonnage": tonnage, "operating_days": len(days_kw) if operating_days is None else operating_days, "days": calendar_days, "synthetic": synthetic,
    }
    return rec, basis

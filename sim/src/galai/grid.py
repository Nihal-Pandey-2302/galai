"""Value to the grid of the load a plan moves between times of day (P13).

The cluster view says how much melting load Galai's plans take out of the
evening; this module prices that move for the distribution company and says
what it is not. Inputs are the usual day's and the plan's load per 15-min slot
(views.unit_shift), so every figure here is a model output on synthetic units.

    unit_value(usual_kw, plan_kw, good_t_day, operating_days, prices="msedcl")
    cluster_value(units, ind_lo, ind_hi, prices="msedcl")

Prices: the exchange price by time of day stands in for the distribution
company's marginal purchase cost (PROXY, an ASSUMPTION). Two published price
sets are carried as the two ends, and an hour a set does not price is swept
between that set's lowest and highest price (UNPRICED). Every parameter
carries its key in params.SOURCES; ASSUMPTION marks the rest.
"""

from __future__ import annotations

SLOTS_PER_H = 4
EVENING = (17.0, 24.0)   # MSEDCL zone D and MERC's peak hours (MERC_M p.561 para 7.13.50); the band the plans empty

# Rs/kWh by clock hour [start_h, end_h); None = not published for that span
PRICE_SETS = {
    "msedcl": {
        "mcp": {
            "rs_kwh": [[0, 6, 3.71], [6, 9, None], [9, 17, 2.84], [17, 24, 6.36]],
            # code + params: the web builds the label from a locale key; label stays as the source line
            "code": "exchange_mcp_by_time", "params": {"from_fy": "FY2023-24", "to": "Feb 2025"},
            "label": "power exchange clearing price by time of day, FY2023-24 and FY2024-25 to Feb 2025, "
                     "MERC's own analysis (exchange and market segment not named)",
            "source": "MERC_M p.563 para 7.13.56; quoted again in MERC_F p.75 para 18.9",
        },
        "allowed": {
            "rs_kwh": [[0, 17, 4.50], [17, 24, 5.50]],
            "code": "merc_allowed_short_term", "params": {"peak_rs_kwh": 5.50, "other_rs_kwh": 4.50},
            "label": "short-term exchange purchase rates MERC allowed in MSEDCL's power purchase cost: "
                     "Rs 5.50/kWh mostly in the evening peak, Rs 4.50/kWh in other hours (two-year price trend)",
            "source": "MERC_M p.398 para 5.9.44; evening peak = 17:00-24:00, the peak hours MERC set "
                      "(MERC_M p.561 para 7.13.50; ASSUMPTION that the allowed evening rate covers all of them)",
        },
    },
}
PROXY = {
    "text": "ASSUMPTION: the exchange price stands in for MSEDCL's marginal power purchase cost. MSEDCL publishes "
            "no purchase cost by hour, argues the exchange price cannot serve as the reference for a licensee on "
            "long-term contracts (MERC_F p.75 para 18.9), and exchange buying is a small share of what it buys "
            "(exchange_share_fy27). Both price sets are carried as the two ends.",
    "exchange_mu_fy27": 1_751, "total_mu_fy27": 180_111,
    "source": "MERC_M p.405 Table 259 (approved FY2026-27 purchase)",
}
UNPRICED = ("ASSUMPTION: an hour a price set does not price (06:00-09:00 in the exchange set) lies between that "
            "set's lowest and highest price; both ends are carried.")
HEADLINE_SET = "allowed"   # the conservative end leads; the exchange-price set is shown beside it
CAPACITY = ("No sourced figure for the cluster's connected or evening load was found (the 2012 cluster energy "
            "figure, SAM_KOL p.19, is internally inconsistent), so the MW is scaled per tonne and not capped by a "
            "capacity source. Bounded only by the usual day's own load in the window, scaled the same way.")
LOSSES = ("At the meter. Grossing up for transmission and distribution losses (MERC_DFR p.50-51) would raise it; "
          "the loss figures are not taken, so it is not applied.")
# MSLDC: upward reserve margins low or negligible in time blocks 75-81 of the day
RESERVE_WINDOW = {"start_h": 18.5, "end_h": 20.25,
                  "source": "MSLDC_AR PDF p.105-106, p.113 (CY2025): unscheduled upward reserve margins low or "
                            "negligible in time blocks 75-81, 18:30-20:15; ramp-up constraints mostly in evening "
                            "peak blocks (PDF p.136)"}
STATE_PEAK = {"mw": 30_307, "date": "2025-04-24", "time": "15:45",
              "source": "MSLDC_AR PDF p.151 (CY2025 maximum demand, time block 63); MERC_M p.482 para 7.1.20"}
NOT_CLAIMED = [
    {"code": "state_peak", "source": "MSLDC_AR PDF p.151; MERC_M p.570 para 7.13.77",
     "text": "Not a cut in Maharashtra's peak demand: the state peak falls in solar hours, where the plans add load."},
    {"code": "dfpo", "source": "MERC_DFR p.45 Reg. 4(c)",
     "text": "Not counted toward MSEDCL's demand flexibility obligation, which is measured at the time of the "
             "state peak."},
    {"code": "net_to_msedcl", "source": "MERC_F p.75 para 18.9; tariff ToD rates",
     "text": "Not a net gain to MSEDCL: its ToD rates pay the foundry for the same move, and that payment can "
             "exceed this value."},
    {"code": "co2_by_time", "source": "CEA_V22 (annual factors only); data/co2_hourly.json",
     "text": "CO2 by time of day is shown only as a sensitivity (three public hourly shapes, METHODOLOGY section "
             "10); the claim stays CEA's flat factor."},
]


def prices_for(tariff_id: str) -> str | None:
    """The price set for a tariff's distribution company, or None where no price set is sourced."""
    key = tariff_id.split("/")[0]
    return key if key in PRICE_SETS else None


def _bands(sets: dict) -> list[float]:
    cuts = {0.0, 24.0}
    for s in sets.values():
        for a, b, _ in s["rs_kwh"]:
            cuts |= {float(a), float(b)}
    return sorted(cuts)


def _price(s: dict, a: float, b: float):
    for lo, hi, v in s["rs_kwh"]:
        if lo <= a and b <= hi:
            return v
    raise ValueError(f"price set does not cover {a}-{b} h in one span")


def _kwh(load_kw: list[float], a: float, b: float) -> float:
    return sum(load_kw[int(a * SLOTS_PER_H):int(b * SLOTS_PER_H)]) / SLOTS_PER_H


def unit_value(usual_kw: list[float], plan_kw: list[float], good_t_day: float, operating_days: float,
               prices: str = "msedcl") -> dict:
    """One unit's typical working day: kWh per price band, usual day vs plan, and the change priced."""
    if len(usual_kw) != 24 * SLOTS_PER_H or len(plan_kw) != 24 * SLOTS_PER_H:
        raise ValueError("load profiles must have one value per 15-min slot from 00:00")
    sets = PRICE_SETS[prices]
    cuts = _bands(sets)
    bands = []
    for a, b in zip(cuts, cuts[1:]):
        bands.append({"start_h": a, "end_h": b, "usual_kwh": _kwh(usual_kw, a, b), "plan_kwh": _kwh(plan_kw, a, b),
                      "rs_kwh": {k: _price(s, a, b) for k, s in sets.items()}})
    rs_day = {}
    for k, s in sets.items():
        known = [v for _, _, v in s["rs_kwh"] if v is not None]
        lo = hi = 0.0
        for bd in bands:
            cut = bd["usual_kwh"] - bd["plan_kwh"]      # kWh the plan no longer buys in this band
            p = bd["rs_kwh"][k]
            ends = (p, p) if p is not None else (min(known), max(known))
            vals = (cut * ends[0], cut * ends[1])
            lo += min(vals)
            hi += max(vals)
        rs_day[k] = {"low": lo, "high": hi}
    rw = RESERVE_WINDOW
    n = (rw["end_h"] - rw["start_h"]) * SLOTS_PER_H
    rw_kw = {"usual": _kwh(usual_kw, rw["start_h"], rw["end_h"]) * SLOTS_PER_H / n,
             "plan": _kwh(plan_kw, rw["start_h"], rw["end_h"]) * SLOTS_PER_H / n}
    ev = next(bd for bd in bands if (bd["start_h"], bd["end_h"]) == EVENING)
    return {
        "prices": prices, "bands": bands, "rs_day": rs_day,
        "rs_per_good_t": {k: {e: v[e] / good_t_day for e in v} for k, v in rs_day.items()},
        "evening_kwh_cut_per_good_t": (ev["usual_kwh"] - ev["plan_kwh"]) / good_t_day,
        "reserve_window_kw": rw_kw,
        "reserve_window_mw_per_mt_yr": (rw_kw["usual"] - rw_kw["plan"]) / 1e3 / (good_t_day * operating_days) * 1e6,
        "reserve_window_usual_mw_per_mt_yr": rw_kw["usual"] / 1e3 / (good_t_day * operating_days) * 1e6,
        "unpriced_kwh_cut": {k: sum(bd["usual_kwh"] - bd["plan_kwh"] for bd in bands if bd["rs_kwh"][k] is None)
                             for k in sets},
    }


def cluster_value(units: dict[str, dict], ind_lo: float, ind_hi: float, prices: str = "msedcl") -> dict:
    """Scale each unit's per-tonne value to the cluster's induction tonnage (low end x low tonnage, high x high).

    units: key -> unit_value(...).
    """
    from . import params
    if not units:
        raise ValueError("no unit to scale")
    sets = PRICE_SETS[prices]
    by_set = {}
    for k in sets:
        lo = min(u["rs_per_good_t"][k]["low"] for u in units.values())
        hi = max(u["rs_per_good_t"][k]["high"] for u in units.values())
        by_set[k] = {"low": lo * ind_lo / 1e7, "high": hi * ind_hi / 1e7}
    rw = [u["reserve_window_mw_per_mt_yr"] for u in units.values()]
    rwu = [u["reserve_window_usual_mw_per_mt_yr"] for u in units.values()]
    share = [u["reserve_window_mw_per_mt_yr"] / u["reserve_window_usual_mw_per_mt_yr"] * 100
             for u in units.values() if u["reserve_window_usual_mw_per_mt_yr"]]
    ev = [u["evening_kwh_cut_per_good_t"] for u in units.values()]
    keys = sorted({"MERC_M", "MERC_F", "MERC_DFR", "MSLDC_AR", "CEA_V22", "SAM_KOL"})
    return {
        "headline_set": HEADLINE_SET,
        "rs_cr_yr_by_price_set": by_set,
        "evening_mwh_yr": {"low": min(ev) * ind_lo / 1e3, "high": max(ev) * ind_hi / 1e3,
                           "start_h": EVENING[0], "end_h": EVENING[1]},
        "reserve_window_mw": {"low": min(rw) * ind_lo / 1e6, "high": max(rw) * ind_hi / 1e6,
                              "start_h": RESERVE_WINDOW["start_h"], "end_h": RESERVE_WINDOW["end_h"],
                              "usual_low": min(rwu) * ind_lo / 1e6, "usual_high": max(rwu) * ind_hi / 1e6,
                              "share_of_usual_pct": {"low": min(share), "high": max(share)} if share else None,
                              "capacity_bound": None, "capacity": CAPACITY},
        "price_sets": sets,
        "proxy": {**PROXY, "exchange_share_fy27_pct": 100 * PROXY["exchange_mu_fy27"] / PROXY["total_mu_fy27"]},
        "unpriced": UNPRICED, "losses": LOSSES,
        "reserve_window": RESERVE_WINDOW, "state_peak": STATE_PEAK,
        "co2_by_time": None,
        "not_claimed": NOT_CLAIMED,
        "basis": "simulated: synthetic units' typical working day, Galai's standing plan against the usual day (the "
                 "evening-peak MW's basis; fleet.json keeps no per-hour load for disturbed days); value at the margin "
                 "to the buyer of the power, not a saving MSEDCL has booked",
        "sources": {k: params.SOURCES[k] for k in keys},
    }

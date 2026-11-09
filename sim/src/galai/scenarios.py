"""Every scenario in the deck, the sensitivity sweep, and the utilisation curve.

All savings are measured against B2 (two-shift day, melt as moulds come)
under the same tariff, so "6.9%" always means the same thing.
"""

import copy
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from . import params
from .baselines import as_moulds_come, back_to_back
from .evaluate import annualise, score
from .milp import solve
from .shop import WINDOWS, Shop, build_shop, shifted_window, window_slots, with_overrides
from .tariff import load, mean_band_value, slot_hour

# One tariff per cluster the deck names, the version in force in Nov 2026;
# ids are paths in the tariff library.
TARIFF_IDS = {
    "msedcl": "msedcl/ht-ia/2026-04-01",     # Kolhapur
    "tnerc": "tnerc/ht-ia/2025-07-01",       # Coimbatore
    "gerc": "gerc/htp-i/2026-04-01",         # Rajkot
    "uppcl": "uppcl/hv-2/2026-07-02",        # Agra
    "kerc": "kerc/ht-2a/2026-04-01",         # Belagavi (HESCOM)
}
TARIFFS = {k: load(v) for k, v in TARIFF_IDS.items()}


def naive_start(shop: Shop, tariff: dict, window) -> int:
    """Where the naive rule starts: the opening of the cheapest band that the
    back-to-back block still fits after, inside the shift (09:00 for MSEDCL,
    10:00 for TNERC, after its morning peak)."""
    slots = window_slots(window)
    block = shop.heats * shop.power_slots
    opens = [j for j in range(len(slots) - block + 1)
             if j == 0 or mean_band_value(tariff, slot_hour(slots[j])) != mean_band_value(tariff, slot_hour(slots[j - 1]))]
    return slots[min(opens, key=lambda j: (mean_band_value(tariff, slot_hour(slots[j])), j))]


@dataclass
class Case:
    code: str
    name: str
    group: str
    window: str
    ecm: bool = False
    rule: str | None = None        # "moulds" | "naive" | None (MILP)
    objective: str = "cost"
    shift_moved: bool = False


CASES = [
    Case("B1", "Legacy night pattern (12-20h & 22-06h), tuned for the pre-2025 tariff", "baseline", "legacy_night", rule="moulds"),
    Case("B2", "Two-shift day (07-23h), melt as moulds come", "baseline", "day_07_23", rule="moulds"),
    Case("R1", "Naive rule: melt back-to-back when the cheap band opens, no optimiser", "rule", "day_07_23", rule="naive"),
    Case("I1", "Scheduler, existing shifts (07-23h)", "scheduler", "day_07_23"),
    Case("I2", "Scheduler + shifts re-timed", "scheduler", "shifted", shift_moved=True),
    Case("I2c", "Scheduler minimising CO2, shifts re-timed", "scheduler", "shifted", objective="co2", shift_moved=True),
    Case("I3", "I2 + ECM package (IGBT furnace, lid, VFD compressed air)", "scheduler+ecm", "shifted", ecm=True, shift_moved=True),
]


SHIFT_OFFSETS_H = (-1, 1)   # I2 moves the 07-23 shift by one hour, the change the deck describes


def extra_cost_lakh(shop: Shop, foundry: dict, case: Case, offset_h: int = 0) -> float:
    """Running costs the schedule creates, deducted from the saving."""
    extra = 0.0
    if case.shift_moved:
        extra += foundry["shift_change_lakh_yr"] * abs(offset_h)
    if case.rule is None and shop.mould_cap_factor > 1.3:
        extra += foundry["extra_crew_lakh_yr"]
    return extra


def best_shift(shop: Shop, foundry: dict, tariff: dict, energy_charge=None,
               offsets=SHIFT_OFFSETS_H) -> int:
    """Shift offset (h) with the lowest net daily cost for the cost-optimal schedule."""
    best = None
    for off in offsets:
        win = shifted_window(off)
        sched = solve(shop, win, tariff, "cost", energy_charge).schedule
        daily = score(sched, shop, win, tariff, energy_charge).cost \
            + foundry["shift_change_lakh_yr"] * abs(off) * 1e5 / shop.operating_days
        if best is None or daily < best[0]:
            best = (daily, off)
    return best[1]


def schedule_for(case: Case, shop: Shop, tariff_key: str, tariff: dict, win, energy_charge=None):
    if case.rule == "moulds":
        return as_moulds_come(shop, win)
    if case.rule == "naive":
        return back_to_back(shop, naive_start(shop, tariff, win))
    return solve(shop, win, tariff, case.objective, energy_charge).schedule


def run_tariff(tariff_key: str, foundry: dict | None = None, tariff: dict | None = None,
               energy_charge: float | None = None, codes=None, shop_overrides: dict | None = None,
               shift_offsets=SHIFT_OFFSETS_H) -> list[dict]:
    foundry = foundry or params.FOUNDRY
    tariff = tariff or TARIFFS[tariff_key]
    rows = []
    offset = None
    for case in CASES:
        if codes and case.code not in codes and case.code not in ("B2", "R1"):
            continue
        shop = with_overrides(build_shop(foundry, ecm=case.ecm), **(shop_overrides or {}))
        if case.window == "shifted":
            if offset is None:   # chosen once on the plain shop, so I2c and I3 share I2's shift
                base_shop = with_overrides(build_shop(foundry), **(shop_overrides or {}))
                offset = best_shift(base_shop, foundry, tariff, energy_charge, shift_offsets)
            win = shifted_window(offset)
        else:
            win = WINDOWS[case.window]
        sched = schedule_for(case, shop, tariff_key, tariff, win, energy_charge)
        sc = score(sched, shop, win, tariff, energy_charge)
        off = offset if case.window == "shifted" else 0
        name = case.name
        if case.window == "shifted":
            a, b = win[0]
            name += f" ({a // 4 % 24:02d}:00-{b // 4 % 24:02d}:00, {off:+d} h)"
        row = {
            "code": case.code, "name": name, "group": case.group,
            "window": [list(w) for w in win], "shift_offset_h": off, "objective": case.objective,
            "cost": sc.cost, "kwh": sc.kwh, "co2": sc.co2, "co2_flat": sc.co2_flat,
            "peak_kva": sc.peak_kva, "cold_starts": sc.cold_starts,
            "cost_t": sc.cost_t, "kwh_t": sc.kwh_t, "co2_t": sc.co2_t, "co2_flat_t": sc.co2_flat_t,
            "extra_cost_lakh": extra_cost_lakh(shop, foundry, case, off),
            "ecm_capex_lakh": shop.ecm_capex_lakh,
            # heat-hours over furnace-hours in the two-shift day
            "utilisation_pct": 100 * shop.heats * shop.cycle_slots / (shop.n_furnaces * 64),
            "starts": [list(s) for s in sched],
            "load_kw": sc.load_kw,
            **annualise(sc, shop, tariff),
        }
        rows.append(row)

    base = next(r for r in rows if r["code"] == "B2")
    rule = next(r for r in rows if r["code"] == "R1")
    for r in rows:
        pct = lambda k: 100 * (1 - r[k] / base[k])
        r["cost_t_vs_B2_pct"] = pct("cost_t")
        r["kwh_t_vs_B2_pct"] = pct("kwh_t")
        r["co2_t_vs_B2_pct"] = pct("co2_t")
        r["co2_flat_t_vs_B2_pct"] = pct("co2_flat_t")
        r["annual_cost_lakh_vs_B2_pct"] = pct("annual_cost_lakh")
        r["gross_saving_lakh_vs_B2"] = base["annual_cost_lakh"] - r["annual_cost_lakh"]
        r["net_saving_lakh_vs_B2"] = r["gross_saving_lakh_vs_B2"] - r["extra_cost_lakh"]
        r["cost_t_vs_rule_pct"] = 100 * (1 - r["cost_t"] / rule["cost_t"])
    # Retrofit payback counts only what the ECMs add on top of the schedule they run with.
    by = {r["code"]: r for r in rows}
    for r in rows:
        r["payback_yr"] = None
        if r["ecm_capex_lakh"] and "I2" in by:
            gain = r["net_saving_lakh_vs_B2"] - by["I2"]["net_saving_lakh_vs_B2"]
            r["payback_yr"] = r["ecm_capex_lakh"] / gain if gain > 0 else None
    return rows


# ---------------------------------------------------------------- sensitivity
def _f(**kw):
    f = copy.deepcopy(params.FOUNDRY)
    f.update(kw)
    return f


def _t(zone_c=None, pass_through=True, **kw):
    """The MSEDCL tariff with one thing changed."""
    t = copy.deepcopy(TARIFFS["msedcl"])
    t.update(kw)
    if zone_c:   # {season name: zone C value}
        for s in t["tod"]["seasons"]:
            next(b for b in s["bands"] if b["zone"] == "C")["value"] = zone_c[s["name"]]
    if not pass_through:
        t["per_unit_lines"] = [ln for ln in t["per_unit_lines"] if ln["line"] == "wheeling"]
        t["duty"] = {"pct": 0, "base": []}
    return t


SENSITIVITY = [
    ("Base case (medium unit, moulding 1.2x, PF 0.95, kVAh)", {}),
    ("Moulding line near-rigid (1.1x)", {"foundry": _f(mould_cap_factor=1.1)}),
    ("Moulding line flexible (1.6x, extra crew costed)", {"foundry": _f(mould_cap_factor=1.6)}),
    ("Mould buffer 3 h", {"foundry": _f(mould_buffer_h=3)}),
    ("Melting share 70% (770 kWh/t, UNIDO reading)", {"foundry": _f(sec_melt_kwh_t=770)}),
    ("MSEDCL FY2025-26 tariff (bill-verified: 8.68 Rs/kVAh, Rs 600/kVA, wheeling 0.74)",
     {"tariff": load("msedcl/ht-ia/2025-07-01")}),
    ("No FAC, duty or tax on sale (energy, ToD, wheeling and demand only)", {"tariff": _t(pass_through=False)}),
    ("Solar rebate FY28+ (-20%/-30%)", {"tariff": _t(zone_c={"Apr-Sep": -0.20, "Oct-Mar": -0.30})}),
    ("No APFC (PF 0.85)", {"foundry": _f(pf_baseline=0.85)}),
    ("Flat grid CO2 (CEA average)", {"co2_flat": True}),
    ("Cold-start penalty 0 kWh", {"foundry": _f(cold_start_kwh=0)}),
    ("Cold-start penalty 100 kWh", {"foundry": _f(cold_start_kwh=100)}),
    ("Small unit: 1,200 t/y, 500 kg furnaces", {"foundry": _f(good_castings_tpa=1200, furnace_kw=500, heat_kwh=325,
                                                                furnace_t_per_heat=0.5, contract_demand_kva=750)}),
    ("Large unit: 8,000 t/y, 2 x 2 t furnaces", {"foundry": _f(good_castings_tpa=8000, furnace_kw=2000, heat_kwh=1300,
                                                                 furnace_t_per_heat=2.0, contract_demand_kva=3000)}),
    ("250 operating days", {"foundry": _f(operating_days=250)}),
    ("Shift may move up to 2 h (allowance costed per hour)", {"shift_offsets": (-2, -1, 1, 2)}),
    ("Furnaces not balanced (one furnace may take every heat)", {"shop_overrides": {"balance_furnaces": False}}),
]


def _sensitivity_row(item) -> dict:
    label, kw = item
    rows = {r["code"]: r for r in run_tariff(
        "msedcl", foundry=kw.get("foundry"), tariff=kw.get("tariff"),
        energy_charge=kw.get("energy_charge"), codes=("I1", "I2", "I3"),
        shop_overrides=kw.get("shop_overrides"),
        shift_offsets=kw.get("shift_offsets", SHIFT_OFFSETS_H),
    )}
    return {
        "case": label,
        "R1_cost_pct": rows["R1"]["cost_t_vs_B2_pct"],
        "I1_cost_pct": rows["I1"]["cost_t_vs_B2_pct"],
        "I2_cost_pct": rows["I2"]["cost_t_vs_B2_pct"],
        "I3_cost_pct": rows["I3"]["cost_t_vs_B2_pct"],
        "I1_kwh_pct": rows["I1"]["kwh_t_vs_B2_pct"],
        "I3_kwh_pct": rows["I3"]["kwh_t_vs_B2_pct"],
        "I2_co2_pct": rows["I2"]["co2_flat_t_vs_B2_pct" if kw.get("co2_flat") else "co2_t_vs_B2_pct"],
        "I3_co2_pct": rows["I3"]["co2_flat_t_vs_B2_pct" if kw.get("co2_flat") else "co2_t_vs_B2_pct"],
        "I1_net_lakh": rows["I1"]["net_saving_lakh_vs_B2"],
        "I2_net_lakh": rows["I2"]["net_saving_lakh_vs_B2"],
        "I3_net_lakh": rows["I3"]["net_saving_lakh_vs_B2"],
        "I2_shift_offset_h": rows["I2"]["shift_offset_h"],
    }


def run_sensitivity() -> list[dict]:
    with ProcessPoolExecutor() as ex:
        return list(ex.map(_sensitivity_row, SENSITIVITY))


# ---------------------------------------------------------------- utilisation
def _utilisation_row(tpa) -> dict:
    f = _f(good_castings_tpa=tpa)
    try:
        rows = {r["code"]: r for r in run_tariff("msedcl", foundry=f, codes=("I1",))}
    except RuntimeError:
        return {"tpa": tpa, "feasible": False}
    return {
        "tpa": tpa, "feasible": True,
        "util_pct": rows["I1"]["utilisation_pct"],
        "I1_cost_pct": rows["I1"]["cost_t_vs_B2_pct"],
        "R1_cost_pct": rows["R1"]["cost_t_vs_B2_pct"],
        "I1_net_lakh": rows["I1"]["net_saving_lakh_vs_B2"],
    }


def run_utilisation(tpas=(1500, 2000, 2500, 2880, 3500, 4000, 4500, 5000, 5500)) -> list[dict]:
    with ProcessPoolExecutor() as ex:
        return list(ex.map(_utilisation_row, tpas))

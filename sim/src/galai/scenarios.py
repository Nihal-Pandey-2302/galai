"""Every scenario in the deck, the sensitivity sweep, and the utilisation curve.

All savings are measured against B2 (two-shift day, melt as moulds come)
under the same tariff, so "6.9%" always means the same thing.
"""

import copy
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

from .workers import default_workers
from . import params
from .baselines import as_moulds_come, back_to_back, block_slots
from .evaluate import annualise, energy_cap_kwh, score
from .milp import solve
from .profile import ShopProfile, archetype
from .rules import violations
from .shop import WINDOWS, Day, Shop, from_profile, heat_row, shifted_window, window_slots, with_overrides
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
    10:00 for TNERC, after its morning peak). If the block fits nowhere, the
    shift's start. Either way the first heat's lining re-heat starts inside the
    shift; the rule ignores only the moulding line."""
    slots = window_slots(window)
    block = block_slots(shop)
    f0, g0 = shop.heat_list[0]
    lead = shop.kinds[f0][g0].cold_extra          # the first heat's lining re-heat stays inside the shift
    opens = [j for j in range(lead, len(slots) - block + 1)
             if j == lead or mean_band_value(tariff, slot_hour(slots[j])) != mean_band_value(tariff, slot_hour(slots[j - 1]))]
    if not opens:
        return slots[lead]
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
    guard: bool = True             # the energy guard (row X13); False: price only


CASES = [
    Case("B1", "Legacy night pattern (12-20h & 22-06h), tuned for the pre-2025 tariff", "baseline", "legacy_night", rule="moulds"),
    Case("B2", "Two-shift day (07-23h), melt as moulds come", "baseline", "day_07_23", rule="moulds"),
    Case("R1", "Naive rule: melt back-to-back when the cheap band opens, no optimiser; ignores the moulding line", "rule",
         "day_07_23", rule="naive"),
    Case("I1", "Scheduler, existing shifts (07-23h)", "scheduler", "day_07_23"),
    Case("I1p", "Scheduler, price only (no energy guard), existing shifts (07-23h)", "scheduler", "day_07_23",
         guard=False),
    Case("I2", "Scheduler + shifts re-timed", "scheduler", "shifted", shift_moved=True),
    Case("I2c", "Scheduler minimising CO2, shifts re-timed", "scheduler", "shifted", objective="co2", shift_moved=True),
    Case("I3", "I2 + ECM package (IGBT furnace, lid, VFD compressed air)", "scheduler+ecm", "shifted", ecm=True, shift_moved=True),
]


SHIFT_OFFSETS_H = (-1, 1)   # I2 moves the 07-23 shift by one hour, the change the deck describes


COSTS = params.ARCHETYPE   # extra_crew_lakh_yr, shift_change_lakh_yr


def extra_cost_lakh(shop: Shop, case: Case, offset_h: int = 0) -> float:
    """Running costs the schedule creates, deducted from the saving."""
    extra = 0.0
    if case.shift_moved:
        extra += COSTS["shift_change_lakh_yr"] * abs(offset_h)
    if case.rule is None and shop.mould_cap_factor > 1.3:
        extra += COSTS["extra_crew_lakh_yr"]
    return extra


def run_tariff(tariff_key: str, profile: ShopProfile | None = None, tariff: dict | None = None,
               energy_charge: float | None = None, codes=None, shop_overrides: dict | None = None,
               shift_offsets=SHIFT_OFFSETS_H, catalogue: list[dict] | None = None,
               legacy_baseline: bool = False) -> list[dict]:
    """Every case for one unit and tariff. Savings are against B2 under the same tariff.
    Every row lists the shop-floor rules its schedule breaks (rules.violations):
    none for the baselines and the scheduler, the moulding line for R1.
    legacy_baseline=True keeps the rows 1-2 even spacing (the v1 fixture)."""
    profile = profile or archetype()
    tariff = tariff or TARIFFS[tariff_key]
    shops = {ecm: with_overrides(from_profile(profile, ecm=ecm, catalogue=catalogue), **(shop_overrides or {}))
             for ecm in (False, True)}
    solved: dict = {}

    def plan(ecm: bool, win, objective="cost", guard=True):
        """(schedule, proven optimal, MIP gap), solved once per shop, window, objective and guard: with the
        energy guard (row X13) the plan spends no more holding and cold-start kWh than the usual day."""
        key = (ecm, tuple(map(tuple, win)), objective, guard)
        if key not in solved:
            cap = energy_cap_kwh(shops[ecm], win) if guard else None
            p = solve(shops[ecm], win, tariff, objective, energy_charge, day=Day(energy_cap_kwh=cap))
            solved[key] = (p.schedule, p.proven_optimal, p.mip_gap)
        return solved[key]

    def annual_cost(ecm, sched, win):
        sc = score(sched, shops[ecm], win, tariff, energy_charge)
        return annualise(sc, shops[ecm], tariff)["annual_cost_lakh"]

    offset = None
    rows = []
    for case in CASES:
        if codes and case.code not in codes and case.code not in ("B2", "R1"):
            continue
        shop = shops[case.ecm]
        if case.window == "shifted":
            if offset is None:   # chosen once on the plain shop, so I2c and I3 share I2's shift
                offset = min(shift_offsets, key=lambda off: annual_cost(False, plan(False, shifted_window(off))[0],
                                                                         shifted_window(off))
                             + COSTS["shift_change_lakh_yr"] * abs(off))
            win = shifted_window(offset)
        else:
            win = WINDOWS[case.window]
        proven, gap = True, 0.0
        if case.rule == "moulds":
            sched = as_moulds_come(shop, win, legacy=legacy_baseline)
        elif case.rule == "naive":
            sched = back_to_back(shop, naive_start(shop, tariff, win))
        else:
            sched, proven, gap = plan(case.ecm, win, case.objective, case.guard)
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
            "peak_kva": sc.peak_kva, "cold_starts": sc.cold_starts, "hold_slots": sc.hold_slots,
            "kwh_cold_start": sc.kwh_cold_start, "kwh_holding": sc.kwh_holding,
            "cost_t": sc.cost_t, "kwh_t": sc.kwh_t, "co2_t": sc.co2_t, "co2_flat_t": sc.co2_flat_t,
            # Challenge 4 intensity measures: tCO2 per good tonne, flat CEA factor for claims, hourly as upside
            "tco2_t": sc.co2_flat_t / 1e3, "tco2_t_hourly": sc.co2_t / 1e3,
            "extra_cost_lakh": extra_cost_lakh(shop, case, off),
            "ecm_capex_lakh": shop.ecm_capex_lakh,
            "melt_utilisation_pct": 100 * shop.melt_utilisation(win),
            "starts": [[h.furnace, h.start] for h in sched],
            "heats": [heat_row(h) for h in sched],      # furnace, start slot, grade, wait slots
            "proven_optimal": proven, "mip_gap": gap,
            "breaks_rules": sorted({v.code for v in violations(sched, shop, win)}),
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
def _f(**kw) -> ShopProfile:
    """The archetype with sheet values changed."""
    return archetype(**kw)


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


def _igbt(lakh_per_kw):
    return [dict(m, lakh_per_kw=lakh_per_kw) if m["name"].startswith("Thyristor") else m for m in params.ECM]


SG_MIX = (("Grey iron", 0.7, 1.0, True), ("SG iron", 0.3, params.SG_IRON[1], params.SG_IRON[2]))

SENSITIVITY = [
    ("Base case (2 x 1 t shared 1,400 kW, yield 0.65, 600 kWh/t liquid, mould wait 1 h)", {}),
    ("Casting yield 0.55", {"profile": _f(casting_yield=0.55)}),
    ("Casting yield 0.75", {"profile": _f(casting_yield=0.75)}),
    ("Melt 550 kWh/t liquid", {"profile": _f(melt_kwh_per_t_liquid=550)}),
    ("Melt 700 kWh/t liquid", {"profile": _f(melt_kwh_per_t_liquid=700)}),
    ("Furnace 0.4 MW/t (2 x 400 kW)", {"profile": _f(furnace_kw_per_t=400, supply_kw=None)}),
    ("Furnace 1.0 MW/t (2 x 1,000 kW)", {"profile": _f(furnace_kw_per_t=1000, supply_kw=None)}),
    ("One supply with changeover (700 kW, one crucible at a time)", {"profile": _f(supply="changeover", supply_kw=None)}),
    ("Shared supply capped at 1,000 kW", {"profile": _f(supply_kw=1000)}),
    ("Mould wait 15 min", {"profile": _f(mould_buffer_h=0.25)}),
    ("Mould wait 3 h", {"profile": _f(mould_buffer_h=3)}),
    ("Moulding line near-rigid (1.1x)", {"profile": _f(mould_cap_factor=1.1)}),
    ("Moulding line flexible (1.6x, extra crew costed)", {"profile": _f(mould_cap_factor=1.6)}),
    ("No cap on moulds waiting", {"profile": _f(mould_max_waiting_t=None)}),
    ("Metal never waits (no holding)", {"profile": _f(max_hold_min=0)}),
    ("Metal may wait 45 min, holding 6% of rating", {"profile": _f(max_hold_min=45, holding_frac=0.06)}),
    ("Open bath radiates less while metal waits (emissivity 0.3)", {"profile": _f(open_bath_emissivity=0.3)}),
    ("Open bath radiates more while metal waits (emissivity 0.5)", {"profile": _f(open_bath_emissivity=0.5)}),
    ("Plans may reach the contract demand (no headroom)", {"profile": _f(cd_headroom_pct=0)}),
    ("Contract-demand headroom 4%", {"profile": _f(cd_headroom_pct=4)}),
    ("No cold-start penalty", {"profile": _f(cold_start_frac=0)}),
    # cold_gap_h is an ASSUMPTION (NOT FOUND, base 2 h): a furnace idle this long restarts cold
    ("Cold start after 2.5 h idle", {"profile": _f(cold_gap_h=2.5)}),
    ("Cold start after 3 h idle", {"profile": _f(cold_gap_h=3)}),
    ("30% SG iron (727 kWh/t median, pours at once)", {"profile": _f(grades=SG_MIX)}),
    ("No APFC (PF 0.85)", {"profile": _f(pf_baseline=0.85)}),
    ("Contract demand 10% above the derived 1,650 kVA (1,815 kVA; no source on real headroom)",
     {"profile": _f(contract_demand_kva=1815)}),
    ("250 operating days", {"profile": _f(operating_days=250)}),
    ("MSEDCL FY2025-26 tariff (bill-verified: 8.68 Rs/kVAh, Rs 600/kVA, wheeling 0.74)",
     {"tariff": load("msedcl/ht-ia/2025-07-01")}),
    ("No FAC, duty or tax on sale (energy, ToD, wheeling and demand only)", {"tariff": _t(pass_through=False)}),
    ("Solar rebate FY28+ (-20%/-30%)", {"tariff": _t(zone_c={"Apr-Sep": -0.20, "Oct-Mar": -0.30})}),
    ("Flat grid CO2 (CEA average)", {"co2_flat": True}),
    ("Shift may move up to 2 h (allowance costed per hour)", {"shift_offsets": (-2, -1, 1, 2)}),
    ("Furnaces not balanced (one furnace may take every heat)", {"shop_overrides": {"balance_furnaces": False}}),
    ("IGBT Rs 7 lakh per 100 kW", {"catalogue": _igbt(0.07)}),
    ("IGBT Rs 8 lakh per 100 kW", {"catalogue": _igbt(0.08)}),
]


def _sensitivity_row(item) -> dict:
    """One sweep row; a shop the scheduler cannot plan is reported as such, not dropped."""
    label, kw = item
    run = lambda codes: {r["code"]: r for r in run_tariff(
        "msedcl", profile=kw.get("profile"), tariff=kw.get("tariff"),
        energy_charge=kw.get("energy_charge"), codes=codes,
        shop_overrides=kw.get("shop_overrides"),
        shift_offsets=kw.get("shift_offsets", SHIFT_OFFSETS_H), catalogue=kw.get("catalogue"),
    )}
    try:
        try:
            rows = run(("B1", "I1", "I2", "I3"))
        except RuntimeError:        # the old night pattern alone may not fit this shop; the row stands without it
            rows = run(("I1", "I2", "I3"))
    except RuntimeError as e:
        return {"case": label, "feasible": False, "note": str(e)}
    co2 = "co2_flat_t_vs_B2_pct" if kw.get("co2_flat") else "co2_t_vs_B2_pct"
    return {
        "case": label, "feasible": True,
        "melt_utilisation_pct": rows["B2"]["melt_utilisation_pct"],
        "B2_cost_t": rows["B2"]["cost_t"], "B2_kwh_t": rows["B2"]["kwh_t"], "B2_tco2_t": rows["B2"]["tco2_t"],
        "R1_cost_pct": rows["R1"]["cost_t_vs_B2_pct"],
        # the night pattern shops built for the old tariff; None where it does not fit the shop
        "B1_cost_pct": rows["B1"]["cost_t_vs_B2_pct"] if "B1" in rows else None,
        "I1_cost_pct": rows["I1"]["cost_t_vs_B2_pct"],
        "I2_cost_pct": rows["I2"]["cost_t_vs_B2_pct"],
        "I3_cost_pct": rows["I3"]["cost_t_vs_B2_pct"],
        "I1_kwh_pct": rows["I1"]["kwh_t_vs_B2_pct"],
        "I2_kwh_pct": rows["I2"]["kwh_t_vs_B2_pct"],
        "I3_kwh_pct": rows["I3"]["kwh_t_vs_B2_pct"],
        "I1_co2_pct": rows["I1"][co2],
        "I2_co2_pct": rows["I2"][co2],
        "I3_co2_pct": rows["I3"][co2],
        "I1_net_lakh": rows["I1"]["net_saving_lakh_vs_B2"],
        "I2_net_lakh": rows["I2"]["net_saving_lakh_vs_B2"],
        "I3_net_lakh": rows["I3"]["net_saving_lakh_vs_B2"],
        "I3_capex_lakh": rows["I3"]["ecm_capex_lakh"],
        "I3_payback_yr": rows["I3"]["payback_yr"],
        "I2_shift_offset_h": rows["I2"]["shift_offset_h"],
    }


def run_sensitivity() -> list[dict]:
    with ProcessPoolExecutor(max_workers=default_workers()) as ex:
        return list(ex.map(_sensitivity_row, SENSITIVITY))


# ---------------------------------------------------------------- utilisation
# Melt-capacity utilisation = daily melt kWh / (melt kW x shift hours): the share
# of what the furnaces could melt in the shift that the day's tonnage needs.
# The rest is the room a plan has to move heats, so savings are stated against it.
#
# Two sweeps. The headline one holds tonnage (and so the moulding line) fixed and
# varies furnace power, so only spare melt capacity changes. The tonnage sweep
# also slows or speeds the moulding line; at low tonnage a 1 t heat's moulds
# cannot all be made inside the 1 h mould wait, so it turns infeasible there.
UTILISATION_TPA = (1500, 2000, 2500, 2880, 3500, 4000, 4500)
UTILISATION_KW_PER_T = (400, 500, 600, 700, 850, 1000, 1200)


def _utilisation_cells(rows) -> dict:
    return {
        "util_pct": rows["B2"]["melt_utilisation_pct"],
        "heats": len(rows["B2"]["heats"]),
        "B2_cost_t": rows["B2"]["cost_t"], "B2_kwh_t": rows["B2"]["kwh_t"], "B2_tco2_t": rows["B2"]["tco2_t"],
        "I1_cost_pct": rows["I1"]["cost_t_vs_B2_pct"],
        "I2_cost_pct": rows["I2"]["cost_t_vs_B2_pct"],
        "R1_cost_pct": rows["R1"]["cost_t_vs_B2_pct"],
        "I1_kwh_pct": rows["I1"]["kwh_t_vs_B2_pct"],
        "I2_kwh_pct": rows["I2"]["kwh_t_vs_B2_pct"],
        "I1_co2_flat_pct": rows["I1"]["co2_flat_t_vs_B2_pct"],
        "I2_co2_flat_pct": rows["I2"]["co2_flat_t_vs_B2_pct"],
        "I1_net_lakh": rows["I1"]["net_saving_lakh_vs_B2"],
        "I2_net_lakh": rows["I2"]["net_saving_lakh_vs_B2"],
    }


def _utilisation_power_row(kw_per_t) -> dict:
    f = _f(furnace_kw_per_t=kw_per_t, supply_kw=None)
    try:
        rows = {r["code"]: r for r in run_tariff("msedcl", profile=f, codes=("I1", "I2"))}
    except RuntimeError as e:
        return {"kw_per_t": kw_per_t, "feasible": False, "note": str(e)}
    return {"kw_per_t": kw_per_t, "feasible": True, "contract_demand_kva": f.contract_demand_kva,
            **_utilisation_cells(rows)}


def run_utilisation_power(kws=UTILISATION_KW_PER_T) -> list[dict]:
    with ProcessPoolExecutor(max_workers=default_workers()) as ex:
        return list(ex.map(_utilisation_power_row, kws))


def _utilisation_row(tpa) -> dict:
    f = _f(good_castings_tpa=tpa)
    try:
        rows = {r["code"]: r for r in run_tariff("msedcl", profile=f, codes=("I1", "I2"))}
    except RuntimeError as e:
        return {"tpa": tpa, "feasible": False, "note": str(e)}
    return {
        "tpa": tpa, "feasible": True,
        "util_pct": rows["B2"]["melt_utilisation_pct"],
        "heats": len(rows["B2"]["heats"]),
        "I1_cost_pct": rows["I1"]["cost_t_vs_B2_pct"],
        "I2_cost_pct": rows["I2"]["cost_t_vs_B2_pct"],
        "R1_cost_pct": rows["R1"]["cost_t_vs_B2_pct"],
        "I1_kwh_pct": rows["I1"]["kwh_t_vs_B2_pct"],
        "I2_kwh_pct": rows["I2"]["kwh_t_vs_B2_pct"],
        "I1_co2_flat_pct": rows["I1"]["co2_flat_t_vs_B2_pct"],
        "I2_co2_flat_pct": rows["I2"]["co2_flat_t_vs_B2_pct"],
        "I1_net_lakh": rows["I1"]["net_saving_lakh_vs_B2"],
        "I2_net_lakh": rows["I2"]["net_saving_lakh_vs_B2"],
    }


def run_utilisation(tpas=UTILISATION_TPA) -> list[dict]:
    with ProcessPoolExecutor(max_workers=default_workers()) as ex:
        return list(ex.map(_utilisation_row, tpas))

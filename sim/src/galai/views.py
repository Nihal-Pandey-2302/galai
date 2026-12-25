"""Data for the owner, auditor and cluster views (plan row 9; served by the API, row 6).

Every number a view shows comes from here or from results.json / fleet.json;
the web app only formats. Functions are dict in, dict out, so the API can pass
what it stores per unit (profile dict, tariff id, Bill records, the latest
calibrate() result):

    owner_card(profile, tariff_id, baseline_bills, bill, calibration=None)
    audit(profile, tariff_id, bills, calibration=None, time_limit=60.0)
    unit_shift(profile, tariff_id, month=None, time_limit=60.0)
    cluster(fleet, shifts=None)
    galai_month(key, month, seed=0, guard=False)      # synthetic demo bill

`galai views` writes data/views.json from the synthetic fleet. Every
threshold and range carries its source below; values with none are ASSUMPTION.
"""

from __future__ import annotations

import calendar
import datetime as dt
import math

from .workers import default_workers
from . import apfc, contract, grid, params
from . import tariff as tariffs
from .baselines import as_moulds_come
from .calibrate import calibrate, savings
from .profile import ShopProfile, melt_supply_kw, with_ecm

SOURCES = {
    "UNIDO_CBE": "UNIDO/BEE/DESL Technology Compendium, Coimbatore foundry cluster, Sept 2020, p.17 summary table "
                 "and p.19-20 (params.SOURCES)",
    "SAM_K": "SAMEEEKSHA Kolhapur foundry case studies K1, K3, K5, K10 (params.SOURCES)",
    "SAM_KOL": "SAMEEEKSHA/SIDBI cluster profile, Kolhapur foundry cluster, c.2012, p.5-8, p.19",
    "BEE_MAP": "BEE/PwC Foundry Sector Energy Mapping 2021, p.26-27, p.52, p.93, p.105",
    "DTE26": "Down To Earth 2026, quoting IIF Kolhapur chapter (SECONDARY)",
    "TERI14": "TERI 2014 induction furnace benchmarks (SECONDARY)",
    "MERC_MYT": "MERC Case 217 of 2024, MSEDCL MYT order, Annexure I p.784-788 (billing demand, LF incentive)",
    "PIB_ADEETIE": "PIB release 2144822, 15 Jul 2025: ADEETIE needs at least 10% energy saving",
    "CEA_V22": "CEA CO2 Baseline Database v22.0, FY2025-26 weighted average (User Guide Table S p.6)",
}

# ---------------------------------------------------------------- benchmarks
BENCHMARK = {
    "kwh_per_good_t": {"low": 1000, "high": 1200, "source": "SAM_KOL p.19 (whole site, induction units)"},
    "melt_kwh_per_t_liquid": {"low": 600, "high": 700, "source": "UNIDO_CBE p.19-20; BEE_MAP p.36"},
    "furnace_kwh_per_kg": {"thyristor": 0.66, "igbt": 0.60, "source": "UNIDO_CBE p.33 Table 12"},
}

# ---------------------------------------------------------------- retrofit ranges
# effect: the share of the affected energy the measure saves, (low, high); the model's own point
# value is params.FURNACE_KWH_FACTOR / LID_KWH_FACTOR / the ECM base_factor. Savings scale linearly
# with the effect on the same plan (ASSUMPTION: the plan does not change with the measure's size).
ECM_RANGES = {
    "Thyristor -> IGBT induction furnace": {
        "capex_lakh_per_kw": (0.07, 0.08),
        "capex_source": "SAM_K: K1 175 kW Rs 12.7 L, K3 100 kW Rs 10.5 L, K5 1,250 kW Rs 99.6 L, about Rs 7-8 L per "
                        "100 kW of melt supply. UNIDO_CBE p.17 gives Rs 8-25 L for the cluster's 500-750 kg furnaces",
        "effect": (0.05, 0.15), "effect_of": "furnace energy",
        "effect_model": 1 - params.FURNACE_KWH_FACTOR["igbt"],
        "effect_source": "BEE_MAP p.93: IGBT furnaces 5-15% more efficient than SCR; model 0.66 -> 0.60 kWh/kg "
                         "(UNIDO_CBE p.33)"},
    "Furnace lid mechanism": {
        "capex_lakh": (2.5, 4.0),
        "capex_source": "UNIDO_CBE p.17: invest Rs 2.5-4 lakh",
        "effect": (0.03, 0.05), "effect_of": "furnace energy",
        "effect_model": 1 - params.LID_KWH_FACTOR,
        "effect_source": "model 3% (TERI14: 20-30 kWh/t); BEE_MAP p.105: insulation and lid cover 5%"},
    "VFD screw compressor + air network": {
        "capex_lakh": (3.0, 15.0),
        "capex_source": "UNIDO_CBE p.17: invest Rs 3-15 lakh; SAM_K K10 Rs 8.5 lakh",
        "effect": (0.05, 0.08), "effect_of": "base load",
        "effect_model": 1 - next(m["effect"]["base_factor"] for m in params.ECM if "base_factor" in m["effect"]),
        "effect_source": "SAM_K K10: 108,930 kWh/yr, about 5-8% of the non-melt load"},
}

# ---------------------------------------------------------------- free-money thresholds
LF_NEAR_POINTS = 10        # ASSUMPTION: "within reach" of the LF incentive = within 10 LF points of its start
ADEETIE_ENERGY_PCT = 10    # PIB_ADEETIE


def _profile(p) -> ShopProfile:
    return ShopProfile.from_dict(p) if isinstance(p, dict) else p


def _days(month: str) -> int:
    y, m = (int(v) for v in month.split("-"))
    return calendar.monthrange(y, m)[1]


def _units(b: dict) -> float:
    return sum(b["zone_units"].values())


# ---------------------------------------------------------------- owner
def owner_card(profile, tariff_id: str, baseline_bills: list[dict], bill: dict,
               calibration: dict | None = None, benefit: dict | None = None) -> dict:
    """The owner's monthly card (docs/PRODUCT.md 3.3): this bill against the
    baseline calibrated from the pre-Galai bills, with the cluster norm and
    whether the numbers are measured (a real bill) or simulated (a synthetic
    unit's bill). `benefit` is the unit's fleet assessment (fleet.json
    units[k].benefit: level and coded reasons), passed through when known."""
    p = _profile(profile)
    cal = calibration or calibrate(p, baseline_bills)
    s = savings(cal, bill, profile=cal.get("profile", p))
    return {
        "unit": p.name, "tariff_id": tariff_id, "month": bill["month"],
        "marker": "synthetic" if bill.get("synthetic") else "measured",
        "savings": s,
        "benchmark": {"kwh_per_good_t": BENCHMARK["kwh_per_good_t"]},
        "calibration": {"confidence": cal.get("confidence"), "reasons": cal.get("reasons"),
                        "months": len(baseline_bills)},
        "benefit": benefit,
    }


# Re-plans in the simulated Galai month are solved to proof, not inside the API's 3 s
# budget: with HiGHS on one thread a proven solve is the same every run, so the
# published month does not depend on how busy the machine was (a 3 s limit gave
# Rajkot 5.30% and 5.46% on two identical runs).
OFFLINE_REPLAN_S = 300.0


def galai_month(key: str, month: str = "2026-04", seed: int = 0, guard: bool = False,
                baseline_bills: list[dict] | None = None, replan_limit_s: float = OFFLINE_REPLAN_S,
                policy: str = "replan") -> dict:
    """A synthetic bill for one month a fleet unit runs Galai (replan policy),
    billed like its pre-Galai year (simulator.year): same disturbances, monthly tonnage
    spread, PF draw, meter noise, standby on days off, and the ratchet history of that year.
    baseline_bills: that year's bills if already at hand (fleet.json), else simulated again.
    replan_limit_s: the solver limit for each re-plan (OFFLINE_REPLAN_S by default, so
    every re-plan is proven and the month reproduces exactly); the bill records how
    many re-plans ran and how many were not proven.
    policy="usual": the same month (same days, draws, PF and meter noise) run the usual way, for the
    saving the simulation knows (the M&V demo's truth)."""
    import random
    from .fleet import _year_job, unit
    from .planning import plan_day
    from .shop import from_profile, window_of
    from dataclasses import replace
    from .simulator import TONNAGE_SPREAD, _heats_per_furnace, _rng, draw_day, operating_dates, run_day
    from .baselines import as_moulds_come
    from .evaluate import month_bill
    u = unit(key)
    p, t = u["profile"], tariffs.load(u["tariff_id"])
    y, m = (int(v) for v in month.split("-"))
    # the month's good tonnage drawn the way simulator.year draws its months' (TONNAGE_SPREAD), one draw shared
    # by both policies, so the truth compares the same month; without it every month after the baseline year
    # would sit at the mean, and a bill model fitted on varied months reads a curved kWh-tonnes line as saving
    p = replace(p, good_t_month=p.good_t_month * random.Random(f"galai-month-tonnage|{p.name}|{t['id']}|{month}|{seed}")
                .uniform(1 - TONNAGE_SPREAD, 1 + TONNAGE_SPREAD))
    shop = from_profile(p)
    window = [tuple(w) for w in window_of(p.shifts)]
    op = set(operating_dates(dt.date(y, m, 1), 1, round(p.operating_days / 12))[0])
    plan = plan_day(p, t, None, {}, time_limit=120.0, why=False, month=m) if policy != "usual" else None
    rng = random.Random(f"galai-month|{p.name}|{t['id']}|{month}|{seed}")
    pf = min(0.995, rng.gauss(p.pf, 0.01))                # as simulator.year
    days_kw, good_t = [], 0.0
    replans = {"count": 0, "unproven": 0, "failures": 0, "time_limit_s": replan_limit_s}
    for d in range(1, _days(month) + 1):
        date = dt.date(y, m, d)
        if date in op:
            draw = draw_day(_rng("day", p.name, seed, date), shop, window, u["disturbances"], _heats_per_furnace(shop))
            res = run_day(p, t, policy, draw, u["disturbances"], m, plan=plan, standby_kw=u["standby_kw"], guard=guard,
                          live_limit=replan_limit_s, schedule=as_moulds_come(shop, window) if policy == "usual" else None)
            replans["count"] += res.replans
            replans["failures"] += res.replan_failures
            replans["unproven"] += sum(1 for r in res.replan_log if not r["proven"])
            good_t += res.tonnes / p.metal_per_good_t
            kw = res.kw
        else:
            kw = [u["standby_kw"]] * tariffs.SLOTS
        days_kw.append([max(0.0, v * (1 + rng.gauss(0, 0.005))) for v in kw])
    year_bills = baseline_bills if baseline_bills is not None else _year_job(key, seed)["bills"]
    rule = t["billing_demand"]
    basis_key = rule.get("ratchet_basis", "billing_demand")
    history = [{"billing_demand": b["billing_demand_kva"], "counted_md": b["billing_demand_inputs"]["md_counted_kva"],
                "recorded_md": b["md_kva"]}[basis_key] for b in year_bills]
    rec, _ = month_bill(t, month, days_kw, pf, p.contract_demand_kva, history, tonnage=good_t, operating_days=len(op))
    rec["policy"] = "usual" if policy == "usual" else "replan" + (" with peak guard" if guard else "")
    rec["replans"] = replans
    return {"bill": rec, "baseline_bills": year_bills}


# ---------------------------------------------------------------- auditor
def _cd_variant(r: dict) -> str:
    """Which wording the contract-demand flag takes (web: auditor.flag.contract_demand.<on|off>_<variant>)."""
    if r["direction"] == "lower":
        return "lower"
    if r["direction"] == "raise":
        if abs(r["saving_rs_year"]) < 0.5:       # no overrun yet, and the higher floor never binds
            return "raise_free"
        return "raise_saves" if r["saving_rs_year"] > 0 else "raise_costs"
    return "lowest" if r["recommended_kva"] == contract.safe_cd([r["max_md_kva"]], r["headroom_pct"] / 100,
                                                                r["step_kva"]) else "no_gain"


def _apfc(bills: list[dict], p: ShopProfile | None = None) -> dict | None:
    try:
        return apfc.row(bills, profile=p)
    except (ValueError, KeyError, ZeroDivisionError):   # bills without kWh and kVAh
        return None


def _flags(p: ShopProfile, t: dict, bills: list[dict], cd_rec: dict | None = None,
           pf_row: dict | None = None) -> list[dict]:
    """Free money visible on the bills (docs/PRODUCT.md 3.4): contract demand,
    load factor, zone-A demand, power factor. `applies` says whether the unit
    can act on it; `evidence` holds the bill numbers behind it."""
    out = []
    rule = t["billing_demand"]
    cd = bills[-1].get("contract_demand_kva") or p.contract_demand_kva
    r = cd_rec or contract.recommend(bills, cd, profile=p)
    out.append({
        "code": "contract_demand", "applies": r["direction"] != "keep",
        "evidence": {"variant": _cd_variant(r), "months": len(bills), "contract_demand_kva": cd,
                     "new_contract_demand_kva": r["recommended_kva"], "floor_pct": rule["cd_floor_pct"],
                     "floor_kva": rule["cd_floor_pct"] / 100 * cd, "months_at_floor": r["current"]["months_at_floor"],
                     "max_md_kva": r["max_md_kva"], "max_md_month": r["max_md_month"], "headroom_pct": r["headroom_pct"],
                     "months_over": r["current"]["months_over"],
                     "months_over_with_margin": r["current"]["months_over_with_margin"],
                     "rs_excess_year": r["current"]["excess_rs_year"],
                     "rs_change_year": abs(r["saving_rs_year"]), "saving_rs_year": r["saving_rs_year"],
                     "rs_fee": r["change"]["fee_rs"] or 0.0},
        "rule": r["rule"],
        "source": "; ".join(v for v in (t["provenance"].get("billing_demand", "")[:160],
                                        t["provenance"].get("excess_demand", "")[:160]) if v)})
    lf = [tariffs.load_factor_pct(_units(b), cd, 24 * b.get("days", _days(b["month"]))) for b in bills]
    inc = t.get("lf_incentive")
    out.append({
        "code": "load_factor",
        "applies": bool(inc) and max(lf) >= inc["from_pct"] - LF_NEAR_POINTS,
        "evidence": {"lf_pct_mean": sum(lf) / len(lf), "lf_pct_max": max(lf),
                     "incentive_from_pct": inc["from_pct"] if inc else None,
                     "incentive_cap_pct": inc["cap_pct"] if inc else None},
        "rule": ("LF incentive on energy charges from 75% LF (MERC_MYT p.784-785); 'applies' within "
                 f"{LF_NEAR_POINTS} points of it (ASSUMPTION)") if inc else "this tariff has no load-factor incentive",
        "source": t["provenance"].get("lf_incentive", "")[:200] if inc else t["id"]})
    over = [b for b in bills if b["md_kva"] > cd + 0.5]
    excess_rs = sum(tariffs.excess_demand_rs(t, b["md_kva"], b.get("contract_demand_kva") or cd,
                                             b["billing_demand_kva"]) for b in bills)
    out.append({
        "code": "contract_demand_exceeded", "applies": bool(over),
        "evidence": {"months_over": len(over), "months": len(bills), "contract_demand_kva": cd,
                     "max_md_kva": max(b["md_kva"] for b in bills), "max_excess_kva": max(
                         (b["md_kva"] - cd for b in over), default=0.0),
                     "rs_year_before_duty": excess_rs, "lakh_year": excess_rs / 1e5},
        "rule": "demand above contract demand is billed at the tariff's excess-demand rate (tariff excess_demand); "
                "the rupees are the year's bills priced with it",
        "source": t["provenance"].get("excess_demand", t["id"])[:240]})
    risk = tariffs.cd_revision_risk(t, {b["month"]: b["md_kva"] for b in bills}, cd)
    out.append({
        "code": "contract_demand_revision",
        "applies": bool(risk) and (risk["triggered"] or risk["one_more_triggers"]),
        "evidence": ({**({"variant": "triggered" if risk["triggered"] else "near"}
                         if risk["triggered"] or risk["one_more_triggers"] else {}),
                      "revised_kva": risk["revised_kva"] or 0.0,
                      "year": risk["worst_year"], "overruns": risk["worst_overruns"],
                      "trigger_overruns": risk["trigger_overruns"], "triggered": risk["triggered"],
                      "one_more_triggers": risk["one_more_triggers"], "by_year": risk["overruns_by_year"],
                      "year_kind": risk["year"]} if risk else {}),
        "rule": risk["rule"] if risk else "no contract-demand revision rule found for this tariff",
        "source": risk["source"] if risk else t["id"]})
    excl = rule.get("md_excluded_zones", [])
    zl = tariffs.zones(t, 1)
    from .shop import window_of, window_slots
    shift_slots = {x % tariffs.SLOTS for x in window_slots([tuple(w) for w in window_of(p.shifts)])}
    night_h = sum(1 for i in shift_slots if zl[i] in excl) * tariffs.SLOT_H
    out.append({
        "code": "zone_a_demand", "applies": bool(excl) and night_h > 0,
        "evidence": {"excluded_zones": excl,
                     "excluded_hours": ", ".join(_band_hours(t, 1, z) for z in excl) if excl else "",
                     "shift_hours_in_excluded_zones": night_h},
        "rule": "MD in the excluded zones does not count toward billing demand, so heats placed there do not "
                "raise the demand charge; it applies when the unit's shifts reach those hours" if excl
                else "every hour's MD counts in this tariff",
        "source": t["provenance"].get("billing_demand", "")[:200]})
    r = pf_row if pf_row is not None else _apfc(bills, p)
    pf = [b["kwh"] / b["kvah"] for b in bills if b.get("kvah")]
    pf_mean = r["pf_mean"] if r else (sum(pf) / len(pf) if pf else p.pf)
    out.append({
        "code": "power_factor", "applies": bool(r and r["flag"]),
        "evidence": ({"variant": "kvah" if t["billing_unit"] == "kVAh" else "kwh", "pf_mean": pf_mean,
                      "target": r["target_pf"], "added_kvar": r["added_kvar"], "rs_capex": 1e5 * r["capex_lakh"],
                      "rs_saving_year": 1e5 * r["saving_lakh_yr"], "payback_yr": r["payback_yr"] or 0.0,
                      "billing_unit": t["billing_unit"]} if r else
                     {"pf_mean": pf_mean, "target": apfc.TARGET_PF, "billing_unit": t["billing_unit"]}),
        "rule": ((f"PF from {r['pf_source']}. " if r else "")
                 + f"Raising the APFC target to PF {apfc.TARGET_PF} (ASSUMPTION, swept {min(apfc.TARGET_SWEEP)}-"
                 f"{max(apfc.TARGET_SWEEP)}): the unit's bills re-billed at it (kVAh and kVA fall by PF / target; "
                 f"the tariff's PF clause on kWh billing); 'applies' when it pays back within "
                 f"{apfc.PAYBACK_FLAG_YR:.0f} years (ASSUMPTION)"),
        "source": (r["pf_clause"] if r else t["id"])[:240]})
    return out


def _band_hours(t: dict, month: int, zone: str) -> str:
    return ", ".join(f"{b['start_h']:02.0f}:00-{b['end_h']:02.0f}:00"
                     for b in tariffs.season(t, month)["bands"] if b["zone"] == zone)



def _plan(p: ShopProfile, t: dict, time_limit: float) -> dict:
    from .planning import plan_day
    return plan_day(p, t, None, {}, time_limit=time_limit, why=False)


def _ecm_basis(p: ShopProfile, t: dict, calibration: dict | None, base: dict, time_limit: float):
    """The profile retrofit rows, the package and the ADEETIE test run on: the lower of nominal and measured
    energy. Retrofit effects are sourced as cuts on nominal energy; a calibrated unit above nominal keeps
    its excess (an open lid, poor practice) out of the retrofit's saving, and one below nominal is not
    credited with energy it does not use. The scheduler row stays on the profile as given (calibrated)."""
    nd = (calibration or {}).get("nominal_profile")
    if not nd:
        return p, base, {"code": "nominal_uncalibrated", "measured_above_nominal_pct": None,
                         "text": "applied to nominal energy: the profile's sourced priors (no calibration)"}
    nom = ShopProfile.from_dict(nd)
    nbase = _plan(nom, t, time_limit)
    gap = 100 * (base["numbers"]["kwh_t"] / nbase["numbers"]["kwh_t"] - 1)
    if gap >= 0:
        return nom, nbase, {"code": "nominal", "measured_above_nominal_pct": gap,
                            "text": f"applied to nominal energy (conservative): the unit's measured energy is "
                                    f"{gap:.1f}% above nominal"}
    return p, base, {"code": "measured", "measured_above_nominal_pct": gap,
                     "text": f"applied to the unit's measured energy (conservative): it is {-gap:.1f}% below nominal"}


def _ecm_row(name: str, capex: float, base: dict, plan: dict, p: ShopProfile) -> dict:
    r = ECM_RANGES[name]
    days = p.operating_days
    saving = (base["numbers"]["total_rs"] - plan["numbers"]["total_rs"]) * days / 1e5
    kwh_cut = 100 * (1 - plan["numbers"]["kwh_t"] / base["numbers"]["kwh_t"])
    lo, hi = (e / r["effect_model"] for e in r["effect"])
    if "capex_lakh_per_kw" in r:
        kw = melt_supply_kw(p)
        clo, chi = (c * kw for c in r["capex_lakh_per_kw"])
    else:
        clo, chi = r["capex_lakh"]
    s_lo, s_hi = saving * lo, saving * hi
    return {
        "name": name, "capex_lakh": capex, "capex_lakh_range": [clo, chi],
        "saving_lakh_yr": saving, "saving_lakh_yr_range": [s_lo, s_hi],
        "payback_yr": capex / saving if saving > 0 else None,
        "payback_yr_range": [clo / s_hi, chi / s_lo] if s_lo > 0 else None,
        "kwh_t_cut_pct": kwh_cut, "kwh_t_cut_pct_range": [kwh_cut * lo, kwh_cut * hi],
        "effect": {"model": r["effect_model"], "range": list(r["effect"]), "of": r["effect_of"]},
        "proven_optimal": plan["solver"]["proven_optimal"],
        "sources": {"capex": r["capex_source"], "effect": r["effect_source"]},
    }


def audit(profile, tariff_id: str, bills: list[dict], calibration: dict | None = None,
          time_limit: float = 60.0) -> dict:
    """The auditor's workbench for one unit (docs/PRODUCT.md 3.4): benchmark
    from its bills, free-money flags, and each retrofit alone on the unit's
    standing plan (year's typical day) with sourced capex and effect ranges,
    plus the package against ADEETIE's 10% energy test."""
    from .shop import from_profile
    p = _profile(profile)
    t = tariffs.load(tariff_id)
    good_t = sum(b["tonnage"] for b in bills)
    cd_rec = contract.recommend(bills, bills[-1].get("contract_demand_kva") or p.contract_demand_kva, profile=p)
    pf_row = _apfc(bills, p)
    base = _plan(p, t, time_limit)
    p_e, base_e, basis = _ecm_basis(p, t, calibration, base, time_limit)
    ecm = []
    for m in params.ECM:
        q, capex = with_ecm(p_e, (m["name"],))
        ecm.append(_ecm_row(m["name"], capex, base_e, _plan(q, t, time_limit), p_e) | {"basis": basis})
    ecm.sort(key=lambda e: e["payback_yr"] if e["payback_yr"] is not None else math.inf)
    q, capex = with_ecm(p_e, True)
    pkg = _plan(q, t, time_limit)
    pkg_saving = (base_e["numbers"]["total_rs"] - pkg["numbers"]["total_rs"]) * p_e.operating_days / 1e5
    pkg_cut = 100 * (1 - pkg["numbers"]["kwh_t"] / base_e["numbers"]["kwh_t"])
    vs = base.get("vs_usual") or {}
    shop = from_profile(p)
    out = {
        "unit": p.name, "tariff_id": tariff_id, "synthetic": any(b.get("synthetic") for b in bills),
        "benchmark": {
            "kwh_per_good_t": {"unit": sum(b["kwh"] for b in bills) / good_t, **BENCHMARK["kwh_per_good_t"]},
            "rs_per_good_t": {"unit": sum(b["charges"]["total"] for b in bills) / good_t,
                              "source": "the unit's bills: total charges / good tonnes"},
            "melt_kwh_per_t_liquid": {"unit": ((calibration or {}).get("fitted", {}).get("melt_kwh_per_t_liquid")
                                               or {}).get("value"),
                                      "unit_range": [((calibration or {}).get("fitted", {}).get("melt_kwh_per_t_liquid")
                                                      or {}).get(k) for k in ("low", "high")],
                                      **BENCHMARK["melt_kwh_per_t_liquid"]},
            "furnace_kwh_per_kg": BENCHMARK["furnace_kwh_per_kg"],
            "months": len(bills),
        },
        "utilisation": {"melt_utilisation_pct": 100 * shop.melt_utilisation(),
                        "definition": "daily melt kWh / (melt kW x shift hours), in % (results.json definitions)"},
        "flags": _flags(p, t, bills, cd_rec, pf_row),
        "apfc": pf_row,
        "contract_demand": {k: v for k, v in cd_rec.items() if k != "curve"} | {
            "curve": [{k: c[k] for k in ("cd_kva", "year_rs", "months_over", "months_over_with_margin", "allowed")}
                      for c in cd_rec["curve"]]},
        "scheduler": {"saving_lakh_yr": vs.get("saving_rs", 0.0) * p.operating_days / 1e5, "capex_lakh": 0.0,
                      "proven_optimal": base["solver"]["proven_optimal"],
                      "basis": "standing plan vs the usual day (B2), year's typical day, x operating days"},
        "ecm": ecm,
        "package": {"capex_lakh": capex, "saving_lakh_yr": pkg_saving,
                    "payback_yr": capex / pkg_saving if pkg_saving > 0 else None, "kwh_t_cut_pct": pkg_cut,
                    "adeetie_energy_pct": ADEETIE_ENERGY_PCT, "passes_adeetie_energy_test": pkg_cut >= ADEETIE_ENERGY_PCT,
                    "proven_optimal": pkg["solver"]["proven_optimal"], "basis": basis},
        "ecm_basis": basis,
        "sources": SOURCES,
    }
    return out


# ---------------------------------------------------------------- cluster and grid
CLUSTER_SCALE = {
    "Kolhapur": {
        "name": "Kolhapur-Sangli",
        "units": {"low": 250, "high": 400, "source": "BEE_MAP p.26-27 (~250, 2021); SAM_KOL p.5-6 (300, c.2012); "
                                                     "DTE26 (350-400, SECONDARY)"},
        "good_t_yr": {"low": 600_000, "high": 800_000, "source": "SAM_KOL p.7 (0.6 Mt, c.2012); DTE26 (~0.8 Mt, SECONDARY)"},
        "induction_share": {"low": 0.25, "high": 0.70, "source": "CONFLICT: BEE_MAP p.27 (cupola 75%, so induction ~25%) "
                                                                 "vs SAM_KOL p.8 (induction ~70%); both ends carried"},
        "evening_peak_zone": "D",
    },
}
DEFINITIONS = {
    "shiftable_mw": "Evening-peak MW moved: on a unit's typical operating day, the average kW the usual day (B2) "
                    "draws in the tariff's evening peak zone minus what Galai's standing plan draws there, in MW. "
                    "Base load is the same on both days, so the difference is melt load moved out of the peak. "
                    "Scaled to the cluster per tonne of good castings: MW per Mt/yr of induction tonnage.",
    "cluster_rs": "Energy-line saving per good tonne (fleet.json disturbed days, replan policy, the unit's headline "
                  "guard: usual rs_t minus replan rs_t; re-plans solved to fleet.json's fixed work limit) x induction "
                  "tonnage. Demand charges excluded.",
    "cluster_tco2_flat": "kWh per good tonne saved x CEA flat factor x induction tonnage (the claim).",
    "cluster_tco2_hourly": "The same with a secondary hourly grid shape (EMBER_26): upside only, never the claim; no "
                           "official hourly emission factor exists for India (CEA publishes annual factors).",
    "range": "low = fewest tonnes x least induction x the less favourable Kolhapur unit; high = the opposite ends.",
    "grid_value": "Value to the grid: on a unit's typical working day, the kWh the usual day (B2) buys in each "
                  "price band minus what Galai's standing plan buys there, priced at the exchange price for that "
                  "band (a proxy for the distribution company's marginal purchase cost), per good tonne, x induction "
                  "tonnage. low = the less favourable unit, price set and unpriced-hour end x low tonnage; high = "
                  "the opposite ends.",
    "reserve_window_mw": "Load moved out of 18:30-20:15, the time blocks where the state load despatch centre "
                         "reports the thinnest upward reserves: average kW, usual day minus plan, scaled like "
                         "evening-peak MW.",
}


def unit_shift(profile, tariff_id: str, month: int | None = None, zone: str | None = None,
               time_limit: float = 60.0) -> dict:
    """One unit's evening-peak MW moved and hourly CO2 change, plan vs usual day (DEFINITIONS)."""
    from .planning import _context, _numbers, plan_day
    p = _profile(profile)
    t = tariffs.load(tariff_id)
    m = month or 1
    _p, shop, window = _context(p, {})
    usual = _numbers(as_moulds_come(shop, window), shop, window, t, month, None)
    plan = plan_day(p, t, None, {}, time_limit=time_limit, why=False, month=month)
    zl = tariffs.zones(t, m)
    zone = zone or max(tariffs.season(t, m)["bands"], key=lambda b: (b["value"], b["end_h"]))["zone"]
    idx = [i for i, z in enumerate(zl) if z == zone]
    u_kw = sum(usual["load_kw"][i] for i in idx) / len(idx)
    p_kw = sum(plan["numbers"]["load_kw"][i] for i in idx) / len(idx)
    good_t_yr = shop.good_t_day * p.operating_days
    prices = grid.prices_for(tariff_id)
    return {
        "zone": zone, "zone_hours": _band_hours(t, m, zone),
        "usual_kw_in_zone": u_kw, "plan_kw_in_zone": p_kw, "shifted_mw": (u_kw - p_kw) / 1e3,
        "good_t_yr": good_t_yr, "mw_per_mt_yr": (u_kw - p_kw) / 1e3 / good_t_yr * 1e6,
        "tco2_t": {"usual": usual["tco2_t"], "plan": plan["numbers"]["tco2_t"]},
        "tco2_t_hourly": {"usual": usual["tco2_t_hourly"], "plan": plan["numbers"]["tco2_t_hourly"]},
        "kwh_t": {"usual": usual["kwh_t"], "plan": plan["numbers"]["kwh_t"]},
        "energy_rs_t": {"usual": usual["energy_rs_t"], "plan": plan["numbers"]["energy_rs_t"]},
        "proven_optimal": plan["solver"]["proven_optimal"],
        "grid": grid.unit_value(usual["load_kw"], plan["numbers"]["load_kw"], shop.good_t_day, p.operating_days,
                                prices) if prices else None,
    }


def cluster(fleet: dict, shifts: dict[str, dict] | None = None, name: str = "Kolhapur") -> dict:
    """Bottom-up cluster and grid view (P5) from the fleet units in that cluster."""
    sc = CLUSTER_SCALE[name]
    rows = {}
    for key, u in fleet["units"].items():
        if u["cluster"] != name:
            continue
        sh = (shifts or {}).get(key) or unit_shift(u["profile"], u["tariff_id"], zone=sc["evening_peak_zone"])
        pol = u["disturbed_days"][u["headline_guard"]]["policies"]
        rs_t = pol["usual"]["rs_t"] - pol["replan"]["rs_t"]
        rows[key] = {"name": u["name"], "rs_t_saving": rs_t,
                     "rs_t_saving_pct": pol["replan"]["energy_rs_t_saving_pct"],
                     "kwh_t_saving": pol["usual"]["kwh_t"] - pol["replan"]["kwh_t"],
                     "mw_per_mt_yr": sh["mw_per_mt_yr"], "shift": sh}
    if not rows:
        raise ValueError(f"no fleet unit in cluster {name}")
    ci = params.CEA["weighted_avg_tco2_mwh"]
    ind_lo = sc["good_t_yr"]["low"] * sc["induction_share"]["low"]
    ind_hi = sc["good_t_yr"]["high"] * sc["induction_share"]["high"]

    def span(f):
        vals = [f(r) for r in rows.values()]
        return min(vals), max(vals)

    rs_lo, rs_hi = span(lambda r: r["rs_t_saving"])
    mw_lo, mw_hi = span(lambda r: r["mw_per_mt_yr"])
    kwh_lo, kwh_hi = span(lambda r: r["kwh_t_saving"])
    hr_lo, hr_hi = span(lambda r: r["shift"]["tco2_t_hourly"]["usual"] - r["shift"]["tco2_t_hourly"]["plan"])
    gv = {k: r["shift"]["grid"] for k, r in rows.items() if r["shift"].get("grid")}
    gp = {v["prices"] for v in gv.values()}
    if len(gp) > 1:
        raise ValueError(f"cluster {name} mixes price sets {sorted(gp)}")
    return {
        "cluster": sc["name"], "synthetic_units": list(rows), "scale": sc,
        "induction_good_t_yr": {"low": ind_lo, "high": ind_hi},
        "rs_cr_yr": {"low": rs_lo * ind_lo / 1e7, "high": rs_hi * ind_hi / 1e7},
        "evening_peak_mw": {"low": mw_lo * ind_lo / 1e6, "high": mw_hi * ind_hi / 1e6,
                            "zone": sc["evening_peak_zone"]},
        "tco2_yr_flat": {"low": kwh_lo * ci / 1e3 * ind_lo, "high": kwh_hi * ci / 1e3 * ind_hi},
        "tco2_yr_hourly_upside": {"low": hr_lo * ind_lo, "high": hr_hi * ind_hi},
        "units": rows, "definitions": DEFINITIONS, "sources": SOURCES,
        "basis": "energy charges only; demand charges are excluded from the cluster figure",
        "replan_node_limit": fleet.get("replan_node_limit"),
        "grid": {**grid.cluster_value(gv, ind_lo, ind_hi, gp.pop()), "units": list(gv),
                 "basis_check": _basis_check(rows, gv)} if gv else None,
    }


def _basis_check(rows: dict, gv: dict) -> dict:
    """The grid value is a typical-day figure; per unit, the disturbed days' energy-line saving per tonne (re-planned,
    the cluster_rs basis) as a share of the typical day's, so a reader can see how far the typical day overstates."""
    out = {}
    for k in gv:
        e = rows[k]["shift"].get("energy_rs_t")
        typ = e["usual"] - e["plan"] if e else None
        out[k] = {"name": rows[k]["name"], "typical_rs_t_saving": typ, "disturbed_rs_t_saving": rows[k]["rs_t_saving"],
                  "ratio": rows[k]["rs_t_saving"] / typ if typ else None}
    return out


# ---------------------------------------------------------------- galai views -> data/views.json
SIMULATED = ("simulated: synthetic units, bills made by the shop simulator and priced by the tariff engine; "
             "model output, not a measured result")


def _unit_views(key: str, u: dict, month: str) -> dict:
    gm = galai_month(key, month, guard=u["headline_guard"] == "guard", baseline_bills=u["year"]["bills"])
    card = owner_card(u["profile"], u["tariff_id"], u["year"]["bills"], gm["bill"], benefit=u.get("benefit"))
    card["bill"] = gm["bill"]
    shift = unit_shift(u["profile"], u["tariff_id"]) if u["cluster"] in CLUSTER_SCALE else None
    return {"owner": card, "audit": audit(u["profile"], u["tariff_id"], u["year"]["bills"], u["calibration"]),
            "shift": shift}


def build(fleet: dict, month: str = "2026-04", keys: list[str] | None = None) -> dict:
    """Owner card, audit and cluster blocks for every fleet unit (all synthetic)."""
    import time
    from concurrent.futures import ProcessPoolExecutor
    t0 = time.time()
    keys = keys or list(fleet["units"])
    with ProcessPoolExecutor(max_workers=default_workers()) as ex:
        jobs = {k: ex.submit(_unit_views, k, fleet["units"][k], month) for k in keys}
        units = {k: j.result() for k, j in jobs.items()}
    shifts = {k: v["shift"] for k, v in units.items() if v["shift"]}
    out = {"synthetic": True, "month": month, "simulated": SIMULATED, "units": units,
           "cluster": cluster(fleet, shifts), "definitions": DEFINITIONS, "sources": SOURCES}
    # the run time is printed, not stored, so two runs give a byte-identical file
    out_seconds = round(time.time() - t0, 1)
    return out, out_seconds

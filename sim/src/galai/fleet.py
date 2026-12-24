"""The synthetic fleet (docs/PRODUCT.md 10) and onboarding from the wizard's answers (3.1).

No foundry shares its bills or load data, so Galai is shown on five
synthetic units, one per cluster the deck names, each sized from published
cluster profiles. They are labelled synthetic wherever they appear. Each unit
is written as the onboarding wizard's answers (FORMS), so it reaches the model
the way a real unit would: onboard(form) -> ShopProfile, then its synthetic
year of bills (simulator.year) goes to calibration (row 4).

Sources (full table with status in the row 5 research notes; page = PDF page):
    TERI12-KOL   TERI 2012, Cluster Profile Report: Kolhapur Foundry Industry, for SIDBI
                 (development.sidbi.in/files/posts/Cluster-Profile-Report---Kolhapur-(Foundry)-Cluster.pdf)
    TERI15-RAJ   TERI 2015, Cluster Profile Report: Rajkot foundries, SAMEEEKSHA
                 (sameeeksha.org/pdf/clusterprofile/Rajkot_Foundries_Gujarat.pdf)
    TERI-RAJ-DD  TERI/SDC, 'Deep dive' approach, Rajkot engineering cluster, 2015-17
                 (sameeeksha.org/pdf/Deep-Dive-approach-Rajkot-engg-cluster.pdf)
    TERI15-BEL   TERI 2015, Cluster Profile: Belgaum foundries, SAMEEEKSHA
                 (sameeeksha.org/pdf/clusterprofile/Belgaum_Foundries_Karnataka.pdf)
    TERI18-AGRA  TERI 2018, Energy Profile: Agra Foundry Cluster, SSEF
                 (sameeeksha.org/pdf/clusterprofile/Agra-Foundry-Cluster.pdf)
    SAM_K        SAMEEEKSHA Kolhapur unit case studies K1-K10 (params.SOURCES)
"""

import math
from dataclasses import replace

from .workers import default_workers
from . import params
from .profile import Furnace, Grade, Moulding, ShopProfile, Supply, archetype, validate
from .simulator import DEDICATED_FEEDER, Disturbances

SOURCES = {
    "TERI12-KOL": "TERI 2012, Cluster Profile Report: Kolhapur Foundry Industry (SIDBI), "
                  "development.sidbi.in/files/posts/Cluster-Profile-Report---Kolhapur-(Foundry)-Cluster.pdf",
    "TERI15-RAJ": "TERI 2015, Cluster Profile Report: Rajkot foundries (SAMEEEKSHA), "
                  "sameeeksha.org/pdf/clusterprofile/Rajkot_Foundries_Gujarat.pdf",
    "TERI-RAJ-DD": "TERI/SDC, 'Deep dive' approach, Rajkot engineering cluster, 2015-17, "
                   "sameeeksha.org/pdf/Deep-Dive-approach-Rajkot-engg-cluster.pdf",
    "TERI15-BEL": "TERI 2015, Cluster Profile: Belgaum foundries (SAMEEEKSHA), "
                  "sameeeksha.org/pdf/clusterprofile/Belgaum_Foundries_Karnataka.pdf",
    "TERI18-AGRA": "TERI 2018, Energy Profile: Agra Foundry Cluster (SSEF), "
                   "sameeeksha.org/pdf/clusterprofile/Agra-Foundry-Cluster.pdf",
}

# ---------------------------------------------------------------- onboarding
# What the wizard asks (3.1), and what "I don't know" falls back to: the
# Kolhapur archetype's sourced values (params.ARCHETYPE).
DEFAULTS = {
    "operating_days":        params.ARCHETYPE["operating_days"],
    "shifts":                [list(params.ARCHETYPE["moulding_shift"])],
    "furnace_type":          params.ARCHETYPE["furnace_type"],
    "furnace_kw_per_t":      params.ARCHETYPE["furnace_kw_per_t"],
    "melt_kwh_per_t_liquid": params.ARCHETYPE["melt_kwh_per_t_liquid"],
    "casting_yield":         params.ARCHETYPE["casting_yield"],
    "base_kwh_per_good_t":   params.ARCHETYPE["base_kwh_per_good_t"],
    "pf":                    params.ARCHETYPE["pf_baseline"],
    "mould_buffer_h":        params.ARCHETYPE["mould_buffer_h"],
    "mould_cap_factor":      params.ARCHETYPE["mould_cap_factor"],
    "mould_max_waiting_heats": 1.5,          # the archetype's 1.5 t floor cap for 1 t heats
    "cold_start_frac":       params.ARCHETYPE["cold_start_frac"],
    "cold_gap_h":            params.ARCHETYPE["cold_gap_h"],
    "holding_frac":          params.ARCHETYPE["holding_frac"],
    "max_hold_min":          params.ARCHETYPE["max_hold_min"],
    "tap_recharge_min":      params.ARCHETYPE["tap_recharge_min"],
    "grades":                [{"name": "Grey iron", "share": 1.0}],
    "off_shift_kw":          0.0,             # standby outside the shift; calibration (row 4) fits it from the bills
}
GRADE_KWH_FACTOR = {"Grey iron": 1.0, "SG iron": params.SG_IRON[1]}
GRADE_CAN_HOLD = {"Grey iron": True, "SG iron": params.SG_IRON[2]}


def _get(form: dict, path: str, used: dict, src: str | None = None, key: str | None = None):
    """A wizard answer, or the default with a note of where it came from."""
    d = form
    for k in path.split("."):
        d = d.get(k) if isinstance(d, dict) else None
        if d is None:
            break
    if d is None or d == "unknown":
        key = key or path.split(".")[-1]
        used[path] = f"default (Kolhapur archetype, params.ARCHETYPE '{key}')"
        return DEFAULTS[key]
    used[path] = src or "owner"
    return d


def onboard(form: dict) -> tuple[ShopProfile, dict]:
    """The wizard's answers -> a ShopProfile, and where each value came from.

    form = {
      "unit":       {"name", "cluster", "tariff_id"},
      "furnaces":   [{"id", "capacity_t", "rated_kw", "type", "has_lid", "supply"}, ...]
                    or {"count", "capacity_t", "rated_kw", "type", "has_lid"}  (identical furnaces on supply "S1")
      "supplies":   [{"id", "kind": "shared"|"changeover", "kw"}]   default: one shared supply, no cap below the sum
      "shop_floor": {"shifts": [["07:00", "23:00"]], "mould_buffer_h", "mould_cap_factor",
                     "mould_rate_t_h", "mould_max_waiting_heats", "grades": [{"name", "share"}]}
      "output":     {"good_t_month", "operating_days"}
      "bill":       {"pf", "contract_demand_kva"}                    from the bill, if the owner has one
      "priors":     {"melt_kwh_per_t_liquid", "casting_yield", "base_kwh_per_good_t", "off_shift_kw", ...}
                    (off_shift_kw: standby load outside the shift, lights, office, cooling water)
                    calibration (row 4) overwrites these from the bills
      "sources":    {path: "where this answer comes from"}            for the synthetic fleet
    }
    Any answer left out or "unknown" takes the archetype default, and the
    second return value says so for every field ("owner", a source, or "default").
    """
    used: dict[str, str] = {}
    srcs = form.get("sources", {})
    g = lambda path, key=None: _get(form, path, used, srcs.get(path), key)
    name = form["unit"]["name"]
    good_t_month = form["output"]["good_t_month"]
    used["output.good_t_month"] = srcs.get("output.good_t_month", "owner")
    days = g("output.operating_days")
    shifts = tuple(tuple(s) for s in g("shop_floor.shifts"))
    ftype = g("furnaces.type", "furnace_type") if isinstance(form["furnaces"], dict) else None
    fs = form["furnaces"]
    if isinstance(fs, dict):
        cap = fs["capacity_t"]
        kw = fs.get("rated_kw") or cap * DEFAULTS["furnace_kw_per_t"]
        if not fs.get("rated_kw"):
            used["furnaces.rated_kw"] = "default (0.7 MW per t, params.ARCHETYPE 'furnace_kw_per_t')"
        furnaces = tuple(Furnace(id=chr(ord("A") + k), capacity_t=cap, rated_kw=kw, type=ftype,
                                 has_lid=bool(fs.get("has_lid", False)), supply=fs.get("supply", "S1"))
                         for k in range(fs["count"]))
    else:
        furnaces = tuple(Furnace(id=f["id"], capacity_t=f["capacity_t"],
                                 rated_kw=f.get("rated_kw") or f["capacity_t"] * DEFAULTS["furnace_kw_per_t"],
                                 type=f.get("type", DEFAULTS["furnace_type"]), has_lid=bool(f.get("has_lid", False)),
                                 supply=f.get("supply", "S1")) for f in fs)
    supplies = tuple(Supply(s["id"], s.get("kind", "shared"), s.get("kw")) for s in form.get("supplies", ())) \
        or (Supply("S1", "shared", None),)
    used.setdefault("supplies", srcs.get("supplies", "owner" if form.get("supplies") else "default: one shared supply"))
    melt = g("priors.melt_kwh_per_t_liquid")
    yld = g("priors.casting_yield")
    grades_in = g("shop_floor.grades")
    grades = tuple(Grade(x["name"], x["share"], melt * GRADE_KWH_FACTOR.get(x["name"], 1.0),
                         can_hold=x.get("can_hold", GRADE_CAN_HOLD.get(x["name"], True))) for x in grades_in)
    from .shop import window_of, window_slots
    shift_h = len(window_slots(window_of(shifts))) / 4
    good_t_day = good_t_month * 12 / days
    base_kw = g("priors.base_kwh_per_good_t") * good_t_day / shift_h
    pf = g("bill.pf")
    cd = (form.get("bill") or {}).get("contract_demand_kva")
    if cd is None:        # DERIVED, as the archetype: what the melt supply and base load can draw, up to 50 kVA
        from .profile import melt_supply_kw
        probe = ShopProfile(name, good_t_month, days, furnaces, grades, shifts, Moulding(1, 1), base_kw, pf, 1.0,
                            supplies)
        cd = math.ceil(round((melt_supply_kw(probe) + base_kw) / pf / 50, 9)) * 50
        used["bill.contract_demand_kva"] = "derived: (melt supply kW + base kW) / PF, rounded up to 50 kVA"
    else:
        used["bill.contract_demand_kva"] = srcs.get("bill.contract_demand_kva", "owner (bill)")
    heat_t = max(f.capacity_t for f in furnaces)
    moulding = Moulding(cap_factor=g("shop_floor.mould_cap_factor"), buffer_h=g("shop_floor.mould_buffer_h"),
                        rate_t_h=(form.get("shop_floor") or {}).get("mould_rate_t_h"),
                        max_waiting_t=g("shop_floor.mould_max_waiting_heats") * heat_t)
    p = ShopProfile(
        name=name, good_t_month=good_t_month, operating_days=days, furnaces=furnaces, grades=grades, shifts=shifts,
        moulding=moulding, base_load_kw=base_kw, pf=pf, contract_demand_kva=cd, supplies=supplies,
        metal_per_good_t=1 / yld, draw_shape="rated", cold_start_frac=g("priors.cold_start_frac"),
        cold_gap_h=g("priors.cold_gap_h"), holding_frac=g("priors.holding_frac"),
        max_hold_min=g("priors.max_hold_min"), tap_recharge_min=g("priors.tap_recharge_min"),
        off_shift_kw=g("priors.off_shift_kw"),
        sources={k: v for k, v in used.items()},
    )
    validate(p)
    return p, used


# ---------------------------------------------------------------- the five units
# Each value is the wizard answer a unit like this would give; its source or
# ASSUMPTION label sits next to it in "sources". Values the wizard leaves out
# take the archetype default (and onboard() records that).
FORMS = {
    "kolhapur_medium": {
        "unit": {"name": "Kolhapur medium unit, 2 x 1 t on a shared supply (synthetic)", "cluster": "Kolhapur",
                 "tariff_id": "msedcl/ht-ia/2026-04-01"},
        "furnaces": {"count": 2, "capacity_t": 1.0, "rated_kw": 700, "type": "thyristor"},
        "supplies": [{"id": "S1", "kind": "shared", "kw": 1400}],
        "output": {"good_t_month": 240, "operating_days": 300},
        "shop_floor": {"shifts": [["07:00", "23:00"]]},
        "sources": {"output.good_t_month": "the archetype (params.ARCHETYPE, docs/PRODUCT.md 7.1)",
                    "furnaces": "the archetype", "supplies": "the archetype (SAM_K K5 topology)",
                    "shop_floor.shifts": "ASSUMPTION (NOT FOUND), the archetype's two moulding shifts",
                    "output.operating_days": "ASSUMPTION (NOT FOUND), the archetype's"},
        "feeder": "town", "priors": {"off_shift_kw": 0.0},
    },
    "kolhapur_small": {
        "unit": {"name": "Kolhapur small unit, one 500 kg furnace (synthetic)", "cluster": "Kolhapur",
                 "tariff_id": "msedcl/ht-ia/2026-04-01"},
        "furnaces": {"count": 1, "capacity_t": 0.5, "rated_kw": 350, "type": "thyristor"},
        "supplies": [{"id": "S1", "kind": "changeover"}],
        "output": {"good_t_month": 60, "operating_days": 300},
        "shop_floor": {"shifts": [["08:00", "20:00"]], "mould_rate_t_h": 0.5},
        "sources": {
            "furnaces": "500 kg / 350 kW: SAM_K K3 (the furnace K3 replaced)",
            "output.good_t_month": "60 t/month = 720 t/yr: TERI12-KOL p.15 small band (<= 1,000 t/yr, 65% of ~300 "
                                   "units); p.17 'many units produce between 50 and 200 tonnes of castings per month'",
            "shop_floor.shifts": "ASSUMPTION (NOT FOUND): one 12 h shift",
            "shop_floor.mould_rate_t_h": "ASSUMPTION: the crew moulds at 0.5 t of metal per hour and stops when "
                                         "the floor is full; at the even pace (0.27 t/h) no 500 kg heat could be "
                                         "poured inside the 1 h mould wait",
            "priors.off_shift_kw": "ASSUMPTION: 10 kW outside the shift (lights, office, cooling water)",
        },
        "feeder": "town", "priors": {"off_shift_kw": 10.0},
    },
    "rajkot_shared3": {
        "unit": {"name": "Rajkot unit, 3 x 500 kg on one shared supply (synthetic)", "cluster": "Rajkot",
                 "tariff_id": "gerc/htp-i/2026-04-01"},
        "furnaces": {"count": 3, "capacity_t": 0.5, "rated_kw": 350, "type": "thyristor"},
        "supplies": [{"id": "S1", "kind": "shared", "kw": 900}],
        "output": {"good_t_month": 125, "operating_days": 300},
        "shop_floor": {"shifts": [["07:00", "23:00"]]},
        "sources": {
            "furnaces": "500 kg: 'most common size of the furnace is 500 kg' (300 kg-3 t), TERI15-RAJ p.9; "
                        "kW NOT FOUND for Rajkot: 0.7 MW/t as the archetype",
            "supplies": "ASSUMPTION: one supply feeding three crucibles is SAM_K K5's (Kolhapur) layout, not found "
                        "for Rajkot; cap 900 kW lets two crucibles melt at full power and a third hold",
            "output.good_t_month": "125 t/month = 1,500 t/yr: TERI-RAJ-DD p.4, 49 of 110 audited units make "
                                   "500-2,000 t/yr; TERI15-RAJ p.11: 1,000 t/yr uses 1.1 GWh",
            "shop_floor.shifts": "ASSUMPTION (NOT FOUND)",
            "priors.off_shift_kw": "ASSUMPTION: 15 kW outside the shift (lights, office, cooling water)",
            "feeder": "ASSUMPTION: outage rates from MSEDCL D5 (PGVCL D5 not read)",
        },
        "feeder": "town", "priors": {"off_shift_kw": 15.0},
    },
    "belagavi_changeover": {
        "unit": {"name": "Belagavi unit, 2 x 500 kg on a changeover supply (synthetic)", "cluster": "Belagavi",
                 "tariff_id": "kerc/ht-2a/2026-04-01"},
        "furnaces": {"count": 2, "capacity_t": 0.5, "rated_kw": 550, "type": "thyristor"},
        "supplies": [{"id": "S1", "kind": "changeover"}],
        "output": {"good_t_month": 125, "operating_days": 300},
        "shop_floor": {"shifts": [["07:00", "23:00"]]},
        "sources": {
            "furnaces": "'most common furnace 500 kg (550 kW)', TERI15-BEL p.9",
            "supplies": "ASSUMPTION: one supply switched between two crucibles (the common layout, foundry research "
                        "notes; not found for Belagavi)",
            "output.good_t_month": "125 t/month: TERI15-BEL p.7, 60 of ~160 units make 100-150 t/month",
            "shop_floor.shifts": "ASSUMPTION (NOT FOUND)",
            "feeder": "ASSUMPTION: outage rates from MSEDCL D5 (HESCOM reliability not read)",
        },
        "feeder": "town", "priors": {"off_shift_kw": 0.0},
    },
    "agra_night": {
        "unit": {"name": "Agra unit, 2 x 1 t on a shared supply, night and morning shifts (synthetic)",
                 "cluster": "Agra", "tariff_id": "uppcl/hv-2/2026-07-02"},
        "furnaces": {"count": 2, "capacity_t": 1.0, "rated_kw": 700, "type": "thyristor"},
        "supplies": [{"id": "S1", "kind": "shared", "kw": 1400}],
        "output": {"good_t_month": 250, "operating_days": 300},
        "shop_floor": {"shifts": [["22:00", "06:00"], ["06:00", "14:00"]]},
        "sources": {
            "furnaces": "1,000 kg is one of Agra's sizes ('300 kg, 500 kg, and 1000 kg'), TERI18-AGRA p.11, p.13; "
                        "kW NOT FOUND: 0.7 MW/t as the archetype (batch ~60 min, 40-80, TERI18-AGRA p.11). A 1 t + "
                        "500 kg pair plans but does not prove optimal in 120 s (gap 4.5%), so two equal crucibles",
            "supplies": "ASSUMPTION: one shared supply, both crucibles at full power (NOT FOUND)",
            "output.good_t_month": "250 t/month: TERI18-AGRA p.10, the Medium band (15 units at 250 t/month); "
                                   "Medium and Large units melt by induction (p.15)",
            "shop_floor.shifts": "ASSUMPTION (NOT FOUND): night and morning shifts, 22:00-14:00, so UPPCL's night "
                                 "(winter 23-05) and morning (summer 05-10) bands are in reach. A round-the-clock unit "
                                 "plans correctly but its day does not prove optimal in 300 s (gap 1.6%)",
            "unit.tariff_id": "ASSUMPTION: DVVNL area on the UPERC HV-2 schedule; Agra city is supplied by the "
                              "Torrent Power franchise (TERI18-AGRA p.14), whose billing was not checked",
            "feeder": "ASSUMPTION: outage rates from MSEDCL D5 (DVVNL reliability not read)",
        },
        "feeder": "town", "priors": {"off_shift_kw": 0.0},
    },
}


def unit(key: str) -> dict:
    """A fleet unit: its onboarded profile, tariff id, disturbance rates and
    standby load, with where each value came from."""
    form = FORMS[key]
    profile, used = onboard(form)
    dist = Disturbances(**DEDICATED_FEEDER) if form["feeder"] == "dedicated" else Disturbances()
    return {"key": key, "cluster": form["unit"]["cluster"], "tariff_id": form["unit"]["tariff_id"],
            "profile": profile, "provenance": used, "disturbances": dist, "standby_kw": profile.off_shift_kw,
            "form": form, "synthetic": True}


def units() -> list[dict]:
    return [unit(k) for k in FORMS]


def matches_archetype() -> bool:
    """The Kolhapur medium unit onboards to the archetype (the regression fixture's sibling)."""
    a = archetype()
    p = unit("kolhapur_medium")["profile"]
    keep = lambda x: replace(x, name="", sources={})
    return keep(a) == keep(p)


# ---------------------------------------------------------------- the fleet run (galai fleet -> data/fleet.json)
DISTURBED_START = "2026-04-01"          # disturbed days run from the FY2026-27 tariff's start
YEAR_START = "2025-04"               # the pre-Galai year of bills


def _seasons(tariff: dict, pf: float, months) -> dict[int, int]:
    """Month -> the first month with the same prices (one standing plan per ToD season)."""
    from .tariff import kwh_price
    first: dict[tuple, int] = {}
    out = {}
    for m in sorted(set(months)):
        key = tuple(round(v, 9) for v in kwh_price(tariff, pf, None, m))
        out[m] = first.setdefault(key, m)
    return out


def _profile(u: dict, cold_gap_h: float | None):
    """The unit's profile, or a copy with another cold-start gap (the cold_gap_h sweep)."""
    from dataclasses import replace
    return u["profile"] if cold_gap_h is None else replace(u["profile"], cold_gap_h=cold_gap_h)


def _disturbed_chunk(key: str, dates: list[str], plans: dict[int, dict], seed: int, live_limit: float,
                     guard: bool, node_limit: int | None = None, cold_gap_h: float | None = None,
                     mould_stop: str | None = None) -> list[dict]:
    """One month of disturbed days; cold_gap_h and mould_stop run the unit at another cold-start gap or under the
    other moulding-stop rule (the usual day and the plan only: re-plans never use it)."""
    import datetime as dt
    from dataclasses import replace
    from .simulator import POLICIES, disturbed_days
    from .tariff import load
    u = unit(key)
    dist = u["disturbances"] if mould_stop is None else replace(u["disturbances"], usual_on_mould_stop=mould_stop)
    pols = POLICIES if mould_stop is None else tuple(p for p in POLICIES if p != "replan")
    return disturbed_days(_profile(u, cold_gap_h), load(u["tariff_id"]), [dt.date.fromisoformat(d) for d in dates], plans,
                          seed=seed, dist=dist, policies=pols, standby_kw=u["standby_kw"], live_limit=live_limit,
                          guard=guard, replan_node_limit=node_limit)


def _plan_job(key: str, month: int, limit: float, node_limit: int | None = None,
              cold_gap_h: float | None = None) -> dict:
    from .planning import plan_day
    from .tariff import load
    u = unit(key)
    return plan_day(_profile(u, cold_gap_h), load(u["tariff_id"]), None, {}, time_limit=limit, why=False, month=month,
                    node_limit=node_limit)


# Reproducible reports (row 3c): HiGHS stops on branch-and-bound nodes, not the
# clock, so fleet.json is the same on any machine load. 100 nodes prove 98-99%
# of re-plans on Agra and Rajkot (median 0.1-0.3 s; 500 and 2,000 prove no more);
# standing plans get room to prove. Wall-clock times go to fleet_timing.json.
REPLAN_NODE_LIMIT = 100
STANDING_NODE_LIMIT = 20000
TIMING_KEYS = ("day_seconds_max", "replan_wall_s")

# The cold-start gap is an ASSUMPTION (NOT FOUND; params.ARCHETYPE["cold_gap_h"], 2 h on every unit). The fleet
# build re-runs each unit's standing plans and disturbed days (headline guard reading, same days and draws) at
# these gaps too; fleet.json keeps the figures the documents quote, per gap (cold_gap_sweep).
COLD_GAP_SWEEP_H = (2.5, 3.0)
# What a shop with no re-plan does with its heats after a moulding stop is an ASSUMPTION too
# (simulator.Disturbances.usual_on_mould_stop). The build also runs each unit under the other rule (headline guard
# reading, same days and draws; the usual day and the plan re-run, the re-plans are the same) as mould_stop_sweep.


def _other_rule(u: dict) -> str:
    from .simulator import MOULD_STOP_RULES
    return next(r for r in MOULD_STOP_RULES if r != u["disturbances"].usual_on_mould_stop)


def sweep_figures(s: dict) -> dict:
    """The figures a sweep keeps from one summarise() reading: no wall-clock values."""
    P = s["policies"]
    pick = lambda d: {k: d[k] for k in ("mean", "p5", "p95")}
    return {"days": s["days"], "months": s["months"], "policies": {
        pol: {"energy_rs_t_saving_pct": pick(P[pol]["energy_rs_t_saving_pct"]),
              "bill_rs_t_saving_pct": pick(P[pol]["bill_rs_t_saving_pct"]),
              "kwh_t_saving_pct": pick(P[pol]["kwh_t_saving_pct"]),
              "heats_short_per_day": P[pol]["heats_short_per_day"]} for pol in P}}

# The per-unit benefit assessment (row 3c, for the audit and owner views).
# ASSUMPTION: thresholds on the headline reading's whole-bill and energy-line
# savings (replan against the usual day); the reasons quote the numbers.
BENEFIT_RULE = {
    "good": "whole bill >= 2% a month and energy lines >= 2% a day",
    "moderate": "whole bill >= 0.5% a month, or energy lines >= 1.5% a day with the whole bill not worse",
    "low": "otherwise",
    "basis": "fleet.json disturbed days, headline reading, replan policy against the usual day; thresholds ASSUMPTION",
}


def _reason(code: str, text: str, **params) -> dict:
    return {"code": code, "params": params, "text": text}


# benefit reason codes (the views translate them; params as named):
#   savings        energy_pct, bill_pct, reading, other_bill_pct, other_reading
#   md_rise        usual_kva, galai_kva
#   heats_lost     extra_per_day
#   one_crucible   (none)
#   high_melt_use  melt_use_pct
def benefit(u: dict) -> dict:
    """low / moderate / good, with the reasons ({code, params, text}), from a unit's fleet results."""
    head = u["headline_guard"]
    other = "no_guard" if head == "guard" else "guard"
    P = u["disturbed_days"][head]["policies"]
    r, us = P["replan"], P["usual"]
    bill, energy = r["bill_rs_t_saving_pct"]["mean"], r["energy_rs_t_saving_pct"]["mean"]
    bill_other = u["disturbed_days"][other]["policies"]["replan"]["bill_rs_t_saving_pct"]["mean"]
    if bill >= 2 and energy >= 2:
        level = "good"
    elif bill >= 0.5 or (energy >= 1.5 and bill >= 0):
        level = "moderate"
    else:
        level = "low"
    reasons = [_reason("savings", f"energy lines {energy:.1f}% a day; whole bill {bill:.1f}% a month "
                                  f"({head.replace('_', ' ')} reading; {bill_other:.1f}% with {other.replace('_', ' ')})",
                       energy_pct=round(energy, 2), bill_pct=round(bill, 2), reading=head,
                       other_bill_pct=round(bill_other, 2), other_reading=other)]
    if bill < 0:
        reasons.append(_reason("md_rise", f"on disturbed days the month's billed demand rises: "
                                          f"{us['billing_demand_kva']:,.0f} kVA on the usual day against "
                                          f"{r['billing_demand_kva']:,.0f} kVA with Galai",
                               usual_kva=round(us["billing_demand_kva"]), galai_kva=round(r["billing_demand_kva"])))
    extra = r["heats_short_per_day"] - us["heats_short_per_day"]
    if extra > 0.02:
        reasons.append(_reason("heats_lost", f"{extra:.2f} more heats a day are not melted than on the usual day",
                               extra_per_day=round(extra, 2)))
    prof = u["profile"]
    used = [f for f in prof["furnaces"] if f.get("available", True)]
    sup = {s["id"]: s for s in prof["supplies"]} if prof.get("supplies") else {}
    one_at_a_time = len(used) < 2 or (len({f.get("supply") for f in used}) == 1
                                      and sup.get(used[0].get("supply"), {}).get("kind") == "changeover")
    if one_at_a_time:
        reasons.append(_reason("one_crucible", "one crucible draws at a time, so there is little room to move heats"))
    use = u["shop"]["melt_utilisation_pct"]
    if use >= 50:
        reasons.append(_reason("high_melt_use", f"melt use {use:.0f}%: little spare furnace time to move heats into",
                               melt_use_pct=round(use)))
    return {"level": level, "reasons": reasons, "bill_saving_pct": bill, "energy_saving_pct": energy}


def _year_job(key: str, seed: int) -> dict:
    from .simulator import year
    from .tariff import load
    u = unit(key)
    return year(u["profile"], load(u["tariff_id"]), start=YEAR_START, seed=seed, dist=u["disturbances"],
                standby_kw=u["standby_kw"])


def calibrate_unit(u: dict, yr: dict) -> dict:
    """Row 4's calibration on the unit's synthetic bills, against the truth they came from.
    The owner's hint is the onboarding profile with the energy priors left at the archetype's."""
    try:
        from .calibrate import calibrate
    except ImportError:
        return {"status": "pending: calibrate() arrives with row 4 (s4-calibration)"}
    hint = u["profile"]
    res = calibrate(hint, yr["bills"])
    tr = yr["truth"]
    fit = res["fitted"]
    out = {"status": "done", "confidence": res.get("confidence"), "reasons": res.get("reasons"),
           "residual_pct": res.get("residual_pct"),
           "tolerance_pct": res.get("tolerance_pct"),
           "fitted": fit, "truth": {k: tr[k] for k in ("melt_kwh_per_good_t", "furnace_kwh_per_good_t", "base_kw",
                                                     "off_shift_kw", "off_shift_kw_realised")}}
    err = {}
    # off_shift_kw is compared with the standby setting; off_shift_kw_realised (standby plus heats
    # and base load run late into overtime, which calibration's model has no term for) is kept to read
    for k in ("melt_kwh_per_good_t", "furnace_kwh_per_good_t", "base_kw", "off_shift_kw"):
        if k in fit and tr.get(k) is not None:
            v, t = fit[k]["value"], tr[k]
            err[k] = {"abs": v - t, "pct": 100 * (v - t) / t if t else None,
                      "inside_range": fit[k].get("low", v) <= t <= fit[k].get("high", v)}
    out["error"] = err
    return out


def build(n_days: int = 1000, seed: int = 0, live_limit: float = 3.0, offline_limit: float = 300.0,
          keys: list[str] | None = None, out_dir=None, replan_node_limit: int | None = REPLAN_NODE_LIMIT,
          standing_node_limit: int | None = STANDING_NODE_LIMIT, workers: int | None = None,
          cold_gap_sweep: tuple[float, ...] = COLD_GAP_SWEEP_H, mould_stop_sweep: bool = True) -> dict:
    """Every fleet unit: onboard, a year of synthetic bills (and a meter sample),
    calibrate, then the three policies over n_days disturbed days, with and
    without the supervisor's peak guard (simulator.run_day).

    With node limits (default) the solves stop on work, not time, and the
    result is the same on any machine load; None falls back to the wall-clock
    limits (live_limit, offline_limit). Wall-clock measurements are returned
    under "timing", for fleet_timing.json, never in fleet.json.

    cold_gap_sweep: the other cold-start gaps (h) to run, guard reading only, beside the unit's own.
    mould_stop_sweep: also run the other moulding-stop rule, guard reading only."""
    import datetime as dt
    import time
    from concurrent.futures import ProcessPoolExecutor
    from pathlib import Path
    from . import meter
    from .simulator import operating_dates, summarise
    from .shop import from_profile
    from .tariff import load
    t0 = time.time()
    keys = keys or list(FORMS)
    start = dt.date.fromisoformat(DISTURBED_START)
    out: dict = {"synthetic": True, "n_days": n_days, "seed": seed, "live_limit_s": live_limit,
                 "replan_node_limit": replan_node_limit, "standing_node_limit": standing_node_limit,
                 "reproducible": replan_node_limit is not None and standing_node_limit is not None,
                 "benefit_rule": BENEFIT_RULE, "sources": SOURCES, "units": {}}
    timing: dict = {"note": "wall-clock seconds, measured; they vary with machine load", "units": {}}
    with ProcessPoolExecutor(max_workers=workers or default_workers()) as ex:
        info = {}
        for k in keys:
            u = unit(k)
            days_pm = round(u["profile"].operating_days / 12)
            cal = [d for m in operating_dates(start, n_days // 20 + 2, days_pm) for d in m][:n_days]
            seasons = _seasons(load(u["tariff_id"]), u["profile"].pf, [d.month for d in cal])
            info[k] = (u, cal, seasons, {m: ex.submit(_plan_job, k, m, offline_limit, standing_node_limit)
                                         for m in set(seasons.values())},
                       ex.submit(_year_job, k, seed),
                       {g: {m: ex.submit(_plan_job, k, m, offline_limit, standing_node_limit, g)
                            for m in set(seasons.values())} for g in cold_gap_sweep})
        jobs = {}
        for k, (u, cal, seasons, pjobs, _y, gjobs) in info.items():
            plans_by_season = {m: j.result() for m, j in pjobs.items()}
            plans = {m: plans_by_season[s] for m, s in seasons.items()}
            # one job per calendar month: the re-planner carries the month's MD from day to day
            by_month: dict[str, list[str]] = {}
            for d in cal:
                by_month.setdefault(d.isoformat()[:7], []).append(d.isoformat())
            for guard in (False, True):
                jobs[k, guard] = [ex.submit(_disturbed_chunk, k, ds, plans, seed, live_limit, guard, replan_node_limit)
                                  for _m, ds in sorted(by_month.items())]
            if mould_stop_sweep:
                jobs[k, "stop"] = [ex.submit(_disturbed_chunk, k, ds, plans, seed, live_limit, True, replan_node_limit,
                                             None, _other_rule(u)) for _m, ds in sorted(by_month.items())]
            for g, gj in gjobs.items():
                gplans = {m: gj[s].result() for m, s in seasons.items()}
                jobs[k, "gap", g] = [ex.submit(_disturbed_chunk, k, ds, gplans, seed, live_limit, True,
                                               replan_node_limit, g) for _m, ds in sorted(by_month.items())]
            info[k] = info[k] + (plans_by_season,)
        for k, (u, cal, seasons, _pj, yj, _gj, plans_by_season) in info.items():
            p, t = u["profile"], load(u["tariff_id"])
            shop = from_profile(p)
            yr = yj.result()
            rob = {}
            tk = timing["units"].setdefault(k, {"disturbed_days": {}, "standing_plans": {}})
            for guard in (False, True):
                rows = [r for j in jobs[k, guard] for r in j.result()]
                if guard:
                    guard_rows = rows
                g = "guard" if guard else "no_guard"
                rob[g] = summarise(rows, p, t)
                tk["disturbed_days"][g] = {pol: {kk: v.pop(kk) for kk in TIMING_KEYS}
                                           for pol, v in rob[g]["policies"].items()}
            for m, pl in plans_by_season.items():
                tk["standing_plans"][m] = {"seconds": pl["solver"]["seconds"]}
            # headline: the guard reading (row 3b: Galai's supervisor view alerts before a
            # heat lifts the month's MD, planning.md_alert); the other reading stays beside it
            pick = "guard"
            sample = None
            if out_dir is not None:
                first = {**yr["series"], "kwh": yr["series"]["kwh"][:31 * 96], "kvah": yr["series"]["kvah"][:31 * 96]}
                sample = Path(out_dir) / f"{k}_meter_{YEAR_START}.csv"
                sample.parent.mkdir(parents=True, exist_ok=True)
                meter.write_csv(first, sample)
            out["units"][k] = {
                "name": p.name, "cluster": u["cluster"], "tariff_id": u["tariff_id"], "synthetic": True,
                "profile": p.to_dict(), "provenance": u["provenance"], "form_sources": u["form"]["sources"],
                "standby_kw": u["standby_kw"], "disturbances": u["disturbances"].to_dict(),
                "shop": {"heats": shop.heats, "melt_utilisation_pct": 100 * shop.melt_utilisation(),
                         "good_t_day": shop.good_t_day},
                "standing_plans": {m: {"numbers": {kk: v for kk, v in pl["numbers"].items() if kk != "load_kw"},
                                       "vs_usual": pl.get("vs_usual"),
                                       "solver": {kk: v for kk, v in pl["solver"].items() if kk != "seconds"},
                                       "heats": [{kk: h[kk] for kk in ("furnace", "start", "tap", "cold", "hold_min")}
                                                 for h in pl["heats"]]}
                                   for m, pl in plans_by_season.items()},
                "season_of_month": seasons,
                "year": {"bills": yr["bills"], "truth": yr["truth"],
                         "meter_sample": None if sample is None else sample.name},
                "calibration": calibrate_unit(u, yr),
                "disturbed_days": rob, "headline_guard": pick,
                "headline_rule": "guard: a late heat waits rather than lift the month's billed demand "
                                 "(Galai's MD alert); no_guard reported beside it",
            }
            out["units"][k]["benefit"] = benefit(out["units"][k])
            if mould_stop_sweep:
                other = [r for j in jobs[k, "stop"] for r in j.result()] + [r for r in guard_rows if r["policy"] == "replan"]
                out["units"][k]["mould_stop_sweep"] = {
                    "rule": u["disturbances"].usual_on_mould_stop, "other_rule": _other_rule(u),
                    "basis": "the headline guard reading's disturbed days and draws under the other rule: the usual day "
                             "and the plan re-run, the re-plans are the same",
                    "other": sweep_figures(summarise(other, p, t))}
            if cold_gap_sweep:
                out["units"][k]["cold_gap_sweep"] = {
                    "basis": "the headline guard reading's disturbed days and draws, standing plans and re-plans "
                             "made at each gap; every policy against the usual day at the same gap",
                    "by_gap_h": {f"{p.cold_gap_h:g}": sweep_figures(rob["guard"]),
                                 **{f"{g:g}": sweep_figures(summarise([r for j in jobs[k, "gap", g] for r in j.result()],
                                                                    _profile(u, g), t)) for g in cold_gap_sweep}}}
    timing["generated_s"] = round(time.time() - t0, 1)
    out["timing"] = timing
    return out

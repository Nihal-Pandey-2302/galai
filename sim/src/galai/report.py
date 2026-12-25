"""Run everything and write results.json (the file the deck and dashboard read)."""

import argparse
import copy
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from .workers import default_workers
from . import params
from .baselines import as_moulds_come
from .evaluate import hourly_ci, score
from .evaluate import annualise
from .milp import solve
from .scenarios import (SENSITIVITY, TARIFF_IDS, TARIFFS, UTILISATION_KW_PER_T, UTILISATION_TPA, _sensitivity_row,
                        _utilisation_power_row, _utilisation_row, run_tariff)
from .profile import archetype
from .shop import WINDOWS, archetype_shop, from_profile
from .tariff import bands_summary, library, load, price_vector

LEGACY_ID = "msedcl/ht-ia/2024-04-01"


def legacy_tariff() -> dict:
    """The current MSEDCL tariff with the pre-April-2025 ToD put back.

    Every other line stays at today's value, so the check isolates the ToD change.
    """
    t = copy.deepcopy(TARIFFS["msedcl"])
    t["tod"] = load(LEGACY_ID)["tod"]
    t["name"] = "MSEDCL HT-I with the pre-April-2025 ToD, other lines at today's values"
    return t


ROOT = Path(__file__).resolve().parents[3]


def legacy_check() -> dict:
    """Night pattern vs day shift under the old and new MSEDCL tariff (slide 2)."""
    shop = archetype_shop()
    out = {}
    for code, win in (("B1", "legacy_night"), ("B2", "day_07_23")):
        sched = as_moulds_come(shop, WINDOWS[win])
        out[f"{code}_old_cost_t"] = score(sched, shop, WINDOWS[win], legacy_tariff()).cost_t
        out[f"{code}_new_cost_t"] = score(sched, shop, WINDOWS[win], TARIFFS["msedcl"]).cost_t
    return out


def cluster(rows: list[dict], sensitivity: list[dict]) -> dict:
    """Scale the per-unit net saving to Kolhapur-Sangli by tonnage.

    Scheduler-only range: rigid moulding line (I1 at 1.1x) up to re-timed shifts (I2).
    """
    k = params.CLUSTERS["Kolhapur-Sangli"]
    to_cr = k["tpa"] / params.ARCHETYPE["good_castings_tpa"] / 100      # lakh per unit -> crore per cluster
    by = {r["code"]: r for r in rows}
    rigid = next(s for s in sensitivity if s["case"].startswith("Moulding line near-rigid"))
    b2, i3 = by["B2"], by["I3"]
    return {
        "units": k["units"], "tpa": k["tpa"], "bill_cr": k["bill_cr"], "gwh": k["gwh"],
        "scheduler_low_cr": rigid["I1_net_lakh"] * to_cr,
        "scheduler_base_cr": by["I1"]["net_saving_lakh_vs_B2"] * to_cr,
        "scheduler_high_cr": by["I2"]["net_saving_lakh_vs_B2"] * to_cr,
        "with_retrofit_cr": i3["net_saving_lakh_vs_B2"] * to_cr,
        "I3_tco2_saved": k["gwh"] * 1e3 * params.CEA["weighted_avg_tco2_mwh"]
                         * (1 - i3["kwh_t"] / b2["kwh_t"]),
    }


def _ecm_alone(name: str, win, tariff_key: str) -> tuple[float, float, float]:
    """(capex, annual cost, kWh/t) of one measure on the plan it gets alone."""
    tariff = TARIFFS[tariff_key]
    shop = archetype_shop(ecm=(name,))
    from .evaluate import energy_cap_kwh
    from .shop import Day
    sc = score(solve(shop, win, tariff, day=Day(energy_cap_kwh=energy_cap_kwh(shop, win))).schedule, shop, win, tariff)
    return shop.ecm_capex_lakh, annualise(sc, shop, tariff)["annual_cost_lakh"], sc.kwh_t


def ecm_ranking(rows: list[dict], ex=None, tariff_key: str = "msedcl") -> list[dict]:
    """Each retrofit measure alone, on top of the I2 schedule's shift, ranked by payback."""
    i2 = next(r for r in rows if r["code"] == "I2")
    win = [tuple(w) for w in i2["window"]]
    names = [m["name"] for m in params.ECM]
    results = (ex.map if ex else map)(_ecm_alone, names, [win] * len(names), [tariff_key] * len(names))
    out = []
    for m, (capex, annual, kwh_t) in zip(params.ECM, results):
        saving = i2["annual_cost_lakh"] - annual
        out.append({
            "name": m["name"], "capex_lakh": capex, "effect": m["effect"],
            "saving_lakh_yr": saving,
            "kwh_t_saving_pct": 100 * (1 - kwh_t / i2["kwh_t"]),
            "payback_yr": capex / saving if saving > 0 else None,
        })
    out.sort(key=lambda e: e["payback_yr"] or 1e9)
    return out


V1_KEYS = ("cost_t", "kwh_t", "co2_t", "annual_cost_lakh", "net_saving_lakh_vs_B2", "cost_t_vs_B2_pct", "payback_yr")


def v1_fixture() -> list[dict]:
    """The deck's v1 archetype on today's MSEDCL tariff, so every moved number can be traced.
    Kept on the rows 1-2 baseline (even spacing alone), a historical record: its
    B2 breaks the moulding line at 07:45 (the first heat taps before the line
    has made a tonne of moulds)."""
    return [{"code": r["code"], **{k: r[k] for k in V1_KEYS}}
            for r in run_tariff("msedcl", profile=archetype(params.ARCHETYPE_V1), catalogue=params.ECM_V1,
                                legacy_baseline=True)]


def tariff_card(t: dict) -> dict:
    """What the dashboard needs to draw a tariff."""
    return {"id": t["id"], "name": t["name"], "bands": bands_summary(t), "energy_charge": t["energy_charge"],
            "wheeling": sum(ln["rs"] for ln in t["per_unit_lines"] if ln["line"] == "wheeling"),
            "demand_charge": t["demand_charge"], "unit": t["billing_unit"]}


def build() -> dict:
    """Every run goes to one process pool, so no stage waits on another's slowest solve."""
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=default_workers()) as ex:
        tariff_jobs = {k: ex.submit(run_tariff, k) for k in TARIFF_IDS}
        sens_jobs = [ex.submit(_sensitivity_row, item) for item in SENSITIVITY]
        util_jobs = [ex.submit(_utilisation_row, tpa) for tpa in UTILISATION_TPA]
        power_jobs = [ex.submit(_utilisation_power_row, k) for k in UTILISATION_KW_PER_T]
        v1_job = ex.submit(v1_fixture)
        from .solar import section as solar_section
        solar = solar_section(ex)
        runs = {k: j.result() for k, j in tariff_jobs.items()}
        ecm = ecm_ranking(runs["msedcl"], ex)
        sens = [j.result() for j in sens_jobs]
        util = [j.result() for j in util_jobs]
        util_power = [j.result() for j in power_jobs]
        v1 = v1_job.result()
    profile = archetype()
    shop = from_profile(profile)
    res = {
        **runs,
        "sensitivity": sens,
        "utilisation_power": util_power,    # headline: tonnage fixed, furnace power swept
        "utilisation": util,                # tonnage swept (moulding line pace moves with it)
        "legacy_check": legacy_check(),
        "cluster": cluster(runs["msedcl"], sens),
        "shop": shop.summary(),
        "profile": profile.to_dict(),
        "params": params.ARCHETYPE,
        "definitions": {
            "melt_utilisation_pct": "Melt-capacity utilisation: daily melt kWh / (melt kW x shift hours), in %. "
                                    "The share of what the furnaces could melt in the shift that the day's tonnage "
                                    "needs; the rest is the room a plan has to move heats.",
            "utilisation_power": "Savings against melt-capacity utilisation at the archetype's tonnage, furnace power "
                                 "swept 400-1,200 kW/t (both crucibles on the supply, contract demand derived). "
                                 "The headline sweep: only spare melt capacity changes.",
            "utilisation": "The same against tonnage (1,500-4,500 t/yr) at 700 kW/t; the moulding line's pace moves "
                           "with tonnage, so at low tonnage 1 t heats cannot be poured inside the 1 h mould wait.",
            "tco2_t": "tCO2 per tonne of good castings, flat CEA weighted-average grid factor (used for claims)",
            "tco2_t_hourly": "tCO2 per tonne of good castings, hourly grid profile (upside, not claimed)",
            "kwh_t": "kWh per tonne of good castings, whole site",
            "cost_t": "Rs per tonne of good castings: every per-unit bill line and duty; demand charges are in annual_cost_lakh",
        },
        "v1_fixture": v1,
        "solar": solar,                     # P7: on-site PV, sizing, grid kWh/t and tCO2/t (solar.section)
        "ecm": [{"name": m["name"], "capex_lakh": from_profile(profile, ecm=(m["name"],)).ecm_capex_lakh,
                 "effect": m["effect"]} for m in params.ECM],
        "sources": params.SOURCES,
        "grid_co2": params.CEA,             # the flat factor every tCO2 claim uses, with its version
        "ci_hourly": hourly_ci(),
        **{f"price_{k}": price_vector(t) for k, t in TARIFFS.items()},
        "price_msedcl_old": price_vector(legacy_tariff()),
        "ecm_ranking": ecm,
        "tariffs": {k: tariff_card(t) for k, t in TARIFFS.items()},
        "tariff_library": {i: load(i) for i in library()},
        "benchmark": {
            "sec_total_cluster_kwh_t": [1000, 1200], "sec_melt_cluster_kwh_t": [600, 700],
            "furnace_kwh_kg": {"thyristor": 0.66, "igbt": 0.60},
            "src": "SAMEEEKSHA Kolhapur cluster profile p.19; UNIDO Coimbatore compendium",
        },
    }
    res["generated_s"] = round(time.time() - t0, 1)
    stopped = [f"{k} {r['code']}" for k in TARIFF_IDS for r in res[k] if not r["proven_optimal"]]
    if stopped:
        print("WARNING: time limit stopped these plans before optimality was proven:", ", ".join(stopped))
    return res


def _code_hash() -> str:
    """The commit the run is made on (+ "-dirty" with uncommitted changes under sim/), for the record."""
    import subprocess
    here = Path(__file__).resolve().parent
    try:
        h = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=here, capture_output=True, text=True,
                           check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", str(here.parents[1])], cwd=here,
                               capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return h + ("-dirty" if dirty else "")


REGISTERED_RUN_NOTE = ("the registered re-run as it ran, before the fix that takes a logged heat that ran fast to have "
                       "finished by the next logged start on its furnace (a re-plan after such a heat was refused as "
                       "furnace_busy and the old plan kept); the run above is the same seeds on the fixed code")


def carry_forward(prev: dict, res: dict, P) -> dict:
    """The pilot re-run `res` is what the file reports; the earlier runs in `prev` (the file it replaces) stay
    beside it, unchanged: the first run under first_run, and the registered re-run under registered_run when it
    was made on other pilot sources (a fix after registration). Applying it again to its own output keeps both."""
    first = prev.get("first_run") or {"design": prev["design"], "units": prev["units"]}
    first["design"]["run"] = "first run (seeds 201-204), before the fixes"
    first["design"]["code"] = P.FIRST_RUN_CODE
    first["design"]["reproducible_on_later_code"] = P.FIRST_RUN_NOTE
    res["design"]["run"] = "re-run (seeds 211-220, registered before any fix was tried)"
    res["first_run"] = first
    registered = prev.get("registered_run")
    if registered is None and "first_run" in prev and tuple(prev["design"].get("seeds", ())) == P.RERUN_SEEDS \
            and prev["design"].get("source_sha256") != res["design"]["source_sha256"]:
        registered = {"design": prev["design"], "units": prev["units"]}
        registered["design"]["superseded"] = REGISTERED_RUN_NOTE
    if registered is not None:
        res["registered_run"] = registered
    return res


def main() -> None:
    ap = argparse.ArgumentParser(prog="galai", description="Galai foundry energy model")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sim = sub.add_parser("simulate", help="run every scenario and write results.json")
    sim.add_argument("-o", "--out", default=str(ROOT / "data" / "results.json"))
    fl = sub.add_parser("fleet", help="synthetic fleet: bills, calibration, disturbed days; writes fleet.json")
    fl.add_argument("-o", "--out", default=str(ROOT / "data" / "fleet.json"))
    fl.add_argument("--days", type=int, default=1000, help="disturbed days per unit")
    fl.add_argument("--seed", type=int, default=0)
    fl.add_argument("--units", nargs="*", help="fleet keys (default: all five)")
    fl.add_argument("--workers", type=int, default=None,
                    help="worker processes (default: min(6, half the cores); env GALAI_WORKERS)")
    fl.add_argument("--replan-node-limit", type=int, default=None,
                    help="branch-and-bound nodes per re-plan (default: fleet.REPLAN_NODE_LIMIT, reproducible); "
                         "0: the live 3 s wall-clock limit instead (results vary with machine load)")
    pv = sub.add_parser("pv-profiles", help="data/pv/<site>.json from PVGIS hourly series (solar.py)")
    pv.add_argument("--raw", required=True, help="folder of <site>_series_2005_2023_t10.json downloads")
    pv.add_argument("--fetch", action="store_true", help="download missing series from PVGIS first")
    vw = sub.add_parser("views", help="owner card, audit and cluster data for the web views; writes views.json")
    vw.add_argument("-o", "--out", default=str(ROOT / "data" / "views.json"))
    vw.add_argument("--fleet", default=str(ROOT / "data" / "fleet.json"))
    vw.add_argument("--month", default="2026-04", help="the simulated Galai month (YYYY-MM)")
    vw.add_argument("--units", nargs="*", help="fleet keys (default: all)")
    from .rig.cli import add_parser as add_rig
    add_rig(sub)
    pl = sub.add_parser("pilot", help="simulated pilot: 30 days observed, 30 with Galai, per fleet unit, with 95% CIs")
    pl.add_argument("-o", "--out", default=str(ROOT / "data" / "pilot.json"))
    pl.add_argument("--units", nargs="*")
    pl.add_argument("--seeds", type=int, default=4, help="pilot seeds per unit (from 201)")
    pl.add_argument("--rerun", action="store_true",
                    help="the re-run registered in spec 7.10: seeds 211-220; the file's first run is kept under "
                         "first_run, and a registered re-run made on other sources under registered_run")
    pl.add_argument("--days", type=int, default=30)
    pl.add_argument("--workers", type=int, default=5, help="processes (one per unit; at most 6 by the heavy-job rule)")
    mc = sub.add_parser("mv-coverage", help="how often the savings report's interval holds the true saving, over "
                        "simulated years per fleet unit; writes mv_coverage.json (heavy)")
    mc.add_argument("-o", "--out", default=str(ROOT / "data" / "mv_coverage.json"))
    mc.add_argument("--seeds", type=int, default=None, help="simulated years per unit (default mv_coverage.SEEDS)")
    mc.add_argument("--units", nargs="*")
    mc.add_argument("--workers", type=int, default=2)
    ts = sub.add_parser("tod-spread", help="the saving on a narrower ToD spread (ASSUMPTION sweep); writes tod_spread.json")
    ts.add_argument("-o", "--out", default=str(ROOT / "data" / "tod_spread.json"))
    ts.add_argument("--workers", type=int, default=2)
    ch = sub.add_parser("co2-hourly", help="CO2 per tonne under three public hourly grid shapes (sensitivity, no "
                                           "solving); writes co2_hourly.json")
    ch.add_argument("-o", "--out", default=str(ROOT / "data" / "co2_hourly.json"))
    ch.add_argument("--results", default=str(ROOT / "data" / "results.json"), help="the results.json to re-price")
    hv = sub.add_parser("heats-validate", help="per-heat energy analytics against the simulator's hidden causes")
    hv.add_argument("-o", "--out", default=str(ROOT / "data" / "heats_validation.json"))
    hv.add_argument("--days", type=int, default=22)
    from .demo_data import add_parser as add_demo
    add_demo(sub)
    from .bill_reader_demo import add_parser as add_reader
    add_reader(sub)
    args = ap.parse_args()

    if args.cmd == "bill-reader":
        from .bill_reader_demo import main as reader_main
        reader_main(args)
        return

    if args.cmd == "demo-data":
        from .demo_data import main as demo_main
        demo_main(args)
        return

    if args.cmd == "pilot":
        from . import pilot as P
        P.DAYS = args.days
        seeds = P.RERUN_SEEDS if args.rerun else tuple(range(201, 201 + args.seeds))
        res = P.run(tuple(args.units) if args.units else P.UNITS, seeds, workers=min(6, args.workers))
        res["design"]["code"] = _code_hash()
        res["design"]["source_sha256"] = P.source_sha256()
        if args.rerun:
            carry_forward(json.loads(Path(args.out).read_text()), res, P)
        Path(args.out).write_text(json.dumps(res, indent=1, sort_keys=True, default=str) + "\n")
        for k, u in res["units"].items():
            for g, v in u["by_guard_wait"].items():
                l0, rg = v["level0_plan_and_replan"], v["rigid_plan"]
                print(f"{k:20} guard {g:>2}: plan+replan kWh/t {l0['kwh_t']['pct']:+.2f}% Rs/t {l0['rs_t']['pct']:+.2f}% "
                      f"{l0['rs_t']['pct_ci95']} | rigid Rs/t {rg['rs_t']['pct']:+.2f}%")
            m = u["level1_prompts"]["mid|0.6"]
            print(f"{'':20} prompts mid 60%: kWh/t {m['kwh_t']['pct']:+.2f}% {m['kwh_t']['pct_ci95']}  "
                  f"Rs/t {m['rs_t']['pct']:+.2f}%  split {m['split_kwh_t']['switchback']}")
        print(f"wrote {args.out}")
        return

    if args.cmd == "co2-hourly":
        from .co2_hourly import SWEPT, build as co2_build
        res = co2_build(json.loads(Path(args.results).read_text()))
        Path(args.out).write_text(json.dumps(res, indent=1) + "\n")
        for code, c in res["change_pct"].items():
            print(f"{code:4} flat {c['flat']:+.2f}%  " + "  ".join(f"{k} {c[k]:+.2f}%" for k in SWEPT)
                  + f"  before {c['before']:+.2f}%")
        print(f"wrote {args.out}")
        return

    if args.cmd == "mv-coverage":
        from . import mv_coverage as mc
        res = mc.run(args.units, args.seeds or mc.SEEDS, workers=min(6, args.workers))
        Path(args.out).write_text(json.dumps(res, indent=1) + "\n")
        o = res["overall"]
        print(f"{o['n']} years: rupee coverage {o['coverage_rs']:.1%} (nominal {res['confidence']:.0%}, se {o['se']:.1%}), "
              f"lower bound above the truth {o['lower_above_truth_rs']:.1%}")
        print(f"wrote {args.out}")
        return

    if args.cmd == "tod-spread":
        from .tod_spread import run as tod_run
        res = tod_run(workers=min(6, args.workers))
        Path(args.out).write_text(json.dumps(res, indent=1) + "\n")
        for a in res["archetype"]:
            print(f"ToD x{a['scale']:<4g} archetype I1 {a['I1_cost_pct']:.2f}% ({a['I1_share_of_order_pct']:.0f}% of the order's)")
        print(f"wrote {args.out}")
        return

    if args.cmd == "heats-validate":
        from .heats_validate import run as validate_heats
        res = validate_heats(args.days)
        Path(args.out).write_text(json.dumps(res, indent=1, default=str, allow_nan=True))
        for m, v in res["modes"].items():
            a = v["holdout_all"]
            print(f"{m:15} heats {a['heats']}  kWh/t error {a['kwh_per_t_error_pct']:.2f}%  unexplained "
                  f"{a['unexplained_kwh_t']:.1f} kWh/t  " + "  ".join(
                      f"{c} r={x['r']:.2f}" if x["r"] is not None else f"{c} r=-" for c, x in a["causes"].items()))
        print(f"wrote {args.out}")
        return

    if args.cmd == "rig":
        from .rig.cli import main as rig_main
        rig_main(args)
        return

    if args.cmd == "pv-profiles":
        from .solar import build_profiles
        for site, y in build_profiles(args.raw, fetch=args.fetch).items():
            print(f"{site:12} {y:,.1f} kWh/kWp/yr")
        return

    if args.cmd == "views":
        from .views import build as build_views
        res, secs = build_views(json.loads(Path(args.fleet).read_text()), month=args.month, keys=args.units)
        Path(args.out).write_text(json.dumps(res, indent=1, default=lambda o: list(o) if isinstance(o, tuple) else str(o)))
        for k, v in res["units"].items():
            s, a = v["owner"]["savings"], v["audit"]["package"]
            print(f"{k:22} bill saving {s['saving_pct']:5.2f}% (simulated)  package kWh/t -{a['kwh_t_cut_pct']:.1f}% "
                  f"payback {a['payback_yr'] or 0:.2f} yr")
        c = res["cluster"]
        print(f"{c['cluster']}: Rs {c['rs_cr_yr']['low']:.1f}-{c['rs_cr_yr']['high']:.1f} cr/yr, "
              f"evening peak {c['evening_peak_mw']['low']:.1f}-{c['evening_peak_mw']['high']:.1f} MW")
        print(f"wrote {args.out} in {secs} s")
        return

    if args.cmd == "fleet":
        from .fleet import build as build_fleet
        from .fleet import REPLAN_NODE_LIMIT, STANDING_NODE_LIMIT
        nl = REPLAN_NODE_LIMIT if args.replan_node_limit is None else (args.replan_node_limit or None)
        res = build_fleet(n_days=args.days, seed=args.seed, keys=args.units, out_dir=Path(args.out).parent / "fleet",
                          replan_node_limit=nl, standing_node_limit=STANDING_NODE_LIMIT if nl else None,
                          workers=args.workers)
        timing = res.pop("timing")
        Path(args.out).write_text(json.dumps(res, indent=1, default=lambda o: list(o) if isinstance(o, tuple) else str(o)))
        tpath = Path(args.out).with_name(Path(args.out).stem + "_timing.json")
        tpath.write_text(json.dumps(timing, indent=1, default=str))
        for k, u in res["units"].items():
            r = u["disturbed_days"][u["headline_guard"]]["policies"]
            print(f"{k:22} replan bill Rs/t saving {r['replan']['bill_rs_t_saving_pct']['mean']:5.2f}% "
                  f"[p5 {r['replan']['bill_rs_t_saving_pct']['p5']:5.2f}, p95 {r['replan']['bill_rs_t_saving_pct']['p95']:5.2f}]  "
                  f"plan only {r['plan']['bill_rs_t_saving_pct']['mean']:5.2f}%  calibration {u['calibration']['status']}  "
                  f"benefit {u['benefit']['level']}")
        print(f"wrote {args.out} (reproducible: {res['reproducible']}) and {tpath.name} in {timing['generated_s']} s")
        return

    if args.cmd == "simulate":
        res = build()
        secs = res.pop("generated_s")         # wall clock: kept out of results.json so a rerun gives the same bytes
        Path(args.out).write_text(json.dumps(res, indent=1, default=lambda o: list(o) if isinstance(o, tuple) else str(o)))
        tpath = Path(args.out).with_name(Path(args.out).stem + "_timing.json")
        tpath.write_text(json.dumps({"note": "wall-clock seconds, measured; they vary with machine load",
                                     "generated_s": secs}, indent=1))
        for r in res["msedcl"]:
            print(f"{r['code']:4} {r['cost_t']:9,.0f} Rs/t  {r['cost_t_vs_B2_pct']:5.1f}% cost  "
                  f"{r['kwh_t_vs_B2_pct']:5.1f}% kWh  {r['co2_flat_t_vs_B2_pct']:5.1f}% CO2(flat)  "
                  f"net Rs {r['net_saving_lakh_vs_B2']:5.1f} L/yr")
        print(f"wrote {args.out} and {tpath.name} in {secs} s")

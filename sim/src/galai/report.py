"""Run everything and write results.json (the file the deck and dashboard read)."""

import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path

from . import params
from .baselines import as_moulds_come
from .evaluate import hourly_ci, score
from .evaluate import annualise
from .milp import solve
from .scenarios import TARIFFS, run_sensitivity, run_tariff, run_utilisation
from .shop import WINDOWS, build_shop
from .tariff import price_vector

ROOT = Path(__file__).resolve().parents[3]


def legacy_check() -> dict:
    """Night pattern vs day shift under the old and new MSEDCL tariff (slide 2)."""
    shop = build_shop()
    out = {}
    for code, win in (("B1", "legacy_night"), ("B2", "day_07_23")):
        sched = as_moulds_come(shop, WINDOWS[win])
        out[f"{code}_old_cost_t"] = score(sched, shop, WINDOWS[win], params.MSEDCL_OLD).cost_t
        out[f"{code}_new_cost_t"] = score(sched, shop, WINDOWS[win], params.MSEDCL_2025).cost_t
    return out


def cluster(rows: list[dict], sensitivity: list[dict]) -> dict:
    """Scale the per-unit net saving to Kolhapur-Sangli by tonnage.

    Scheduler-only range: rigid moulding line (I1 at 1.1x) up to re-timed shifts (I2).
    """
    k = params.CLUSTERS["Kolhapur-Sangli"]
    to_cr = k["tpa"] / params.FOUNDRY["good_castings_tpa"] / 100      # lakh per unit -> crore per cluster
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


def ecm_ranking(rows: list[dict], tariff_key: str = "msedcl") -> list[dict]:
    """Each retrofit measure alone, on top of the I2 schedule, ranked by payback."""
    tariff = TARIFFS[tariff_key]
    i2 = next(r for r in rows if r["code"] == "I2")
    win = [tuple(w) for w in i2["window"]]
    out = []
    for name, capex, effect in params.ECM:
        shop = build_shop(ecm=(name,))
        sc = score(solve(shop, win, tariff).schedule, shop, win, tariff)
        saving = i2["annual_cost_lakh"] - annualise(sc, shop, tariff)["annual_cost_lakh"]
        out.append({
            "name": name, "capex_lakh": capex, "effect": effect,
            "saving_lakh_yr": saving,
            "kwh_t_saving_pct": 100 * (1 - sc.kwh_t / i2["kwh_t"]),
            "payback_yr": capex / saving if saving > 0 else None,
        })
    out.sort(key=lambda e: e["payback_yr"] or 1e9)
    return out


def tariff_bands(tariff: dict) -> list[dict]:
    """ToD bands as (start_h, end_h, fraction of energy charge), seasons averaged."""
    split = tariff.get("season_split", 0.5)
    return [{"start_h": a, "end_h": b, "frac": split * s1 + (1 - split) * s2}
            for a, b, s1, s2 in tariff["tod_bands"]]


def build() -> dict:
    t0 = time.time()
    msedcl = run_tariff("msedcl")
    tnerc = run_tariff("tnerc")
    shop = build_shop()
    sens = run_sensitivity()
    res = {
        "msedcl": msedcl,
        "tnerc": tnerc,
        "sensitivity": sens,
        "utilisation": run_utilisation(),
        "legacy_check": legacy_check(),
        "cluster": cluster(msedcl, sens),
        "shop": asdict(shop),
        "params": params.FOUNDRY,
        "ecm": [{"name": n, "capex_lakh": c, "effect": e} for n, c, e in params.ECM],
        "sources": params.SOURCES,
        "ci_hourly": hourly_ci(),
        "price_msedcl": price_vector(TARIFFS["msedcl"]),
        "price_tnerc": price_vector(TARIFFS["tnerc"]),
        "price_msedcl_old": price_vector(params.MSEDCL_OLD),
        "ecm_ranking": ecm_ranking(msedcl),
        "tariffs": {
            "msedcl": {"name": params.MSEDCL_2025["name"], "bands": tariff_bands(params.MSEDCL_2025),
                       "energy_charge": params.MSEDCL_2025["energy_charge_rs_kwh"],
                       "wheeling": params.MSEDCL_2025["wheeling_rs_kwh"], "unit": "kVAh"},
            "tnerc": {"name": params.TNERC_2025["name"], "bands": tariff_bands(params.TNERC_2025),
                      "energy_charge": params.TNERC_2025["energy_charge_rs_kwh"],
                      "wheeling": params.TNERC_2025["wheeling_rs_kwh"], "unit": "kWh"},
        },
        "benchmark": {
            "sec_total_cluster_kwh_t": [1000, 1200], "sec_melt_cluster_kwh_t": [600, 700],
            "furnace_kwh_kg": {"thyristor": 0.66, "igbt": 0.60},
            "src": "SAMEEEKSHA Kolhapur cluster profile p.19; UNIDO Coimbatore compendium",
        },
    }
    res["generated_s"] = round(time.time() - t0, 1)
    return res


def main() -> None:
    ap = argparse.ArgumentParser(prog="galai", description="Galai foundry energy model")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sim = sub.add_parser("simulate", help="run every scenario and write results.json")
    sim.add_argument("-o", "--out", default=str(ROOT / "data" / "results.json"))
    args = ap.parse_args()

    if args.cmd == "simulate":
        res = build()
        Path(args.out).write_text(json.dumps(res, indent=1, default=lambda o: list(o) if isinstance(o, tuple) else str(o)))
        for r in res["msedcl"]:
            print(f"{r['code']:4} {r['cost_t']:9,.0f} Rs/t  {r['cost_t_vs_B2_pct']:5.1f}% cost  "
                  f"{r['kwh_t_vs_B2_pct']:5.1f}% kWh  {r['co2_flat_t_vs_B2_pct']:5.1f}% CO2(flat)  "
                  f"net Rs {r['net_saving_lakh_vs_B2']:5.1f} L/yr")
        print(f"wrote {args.out} in {res['generated_s']} s")

"""The README's results block, written from the data files only.

    uv run python ../docs/readme_numbers.py            # print the block
    uv run python ../docs/readme_numbers.py --write    # put it into README.md between the markers
    uv run python ../docs/readme_numbers.py --check    # exit 1 if README.md is out of date

Every number in the block is a key in data/fleet.json, data/views.json,
data/results.json (the solar rows) or data/pilot.json when the pilot has run
(the generated model outputs; see docs/PRODUCT.md 7.3, 7.7, 7.8 and 7.10);
the list under the table names each key. Nothing here computes a number:
it picks, rounds and formats. Run it again whenever `galai fleet` or `galai views`
regenerates the data.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
START = "<!-- numbers:start (docs/readme_numbers.py writes this block; do not edit by hand) -->"
END = "<!-- numbers:end -->"

LEVEL = {"good": "good", "moderate": "moderate", "low": "low"}


def pct(v: float, d: int = 1) -> str:
    return f"{v:.{d}f}%"


def chg(v: float, d: int = 1) -> str:
    """A change, signed, with a true minus: minus is a lower bill or less energy in every table."""
    s = f"{v:+.{d}f}%"
    return "0%" if float(s[:-1]) == 0 else s.replace("-", "\u2212")


def block() -> str:
    fleet = json.loads((ROOT / "data" / "fleet.json").read_text())
    views = json.loads((ROOT / "data" / "views.json").read_text())
    solar = json.loads((ROOT / "data" / "results.json").read_text())["solar"]["msedcl"]
    pilot_path = ROOT / "data" / "pilot.json"
    pilot = None
    if pilot_path.exists():
        from galai.api.pilot_api import summary      # the headline by the rule fixed before the run
        pilot = summary(json.loads(pilot_path.read_text()))
    rows = []
    for key, u in fleet["units"].items():
        b = u["benefit"]
        pkg = views["units"][key]["audit"]["package"]
        rows.append(
            f"| {u['name'].replace(' (synthetic)', '')} | `{u['tariff_id']}` | {LEVEL[b['level']]} "
            f"| {chg(-b['bill_saving_pct'])} | {chg(-b['energy_saving_pct'])} "
            f"| {chg(-pkg['kwh_t_cut_pct'])} | {pkg['payback_yr']:.1f} yr |"
        )
    kwh = [u["disturbed_days"][u["headline_guard"]]["policies"]["replan"]["kwh_t_saving_pct"]["mean"]
           for u in fleet["units"].values()]
    passes = sum(views["units"][k]["audit"]["package"]["passes_adeetie_energy_test"] for k in fleet["units"])
    adeetie = views["units"][next(iter(fleet["units"]))]["audit"]["package"]["adeetie_energy_pct"]
    c = views["cluster"]
    lo, hi = c["rs_cr_yr"]["low"], c["rs_cr_yr"]["high"]
    mlo, mhi = c["evening_peak_mw"]["low"], c["evening_peak_mw"]["high"]
    ulo, uhi = c["scale"]["units"]["low"], c["scale"]["units"]["high"]
    rule = fleet["benefit_rule"]
    results = json.loads((ROOT / "data" / "results.json").read_text())
    raw_pilot = json.loads(pilot_path.read_text()) if pilot else None
    worse = [fleet["units"][k]["name"].split(",")[0].replace(" (synthetic)", "")
             for k in fleet["units"] if fleet["units"][k]["benefit"]["bill_saving_pct"] < 0]
    return "\n".join([
        START,
        "",
        *headline_lines(results, fleet, views, pilot),
        "In every table below a change is Galai against the usual day (in the pilot, against the month before Galai): "
        "a minus sign means a lower bill or less energy.",
        "",
        *foundry_lines(results),
        "**Simulated, on five synthetic units** built from published cluster studies; no real foundry's data. "
        f"Savings are Galai's plan, re-planned on each upset, against the usual day over the same "
        f"{fleet['n_days']:,} "
        "disturbed days per unit (slow heats, power cuts, furnace trips, moulding-line stops).",
        "",
        "| Unit (synthetic) | Tariff | Benefit | Whole bill, per month | Energy lines, per day | Retrofit package: kWh/t | Package payback |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
        *([f"A plus on the whole bill ({', '.join(worse)}) means the month's bill came out higher than on the usual day; "
           "the unit's `benefit.reasons` say why (for example, billed demand rising on disturbed days).", ""] if worse else []),
        f"kWh per tonne under the plan stays within {max(abs(x) for x in kwh):.2f}% of the usual day on every unit: "
        f"scheduling moves rupees, not kWh. The retrofit package clears ADEETIE's {adeetie}% "
        f"energy test on {passes} of {len(fleet['units'])} units.",
        "",
        f"Kolhapur-Sangli cluster, scaled bottom-up ({ulo} to {uhi} units, both ends of the published "
        f"induction share): Rs {lo:.1f} to {hi:.1f} crore a year on the energy lines, and {mlo:.1f} to {mhi:.1f} MW "
        "out of the evening peak.",
        "",
        *solar_lines(solar),
        *pilot_lines(pilot, raw_pilot, fleet),
        "Where each number comes from:",
        "",
        "- Benefit: `data/fleet.json` `units.<unit>.benefit.level`; the rule is `benefit_rule` there: "
        f"good = {rule['good']}; moderate = {rule['moderate']}; low = {rule['low']} (thresholds ASSUMPTION).",
        "- Whole bill and energy lines: `units.<unit>.benefit.bill_saving_pct` and `.energy_saving_pct` "
        "(the guard reading, `headline_guard`; the no-guard reading is in `disturbed_days.no_guard`).",
        "- kWh per tonne: `data/fleet.json` `units.<unit>.disturbed_days.<headline_guard>.policies.replan.kwh_t_saving_pct.mean`.",
        "- Retrofit package (IGBT furnace, lid, VFD compressed air): `data/views.json` "
        "`units.<unit>.audit.package.kwh_t_cut_pct`, `.payback_yr` and `.passes_adeetie_energy_test`.",
        "- Cluster: `data/views.json` `cluster.rs_cr_yr` and `cluster.evening_peak_mw` (low and high), "
        "`cluster.scale` for the unit count and its sources.",
        "- Rooftop solar: `data/results.json` `solar.msedcl.rows[]` at `recommended_kwp.btm_zero_export` "
        "(`attribution_lakh`, `invest.payback_yr`); the model foundry on MSEDCL, PVGIS yield.",
        *(["- Pilot: `data/pilot.json` through `galai.api.pilot_api.summary` (`units.<unit>.headline`); Level 0 is "
           "`units.<unit>.by_guard_wait.<guard>.level0_plan_and_replan.rs_t.pct`."] if pilot else []),
        "",
        END,
    ])


def foundry_lines(r: dict) -> list[str]:
    """The model foundry (the archetype, results.json): each scenario against the usual day B2."""
    rows = {x["code"]: x for x in r["msedcl"]}
    b2, r1, i3 = rows["B2"], rows["R1"], rows["I3"]
    p, shop = r["profile"], r["shop"]
    cut = lambda v: chg(-v)
    def row(label: str, x: dict, net: str) -> str:
        return (f"| {label} | {cut(x['cost_t_vs_B2_pct'])} | {cut(x['kwh_t_vs_B2_pct'])} | {cut(x['co2_flat_t_vs_B2_pct'])} "
                f"| {cut(x['co2_t_vs_B2_pct'])} | {net} |")
    other = {"tnerc": "Tamil Nadu", "gerc": "Gujarat", "uppcl": "UP", "kerc": "Karnataka"}
    i2 = {k: next(x for x in r[k] if x["code"] == "I2") for k in other}
    util = sorted(r["utilisation_power"], key=lambda x: x["kw_per_t"])
    kw_t = max(f["rated_kw"] / f["capacity_t"] for f in p["furnaces"])
    here = next((x for x in util if x["kw_per_t"] == kw_t), None)
    return [
        f"**The model foundry** (`data/results.json`): {p['name']}, MSEDCL HT-I(A) FY2026-27. The usual day melts as moulds "
        f"come in two shifts and obeys every shop-floor rule the scheduler obeys, so each saving is against a day the shop "
        f"can run: Rs {b2['cost_t']:,.0f} per tonne on the energy lines, {shop['heats']} heats a day.",
        "",
        "| Scenario | Energy cost / t | kWh / t | CO\u2082 / t (CEA flat) | CO\u2082 / t (hourly, upside only) | Net saving / yr |",
        "|---|---|---|---|---|---|",
        row("Naive rule: melt when the cheap band opens, no optimiser; ignores the moulding line, so not a day the shop can run", r1,
            f"Rs {r1['net_saving_lakh_vs_B2']:.1f} L (billed demand {r1['billing_demand_kva']:,.0f} kVA)"),
        row("Galai, existing shifts", rows["I1"], f"Rs {rows['I1']['net_saving_lakh_vs_B2']:.1f} L"),
        row("Galai, shift moved one hour earlier", rows["I2"], f"Rs {rows['I2']['net_saving_lakh_vs_B2']:.1f} L"),
        row(f"Galai + retrofit package (Rs {i3['ecm_capex_lakh']:.2f} L capex)", i3,
            f"Rs {i3['net_saving_lakh_vs_B2']:.1f} L, payback {i3['payback_yr']:.1f} yr"),
        f"| Same unit, shift moved: {' / '.join(other.values())} | {' / '.join(cut(i2[k]['cost_t_vs_B2_pct']) for k in other)} | | | | |",
        "",
        "How much a plan can save depends on spare melt capacity (melt-capacity utilisation = daily melt kWh / "
        "(melt kW x shift hours)). The same unit with other furnace sizes:",
        "",
        "| Furnace kW per t | Contract demand | Utilisation | Energy cost / t, existing shifts | Energy cost / t, shift moved |",
        "|---|---|---|---|---|",
        *[f"| {x['kw_per_t']:,}{' (this unit)' if x is here else ''} | {x['contract_demand_kva']:,} kVA | {x['util_pct']:.0f}% "
          f"| {chg(-x['I1_cost_pct'])} | {chg(-x['I2_cost_pct'])} |" for x in util if x["feasible"]],
        "",
        "At 500 kW per tonne the contract demand, less its headroom, leaves no room to run both crucibles at full power "
        "together (`docs/PRODUCT.md` 7.3).",
        "",
        "Every plan in `data/results.json` is proven optimal (`proven_optimal`, `mip_gap`). The hourly CO\u2082 column is "
        "upside only and not unique: plans that tie on cost and kWh can differ in it.",
        "",
    ]


def headline_lines(r: dict, fleet: dict, views: dict, pilot: dict | None) -> list[str]:
    """Three lines a reader sees first; each figure is one of the tables below."""
    i1 = next(x for x in r["msedcl"] if x["code"] == "I1")
    bill = [u["benefit"]["bill_saving_pct"] for u in fleet["units"].values()]
    cut = [views["units"][k]["audit"]["package"]["kwh_t_cut_pct"] for k in fleet["units"]]
    out = [
        f"- Scheduling alone, no capital: the model foundry's energy cost per tonne falls {i1['cost_t_vs_B2_pct']:.1f}% "
        f"with today's shifts; across the five synthetic units the whole bill falls {min(bill):.1f} to {max(bill):.1f}% a month.",
        f"- The retrofit package (IGBT furnace, lid, VFD compressed air) cuts kWh per tonne {min(cut):.1f} to {max(cut):.1f}%.",
    ]
    if pilot:
        h = [u["headline"] for u in pilot["units"].values() if u["headline"].get("change_pct") is not None]
        falls = sum(x["change_pct"] < 0 for x in h)
        clear = sum(x["change_pct"] < 0 and x["excludes_zero"] for x in h)
        units = f"all {len(h)} units" if falls == len(h) else f"{falls} of {len(h)} units"
        ci = ("every 95% interval clear of zero" if clear == falls
              else f"{clear} of them with the 95% interval clear of zero")
        out.append(f"- In the simulated pilot, Rs per tonne falls on {units}, {ci}.")
    return [*out, ""]


def solar_lines(s: dict) -> list[str]:
    kwp = s["recommended_kwp"]["btm_zero_export"]
    r = next(x for x in s["rows"] if x["arrangement"] == "btm_zero_export" and x["kwp"] == kwp)
    a, inv = r["attribution_lakh"], r["invest"]
    pay = "no payback in the panels' life" if inv["payback_yr"] is None else f"payback {inv['payback_yr']:.1f} years"
    return [
        f"Rooftop solar on the model foundry (MSEDCL, {kwp:,} kWp, the best size that fits the roof, no export): "
        f"the panels save Rs {a['rooftop_pv']:.1f} lakh a year, planning heats around them Rs {a['galai_increment']:.1f} "
        f"lakh more; {pay}.",
        "",
    ]


def pilot_lines(p: dict | None, raw: dict | None, fleet: dict) -> list[str]:
    if not p:
        return []
    d = p["design"]
    guard = str(d["guard_wait_min"])
    l0 = {k: raw["units"][k]["by_guard_wait"][guard]["level0_plan_and_replan"]["rs_t"]["pct"] for k in p["units"]}
    lo_k, hi_k = min(l0, key=l0.get), max(l0, key=l0.get)
    nm = lambda k: fleet["units"].get(k, {}).get("name", k).split(",")[0].replace(" (synthetic)", "")
    rows = []
    for k, u in p["units"].items():
        h = u["headline"]
        if h.get("change_pct") is None:
            continue
        rows.append(f"| {nm(k)} | {chg(h['change_pct'])} | {chg(h['ci95_low_pct'])} to {chg(h['ci95_high_pct'])} "
                    f"| {'yes' if h['excludes_zero'] else 'no'} |")
    lv = float(p["units"][next(iter(p["units"]))]["headline"]["level"])
    return [
        f"Simulated pilot, {d['observe_days']} days as usual then {d['galai_days']} with Galai on each unit, "
        f"{len(d['seeds'])} runs each "
        f"(headline fixed before the run: Rs per tonne, whole bill, prompts followed on {lv:.0%} of days):",
        "",
        "| Unit (synthetic) | Rs per tonne | 95% interval | Clear of zero |",
        "|---|---|---|---|",
        *rows,
        "",
        "The pilot measures something different from the fleet table. It compares a month with Galai against the month "
        "before it, and its headline includes the prompts drawn from the site meter and heat log (Level 1). With plans "
        f"and re-plans alone (Level 0, no meter) Rs per tonne changes {chg(l0[hi_k])} ({nm(hi_k)}) to {chg(l0[lo_k])} "
        f"({nm(lo_k)}). The fleet table compares the plan with the usual day on the same disturbed days. "
        "Why the figures differ: `docs/PRODUCT.md` 7.10.",
        "",
    ]


def main() -> None:
    text = block()
    readme = ROOT / "README.md"
    if "--write" in sys.argv or "--check" in sys.argv:
        s = readme.read_text()
        if START not in s or END not in s:
            sys.exit("README.md has no numbers block markers")
        new = s[:s.index(START)] + text + s[s.index(END) + len(END):]
        if "--check" in sys.argv:
            if new != s:
                sys.exit("README.md numbers are out of date: run docs/readme_numbers.py --write")
            print("README.md numbers match the data files")
            return
        readme.write_text(new)
        print("README.md numbers written")
        return
    print(text)


if __name__ == "__main__":
    main()

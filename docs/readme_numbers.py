"""Every figure in README.md, written from the generated data files only.

    cd sim
    uv run python ../docs/readme_numbers.py            # print the blocks
    uv run python ../docs/readme_numbers.py --write    # put them into README.md between their markers
    uv run python ../docs/readme_numbers.py --check    # exit 1 if README.md is out of date

README.md holds several blocks, each between `<!-- numbers:NAME ... -->` and `<!-- /numbers:NAME -->`; text
outside the blocks carries no figures. docs/RUBRIC.md, the map from each judging criterion to its evidence, holds
one block written the same way; --write and --check cover both files. Every figure is a key in data/results.json, data/fleet.json,
data/views.json, data/pilot.json (through the pilot summary) or the static demo's generated files in
web/public/demo/ (the bill check, the meter rig's scripted day and the savings report); the list at the end of
the results block names the keys. Nothing here computes a result: it picks, counts, rounds and formats.
Run it again whenever `galai simulate`, `galai fleet`, `galai views`, `galai pilot` or `galai demo-data`
regenerates the data.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "web" / "public" / "demo"


def marks(name: str) -> tuple[str, str]:
    return (f"<!-- numbers:{name} (docs/readme_numbers.py writes this block; do not edit by hand) -->",
            f"<!-- /numbers:{name} -->")


def load(p: Path) -> dict:
    return json.loads(p.read_text())


def pct(v: float, d: int = 1) -> str:
    return f"{v:.{d}f}%"


def chg(v: float, d: int = 1) -> str:
    """A change, signed, with a true minus: minus is a lower bill or less energy in every table."""
    s = f"{v:+.{d}f}%"
    return "0%" if float(s[:-1]) == 0 else s.replace("-", "−")


def inr(v: float, d: int = 0) -> str:
    """Indian digit grouping: 266536 -> 2,66,536; 354798.96 -> 3,54,798.96."""
    s = f"{abs(v):.{d}f}"
    whole, _, frac = s.partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(([head] if head else []) + parts) + "," + tail
    return ("-" if v < 0 else "") + whole + ("." + frac if frac else "")


WORD = {2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}
STATE = {"msedcl": "Maharashtra", "gerc": "Gujarat", "kerc": "Karnataka", "uppcl": "Uttar Pradesh", "tnerc": "Tamil Nadu"}


def word(n: int) -> str:
    return WORD.get(n, f"{n:,}")


def short(name: str) -> str:
    return name.split(",")[0].replace(" (synthetic)", "")


class D:
    """The data files, loaded once."""

    def __init__(self):
        self.r = load(ROOT / "data" / "results.json")
        self.f = load(ROOT / "data" / "fleet.json")
        self.v = load(ROOT / "data" / "views.json")
        self.row = {x["code"]: x for x in self.r["msedcl"]}
        self.rig = load(DEMO / "rig" / "kolhapur_medium.json")
        self.bill = load(DEMO / "bill_check.json")
        self.mv = load(DEMO / "units" / "kolhapur_medium.mv.json")
        p = ROOT / "data" / "pilot.json"
        self.pilot = self.raw_pilot = None
        if p.exists():
            from galai.api.pilot_api import summary      # the headline by the rule fixed before the run
            self.raw_pilot = load(p)
            self.pilot = summary(self.raw_pilot)

    def pilot_counts(self) -> tuple[int, int, int]:
        h = [u["headline"] for u in self.pilot["units"].values() if u["headline"].get("change_pct") is not None]
        return (sum(x["change_pct"] < 0 for x in h), sum(x["change_pct"] < 0 and x["excludes_zero"] for x in h), len(h))

    def package(self, k: str) -> dict:
        return self.v["units"][k]["audit"]["package"]


# ---------------------------------------------------------------- the first screen
def top(d: D) -> list[str]:
    i1, i3 = d.row["I1"], d.row["I3"]
    if round(i3["kwh_t_vs_B2_pct"], 1) != round(i3["co2_flat_t_vs_B2_pct"], 1):
        sys.exit("I3: kWh and CO2 per tonne no longer fall by the same share; reword the README's first screen")
    adeetie = d.package(next(iter(d.f["units"])))["adeetie_energy_pct"]
    total = next(ln for ln in d.bill["bills"][0]["lines"] if ln["line"] == "total")
    falls, clear, n = d.pilot_counts()
    pilot = (f"- **{falls} of {n} units** cut their cost per tonne in a simulated pilot"
             + (", every 95% interval clear of zero." if clear == falls else f", {clear} with the 95% interval clear of zero."))
    return [
        f"- **{pct(i1['cost_t_vs_B2_pct'])} lower energy charges per tonne** from the plan alone, on the shop's own shifts "
        f"and with no new equipment: Rs {i1['net_saving_lakh_vs_B2']:.1f} lakh a year on our model foundry.",
        f"- **{pct(i3['kwh_t_vs_B2_pct'])} less energy and CO₂ per tonne** once the plan runs with the retrofit "
        f"package Galai ranks for the unit's auditor, clearing ADEETIE's {adeetie}% energy test.",
        f"- **Rs {inr(total['printed'], 2)}**: a real public MSEDCL HT bill rebuilt by our bill engine, line by line, "
        "to the paisa.",
        pilot,
        "",
        f"The {word(len(d.f['units']))} foundry units Galai runs on are synthetic, built from published cluster audits, "
        "and the meter is simulated: it speaks real Modbus on Schneider's published EM6400NG register map, so a real "
        "meter connects by changing its address. The tariffs and the "
        "bill engine are real, and every result on this page is generated from the data files.",
    ]


# ---------------------------------------------------------------- the story
def tariff(d: D) -> list[str]:
    lc, b1 = d.r["legacy_check"], d.row["B1"]
    return [
        "From April 2025 Maharashtra's industrial tariff made the solar hours cheap and the evening dear (MERC Case 75 "
        f"of 2025). On our model foundry, the night pattern that shops built for the old tariff cost Rs "
        f"{inr(lc['B1_old_cost_t'])} a tonne against Rs {inr(lc['B2_old_cost_t'])} for a plain two-shift day. Under the "
        f"FY2026-27 tariff it costs Rs {inr(lc['B1_new_cost_t'])} against Rs {inr(lc['B2_new_cost_t'])}: "
        f"{pct(-b1['cost_t_vs_B2_pct'])} dearer. The cheapest way to melt has flipped, and most shops still run the "
        "old schedule.",
    ]


def rule(d: D) -> list[str]:
    r1, i1 = d.row["R1"], d.row["I1"]
    if not r1["breaks_rules"] or i1["breaks_rules"]:
        sys.exit("R1 should break the moulding rule and I1 none; reword the README's rule section")
    return [
        "The obvious fix is to melt everything the moment the cheap band opens. It cuts the energy charge per tonne "
        f"by {pct(r1['cost_t_vs_B2_pct'])}, but both furnaces then run together, billed demand climbs from "
        f"{i1['billing_demand_kva']:,.0f} to {r1['billing_demand_kva']:,.0f} kVA, and the demand charge eats the "
        f"saving: the year nets Rs {r1['net_saving_lakh_vs_B2']:.1f} lakh. It also ignores the moulding line, so a "
        f"shop could not run it. Galai's plan keeps billed demand at {i1['billing_demand_kva']:,.0f} kVA, keeps every "
        f"shop-floor rule and nets Rs {i1['net_saving_lakh_vs_B2']:.1f} lakh a year.",
    ]


def live(d: D) -> list[str]:
    al = d.rig["md_alerts"][0]
    st = d.rig["frames"][-1]["state"]
    fl, rp = st["faults"][0], st["replans"][0]
    if not (fl["proven"] and rp["proven"]) or rp["shortfall"]:
        sys.exit("the demo day's re-plan is no longer proven or loses a heat; reword the README's live day")
    tapped = rp["heats"] - rp["shortfall"]
    return [
        f"At {al['now']} the supervisor is about to start furnace {al.get('furnace', 'B')}. The meter shows "
        f"{al['now_kva']:,.0f} kVA; starting now would lift the month's billed demand to {al['start_now_kva']:,.0f} kVA "
        f"and add Rs {inr(al['rs_month'])} to this month's bill. Galai says wait {al['wait_min']} minutes and start at "
        f"{al['start_at']}, at no extra cost today. Later furnace {fl['furnace']} trips with a heat in it: Galai "
        "re-plans the rest of the day in under a second on the live system, proves the new plan is the best one, and "
        f"{tapped} of {rp['heats']} heats still tap.",
        "",
        "```mermaid",
        "sequenceDiagram",
        "    participant M as Meter (simulated, Modbus)",
        "    participant G as Galai",
        "    participant S as Supervisor",
        "    M->>G: Live kW and kVA",
        f"    Note over G: {al['now']} starting furnace {al.get('furnace', 'B')} now would lift billed demand to "
        f"{al['start_now_kva']:,.0f} kVA",
        f"    G->>S: Wait {al['wait_min']} min, start {al['start_at']}, no extra cost. Start now, Rs {inr(al['rs_month'])} "
        "more this month",
        "    S->>G: Waits",
        f"    M->>G: Furnace {fl['furnace']} trips with a heat in it",
        "    G->>G: Re-plans the rest of the day and proves it best",
        f"    G->>S: New plan, {tapped} of {rp['heats']} heats still tap, the day costs Rs {inr(fl['change_rs'])} more",
        "```",
    ]


def evidence(d: D) -> list[str]:
    bills = d.bill["bills"]
    lines = [ln for b in bills for ln in b["lines"]]
    total = next(ln for ln in bills[0]["lines"] if ln["line"] == "total")
    units = d.f["units"]
    inside = sum(bool(u["calibration"]["error"]["melt_kwh_per_good_t"]["inside_range"]) for u in units.values())
    energy = [u["benefit"]["energy_saving_pct"] for u in units.values()]
    bill = [u["benefit"]["bill_saving_pct"] for u in units.values()]
    kwh = [u["disturbed_days"][u["headline_guard"]]["policies"]["replan"]["kwh_t_saving_pct"]["mean"] for u in units.values()]
    tot, truth = d.mv["total"], d.mv["truth"]
    falls, clear, n = d.pilot_counts()
    states = sorted({STATE[u["tariff_id"].split("/")[0]] for u in units.values()})
    names = [short(u["name"]).replace(" unit", "") for u in units.values()]
    return [
        f"- **A real bill, to the paisa.** The bill engine rebuilds MSEDCL's public HT bill and lands on its printed "
        f"total, Rs {inr(total['printed'], 2)}. Across {word(len(bills))} public bills, {sum(x['verdict'] == 'match' for x in lines)} "
        f"of {len(lines)} printed lines match to the paisa; the bill reader reads the PDFs into the same lines.",
        f"- **{word(len(units)).capitalize()} units** ({', '.join(names[:-1])} and {names[-1]}) on the tariffs "
        f"of {word(len(states))} states ({', '.join(states[:-1])} and {states[-1]}), each built from a published "
        "cluster audit, with its own furnaces, shifts and moulding line.",
        f"- **Calibration from bills.** Given only a year of a unit's bills, the model recovers the settings that made "
        f"them inside its stated range on {inside} of {len(units)} units.",
        f"- **{d.f['n_days']:,} disturbed days per unit** (slow heats, power cuts, furnace trips, moulding-line stops), "
        f"re-planned as they happen: energy charges per tonne fall {pct(min(energy))} to {pct(max(energy))}, the whole "
        f"bill {pct(min(bill))} to {pct(max(bill))} a month, kWh per tonne moves {max(abs(x) for x in kwh):.2f}% at most, "
        "and no unit melts fewer heats than its usual day.",
        f"- **A savings report the way an M&V auditor writes it** (IPMVP Option C, from bills only): Rs "
        f"{tot['avoided_rs'] / 1e5:.1f} lakh avoided in a year on Kolhapur medium, {tot['confidence']:.0%} interval Rs "
        f"{tot['avoided_rs_low'] / 1e5:.1f} to {tot['avoided_rs_high'] / 1e5:.1f} lakh; the simulated truth, Rs "
        f"{truth['avoided_rs'] / 1e5:.1f} lakh, sits inside it.",
        f"- **A simulated pilot with its rules fixed before it ran**: a month as usual, then a month with Galai. Cost per "
        f"tonne falls on {falls} of {n} units" + (", every interval clear of zero." if clear == falls else "."),
    ]


def beyond(d: D) -> list[str]:
    a = d.v["units"]["kolhapur_medium"]["audit"]
    cd, pf = a["contract_demand"], a["apfc"]
    if cd["lines_rs_year"]["excess_rs"]["recommended"] != 0:
        sys.exit("the recommended contract demand still pays an overrun charge; reword the README")
    label = {"furnace_lid": "a furnace lid", "base_factor": "a VFD compressor", "furnace_type": "an IGBT furnace supply"}
    ecm = ", ".join(f"{label[next(iter(e['effect']))]} {e['payback_yr']:.1f} yr" for e in d.r["ecm_ranking"])
    passes = sum(d.package(k)["passes_adeetie_energy_test"] for k in d.f["units"])
    c, g = d.v["cluster"], d.v["cluster"]["grid"]["rs_cr_yr_by_price_set"]["allowed"]
    s = d.r["solar"]["msedcl"]
    kwp = s["recommended_kwp"]["btm_zero_export"]
    sr = next(x for x in s["rows"] if x["arrangement"] == "btm_zero_export" and x["kwp"] == kwp)
    return [
        "- **The owner** gets a monthly card measured from the bill: what the plan saved, kWh per tonne, and one action.",
        f"- **The auditor** gets a workbench that finds money on the bill itself. On Kolhapur medium, demand went over "
        f"the contract {cd['current']['months_over']} times in a year; raising the contract demand to "
        f"{cd['recommended_kva']:,} kVA ends the overrun charge. A power factor of {pf['target_pf']:.2f} costs Rs "
        f"{pf['capex_lakh']:.1f} lakh once and saves Rs {pf['saving_lakh_yr']:.1f} lakh a year under kVAh billing. "
        f"Retrofits are ranked by payback ({ecm}), the package clears ADEETIE's energy test on {passes} of "
        f"{len(d.f['units'])} units, and a printable pre-DPR goes to the auditor.",
        f"- **The cluster.** Kolhapur-Sangli, scaled bottom-up: Rs {c['rs_cr_yr']['low']:.1f} to "
        f"{c['rs_cr_yr']['high']:.1f} crore a year on the energy lines, and {c['evening_peak_mw']['low']:.1f} to "
        f"{c['evening_peak_mw']['high']:.1f} MW moved out of the evening peak, worth Rs {g['low']:.1f} to "
        f"{g['high']:.1f} crore a year to the grid at the rates MERC allowed. It is not a cut in the state peak, "
        "which falls in the solar hours.",
        f"- **Rooftop solar.** On the model foundry, {kwp:,} kWp (the best size that fits the roof) saves Rs "
        f"{sr['attribution_lakh']['rooftop_pv']:.1f} lakh a year, and Galai credits itself nothing for melting into "
        "it." if sr["attribution_lakh"]["galai_melts_into_sun"] == 0 else
        f"- **Rooftop solar.** On the model foundry, {kwp:,} kWp saves Rs {sr['attribution_lakh']['rooftop_pv']:.1f} lakh a year.",
    ]


# ---------------------------------------------------------------- the results in detail
def results(d: D) -> list[str]:
    fleet, views = d.f, d.v
    rows = []
    for key, u in fleet["units"].items():
        b = u["benefit"]
        pkg = views["units"][key]["audit"]["package"]
        rows.append(f"| {u['name'].replace(' (synthetic)', '')} | `{u['tariff_id']}` | {b['level']} "
                    f"| {chg(-b['bill_saving_pct'])} | {chg(-b['energy_saving_pct'])} "
                    f"| {chg(-pkg['kwh_t_cut_pct'])} | {pkg['payback_yr']:.1f} yr |")
    worse = [short(u["name"]) for u in fleet["units"].values() if u["benefit"]["bill_saving_pct"] < 0]
    rule_ = fleet["benefit_rule"]
    return [
        "A change is Galai against the usual day (in the pilot, against the month before Galai): a minus sign means a "
        "lower bill or less energy.",
        "",
        *foundry_lines(d.r),
        f"**The five units**, Galai re-planning on each upset against the usual day over the same "
        f"{fleet['n_days']:,} disturbed days per unit:",
        "",
        "| Unit (synthetic) | Tariff | Benefit | Whole bill, per month | Energy lines, per day | Retrofit package: kWh/t | Package payback |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
        *([f"A plus on the whole bill ({', '.join(worse)}) means the month's bill came out higher than on the usual day; "
           "the unit's `benefit.reasons` say why.", ""] if worse else []),
        *pilot_lines(d),
        "<details><summary>Where each number comes from</summary>",
        "",
        "- Model foundry: `data/results.json` `msedcl[code=...]` (B2 the usual day, R1 the naive rule, I1 to I3 Galai); "
        "`legacy_check` for the old tariff; `utilisation_power` for furnace sizes; `ecm_ranking` for retrofit paybacks; "
        "`solar.msedcl` for rooftop solar.",
        "- Benefit: `data/fleet.json` `units.<unit>.benefit.level`; the rule is `benefit_rule` there: "
        f"good = {rule_['good']}; moderate = {rule_['moderate']}; low = {rule_['low']} (thresholds ASSUMPTION).",
        "- Whole bill and energy lines: `units.<unit>.benefit.bill_saving_pct` and `.energy_saving_pct` "
        "(the guard reading, `headline_guard`; the no-guard reading is in `disturbed_days.no_guard`). kWh per tonne: "
        "`units.<unit>.disturbed_days.<headline_guard>.policies.replan.kwh_t_saving_pct.mean`. Calibration: "
        "`units.<unit>.calibration.error.melt_kwh_per_good_t.inside_range`.",
        "- Retrofit package, contract demand, power factor: `data/views.json` `units.<unit>.audit.package`, "
        "`.contract_demand`, `.apfc`. Cluster: `cluster.rs_cr_yr`, `cluster.evening_peak_mw`, "
        "`cluster.grid.rs_cr_yr_by_price_set.allowed`.",
        "- Bill check, the meter rig's scripted day and the savings report: the static demo's generated files "
        "`web/public/demo/bill_check.json`, `rig/kolhapur_medium.json` (`md_alerts`, the last frame's `faults` and "
        "`replans`) and `units/kolhapur_medium.mv.json`.",
        *(["- Pilot: `data/pilot.json` through `galai.api.pilot_api.summary` (`units.<unit>.headline`); Level 0 is "
           "`units.<unit>.by_guard_wait.<guard>.level0_plan_and_replan.rs_t.pct`."] if d.pilot else []),
        "",
        "</details>",
    ]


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
        f"**The model foundry** (`data/results.json`): {p['name']}, MSEDCL HT-I(A) FY2026-27. The usual day melts as "
        f"moulds come in two shifts and keeps every shop-floor rule the plan keeps: Rs {b2['cost_t']:,.0f} per tonne on "
        f"the energy lines, {shop['heats']} heats a day. Every plan is proven optimal.",
        "",
        "| Scenario | Energy cost / t | kWh / t | CO₂ / t (CEA flat) | CO₂ / t (hourly, upside only) | Net saving / yr |",
        "|---|---|---|---|---|---|",
        row("Naive rule: melt when the cheap band opens; ignores the moulding line", r1,
            f"Rs {r1['net_saving_lakh_vs_B2']:.1f} L (billed demand {r1['billing_demand_kva']:,.0f} kVA)"),
        row("Galai, existing shifts", rows["I1"], f"Rs {rows['I1']['net_saving_lakh_vs_B2']:.1f} L"),
        row("Galai, shift moved one hour earlier", rows["I2"], f"Rs {rows['I2']['net_saving_lakh_vs_B2']:.1f} L"),
        row(f"Galai + retrofit package (Rs {i3['ecm_capex_lakh']:.2f} L capex)", i3,
            f"Rs {i3['net_saving_lakh_vs_B2']:.1f} L, payback {i3['payback_yr']:.1f} yr"),
        f"| Same unit, shift moved: {' / '.join(other.values())} | {' / '.join(cut(i2[k]['cost_t_vs_B2_pct']) for k in other)} | | | | |",
        "",
        "<details><summary>The same unit with other furnace sizes: the saving follows spare melt capacity</summary>",
        "",
        "Melt-capacity utilisation = daily melt kWh / (melt kW x shift hours).",
        "",
        "| Furnace kW per t | Contract demand | Utilisation | Energy cost / t, existing shifts | Energy cost / t, shift moved |",
        "|---|---|---|---|---|",
        *[f"| {x['kw_per_t']:,}{' (this unit)' if x is here else ''} | {x['contract_demand_kva']:,} kVA | {x['util_pct']:.0f}% "
          f"| {chg(-x['I1_cost_pct'])} | {chg(-x['I2_cost_pct'])} |" for x in util if x["feasible"]],
        "",
        "At 500 kW per tonne the contract demand, less its headroom, leaves no room to run both crucibles at full power "
        "together (`docs/PRODUCT.md` 7.3). The hourly CO₂ column is upside only and not unique: plans that tie on "
        "cost and kWh can differ in it.",
        "",
        "</details>",
        "",
    ]


def pilot_lines(d: D) -> list[str]:
    p, raw = d.pilot, d.raw_pilot
    if not p:
        return []
    des = p["design"]
    guard = str(des["guard_wait_min"])
    l0 = {k: raw["units"][k]["by_guard_wait"][guard]["level0_plan_and_replan"]["rs_t"]["pct"] for k in p["units"]}
    lo_k, hi_k = min(l0, key=l0.get), max(l0, key=l0.get)
    nm = lambda k: short(d.f["units"].get(k, {}).get("name", k))
    rows = []
    for k, u in p["units"].items():
        h = u["headline"]
        if h.get("change_pct") is None:
            continue
        rows.append(f"| {nm(k)} | {chg(h['change_pct'])} | {chg(h['ci95_low_pct'])} to {chg(h['ci95_high_pct'])} "
                    f"| {'yes' if h['excludes_zero'] else 'no'} |")
    lv = float(p["units"][next(iter(p["units"]))]["headline"]["level"])
    return [
        f"**Simulated pilot**, {des['observe_days']} days as usual then {des['galai_days']} with Galai on each unit, "
        f"{len(des['seeds'])} runs each; headline fixed before the run: Rs per tonne, whole bill, prompts followed on "
        f"{lv:.0%} of days.",
        "",
        "| Unit (synthetic) | Rs per tonne | 95% interval | Clear of zero |",
        "|---|---|---|---|",
        *rows,
        "",
        "The pilot compares a month with Galai against the month before it, and its headline includes the prompts drawn "
        f"from the site meter and heat log. With plans and re-plans alone Rs per tonne changes {chg(l0[hi_k])} "
        f"({nm(hi_k)}) to {chg(l0[lo_k])} ({nm(lo_k)}). Why it differs from the table above: `docs/PRODUCT.md` 7.10.",
        "",
    ]


# ---------------------------------------------------------------- the rubric map
VIDEO = "https://youtu.be/N5JG1GZEt2I"
CRITERIA = [   # the judging criteria as published for the round, with their weights
    ("impact", "Impact and measurability", 25),
    ("problem", "Problem", 20),
    ("architecture", "Architecture and design", 20),
    ("feasibility", "Feasibility and affordability", 20),
    ("sustainability", "Sustainability", 15),
]
SECTION = {   # README headings, as GitHub anchors
    "how": ("How it works", "how-it-works"),
    "tariff": ("The tariff moved", "the-tariff-moved"),
    "phone": ("Tomorrow's plan on the supervisor's phone", "tomorrows-plan-on-the-supervisors-phone"),
    "rule": ("Why the obvious rule falls short", "why-the-obvious-rule-falls-short"),
    "live": ("A live day", "a-live-day-warn-first-re-plan-when-something-breaks"),
    "evidence": ("The evidence", "the-evidence"),
    "beyond": ("For the owner, the auditor and the cluster", "for-the-owner-the-auditor-and-the-cluster"),
    "results": ("Results in detail", "results-in-detail"),
    "local": ("Run it locally", "run-it-locally"),
    "regen": ("Regenerate the numbers and run the tests", "regenerate-the-numbers-and-run-the-tests"),
}


def at(t: str) -> str:
    """A chapter of the demo video, as a link that starts there."""
    m, s = (int(x) for x in t.split(":"))
    return f"[{t}]({VIDEO}?t={60 * m + s})"


def rubric_rows(d: D) -> dict[str, list[dict]]:
    """Each criterion's evidence: the claim with its figures, and where to read, watch and check it.

    `deck` is the slide of the Phase 2 deck in the submission, `video` a chapter of the demo video; the claim text
    is the only place a figure appears, and every figure comes from the data files like the rest of this script."""
    from galai.rig import registers
    i1, i3, r1, b1 = d.row["I1"], d.row["I3"], d.row["R1"], d.row["B1"]
    lc = d.r["legacy_check"]
    units = d.f["units"]
    n = len(units)
    energy = [u["benefit"]["energy_saving_pct"] for u in units.values()]
    bill = [u["benefit"]["bill_saving_pct"] for u in units.values()]
    inside = sum(bool(u["calibration"]["error"]["melt_kwh_per_good_t"]["inside_range"]) for u in units.values())
    lines = [ln for b in d.bill["bills"] for ln in b["lines"]]
    total = next(ln for ln in d.bill["bills"][0]["lines"] if ln["line"] == "total")
    tot, truth, inv = d.mv["total"], d.mv["truth"], d.mv["invoice"]
    falls, clear, npil = d.pilot_counts()
    plans = [x for k in ("msedcl", "tnerc", "gerc", "uppcl", "kerc") for x in d.r[k] if x["group"].startswith("scheduler")]
    proven = sum(bool(x["proven_optimal"]) for x in plans)
    al = d.rig["md_alerts"][0]
    rp = d.rig["frames"][-1]["state"]["replans"][0]
    a = d.v["units"]["kolhapur_medium"]["audit"]
    cd, pf = a["contract_demand"], a["apfc"]
    passes = sum(d.package(k)["passes_adeetie_energy_test"] for k in units)
    adeetie = d.package(next(iter(units)))["adeetie_energy_pct"]
    c, g = d.v["cluster"], d.v["cluster"]["grid"]["rs_cr_yr_by_price_set"]["allowed"]
    s = d.r["solar"]["msedcl"]
    kwp = s["recommended_kwp"]["btm_zero_export"]
    sr = next(x for x in s["rows"] if x["arrangement"] == "btm_zero_export" and x["kwp"] == kwp)
    T = "sim/tests/"
    return {
        "impact": [
            dict(claim=f"The plan alone cuts energy charges per tonne by {pct(i1['cost_t_vs_B2_pct'])} on the model "
                       f"foundry, Rs {i1['net_saving_lakh_vs_B2']:.1f} lakh a year, with no new equipment, against a usual "
                       "day held to the same shop-floor rules.",
                 readme="results", deck="5", video="0:00", code="`sim/src/galai/evaluate.py`, `sim/src/galai/baselines.py`",
                 test=f"`{T}test_results.py::test_every_plan_in_results_obeys_the_shop_floor`", val="4, 6"),
            dict(claim=f"It holds on bad days: over {d.f['n_days']:,} disturbed days per unit, re-planned as they happen, "
                       f"energy charges per tonne fall {pct(min(energy))} to {pct(max(energy))} and the whole bill "
                       f"{pct(min(bill))} to {pct(max(bill))} a month on all {word(n)} units.",
                 readme="evidence", deck="9", video="2:05", code="`sim/src/galai/simulator.py`, `sim/src/galai/fleet.py`",
                 test=f"`{T}test_simulator.py::test_disturbed_days_keep_the_floor`", val="7"),
            dict(claim=f"Measured the way an M&V auditor measures (IPMVP Option C, bills only): Rs "
                       f"{tot['avoided_rs'] / 1e5:.1f} lakh avoided in a year on Kolhapur medium, {tot['confidence']:.0%} "
                       f"interval Rs {tot['avoided_rs_low'] / 1e5:.1f} to {tot['avoided_rs_high'] / 1e5:.1f} lakh, with the "
                       f"simulated truth, Rs {truth['avoided_rs'] / 1e5:.1f} lakh, inside it.",
                 readme="evidence", deck="11", video="2:35", code="`sim/src/galai/mv.py`",
                 test=f"`{T}test_mv.py::test_recovers_a_known_saving`", val="20"),
            dict(claim=f"A simulated pilot judged by a rule fixed before it ran: cost per tonne falls on {falls} of {npil} "
                       f"units" + (", every 95% interval clear of zero." if clear == falls else f", {clear} with the 95% interval clear of zero."),
                 readme="results", deck="11", video="", code="`sim/src/galai/pilot.py`",
                 test=f"`{T}test_pilot.py::test_pilot_output_repeats_byte_for_byte_and_has_the_split`", val="18"),
            dict(claim=f"The auditor's workbench finds money on the bill itself: a contract demand of "
                       f"{cd['recommended_kva']:,} kVA ends the overrun charge, and a power factor of {pf['target_pf']:.2f} "
                       f"costs Rs {pf['capex_lakh']:.1f} lakh once and saves Rs {pf['saving_lakh_yr']:.1f} lakh a year, "
                       "each priced by re-billing the unit's own months.",
                 readme="beyond", deck="12", video="2:57", code="`sim/src/galai/contract.py`, `sim/src/galai/apfc.py`",
                 test=f"`{T}test_contract.py::test_year_is_the_bill_engine`, `{T}test_apfc.py::test_kvah_row_is_the_bill_engine_at_both_pfs`",
                 val="14, 15"),
        ],
        "problem": [
            dict(claim=f"The tariff flipped: the night pattern shops built for the old MSEDCL tariff cost Rs "
                       f"{inr(lc['B1_old_cost_t'])} a tonne against Rs {inr(lc['B2_old_cost_t'])} for a two-shift day; "
                       f"under FY2026-27 it costs Rs {inr(lc['B1_new_cost_t'])} against Rs {inr(lc['B2_new_cost_t'])}, "
                       f"{pct(-b1['cost_t_vs_B2_pct'])} dearer.",
                 readme="tariff", deck="2", video="0:00", code="`sim/src/galai/tariffs/`, `sim/src/galai/tariff.py`",
                 test=f"`{T}test_tariff.py::test_slot_prices_agree_with_the_bill`", val="2, 12"),
            dict(claim=f"The tariff model is checked on a real public MSEDCL HT bill: Rs {inr(total['printed'], 2)} "
                       f"rebuilt to the paisa, and {sum(x['verdict'] == 'match' for x in lines)} of {len(lines)} printed "
                       f"lines across {word(len(d.bill['bills']))} public bills.",
                 readme="evidence", deck="7", video="2:05", code="`sim/src/galai/bill.py`, `sim/src/galai/tariff.py`",
                 test=f"`{T}test_tariff.py::test_msedcl_rebuilds_dec_2025_bill`, `{T}test_bill.py::test_parsed_bill_reconciles_to_the_paisa`",
                 val="1"),
            dict(claim=f"The obvious fix fails on the shop floor: melting everything when the cheap band opens lifts "
                       f"billed demand from {i1['billing_demand_kva']:,.0f} to {r1['billing_demand_kva']:,.0f} kVA, nets Rs "
                       f"{r1['net_saving_lakh_vs_B2']:.1f} lakh a year against Galai's Rs {i1['net_saving_lakh_vs_B2']:.1f} "
                       "lakh, and breaks the moulding line.",
                 readme="rule", deck="3", video="0:51", code="`sim/src/galai/baselines.py`, `sim/src/galai/rules.py`",
                 test=f"`{T}test_results.py::test_baseline_obeys_the_shop_floor_in_every_sweep`", val="6"),
        ],
        "architecture": [
            dict(claim=f"Three layers, as Schneider's EcoStruxure names them: an energy meter on Schneider's published "
                       f"EM6400NG register list ({len(registers.MAP)} registers, each checked against the list), a Modbus "
                       "gateway on the shop floor, and Galai in the apps and analytics layer. The meter is simulated.",
                 readme="how", deck="6", video="1:17", code="`sim/src/galai/rig/registers.py`, `sim/src/galai/rig/gateway.py`",
                 test=f"`{T}test_rig.py::test_map_follows_the_list`, `{T}test_rig.py::test_gateway_reads_equal_simulator_truth`",
                 val="11"),
            dict(claim=f"A MILP planner (PuLP and HiGHS) whose plans are priced by a separate evaluator and checked by "
                       f"separate shop-floor rules: {proven} of {len(plans)} scenario plans proven optimal, and the "
                       "solver's objective equals the evaluator's price.",
                 readme="how", deck="6", video="0:25", code="`sim/src/galai/milp.py`, `sim/src/galai/evaluate.py`, `sim/src/galai/rules.py`",
                 test=f"`{T}test_planning.py::test_solver_plans_pass_the_independent_rules`, `{T}test_planning.py::test_solver_objective_matches_the_evaluator`",
                 val="2, 4, 5, 10"),
            dict(claim=f"On a live day: at {al['now']} the demand alert prices a start at Rs {inr(al['rs_month'])} "
                       f"this month and says wait {al['wait_min']} minutes; a furnace trip is re-planned, proven, and "
                       f"{rp['heats'] - rp['shortfall']} of {rp['heats']} heats still tap.",
                 readme="live", deck="8", video="1:17", code="`sim/src/galai/planning.py` (`replan`, `md_alert`), `sim/src/galai/rig/driver.py`",
                 test=f"`{T}test_rig.py::test_fault_replans_within_3s`, `{T}test_rig.py::test_demo_scenario_alert_on_cue`",
                 val="11, 13"),
            dict(claim="One command rebuilds every data file, and the same inputs give the same files to the byte.",
                 readme="regen", deck="13", video="", code="`scripts/reproduce.sh`",
                 test=f"`{T}test_fleet.py::test_fleet_build_is_reproducible`", val="8"),
            dict(claim="A live solver behind the public demo, so a visitor re-plans a day in the browser. (coming)",
                 readme="", deck="", video="", code="", test="", val=""),
        ],
        "feasibility": [
            dict(claim=f"Galai starts from what a unit already has (its bills, nameplates, shifts and tonnage) and no new "
                       f"sensors: given only a year of bills, calibration recovers the settings inside its stated range "
                       f"on {inside} of {n} units.",
                 readme="how", deck="7", video="2:05", code="`sim/src/galai/calibrate.py`, `sim/src/galai/bill.py`",
                 test=f"`{T}test_calibrate.py::test_recovers_known_settings`, `{T}test_fleet.py::test_year_and_calibration`",
                 val="3"),
            dict(claim="The supervisor's screens run on a phone, from a share link with no login, in English, Hindi and "
                       "Marathi, and print as a sheet for the shop floor.",
                 readme="phone", deck="4", video="0:25", code="`web/src/views/supervisor/`, `web/src/locales/`",
                 test="`web/e2e/static.spec.ts`", val="23, 24"),
            dict(claim="Open source end to end, nothing paid: the public demo is a static site, and the live system runs "
                       "from one Docker Compose file.",
                 readme="local", deck="14", video="", code="`deploy/compose.yaml`",
                 test=f"`{T}test_deploy.py::test_site_serves_web_and_api`", val=""),
            dict(claim=f"The foundry pays only from the saving measured on its bills, invoiced on the lower bound of the "
                       f"interval: Rs {inr(inv['amount_due_rs'])} for the year on Kolhapur medium at a {inv['share']:.0%} share.",
                 readme="", deck="14", video="", code="`sim/src/galai/mv.py`",
                 test=f"`{T}test_mv.py::test_invoice_at_any_share`", val="20"),
            dict(claim="A bill reader for a photo or any PDF, accepted only when the bill engine reproduces it to the "
                       "paisa. (coming)",
                 readme="", deck="", video="", code="", test="", val=""),
        ],
        "sustainability": [
            dict(claim=f"With the retrofit package Galai ranks, energy and CO₂ per tonne fall {pct(i3['kwh_t_vs_B2_pct'])} "
                       f"on the model foundry, and the package clears ADEETIE's {adeetie}% energy test on {passes} of {n} units.",
                 readme="results", deck="10", video="2:57", code="`sim/src/galai/views.py`, `sim/src/galai/evaluate.py`",
                 test=f"`{T}test_views.py::test_audit_package_and_adeetie`", val=""),
            dict(claim=f"Stated plainly: the plan alone moves cost, not energy (kWh per tonne {chg(-i1['kwh_t_vs_B2_pct'])}), "
                       "so the energy and CO₂ cut is claimed for the retrofits only.",
                 readme="results", deck="13", video="", code="`sim/src/galai/evaluate.py`",
                 test=f"`{T}test_results.py::test_every_plan_in_results_obeys_the_shop_floor`", val="6"),
            dict(claim=f"Kolhapur-Sangli, scaled bottom-up: {c['evening_peak_mw']['low']:.1f} to "
                       f"{c['evening_peak_mw']['high']:.1f} MW moved out of the evening peak, worth Rs {g['low']:.1f} to "
                       f"{g['high']:.1f} crore a year to the grid at the rates MERC allowed; not a cut in the state peak.",
                 readme="beyond", deck="12", video="3:18", code="`sim/src/galai/grid.py`, `sim/src/galai/views.py`",
                 test=f"`{T}test_grid.py::test_the_same_load_is_worth_nothing`", val="16"),
            dict(claim=f"Rooftop solar is credited to the roof: {kwp:,} kWp saves Rs "
                       f"{sr['attribution_lakh']['rooftop_pv']:.1f} lakh a year, and Galai credits itself "
                       + ("nothing" if sr["attribution_lakh"]["galai_melts_into_sun"] == 0 else
                          f"Rs {sr['attribution_lakh']['galai_melts_into_sun']:.1f} lakh") + " for melting into it.",
                 readme="beyond", deck="", video="", code="`sim/src/galai/solar.py`",
                 test=f"`{T}test_solar.py::test_attribution_adds_up_and_credits_the_sun`", val="19"),
        ],
    }


def rubric(d: D) -> list[str]:
    """README: one line per criterion, its first piece of evidence, and where to read, watch and check it."""
    rows = rubric_rows(d)
    out = ["| Criterion | The evidence | Read | Watch | Check |", "|---|---|---|---|---|"]
    for key, name, w in CRITERIA:
        r = rows[key][0]
        title, anchor = SECTION[r["readme"]]
        out.append(f"| **{name}** ({w}) | {r['claim']} | [{title}](#{anchor}) | {at(r['video'])} | {r['test'].split(', ')[0]} |")
    return [
        "How each judging criterion is met, with the strongest evidence first. The full map, with every claim, deck "
        "slide, code path and test: [docs/RUBRIC.md](docs/RUBRIC.md).",
        "",
        *out,
    ]


def rubric_doc(d: D) -> list[str]:
    """docs/RUBRIC.md: every claim, criterion by criterion."""
    rows = rubric_rows(d)
    out = []
    for key, name, w in CRITERIA:
        out += [f"## {name} ({w} points)", "",
                "| Evidence | README | Deck | Video | Code | Test | VALIDATION |", "|---|---|---|---|---|---|---|"]
        for r in rows[key]:
            if not r["readme"] and not r["code"]:
                out.append(f"| {r['claim']} | | | | | | |")
                continue
            readme = f"[{SECTION[r['readme']][0]}](../README.md#{SECTION[r['readme']][1]})" if r["readme"] else ""
            out.append(f"| {r['claim']} | {readme} | {r['deck']} | {at(r['video']) if r['video'] else ''} "
                       f"| {r['code']} | {r['test']} | {r['val']} |")
        out.append("")
    return out[:-1]


BLOCKS = {"top": top, "rubric": rubric, "tariff": tariff, "rule": rule, "live": live, "evidence": evidence,
          "beyond": beyond, "results": results}
TARGETS = {ROOT / "README.md": BLOCKS, ROOT / "docs" / "RUBRIC.md": {"rubric-map": rubric_doc}}


def main() -> None:
    d = D()
    write, check = "--write" in sys.argv, "--check" in sys.argv
    printed = []
    for path, blocks in TARGETS.items():
        texts = {k: "\n".join([marks(k)[0], "", *fn(d), "", marks(k)[1]]) for k, fn in blocks.items()}
        name = path.relative_to(ROOT)
        if not (write or check):
            printed += texts.values()
            continue
        s = old = path.read_text()
        for k, text in texts.items():
            a, b = marks(k)
            if s.count(a) != 1 or s.count(b) != 1:
                sys.exit(f"{name} needs exactly one '{a}' and one '{b}'")
            s = s[:s.index(a)] + text + s[s.index(b) + len(b):]
        if check:
            if s != old:
                sys.exit(f"{name} numbers are out of date: run docs/readme_numbers.py --write")
            print(f"{name} numbers match the data files ({len(texts)} blocks)")
        else:
            path.write_text(s)
            print(f"{name} numbers written ({len(texts)} blocks)")
    if printed:
        print("\n\n".join(printed))


if __name__ == "__main__":
    main()

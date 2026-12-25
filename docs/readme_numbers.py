"""Every figure in README.md, docs/RESULTS.md, docs/RUBRIC.md and the blocks of docs/METHODOLOGY.md and
docs/VALIDATION.md, written from the generated data files only.

    cd sim
    uv run python ../docs/readme_numbers.py            # print the blocks
    uv run python ../docs/readme_numbers.py --write    # put them into the files between their markers
    uv run python ../docs/readme_numbers.py --check    # exit 1 if any file is out of date

README.md holds several blocks, each between `<!-- numbers:NAME ... -->` and `<!-- /numbers:NAME -->`; text
outside the blocks carries no figures. docs/RESULTS.md (the results in detail) and docs/RUBRIC.md (the map from
each judging criterion to its evidence) hold blocks written the same way, and so do docs/METHODOLOGY.md and
docs/VALIDATION.md, where one block is written into both so the method and its check quote the same figures;
--write and --check cover all five files. Every figure is a key in data/results.json, data/fleet.json,
data/views.json, data/pilot.json (through the pilot summary) or the static demo's generated files in
web/public/demo/ (the bill check, the meter rig's scripted day and the savings report), the latency, bill-reader and
voice files in data/, and the hosted solver's recorded re-plan in web/src/fixtures/live/; the list at the end of
the results block names the keys. Nothing here computes a result: it picks, counts, rounds and formats.
Run it again whenever `galai simulate`, `galai fleet`, `galai views`, `galai pilot` or `galai demo-data`
regenerates the data.
"""

import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "web" / "public" / "demo"


def marks(name: str) -> tuple[str, str]:
    return (f"<!-- numbers:{name} (docs/readme_numbers.py writes this block; do not edit by hand) -->",
            f"<!-- /numbers:{name} -->")


def load(p: Path) -> dict:
    return json.loads(p.read_text())


def public_commit(h: str) -> tuple[str, bool]:
    """The public hash for a commit a data file quotes: docs/COMMIT_MAP.md maps hashes from before the history was
    rewritten. Returns (hash, True) when the quoted one is from before the rewrite."""
    for line in (ROOT / "docs" / "COMMIT_MAP.md").read_text().splitlines():
        c = [x.strip() for x in line.split("|")]
        if len(c) > 3 and c[1] == h:
            return c[2], True
    return h, False


def secs(ms: float) -> str:
    """Milliseconds as seconds to one decimal: 5368 -> "5.4 s"."""
    return f"{ms / 1000:.1f} s"


def pct(v: float, d: int = 1) -> str:
    return f"{0.0 if round(v, d) == 0 else v:.{d}f}%"      # never "-0.0%"


def chg(v: float, d: int = 1) -> str:
    """A change, signed, with a true minus: minus is a lower bill or less energy in every table."""
    s = f"{v:+.{d}f}%"
    return "0%" if float(s[:-1]) == 0 else s.replace("-", "−")


def mv_split(mv: dict) -> dict:
    """A savings report's avoided rupees in parts, from a unit's web/public/demo/units/<unit>.mv.json (D.unit_mv):
    timing_rs, from timing heats (total.tod_shift_rs); demand_rs, the demand charge (months[].decomposition.demand_rs
    summed), a lower monthly peak: the plan keeps the furnaces apart and the alert warns before a costly start, against
    baseline bills with no demand guard; volume_rs, volume and the rest
    (months[].decomposition.volume_and_other_rs). The parts add up to total_rs (total.avoided_rs), or the build stops.
    The deck and the handout import this too."""
    timing = mv["total"]["tod_shift_rs"]
    demand = sum(m["decomposition"]["demand_rs"] for m in mv["months"])
    volume = sum(m["decomposition"]["volume_and_other_rs"] for m in mv["months"])
    total = mv["total"]["avoided_rs"]
    if abs(timing + demand + volume - total) > 1:
        sys.exit("a savings report's parts no longer add up to its avoided rupees; check mv_split")
    return dict(total_rs=total, timing_rs=timing, demand_rs=demand, volume_rs=volume,
                source="mv.json total.avoided_rs = total.tod_shift_rs + sum of months[].decomposition.demand_rs "
                       "+ sum of months[].decomposition.volume_and_other_rs")


def split_parts(mv: dict) -> tuple[float, float, float, float]:
    """A savings report's avoided rupees as printed, in lakh rounded to 0.1: (timing, demand, volume, total). One
    part takes the rounding so the three add up to the total as printed: timing, or, where that would move timing
    more than 0.1 lakh from its own value, volume, then demand; the build stops if none can. split_words, the deck
    and the handout all print from this."""
    sp = mv_split(mv)
    true = {k: sp[f"{k}_rs"] / 1e5 for k in ("timing", "demand", "volume")}
    total = round(sp["total_rs"] / 1e5, 1)
    for absorb in ("timing", "volume", "demand"):
        part = {k: round(v, 1) for k, v in true.items()}
        part[absorb] = round(total - sum(v for k, v in part.items() if k != absorb), 1)
        if abs(part[absorb] - true[absorb]) <= 0.1 + 1e-9:
            break
    else:
        sys.exit("a savings report's parts no longer round to its total; check split_parts")
    return part["timing"] + 0.0, part["demand"] + 0.0, part["volume"] + 0.0, total + 0.0     # + 0.0: no "-0.0"


def split_words(mv: dict, why: bool = False) -> str:
    """The clause that goes with every avoided-rupees figure from a savings report, from split_parts. why: name the
    peak's reason in a bracket (PEAK_WHY in a few words), for a place with no room for the sentence."""
    timing, demand, volume, _ = split_parts(mv)
    vol = f", plus Rs {volume:.1f} lakh from volume" if volume > 0 else (
        f", less Rs {-volume:.1f} lakh from volume" if volume < 0 else "")
    peak = " (furnaces kept apart, and an alert before a costly start)" if why else ""
    return (f"of which Rs {timing:.1f} lakh from timing heats and Rs {demand:.1f} lakh from a lower monthly peak{peak}"
            f"{vol}, against bills with no demand guard")


PEAK_WHY = "The peak is lower because the plan keeps the furnaces apart and the alert warns before a costly start."


def mv_vs_plan(d: "D", lead: str = "It reads") -> str:
    """Why the bill-measured saving reads above the planned day's on the same unit: the year before Galai, which the
    bills carry, overlapped and overran (its highest demand, from the contract-demand audit of that year), while the
    planned day's usual day keeps the furnaces apart (its billed demand is the contract floor)."""
    cd = d.v["units"]["kolhapur_medium"]["audit"]["contract_demand"]
    i1, b2 = d.row["I1"], d.row["B2"]
    if cd["max_md_kva"] <= cd["current_kva"] or b2["billing_demand_kva"] >= cd["current_kva"]:
        sys.exit("the year before Galai no longer overran, or the usual day no longer stays under the contract; reword mv_vs_plan")
    return (f"{lead} above the planned day's Rs {i1['net_saving_lakh_vs_B2']:.1f} lakh because the year before Galai "
            f"had overlaps and overruns (highest demand {cd['max_md_kva']:,.0f} kVA on a {cd['current_kva']:,.0f} kVA "
            "contract), while the planned day's usual day already keeps the furnaces apart.")


RETROFITS = {"furnace_lid": "a furnace lid", "base_factor": "a compressor drive", "furnace_type": "an IGBT furnace supply"}


def retrofit_names(d: "D") -> str:
    """The retrofit package in plain words, from results.json ecm (the measures behind I3), in payback order."""
    names = [RETROFITS[next(iter(m["effect"]))] for m in sorted(d.r["ecm_ranking"], key=lambda m: m["payback_yr"])]
    if sorted(next(iter(m["effect"])) for m in d.r["ecm"]) != sorted(RETROFITS):
        sys.exit("the retrofit package's measures changed; reword retrofit_names")
    return ", ".join(names[:-1]) + " and " + names[-1]


def kwh_change(x: dict) -> float:
    """A scenario's change in kWh per tonne against the usual day, plus for more energy (results.json keeps a cut)."""
    return -x["kwh_t_vs_B2_pct"]


def adds_energy(x: dict) -> bool:
    """Whether a plan uses more energy per tonne than the usual day, at the one decimal the tables print. The
    sentences that say so switch on this, so the wording follows the data (an energy guard can bring it to 0%)."""
    return round(kwh_change(x), 1) > 0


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


WORD = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six", 7: "seven", 8: "eight", 9: "nine"}
STATE = {"msedcl": "Maharashtra", "gerc": "Gujarat", "kerc": "Karnataka", "uppcl": "Uttar Pradesh", "tnerc": "Tamil Nadu"}


def word(n: int) -> str:
    return WORD.get(n, f"{n:,}")


def short(name: str) -> str:
    return name.split(",")[0].replace(" (synthetic)", "")


class D:
    """The data files, loaded once."""

    def __init__(self):
        self.r = load(ROOT / "data" / "results.json")
        self.co2h = load(ROOT / "data" / "co2_hourly.json")     # CO2 under three public hourly shapes (galai co2-hourly)
        self.f = load(ROOT / "data" / "fleet.json")
        self.v = load(ROOT / "data" / "views.json")
        self.row = {x["code"]: x for x in self.r["msedcl"]}
        self.rig = load(DEMO / "rig" / "kolhapur_medium.json")
        self.bill = load(DEMO / "bill_check.json")
        self.mv = load(DEMO / "units" / "kolhapur_medium.mv.json")
        self.cov = load(ROOT / "data" / "mv_coverage.json")     # the savings report over simulated years (galai mv-coverage)
        self.live = load(ROOT / "data" / "live_latency.json")      # the hosted live solver (deploy/live_latency.py)
        self.reader = load(ROOT / "data" / "bill_reader.json")
        self.voice = load(ROOT / "data" / "voice_parser.json")      # the voice parser's phrase table (web vitest)
        # the hosted solver's recorded re-plan of the demo fault, which the static demo and its tests replay
        self.live_replan = load(ROOT / "web" / "src" / "fixtures" / "live" / "kolhapur_medium.replan.json")
        self.timing = load(ROOT / "data" / "fleet_timing.json")    # wall-clock seconds of the fleet run
        self.install = load(ROOT / "docs" / "install_costs.json")   # what a shop installs, with its sources
        p = ROOT / "data" / "pilot.json"
        self.pilot = self.raw_pilot = None
        if p.exists():
            from galai.api.pilot_api import summary      # the headline by the rule fixed before the run
            self.raw_pilot = load(p)
            self.pilot = summary(self.raw_pilot)

    def pilot_counts(self) -> tuple[int, int, int]:
        h = [u["headline"] for u in self.pilot["units"].values() if u["headline"].get("change_pct") is not None]
        return (sum(x["change_pct"] < 0 for x in h), sum(x["change_pct"] < 0 and x["excludes_zero"] for x in h), len(h))

    def reader_counts(self) -> dict:
        """The bill reader's SIE inputs: good bills accepted, the deliberate mistakes flagged, cost and time a bill."""
        sie = [x for x in self.reader["inputs"] if x["reader"] == "sie"]
        good = [x for x in sie if x["expect"] == "accepted"]
        bad = [x for x in sie if x["expect"] == "flagged"]
        s = self.reader["summary"]["sie"]
        return dict(good=len(good), accepted=sum(x["verdict"]["status"] == "accepted" for x in good),
                    bad=len(bad), flagged=sum(x["verdict"]["status"] == "flagged" for x in bad),
                    usd=s["usd_per_bill"], secs=s["median_ms_per_bill"] / 1000)

    def unit_mv(self, k: str) -> dict:
        """A unit's savings report (the static demo's generated mv file)."""
        return load(DEMO / "units" / f"{k}.mv.json")

    def package(self, k: str) -> dict:
        return self.v["units"][k]["audit"]["package"]


# ---------------------------------------------------------------- the first screen
SCHED_TARIFFS = ("msedcl", "tnerc", "gerc", "uppcl", "kerc")


def scenario_plans(d: D) -> tuple[list[dict], int]:
    """The optimised scenario plans in results.json (every scheduler row under the five tariffs, I1p included when
    present) and how many are proven optimal. The one count behind the architecture card, the RUBRIC architecture row
    and Validation 4."""
    rows = [x for k in SCHED_TARIFFS for x in d.r[k] if x["group"].startswith("scheduler")]
    return rows, sum(bool(x["proven_optimal"]) for x in rows)


def hero_caption(d: D) -> str:
    """The hero's caption: tomorrow's plan on the demo unit against its usual day, from the demo file the hero is
    shot from. It names the dear evening hours only if Galai's plan has fewer heats there than the usual day."""
    u = load(DEMO / "units" / "kolhapur_medium.json")
    p, bands = u["tomorrow"]["plan"], u["tomorrow"]["tod"]["bands"]
    dear = {b["zone"] for b in bands if b["kind"] == "dear"}
    if not dear or min(b["start_h"] for b in bands if b["kind"] == "dear") < 16:
        sys.exit("the demo day's dear band is no longer the evening; reword the hero caption")
    heats, usual = p["heats"], p["usual_heats"]
    if len(heats) != len(usual):
        sys.exit("the demo plan and its usual day no longer melt the same heats; reword the hero caption")
    fewer = sum(h["zone"] in dear for h in usual) - sum(h["zone"] in dear for h in heats)
    tail = f", with {word(fewer)} fewer in the dear evening hours" if fewer > 0 else ""
    return (f"Maharashtra's tariff now makes the evening dear. Tomorrow's plan for a synthetic "
            f"{word(len({h['furnace'] for h in heats}))}-furnace foundry: orange is Galai's plan, blue the usual day. "
            f"Same {len(heats)} heats, Rs {inr(p['vs_usual']['saving_rs'])} cheaper on the demo day{tail}.")


def top(d: D) -> list[str]:
    """The hero's caption and the line under it; the headline figures are on the judges' cards just below."""
    return [hero_caption(d), "",
            f"The {word(len(d.f['units']))} units are synthetic, built from published cluster audits, and the meter is "
            "simulated on Schneider's EM6400NG register map; the tariffs and the bill engine are real."]


# ---------------------------------------------------------------- the story
def hero(d: D) -> dict:
    """The one figure the README, the deck and the form lead with: the plan alone on the model foundry (Kolhapur
    medium, synthetic), on its own shifts with no capital, against its usual day (B2, the plain two-shift day):
    energy charges per tonne and the rupees a year (results.json msedcl I1)."""
    i1 = d.row["I1"]
    if i1["shift_offset_h"] != 0 or i1["ecm_capex_lakh"] != 0 or i1["cost_t_vs_B2_pct"] <= 0:
        sys.exit("I1 is no longer the plan alone on the usual shifts with a cut; reword the hero figure")
    return dict(pct=pct(i1["cost_t_vs_B2_pct"]), lakh=f"{i1['net_saving_lakh_vs_B2']:.1f}", cost_t=inr(i1["cost_t"]),
                energy="" if adds_energy(i1) else "no extra energy per tonne")


def problem(d: D) -> list[str]:
    """The problem and its basis: every Rs-a-year figure in the README is against the plain two-shift day (B2).
    The night pattern (B1) to the plain day is the shift change, which needs no software; the plain day to
    Galai's plan (I1) is Galai's timing."""
    lc, b1, r1, i1 = d.r["legacy_check"], d.row["B1"], d.row["R1"], d.row["I1"]
    h = hero(d)
    if not r1["breaks_rules"] or i1["breaks_rules"]:
        sys.exit("R1 should break the moulding rule and I1 none; reword the README's problem section")
    if b1["net_saving_lakh_vs_B2"] >= 0:
        sys.exit("the night pattern no longer costs more than the plain day; reword the README's problem section")
    return [
        "From April 2025 Maharashtra's industrial tariff made the solar hours cheap and the evening dear (MERC Case 75 "
        f"of 2025). On our model foundry (Kolhapur medium, synthetic), the night pattern shops built for the old tariff "
        f"now costs Rs {inr(lc['B1_new_cost_t'])} a tonne in energy charges against Rs {inr(lc['B2_new_cost_t'])} for a "
        f"plain two-shift day: {pct(-b1['cost_t_vs_B2_pct'])} dearer. Moving to the plain day is worth Rs "
        f"{-b1['net_saving_lakh_vs_B2']:.1f} lakh a year and needs no software; Galai is measured against the plain day.",
        "",
        "Melting everything the moment the cheap band opens is no answer. Both furnaces run together, billed demand "
        f"climbs from {i1['billing_demand_kva']:,.0f} to {r1['billing_demand_kva']:,.0f} kVA, the year nets only Rs "
        f"{r1['net_saving_lakh_vs_B2']:.1f} lakh, and the moulding line cannot keep up. Galai's plan "
        f"keeps every shop-floor rule and takes the tonne to Rs {h['cost_t']}, {h['pct']} less: Rs {h['lakh']} lakh "
        "a year.",
    ]


def replan_secs(d: D) -> tuple[float, float]:
    """Re-plan time after a fault: the median on the shop's machine (the fleet's disturbed days, the demo unit's
    headline guard) and the median round trip on the hosted demo."""
    u = d.f["units"]["kolhapur_medium"]
    local = d.timing["units"]["kolhapur_medium"]["disturbed_days"][u["headline_guard"]]["replan"]["replan_wall_s"]["p50"]
    return local, d.live["summary"]["warm_replan"]["round_trip_ms"]["median"] / 1000


def live(d: D) -> list[str]:
    # one line; the chart's two cards carry the figures
    day = live_day(d)
    if day["alert"]["wait_rs"] != 0 or day["trip"]["tapped"] != day["trip"]["heats"]:
        sys.exit("the demo day's wait now costs, or the trip loses a heat; reword the README's live day")
    return [
        "The scripted demo day on the simulated meter: one costly start avoided, one furnace trip re-planned.",
        "",
        *picture("live", pictures(d)["live"]["alt"]),
    ]


def truth_side(mv: dict) -> str:
    """Whether a savings report's interval holds the simulated true saving: "inside" or "outside"."""
    t = mv["total"]
    return "inside" if t["avoided_rs_low"] <= mv["truth"]["avoided_rs"] <= t["avoided_rs_high"] else "outside"


def coverage(d: D) -> dict:
    """The savings report over simulated years (data/mv_coverage.json overall), its rule rechecked from the counts:
    the method holds if the rupee coverage is within two binomial standard errors of the nominal confidence."""
    c, o = d.cov["confidence"], d.cov["overall"]
    se = math.sqrt(c * (1 - c) / o["n"])
    if abs(se - o["se"]) > 1e-12 or o["within_two_se"] != (abs(o["coverage_rs"] - c) <= 2 * se):
        sys.exit("mv_coverage.json's standard error or rule flag disagrees with its counts; re-run galai mv-coverage")
    if len(d.cov["units"]) * len(d.cov["seeds"]) != o["n"]:
        sys.exit("mv_coverage.json's years are not every unit at every seed; reword coverage_words")
    return o


def coverage_words(d: D) -> str:
    """'over 500 simulated years (100 a unit) the 90% interval holds the true saving in 89.8% (nominal 90%)',
    with the rule's verdict when it fails."""
    o, c = coverage(d), d.cov["confidence"]
    return (f"over {o['n']:,} simulated years ({len(d.cov['seeds'])} a unit) the {c:.0%} interval holds the true saving "
            f"in {pct(100 * o['coverage_rs'])} (nominal {c:.0%}"
            + ("" if o["within_two_se"] else f", more than two standard errors of {100 * o['se']:.1f} points away") + ")")


def bills_check(d: D) -> bool:
    """The bills check: Kolhapur medium's saving clears zero and the method holds over simulated years."""
    return d.mv["total"]["avoided_rs_low"] > 0 and coverage(d)["within_two_se"]


def clears_zero(d: D) -> str:
    return "clears zero" if d.mv["total"]["avoided_rs_low"] > 0 else "does not clear zero"


def fee_rate_words(d: D) -> str:
    """How often an invoice on the lower bound charges for more saving than there was (mv_coverage.json)."""
    o, km = coverage(d), d.cov["units"]["kolhapur_medium"]
    n = len(d.cov["seeds"])
    return (f"the lower bound sits above the true saving in {round(o['lower_above_truth_rs'] * 100)} of 100 simulated "
            f"years over the fleet and in {round(km['lower_above_truth_rs'] * n)} of {n} on Kolhapur medium")


def evidence(d: D) -> list[str]:
    """The headline (hero()), then three checks that it holds, each a pass or fail: disturbed days, the simulated
    pilot, the bills. The bills' split and why they read above the plan stay in RUBRIC Impact 3."""
    bills = d.bill["bills"]
    lines = [ln for b in bills for ln in b["lines"]]
    total = next(ln for ln in bills[0]["lines"] if ln["line"] == "total")
    units = d.f["units"]
    inside = sum(bool(u["calibration"]["error"]["melt_kwh_per_good_t"]["inside_range"]) for u in units.values())
    down = sum(u["benefit"]["energy_saving_pct"] > 0 for u in units.values())
    tot, truth = d.mv["total"], d.mv["truth"]
    falls, clear, n = d.pilot_counts()
    h = hero(d)
    cov, km_cov = coverage(d), d.cov["units"]["kolhapur_medium"]
    if not bills_check(d):
        sys.exit("the bills check fails: Kolhapur medium's saving no longer clears zero, or coverage over simulated years "
                 "is off the rule; reword the bills check")
    if km_cov["low_md_month_share"] <= cov["low_md_month_share"]:
        sys.exit("Kolhapur medium's demand charge is no longer lumpier than the fleet's; reword the bills check")
    if tot["avoided_rs"] / 1e5 <= d.row["I1"]["net_saving_lakh_vs_B2"] or mv_split(d.mv)["demand_rs"] <= 0:
        sys.exit("the bills no longer read above the planned day; reword the bills check")
    return [
        f"**The headline: the plan alone cuts energy charges per tonne by {h['pct']}, Rs {h['lakh']} lakh a year**, on "
        "Kolhapur medium (synthetic) against its usual day, on the same shifts with no new equipment"
        + (f" and {h['energy']}." if h["energy"] else ".") + " Three checks that it holds:",
        "",
        f"- **On bad days**: {d.f['n_days']:,} disturbed days per unit, re-planned as they happen. Energy charges per "
        f"tonne still fall on {down} of {len(units)} units, {melts_fewer(d)}.",
        f"- **In a simulated pilot**: cost per tonne falls on {falls} of "
        f"{n} units" + (", every interval clear of zero." if clear == falls else "."),
        f"- **On the bills**: rebuilt from a simulated year of bills as an M&V auditor would (IPMVP Option C), the saving "
        f"{clears_zero(d)}: Rs {tot['avoided_rs_low'] / 1e5:.1f} to {tot['avoided_rs_high'] / 1e5:.1f} lakh a year "
        f"({tot['confidence']:.0%} interval). Over {cov['n']:,} simulated years such intervals hold the true saving "
        f"{pct(100 * cov['coverage_rs'])} of the time, as they should ({pct(100 * km_cov['coverage_rs'])} on Kolhapur "
        f"medium, whose demand charge is lumpy); this year's, Rs {truth['avoided_rs'] / 1e5:.1f} lakh, falls "
        f"{truth_side(d.mv)}. It is larger "
        "than the headline because it also counts a lower monthly peak against a year with no demand guard "
        "([how](docs/RUBRIC.md#impact-and-measurability)).",
        "",
        "The rest of the evidence:",
        "",
        f"- **A real bill, to the paisa.** Rs {inr(total['printed'], 2)} rebuilt line by line; "
        f"{sum(x['verdict'] == 'match' for x in lines)} of {len(lines)} printed lines match across {word(len(bills))} "
        "public MSEDCL bills.",
        f"- **Calibration from bills** recovers known settings inside its stated range on {inside} of {len(units)} units.",
        cluster_bullet(d),
    ]


def cluster_bullet(d: D) -> str:
    """The README's scale line: Kolhapur-Sangli from views.json cluster (Methodology 9). The evening-peak MW, not the
    reserve window, whose low end can be below zero."""
    c = d.v["cluster"]
    rs, mw = c["rs_cr_yr"], c["evening_peak_mw"]
    if not 0 < mw["low"] <= mw["high"] or not 0 < rs["low"] <= rs["high"]:
        sys.exit("the cluster's evening-peak MW or crore range is no longer positive; reword the README's cluster line")
    return (f"- **Kolhapur-Sangli cluster**, the two synthetic Kolhapur units scaled per tonne to the cluster's published size: "
            f"Rs {rs['low']:.1f} to {rs['high']:.1f} crore a year off energy charges, and {mw['low']:.1f} to "
            f"{mw['high']:.1f} MW moved out of the evening peak ([how](docs/METHODOLOGY.md#9-cluster-figures-are-ranges-"
            "scaled-from-two-units)).")


def beyond(d: D) -> list[str]:
    checks = auditor_checks(d)["claim"]      # the same wording as the rubric's Feasibility row
    label = RETROFITS
    ecm = ", ".join(f"{label[next(iter(e['effect']))]} {e['payback_yr']:.1f} yr" for e in d.r["ecm_ranking"])
    passes = sum(d.package(k)["passes_adeetie_energy_test"] for k in d.f["units"])
    c, g = d.v["cluster"], d.v["cluster"]["grid"]["rs_cr_yr_by_price_set"]["allowed"]
    s = d.r["solar"]["msedcl"]
    kwp = s["recommended_kwp"]["btm_zero_export"]
    sr = next(x for x in s["rows"] if x["arrangement"] == "btm_zero_export" and x["kwp"] == kwp)
    rc = d.reader_counts()
    return [
        "- **The owner** gets a monthly card measured from the bill: what the plan saved, kWh per tonne, and one action.",
        f"- **The auditor** gets a workbench (here, Kolhapur medium). {checks} "
        f"Retrofits are ranked by payback ({ecm}), the package clears ADEETIE's energy test on {passes} of "
        f"{len(d.f['units'])} units, and a printable pre-DPR goes to the auditor.",
        f"- **The cluster.** Kolhapur-Sangli, scaled bottom-up: Rs {c['rs_cr_yr']['low']:.1f} to "
        f"{c['rs_cr_yr']['high']:.1f} crore a year on the energy lines, and {c['evening_peak_mw']['low']:.1f} to "
        f"{c['evening_peak_mw']['high']:.1f} MW moved out of the evening peak, worth Rs {g['low']:.1f} to "
        f"{g['high']:.1f} crore a year to the grid at the rates MERC allowed. It is not a cut in the state peak, "
        "which falls in the solar hours.",
        f"- **Bill photos.** A photo or a scanned PDF is read by Superlinked SIE into the same bill as a PDF, and "
        f"is accepted only when it rebuilds to the paisa: {rc['accepted']} of {rc['good']} public sample bills "
        f"accepted, the bill with a wrong page flagged at the line that differs ({rc['flagged']} of {rc['bad']}), "
        f"in a median {rc['secs']:.0f} s and USD {rc['usd']:.3f} a bill. A PDF with a text layer needs no call.",
        f"- **Rooftop solar.** On the model foundry, {kwp:,} kWp (the best size that fits the roof) saves Rs "
        f"{sr['attribution_lakh']['rooftop_pv']:.1f} lakh a year, and Galai credits itself nothing for melting into "
        "it." if sr["attribution_lakh"]["galai_melts_into_sun"] == 0 else
        f"- **Rooftop solar.** On the model foundry, {kwp:,} kWp saves Rs {sr['attribution_lakh']['rooftop_pv']:.1f} lakh a year.",
    ]


# ---------------------------------------------------------------- the results in detail
def payback_basis(d: D) -> str:
    """The two paybacks of the same package on the archetype, each with its basis."""
    pkg = d.v["units"]["kolhapur_medium"]["audit"]["package"]
    i2, i3 = d.row["I2"], d.row["I3"]
    share = i3["net_saving_lakh_vs_B2"] - i2["net_saving_lakh_vs_B2"]
    if abs(i3["ecm_capex_lakh"] / share - i3["payback_yr"]) > 0.01 or abs(pkg["capex_lakh"] - i3["ecm_capex_lakh"]) > 0.01:
        sys.exit("the model foundry's package payback no longer has the basis RESULTS names; reword payback_basis")
    return ("Two paybacks for the same package, on two bases. Package payback in this table is the auditor's figure "
            "(`views.json` `units.<unit>.audit.package`): the package on the unit's own standing plan and shifts, a "
            f"typical day times the operating days (Kolhapur medium: Rs {pkg['saving_lakh_yr']:.1f} lakh a year, "
            f"{pkg['payback_yr']:.1f} yr). The model foundry table above prices the same Rs {i3['ecm_capex_lakh']:.2f} "
            "lakh on top of the plan with the shift moved an hour, over the year's months, and counts only what the "
            f"retrofits add (Rs {share:.1f} lakh a year, {i3['payback_yr']:.1f} yr; `results.json` `msedcl[I3].payback_yr`).")


def results(d: D) -> list[str]:
    fleet, views = d.f, d.v
    rows = []
    rows2 = []
    for key, u in fleet["units"].items():
        b = u["benefit"]
        pkg = views["units"][key]["audit"]["package"]
        nm = u['name'].replace(' (synthetic)', '')
        rows.append(f"| {nm} | {b['level']} | {chg(-b['bill_saving_pct'])} | {chg(-b['energy_saving_pct'])} |")
        rows2.append(f"| {short(u['name'])} | `{u['tariff_id']}` | {chg(-pkg['kwh_t_cut_pct'])} | {pkg['payback_yr']:.1f} yr |")
    worse = [short(u["name"]) for u in fleet["units"].values() if u["benefit"]["bill_saving_pct"] < 0]
    rule_ = fleet["benefit_rule"]
    return [
        "A change is Galai against the usual day (in the pilot, against the month before Galai): a minus sign means a "
        "lower bill or less energy.",
        "",
        *foundry_lines(d.r, d.co2h),
        f"**The five units**, Galai re-planning on each upset against the usual day over the same "
        f"{fleet['n_days']:,} disturbed days per unit:",
        "",
        "| Unit (synthetic) | Benefit | Whole bill, per month | Energy lines, per day |",
        "|---|---|---|---|",
        *rows,
        "",
        "Each unit's tariff and its retrofit package:",
        "",
        "| Unit | Tariff | Retrofit package: kWh/t | Package payback |",
        "|---|---|---|---|",
        *rows2,
        "",
        payback_basis(d),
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
        "(the demand guard reading, `headline_guard`; the no-guard reading is in `disturbed_days.no_guard`). kWh per tonne: "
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


# ---------------------------------------------------------------- CO2 by time of day, a sensitivity
CO2_LINK = "METHODOLOGY.md#10-value-to-the-grid-uses-mercs-published-prices-and-claims-no-peak-cut"


def co2_span(c: dict) -> str:
    """A plan's CO2 change across the three swept hourly shapes, smaller change first, signs as they come."""
    a, b = sorted((c["swept_low"], c["swept_high"]), key=abs)
    return f"{chg(a)} to {chg(b)}"


def co2_hourly_lines(d: D) -> list[str]:
    """Methodology 10: CO2 per tonne under three public hourly shapes (data/co2_hourly.json), beside the flat claim."""
    h = d.co2h
    c, sh, peak = h["change_pct"], h["shapes"], h["caveats"]["state_peak"]
    if c["I1"]["flat"] != 0:
        sys.exit("the plan on existing shifts now moves flat-factor CO2; reword the CO2 sensitivity")
    label = [("R1", "Naive rule (ignores the moulding line)"), ("I1", "Galai, existing shifts"),
             ("I1p", "Galai, existing shifts, cost only"), ("I2", "Galai, shift moved one hour earlier"),
             ("I3", "Galai + retrofit package")]
    date = dt_words(peak["date"])
    return [
        "**CO2 by time of day: a sensitivity, not a claim** (`data/co2_hourly.json`, written by `galai co2-hourly`). "
        "The claim is CEA's flat factor; under it Galai's plan on existing shifts moves CO2 per tonne by "
        f"{chg(c['I1']['flat'])}, since it adds no kWh. To see what timing alone does, the archetype's plans are "
        "re-priced by the evaluator, with no new solve, under three public hourly shapes. Each is an ASSUMPTION and each "
        f"is rescaled so its demand-weighted mean is CEA's 0.675 t/MWh, so only when the load is drawn moves the figure "
        "(`sim/src/galai/co2_shapes.json`, built from the daily reports by `scripts/build_co2_shapes.py`; the raw files "
        "stay out of the repository, and the shape file names each one by URL and SHA-256):",
        "",
        *[f"- **{k}.** {sh[k]['label']} ({sh[k]['days']} days): midday (12:00) at {sh[k]['rel_at_hour'][12]:.2f} of the "
          f"mean, evening (19:00) at {sh[k]['rel_at_hour'][19]:.2f}." for k in ("A", "B", "C")],
        "",
        "| Against the usual day | CEA flat (claimed) | A | B | C | Ember shape (results.json) |",
        "|---|---|---|---|---|---|",
        *[f"| {lab} | {chg(c[k]['flat'])} | {chg(c[k]['A'])} | {chg(c[k]['B'])} | {chg(c[k]['C'])} | "
          f"{chg(c[k]['before'])} |" for k, lab in label],
        "",
        f"Timing alone, Galai on existing shifts: {co2_span(c['I1'])} across the three shapes "
        f"(`change_pct.I1`); the Ember-based shape in `results.json`, {chg(c['I1']['before'])}.",
        "",
        "- **Average, not marginal.** These are average intensities by hour. No official hourly or marginal factor is "
        "published for India; a marginal factor could be flatter or steeper.",
        f"- **Not a peak benefit.** Maharashtra's 2025 demand peak, {peak['mw']:,} MW, came at {peak['time']} on "
        f"{date}, in solar hours (MSLDC annual report PDF p.151). Load moved into midday lowers average-mix CO2 but adds "
        "load near the state's peak.",
        "- **Solar seen by the load despatch centre.** MSLDC's solar column counts solar reporting to it; rooftop solar "
        "shows only as lower demand, which likely makes B and C shallower than the true mix.",
        "- **One month's weekdays each.** Each shape is one month; the year is not swept month by month.",
        "",
        "Hourly data: Grid-India (NLDC) Daily PSP Reports and MSLDC (Maharashtra SLDC, MSETCL) Daily System Reports; "
        "fuel factors: CEA CO2 Baseline Database v22.0.",
    ]


def dt_words(iso: str) -> str:
    import datetime as _dt
    x = _dt.date.fromisoformat(iso)
    return f"{x.day} {x.strftime('%b')} {x.year}"


def foundry_lines(r: dict, co2h: dict) -> list[str]:
    """The model foundry (the archetype, results.json): each scenario against the usual day B2."""
    rows = {x["code"]: x for x in r["msedcl"]}
    b2, r1, i3 = rows["B2"], rows["R1"], rows["I3"]
    p, shop = r["profile"], r["shop"]
    cut = lambda v: chg(-v)

    def row(label: str, x: dict, net: str) -> str:
        return f"| {label} | {cut(x['cost_t_vs_B2_pct'])} | {cut(x['kwh_t_vs_B2_pct'])} | {net} |"

    def co2(label: str, x: dict) -> str:
        c = co2h["change_pct"][x["code"]]
        if abs(c["flat"] + x["co2_flat_t_vs_B2_pct"]) > 1e-3:
            sys.exit("data/co2_hourly.json is stale against results.json: run galai co2-hourly")
        return f"| {label} | {chg(c['flat'])} | {co2_span(c)} |"
    if not all(x["proven_optimal"] for x in r["msedcl"] if x["group"].startswith("scheduler")):
        sys.exit("a scheduler plan in results.json is not proven optimal; reword RESULTS' model foundry line")
    price_only = rows.get("I1p")     # the plan priced on cost alone, beside the guarded plan; absent: no row
    po_label = "Galai, existing shifts, cost only (no energy guard)"
    labels = [("Naive rule: melt when the cheap band opens; ignores the moulding line", r1),
              ("Galai, existing shifts", rows["I1"]), *([(po_label, price_only)] if price_only else []),
              ("Galai, shift moved one hour earlier", rows["I2"]),
              (f"Galai + retrofit package (Rs {i3['ecm_capex_lakh']:.2f} L capex)", i3)]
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
        "| Scenario | Energy cost / t | kWh / t | Net saving / yr |",
        "|---|---|---|---|",
        row("Naive rule: melt when the cheap band opens; ignores the moulding line", r1,
            f"Rs {r1['net_saving_lakh_vs_B2']:.1f} L (billed demand {r1['billing_demand_kva']:,.0f} kVA)"),
        row("Galai, existing shifts", rows["I1"], f"Rs {rows['I1']['net_saving_lakh_vs_B2']:.1f} L"),
        *([row(po_label, price_only, f"Rs {price_only['net_saving_lakh_vs_B2']:.1f} L")] if price_only else []),
        row("Galai, shift moved one hour earlier", rows["I2"], f"Rs {rows['I2']['net_saving_lakh_vs_B2']:.1f} L"),
        row(f"Galai + retrofit package (Rs {i3['ecm_capex_lakh']:.2f} L capex)", i3,
            f"Rs {i3['net_saving_lakh_vs_B2']:.1f} L, payback {i3['payback_yr']:.1f} yr on the retrofits' share"),
        f"| Same unit, shift moved: {' / '.join(other.values())} | {' / '.join(cut(i2[k]['cost_t_vs_B2_pct']) for k in other)} | | |",
        "",
        "CO₂ per tonne for the same scenarios:",
        "",
        "| Scenario | CO₂ / t (CEA flat, claimed) | CO₂ / t, three hourly shapes (sensitivity) |",
        "|---|---|---|",
        *[co2(lab, x) for lab, x in labels],
        "",
        "The hourly column is a sensitivity, not a claim: the range across three public hourly shapes (Grid-India "
        "all-India, and MSLDC's MSEDCL area in November and in May 2026), each rescaled to CEA's mean, so only timing "
        "moves it (`data/co2_hourly.json`). They are average, not marginal, factors, and load moved into midday sits "
        f"near Maharashtra's 2025 peak, {co2h['caveats']['state_peak']['time']} in solar hours "
        f"([METHODOLOGY 10]({CO2_LINK})).",
        "",
        "<details><summary>The same unit with other furnace sizes: energy cost and the whole bill</summary>",
        "",
        "Melt-capacity utilisation = daily melt kWh / (melt kW x shift hours).",
        "",
        "| Furnace kW per t | Utilisation | Energy cost / t: existing shifts, shift moved | Whole bill / yr, existing shifts: "
        "energy lines + demand |",
        "|---|---|---|---|",
        *[f"| {x['kw_per_t']:,}{', this unit' if x is here else ''} ({x['contract_demand_kva']:,} kVA) | {x['util_pct']:.0f}% "
          f"| {chg(-x['I1_cost_pct'])}, {chg(-x['I2_cost_pct'])} | Rs {x['I1_net_lakh']:.1f} L: "
          f"{size_split(r, x)[0]:.1f} + {size_split(r, x)[1]:.1f} |" for x in util if x["feasible"]],
        "",
        "What each column measures. Both are Galai's plan against the usual day at the same furnace size, with that "
        "size's contract demand, the same tonnage and the same rules. Energy cost / t is the per-tonne bill lines only "
        "(energy, time of day, duty; `I1_cost_pct`, `I2_cost_pct`). Whole bill / yr is the year's saving with the "
        "demand charge and the load-factor incentive in it (`I1_net_lakh`); its first part is the energy-cost column "
        f"times the year's {archetype_tonnes(r):,.0f} t, the second the rest: demand charge and load-factor incentive. Where the first "
        "column is small and the bill still falls, the saving comes from the demand side of the bill, not from timing.",
        "",
        "At 500 kW per tonne the contract demand, less its headroom, leaves no room to run both crucibles at full power "
        "together (`docs/PRODUCT.md` 7.3).",
        "",
        "</details>",
        "",
    ]


# ---------------------------------------------------------------- who Galai pays for
def _benefit_thresholds(f: dict) -> tuple[float, float]:
    """The energy-lines thresholds of fleet.json benefit_rule (good, moderate), read from its text."""
    import re
    rule = f["benefit_rule"]
    g = re.search(r"energy lines >= ([\d.]+)%", rule["good"])
    m = re.search(r"energy lines >= ([\d.]+)%", rule["moderate"])
    if not (g and m):
        sys.exit("fleet.json benefit_rule no longer names its energy-lines thresholds; reword who_pays")
    return float(g.group(1)), float(m.group(1))


def archetype_tonnes(r: dict) -> float:
    """Good tonnes a year on the archetype: the usual day's energy lines a year over its energy lines per tonne."""
    b2 = next(x for x in r["msedcl"] if x["code"] == "B2")
    return b2["annual_energy_cost_lakh"] * 1e5 / b2["cost_t"]


def size_split(r: dict, x: dict) -> tuple[float, float]:
    """A furnace-size row's whole-bill saving on existing shifts (I1_net_lakh) in two parts, in lakh: the energy lines
    (I1_cost_pct of the usual day's energy cost per tonne, times the archetype's tonnage, which the sweep keeps) and
    the rest, the demand charge and load-factor incentive."""
    energy = x["B2_cost_t"] * x["I1_cost_pct"] / 100 * archetype_tonnes(r) / 1e5
    return energy, round(x["I1_net_lakh"] - energy, 1) + 0.0     # + 0.0: no "-0.0"


def who_pays(d: D) -> dict:
    """The facts behind 'who Galai pays for', from results.json's sweeps (Galai's plan on existing shifts against the
    usual day, energy cost per tonne) and fleet.json's benefit thresholds."""
    r = d.r
    good, moderate = _benefit_thresholds(d.f)
    base = next(s for s in r["sensitivity"] if s["case"].startswith("Base case"))
    power = sorted((x for x in r["utilisation_power"] if x["feasible"]), key=lambda x: x["kw_per_t"])
    tons = sorted((x for x in r["utilisation"] if x["feasible"]), key=lambda x: x["tpa"])
    if len({x["heats"] for x in power}) != 1:
        sys.exit("the furnace-size sweep no longer keeps the tonnage; size_split needs another basis")
    here = next(x for x in power if abs(x["I1_cost_pct"] - base["I1_cost_pct"]) < 1e-9)
    e, rest = size_split(r, here)
    if abs(rest) > 0.05:
        sys.exit("on the archetype's own size the energy part no longer equals the whole-bill saving; check size_split")
    pts = [(x["util_pct"], x["I1_cost_pct"]) for x in power + tons]
    u_ok = max(u for u, _ in pts if all(c >= good for v, c in pts if v <= u))
    ok = [c for u, c in pts if u <= u_ok]
    hi_pts = [c for u, c in pts if u > u_ok]
    case = {s["case"]: s for s in r["sensitivity"]}
    pick = lambda pre: [s for c, s in case.items() if c.startswith(pre)]
    mould = sorted(pick("Moulding line"), key=lambda s: s["I1_cost_pct"])
    wait = pick("Mould wait")
    change = pick("One supply with changeover")
    if len(mould) != 2 or len(change) != 1:
        sys.exit("results.json sensitivity no longer has the moulding-pace or changeover cases; reword who_pays")
    weak = [c for u, c in pts if u > u_ok] + [mould[0]["I1_cost_pct"], change[0]["I1_cost_pct"]]
    return dict(good=good, moderate=moderate, base=base, power=power, tons=tons, here=here, u_ok=u_ok, ok=ok,
                hi_pts=hi_pts, mould=mould, wait=wait, change=change[0], weak_under=sum(c < moderate for c in weak),
                weak_n=len(weak), low_sizes=[x for x in power if x["I1_cost_pct"] < moderate])


def _case_label(c: str) -> str:
    return c[0].lower() + c[1:]


def tornado(d: D, w: dict) -> list[str]:
    """What moves the plan's saving most: every existing sweep, lowest and highest against the archetype."""
    r, base = d.r, w["base"]["I1_cost_pct"]
    groups = {"Moulding line's pace": "Moulding line", "Mould wait": "Mould wait",
              "Supply layout": ("One supply with changeover", "Shared supply capped"),
              "Melt energy per liquid tonne": "Melt ", "Casting yield": "Casting yield",
              "Operating days a year": "250 operating days", "Cold-start gap": "Cold start after"}
    skip = ("Base case", "Furnace 0.4 MW/t", "Furnace 1.0 MW/t")     # the furnace-size sweep covers these
    rows, used = [], set()
    arche = ("the archetype", base)

    def add(label, pts, notes=""):
        lo, hi = min(pts + [arche], key=lambda p: p[1]), max(pts + [arche], key=lambda p: p[1])
        rows.append((hi[1] - lo[1], label, lo, hi, notes))
    add("Furnace power", [(f"{x['kw_per_t']:,} kW/t", x["I1_cost_pct"]) for x in w["power"]])
    no_t = [x["tpa"] for x in r["utilisation"] if not x["feasible"]]
    add("Tonnage a year", [(f"{x['tpa']:,} t", x["I1_cost_pct"]) for x in w["tons"]],
        f"; no plan the rules allow at {', '.join(f'{t:,}' for t in no_t)} t" if no_t else "")
    for label, pre in groups.items():
        cs = [s for s in r["sensitivity"] if s["case"].startswith(pre)]
        if not cs:              # a sweep the data file does not carry yet
            continue
        used |= {s["case"] for s in cs}
        bad = [s["case"] for s in cs if not s["feasible"]]
        add(label, [(_case_label(s["case"]), s["I1_cost_pct"]) for s in cs if s["feasible"]],
            "; no plan the rules allow: " + ", ".join(_case_label(c) for c in bad) if bad else "")
    for s in r["sensitivity"]:
        if s["feasible"] and s["case"] not in used and not s["case"].startswith(skip):
            add(s["case"], [(_case_label(s["case"]), s["I1_cost_pct"])])
    rows.sort(key=lambda x: -x[0])
    big = [x for x in rows if x[0] >= 0.5]
    small = len(rows) - len(big)
    return [
        f"What moves the plan's saving most, from the sweeps already run (`results.json` `utilisation_power`, "
        f"`utilisation`, `sensitivity`): energy cost per tonne, Galai on existing shifts against the usual day; the "
        f"archetype saves {base:.1f}%.",
        "",
        "| What changes | Lowest | Highest | Spread, points |",
        "|---|---|---|---|",
        *[f"| {lab} | {lo[1]:.1f}%, {lo[0]} | {hi[1]:.1f}%, {hi[0]}{note} | {sp:.1f} |" for sp, lab, lo, hi, note in big],
        "",
        f"{word(small).capitalize()} other cases move it by less than 0.5 point (tariff year, holding, contract-demand "
        "headroom and the rest of `sensitivity`).",
    ]


def who_pays_lines(d: D) -> list[str]:
    """RESULTS, who Galai pays for: the rule from the sweeps, the honest line and the tornado table."""
    w = who_pays(d)
    g, m, base = w["good"], w["moderate"], w["base"]
    low = w["low_sizes"]
    near, flex = w["mould"]
    wait_ok = [s for s in w["wait"] if s["feasible"]]
    wait_no = [s for s in w["wait"] if not s["feasible"]]
    ch = w["change"]
    lows = " and ".join(f"{x['kw_per_t']:,}" for x in low)
    splits = [size_split(d.r, x) for x in low]
    out = [
        f"**Who Galai pays for:** a shop with spare melt capacity and a moulding line that can change its pace. Above "
        f"{w['u_ok']:.0f}% melt-capacity utilisation, with one crucible at a time or with a near-rigid moulding line, "
        f"the plan's saving can fall under {m:g}% ({w['weak_under']} of {w['weak_n']} such cases in the sweeps did). "
        "Galai says so on each unit's benefit card (`benefit` in `fleet.json`: the level and its reason, such as high "
        "melt use or one crucible at a time); for such a shop the docs suggest starting with the auditor's checks "
        "(contract demand, power factor, retrofits), which do not depend on moving heats.",
        "",
        f"The rule, from the sweeps (`results.json`; Galai's plan on existing shifts against the usual day, energy cost "
        f"per tonne). The thresholds, {g:g}% and {m:g}%, are the energy-lines levels of the unit benefit card "
        "(`fleet.json` `benefit_rule`, ASSUMPTION).",
        "",
        f"- **Spare melt capacity.** At or below {w['u_ok']:.0f}% melt-capacity utilisation every sweep point saved "
        f"{min(w['ok']):.1f}% to {max(w['ok']):.1f}% ({len(w['ok'])} points across furnace size and tonnage); above it, "
        f"{min(w['hi_pts']):.1f}% to {max(w['hi_pts']):.1f}% ({len(w['hi_pts'])} points), depending on the case.",
    ]
    if low:
        out.append(
            f"- **Furnace power.** At {lows} kW per tonne the plan saves "
            + (f"{low[0]['I1_cost_pct']:.1f}%" + (" each" if len(low) > 1 else "")
               if len({f"{x['I1_cost_pct']:.1f}" for x in low}) == 1
               else " and ".join(f"{x['I1_cost_pct']:.1f}%" for x in low)) + " on energy cost, yet the whole bill still falls "
            + " and ".join(f"Rs {x['I1_net_lakh']:.1f} lakh" for x in low) + " a year, of which "
            + " and ".join(f"Rs {s[1]:.1f} lakh" for s in splits) + " is the demand charge and load-factor incentive "
            "(the furnace-size table above). The benefit does not vanish at these ratings; it moves off the energy lines.")
    out += [
        f"- **Moulding flexibility.** With the moulding line {near['case'].removeprefix('Moulding line ')} the plan saves "
        f"{near['I1_cost_pct']:.1f}%; {flex['case'].removeprefix('Moulding line ')}, {flex['I1_cost_pct']:.1f}%; the "
        f"archetype, {base['I1_cost_pct']:.1f}%" + (f"; " + ", ".join(f"{_case_label(s['case'])} gives {s['I1_cost_pct']:.1f}%" for s in wait_ok)
                        if wait_ok else "")
        + (f", and {', '.join(_case_label(s['case']) for s in wait_no)} leaves no plan the rules allow" if wait_no else "")
        + ".",
        f"- **One crucible at a time.** On {_case_label(ch['case'])} the plan saves {ch['I1_cost_pct']:.1f}% on energy "
        f"cost and Rs {ch['I1_net_lakh']:.1f} lakh a year.",
        "",
        *tornado(d, w),
    ]
    return out


def who_pays_brief(d: D) -> str:
    """The honest line for RESULTS' top screen."""
    w = who_pays(d)
    return (f"- **Who it pays for:** shops with spare melt capacity and a moulding line that can change its pace: at or "
            f"below {w['u_ok']:.0f}% melt-capacity utilisation every sweep point saved {min(w['ok']):.1f}% or more. Above "
            f"it, with one crucible at a time or a near-rigid moulding line, the saving can fall under "
            f"{w['moderate']:g}%; Galai says so on the unit's card, and the docs suggest starting with the auditor's checks "
            "([who Galai pays for](#who-galai-pays-for)).")


def results_brief(d: D) -> list[str]:
    """RESULTS, the top screen: the headline, the disturbed days, the pilot and the bill-measured saving, one line each."""
    i1, i3 = d.row["I1"], d.row["I3"]
    us = d.f["units"]
    bill = [us[k]["benefit"]["bill_saving_pct"] for k in us]
    kwh = (f" (kWh per tonne {chg(kwh_change(i1))}, from holding metal)" if adds_energy(i1) else " and no extra energy per tonne")
    out = [
        "## In two minutes",
        "",
        f"- **The model foundry** (Kolhapur medium, synthetic): Galai's plan cuts energy cost per tonne by "
        f"{pct(i1['cost_t_vs_B2_pct'])} on the shop's own shifts, Rs {i1['net_saving_lakh_vs_B2']:.1f} lakh a year, with no "
        f"new equipment{kwh}. With a furnace lid, a compressor drive and an IGBT furnace supply, ranked by payback, "
        "energy per tonne falls "
        f"{pct(i3['kwh_t_vs_B2_pct'])}.",
        f"- **Five units, 1,000 disturbed days each:** re-planned on every upset, the whole bill falls {min(bill):.1f}% to "
        f"{max(bill):.1f}% a month against each unit's usual day.",
    ]
    if d.pilot:
        down, clear, n = d.pilot_counts()
        h = [u["headline"]["change_pct"] for u in d.pilot["units"].values() if u["headline"].get("change_pct") is not None]
        out.append(f"- **Simulated pilot:** judged by a rule fixed before the run, Rs per tonne falls {pct(-max(h))} to "
                   f"{pct(-min(h))}, clear of zero on {clear} of {n} units.")
    t, tr = d.mv["total"], d.mv["truth"]
    side = ("" if t["avoided_rs_low"] <= tr["avoided_rs"] <= t["avoided_rs_high"] else
            ", below the interval" if tr["avoided_rs"] < t["avoided_rs_low"] else ", above the interval")
    out += [
        f"- **Measured from later bills:** on Kolhapur medium the report finds Rs {t['avoided_rs'] / 1e5:.1f} lakh avoided "
        f"over {t['months']} months (90% interval {t['avoided_rs_low'] / 1e5:.1f} to {t['avoided_rs_high'] / 1e5:.1f}), "
        f"against a true Rs {tr['avoided_rs'] / 1e5:.1f} lakh{side}; Rs {split_parts(d.mv)[0]:.1f} lakh of it from timing heats. "
        f"O{coverage_words(d)[1:]}.",
        who_pays_brief(d),
        "- **Beyond the plan:** the auditor's findings on the bill itself, the cluster's range, and rooftop solar credited "
        "to the roof.",
        "- **Limits:** synthetic units and a simulated meter; the limits are stated once, in "
        "[METHODOLOGY 14](METHODOLOGY.md#14-what-the-model-cannot-show).",
    ]
    return out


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
        *_belagavi_gap(d, l0),
    ]


def _belagavi_gap(d: D, l0: dict) -> list[str]:
    """Belagavi's pilot saving is several times its disturbed days'; say why in one line (PRODUCT 7.10): the prompts,
    and the time-of-day season only where plans and re-plans alone already save more in the pilot."""
    p, us = d.pilot, d.f["units"]
    k = "belagavi_changeover"
    if -p["units"][k]["headline"]["change_pct"] < 2 * us[k]["benefit"]["bill_saving_pct"]:
        sys.exit("Belagavi's pilot saving is no longer much larger than on its disturbed days; reword RESULTS' pilot line")
    des, h = d.raw_pilot["design"], p["units"][k]["headline"]["change_pct"]
    dd = -us[k]["benefit"]["bill_saving_pct"]
    month = lambda iso: ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                         "October", "November", "December"][int(iso[5:7]) - 1] + " " + iso[:4]
    head = (f"Why Belagavi's pilot saving ({chg(h)}) is much larger than on its disturbed days ({chg(dd)} a month): ")
    prompts = f"the prompts add {abs(h - l0[k]):.1f} points to the {chg(l0[k])} of plans and re-plans alone"
    if round(l0[k], 1) >= round(dd, 1) - 0.1:
        return [head + prompts + ", which on their own save about what they save on the disturbed days.", ""]
    return [head + f"the pilot is observed from {month(des['observe_start'])} and run with Galai from "
            f"{month(des['galai_start'])}, inside KERC's time-of-day season (December to June), while the disturbed days "
            f"average a year of which half has no time-of-day price; and {prompts}.", ""]


# ---------------------------------------------------------------- the rubric map
VIDEO = "https://youtu.be/N5JG1GZEt2I"   # SWAP: the narration v3 video's link
V = {   # where each block of the narration v3 video starts (its YouTube chapter list); SWAP: set
        # every time from the recording. Scenes the v3 video does not show (calibration, the owner's savings report,
        # the cluster) carry no video link.
    "v01": "0:00",   # the tariff now charges for when you melt
    "v03": "0:43",   # why "melt everything in the cheap hours" falls short
    "v04": "1:02",   # how it is built: EcoStruxure's three layers
    "v05": "1:21",   # the supervisor's phone: why each heat sits where it does
    "v06": "1:42",   # the result, in the challenge's own measure
    "v08": "2:14",   # a live day: the demand alert
    "v10": "2:58",   # energy and CO2: the auditor's workbench
    "v11": "3:38",   # the bill check: a real MSEDCL bill to the paisa
    "v12": "3:57",   # three checks that the saving holds
}
CRITERIA = [   # the judging criteria as published for the round; no weights (none were confirmed for this round)
    ("impact", "Impact and measurability"),
    ("problem", "Problem"),
    ("architecture", "Architecture and design"),
    ("feasibility", "Feasibility and affordability"),
    ("sustainability", "Sustainability"),
]
SECTION = {   # key -> (title, file from the repo root, GitHub anchor or "" for the page itself)
    "how": ("How it works", "README.md", "how-it-works"),
    "tariff": ("The problem", "README.md", "the-problem"),
    "rule": ("The problem", "README.md", "the-problem"),
    "live": ("A live day", "README.md", "a-live-day"),
    "phone": ("See it", "README.md", "see-it"),
    "evidence": ("The evidence", "README.md", "the-evidence"),
    "local": ("Run it locally", "README.md", "run-it-locally"),
    "results": ("Results in detail", "docs/RESULTS.md", ""),
    "beyond": ("What the owner, the auditor and the cluster get", "docs/RESULTS.md", "what-the-owner-the-auditor-and-the-cluster-get"),
    "regen": ("Regenerate the numbers", "docs/RESULTS.md", "regenerate-the-numbers-and-run-the-tests"),
    "m-planner": ("Methodology 5", "docs/METHODOLOGY.md", "5-the-planner-keeps-every-shop-floor-rule-and-never-does-worse-than-the-usual-day"),
    "m-mv": ("Methodology 12", "docs/METHODOLOGY.md", "12-savings-are-measured-from-later-bills-with-an-interval"),
    "m-audit": ("Methodology 8", "docs/METHODOLOGY.md", "8-contract-demand-and-power-factor-are-priced-by-re-billing-the-same-months"),
    "m-cluster": ("Methodology 9, 10", "docs/METHODOLOGY.md", "9-cluster-figures-are-ranges-scaled-from-two-units"),
    "who": ("Who Galai pays for", "docs/RESULTS.md", "who-galai-pays-for"),
    "m-co2": ("Methodology 10", "docs/METHODOLOGY.md", CO2_LINK.split("#")[1]),
    "m-pilot": ("Methodology 7", "docs/METHODOLOGY.md", "7-the-saving-holds-on-bad-days-and-in-a-simulated-pilot"),
}


def section_link(key: str, here: str) -> str:
    """A markdown link to a section, relative to the file `here` (a path from the repo root)."""
    title, f, anchor = SECTION[key]
    depth = here.count("/")
    rel = f if not depth else (f.split("/", 1)[1] if f.startswith("docs/") else "../" * depth + f)
    if rel == here.rsplit("/", 1)[-1] and anchor:
        rel = ""
    return f"[{title}]({rel}{'#' + anchor if anchor else ''})"


def at(t: str) -> str:
    """A chapter of the demo video, as a link that starts there."""
    m, s = (int(x) for x in t.split(":"))
    return f"[{t}]({VIDEO}?t={60 * m + s})"


PROMPTS_AT = "mid|0.6"     # the pilot's headline setting: mid prompt effects, 60% follow-through


def prompts_kwh(d: D) -> dict:
    """The per-heat prompts' share of kWh per tonne in the simulated pilot (data/pilot.json, headline run, Level 1 at
    PROMPTS_AT): split_kwh_t.simulator.prompts over the observed period's kWh/t, per unit. Only the prompts' share:
    the Level 1 total also carries planning (on Rajkot, the cold-gap artifact), so it is never used here."""
    p = d.raw_pilot
    ds = p["design"]
    pct, cross, swept = {}, [], []
    if PROMPTS_AT not in ds["configs"]:
        sys.exit(f"pilot.json design no longer runs {PROMPTS_AT}; prompts_kwh needs its headline setting")
    for k in UNIT_ORDER:
        try:
            m = p["units"][k]["level1_prompts"][PROMPTS_AT]
            kwh, before = m["split_kwh_t"]["simulator"]["prompts"], m["kwh_t"]["before"]
            ci = m["split_kwh_t"]["switchback"]["prompts_ci95"]
        except (KeyError, TypeError):
            sys.exit(f"data/pilot.json has no prompts' kWh/t split for {k} at {PROMPTS_AT}; prompts_kwh needs it")
        if kwh >= 0:
            sys.exit(f"the prompts no longer cut kWh/t on {k} in pilot.json; reword prompts_kwh_row")
        pct[k] = -100 * kwh / before
        if ci[1] >= 0:
            cross.append(k)
        for c in ds["configs"]:
            try:
                x = p["units"][k]["level1_prompts"][c]
                swept.append(-100 * x["split_kwh_t"]["simulator"]["prompts"] / x["kwh_t"]["before"])
            except (KeyError, TypeError):
                sys.exit(f"data/pilot.json has no prompts' kWh/t split for {k} at {c}; prompts_kwh needs every swept setting")
    lever = lambda *cs: (min(ds["effects"][e][c] for e in ds["effects"] for c in cs),
                         max(ds["effects"][e][c] for e in ds["effects"] for c in cs))
    hp, ov = lever("holding", "part_power"), lever("overshoot")
    return dict(pct=pct, lo=min(pct.values()), hi=max(pct.values()), cross=cross,
                swept=(min(swept), max(swept)), eff_hold_part=hp, eff_overshoot=ov,
                ft=(min(ds["follow_through"]), max(ds["follow_through"])))


def prompts_kwh_row(d: D) -> dict:
    """Sustainability: the energy cut Galai's own prompts make in the simulated pilot (prompts_kwh), beside the plan
    alone, which adds no energy per tonne."""
    x = prompts_kwh(d)
    if not x["cross"]:
        tail = "on every unit the switchback interval stays clear of zero"
    else:
        names = " and ".join(UNIT_NAME[k] for k in x["cross"])
        tail = f"on {names} the interval reaches zero"
    i1 = d.row["I1"]
    plan = (f"The plan alone adds {chg(kwh_change(i1))} kWh per tonne." if adds_energy(i1) else
            "The plan alone adds no energy per tonne.")
    hp, ov, ft = x["eff_hold_part"], x["eff_overshoot"], x["ft"]
    return dict(claim=f"Galai's per-heat prompts (holding, tap overshoot, part power, slow charge) cut kWh per tonne "
                      f"{x['lo']:.1f} to {x['hi']:.1f}% in the simulated pilot at the middle setting, if followed as "
                      f"assumed, and {x['swept'][0]:.1f} to {x['swept'][1]:.1f}% across the swept settings (ASSUMPTION: "
                      f"prompt effects {hp[0]:.0%} to {hp[1]:.0%} of holding and part-power minutes and {ov[0]:.0%} to "
                      f"{ov[1]:.0%} of tap overshoot, follow-through {ft[0]:.0%} to {ft[1]:.0%}). A real pilot measures "
                      f"it by switchback; {tail}. {plan}",
                readme="", doc="m-pilot", video="", code="`sim/src/galai/pilot.py`, `sim/src/galai/losses.py`",
                test="`sim/tests/test_readme_numbers.py` (`test_prompts_kwh_share_per_unit`)", val="18")


def co2_timing_row(d: D) -> dict:
    """Sustainability: what timing alone does to CO2 per tonne under three public hourly shapes (data/co2_hourly.json),
    a sensitivity beside the claim, which stays on CEA's flat factor."""
    c = d.co2h["change_pct"]["I1"]
    if c["flat"] != 0 or not (c["swept_low"] < 0 and c["swept_high"] < 0):
        sys.exit("the plan on existing shifts no longer keeps flat CO2 and cuts it on every hourly shape; reword co2_timing_row")
    return dict(claim=f"Galai's plan moves flexible melting into the solar hours. As a sensitivity, under three public hourly "
                      f"grid shapes (Grid-India all-India; MSLDC's MSEDCL area, November and May), the plan on existing "
                      f"shifts moves CO₂ per tonne by "
                      f"{co2_span(c)}. The claim stays on CEA's flat factor, under which it is {chg(c['flat'])}. These are "
                      "average, not marginal, factors, and Maharashtra's 2025 peak came in solar hours, so this is no "
                      "peak benefit.",
                readme="", doc="m-co2", video="", code="`sim/src/galai/co2_hourly.py`, `sim/src/galai/evaluate.py` (`hourly_ci`)",
                test="`sim/tests/test_co2_hourly.py`, `sim/tests/test_readme_numbers.py` "
                     "(`test_co2_timing_is_a_sensitivity_beside_the_flat_claim`)", val="")


def published_outputs() -> dict:
    """Architecture: the gateway publishes Galai's outputs as a read-only Modbus TCP device (rig/outputs.py OUTPUTS,
    docs/galai_registers.md). Untested with Power Monitoring Expert: the row says so."""
    from galai.rig import outputs
    n = sum(2 if o.dtype == "INT32U" else 1 for o in outputs.OUTPUTS)
    return dict(claim=f"The gateway also publishes Galai's outputs as a read-only Modbus TCP device ({n} registers: the "
                      "next heat to switch on, the demand alert, the rupees at risk this month and the planned kVA), so "
                      "monitoring software that reads a generic Modbus device, such as EcoStruxure Power Monitoring "
                      "Expert, can show them beside the meter. Untested with Power Monitoring Expert.",
                readme="", doc="", video="",
                code="`sim/src/galai/rig/outputs.py`, [galai_registers.md](galai_registers.md)",
                test="`sim/tests/test_rig_outputs.py::test_a_modbus_client_reads_the_planned_values_and_cannot_write`, "
                     "`sim/tests/test_rig_outputs.py::test_the_document_lists_every_register`", val="")


def who_pays_row(d: D) -> dict:
    """Feasibility: who Galai pays for, from RESULTS' who-pays facts (who_pays). The app shows each unit's level on its
    benefit card; the suggestion to start with the auditor's checks is the docs', not the app's."""
    w = who_pays(d)
    return dict(claim=f"Who it pays for: shops with spare melt capacity and a moulding line that can change its pace. Above "
                      f"{w['u_ok']:.0f}% melt-capacity utilisation, with one crucible at a time or a near-rigid moulding "
                      f"line, the plan's saving can fall under {w['moderate']:g}% ({w['weak_under']} of {w['weak_n']} such "
                      "cases in the sweeps). The app shows each unit's level and its reason on the unit's benefit card; for such a "
                      "shop the docs suggest starting with the auditor's checks, which do not depend on moving heats.",
                readme="", doc="who", video="", code="`sim/src/galai/fleet.py` (`benefit`, `BENEFIT_RULE`), `docs/readme_numbers.py` (`who_pays`)",
                test="`sim/tests/test_readme_numbers.py` (`test_who_pays_is_a_feasibility_limit`)", val="",
                check="`docs/readme_numbers.py --check`")


def revision_words(cd: dict) -> str:
    """The utility's own revision of the contract demand after overruns (views.json audit.contract_demand.current.
    revision, MERC Supply Code 7.6): said only when it was triggered or one more overrun would trigger it."""
    r = cd["current"].get("revision") or {}
    if not r:
        return ""
    n, t, yr = r["worst_overruns"], r["trigger_overruns"], r["worst_year"]
    if r["triggered"]:
        return f", after {n} overruns in {yr}, enough for the utility to revise it anyway"
    if r["one_more_triggers"]:
        if t - n != 1:
            sys.exit("contract demand revision: one_more_triggers no longer means one short; reword revision_words")
        return (f", after {n} overruns in {yr}, one short of the {t} that let the utility revise it to the year's "
                "highest")
    return ""


def auditor_checks(d: D) -> dict:
    """Feasibility: the contract-demand and power-factor checks the auditor runs, worded as checks, not as money found.
    Both re-bill the unit's year before Galai (views.json audit); the power factors are synthetic (Methodology 14)."""
    T = "sim/tests/"
    a = d.v["units"]["kolhapur_medium"]["audit"]
    cd, pf = a["contract_demand"], a["apfc"]
    over = cd["lines_rs_year"]["excess_rs"]
    if over["recommended"] != 0 or pf["pf_source_code"] != "synthetic":
        sys.exit("the auditor checks changed (overrun charge left, or measured power factors); reword auditor_checks")
    net = cd["saving_rs_year"]
    cost = (f"and saves Rs {inr(net)} a year net" if net > 0 else f"but costs Rs {inr(-net)} a year more net")
    return dict(claim=f"Checks the auditor runs, each by re-billing the unit's own year before Galai: raising the contract "
                      f"demand from {cd['current_kva']:,.0f} to {cd['recommended_kva']:,} kVA ends Rs "
                      f"{inr(over['current'])} of overrun charges {cost}{revision_words(cd)}; a power factor of "
                      f"{pf['target_pf']:.2f} prices at "
                      f"Rs {pf['saving_lakh_yr']:.1f} lakh a year for Rs {pf['capex_lakh']:.1f} lakh, on synthetic power "
                      "factors, so it shows the method, not a measured gain.",
                readme="beyond", doc="m-audit", video=V["v10"], code="`sim/src/galai/contract.py`, `sim/src/galai/apfc.py`",
                test=f"`{T}test_contract.py::test_year_is_the_bill_engine`, `{T}test_apfc.py::test_kvah_row_is_the_bill_engine_at_both_pfs`",
                val="14, 15")


def rubric_rows(d: D) -> dict[str, list[dict]]:
    """Each criterion's evidence: the claim with its figures, and where to read, watch and check it.

    `video` is a chapter of the demo video (no slide numbers: the decks are renumbered between versions); the claim text
    is the only place a figure appears, and every figure comes from the data files like the rest of this script.

    To add evidence, append one dict to its criterion's list: claim (the sentence, figures read from a data file
    loaded in D), readme (a key of SECTION, or "" for none), doc (optional, a second SECTION key), video
    ("m:ss" or ""), code, test, val (the VALIDATION.md section, or ""), check (optional: the test or script that
    checks a claim with no VALIDATION section). Empty fields print as empty cells. The README's table shows the first row of each
    criterion only, so a new row goes after the first."""
    from galai.rig import registers
    i1, i3, r1, b1 = d.row["I1"], d.row["I3"], d.row["R1"], d.row["B1"]
    lm = live_meter(d)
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
    plans, proven = scenario_plans(d)
    al = d.rig["md_alerts"][0]
    rp = d.rig["frames"][-1]["state"]["replans"][0]
    passes = sum(d.package(k)["passes_adeetie_energy_test"] for k in units)
    rc = d.reader_counts()
    adeetie = d.package(next(iter(units)))["adeetie_energy_pct"]
    c, g = d.v["cluster"], d.v["cluster"]["grid"]["rs_cr_yr_by_price_set"]["allowed"]
    s = d.r["solar"]["msedcl"]
    kwp = s["recommended_kwp"]["btm_zero_export"]
    sr = next(x for x in s["rows"] if x["arrangement"] == "btm_zero_export" and x["kwp"] == kwp)
    T = "sim/tests/"
    lv = d.live["summary"]
    ls = {k: lv[k]["round_trip_ms"] for k in ("cold_plan", "warm_replan")} | {"same": lv["warm_replan"]["same_cost_as_precomputed"]}
    return {
        "impact": [
            dict(claim=f"The plan alone cuts energy charges per tonne by {pct(i1['cost_t_vs_B2_pct'])} on the model "
                       f"foundry, Rs {i1['net_saving_lakh_vs_B2']:.1f} lakh a year, with no new equipment, against a usual "
                       "day held to the same shop-floor rules.",
                 readme="results", video=V["v06"], code="`sim/src/galai/evaluate.py`, `sim/src/galai/baselines.py`",
                 test=f"`{T}test_results.py::test_every_plan_in_results_obeys_the_shop_floor`", val="4, 6"),
            dict(claim=f"It holds on bad days: over {d.f['n_days']:,} disturbed days per unit, re-planned as they happen, "
                       f"energy charges per tonne fall {pct(min(energy))} to {pct(max(energy))} and the whole bill "
                       f"{pct(min(bill))} to {pct(max(bill))} a month on all {word(n)} units.",
                 readme="evidence", video=V["v12"], code="`sim/src/galai/simulator.py`, `sim/src/galai/fleet.py`",
                 test=f"`{T}test_simulator.py::test_disturbed_days_keep_the_floor`", val="7"),
            dict(claim=f"Measured the way an M&V auditor measures (IPMVP Option C, bills only): Rs "
                       f"{tot['avoided_rs'] / 1e5:.1f} lakh avoided in a year on Kolhapur medium ({split_words(d.mv)}), {tot['confidence']:.0%} "
                       f"interval Rs {tot['avoided_rs_low'] / 1e5:.1f} to {tot['avoided_rs_high'] / 1e5:.1f} lakh, with the "
                       f"simulated truth, Rs {truth['avoided_rs'] / 1e5:.1f} lakh, {truth_side(d.mv)} it; {coverage_words(d)}. "
                       f"{PEAK_WHY} {mv_vs_plan(d)}",
                 readme="evidence", video="", code="`sim/src/galai/mv.py`",
                 test=f"`{T}test_mv.py::test_recovers_a_known_saving`", val="20"),
            dict(claim=f"A simulated pilot judged by a rule fixed before it ran: cost per tonne falls on {falls} of {npil} "
                       f"units" + (", every 95% interval clear of zero." if clear == falls else f", {clear} with the 95% interval clear of zero."),
                 readme="results", video="", code="`sim/src/galai/pilot.py`",
                 test=f"`{T}test_pilot.py::test_pilot_output_repeats_byte_for_byte_and_has_the_split`", val="18"),
        ],
        "problem": [
            dict(claim=f"The tariff flipped: the night pattern shops built for the old MSEDCL tariff cost Rs "
                       f"{inr(lc['B1_old_cost_t'])} a tonne against Rs {inr(lc['B2_old_cost_t'])} for a two-shift day; "
                       f"under FY2026-27 it costs Rs {inr(lc['B1_new_cost_t'])} against Rs {inr(lc['B2_new_cost_t'])}, "
                       f"{pct(-b1['cost_t_vs_B2_pct'])} dearer.",
                 readme="tariff", video=V["v01"], code="`sim/src/galai/tariffs/`, `sim/src/galai/tariff.py`",
                 test=f"`{T}test_tariff.py::test_slot_prices_agree_with_the_bill`", val="2, 12"),
            dict(claim=f"The tariff model is checked on a real public MSEDCL HT bill: Rs {inr(total['printed'], 2)} "
                       f"rebuilt to the paisa, and {sum(x['verdict'] == 'match' for x in lines)} of {len(lines)} printed "
                       f"lines across {word(len(d.bill['bills']))} public bills.",
                 readme="evidence", video=V["v11"], code="`sim/src/galai/bill.py`, `sim/src/galai/tariff.py`",
                 test=f"`{T}test_tariff.py::test_msedcl_rebuilds_dec_2025_bill`, `{T}test_bill.py::test_parsed_bill_reconciles_to_the_paisa`",
                 val="1"),
            dict(claim=f"The obvious fix fails on the shop floor: melting everything when the cheap band opens lifts "
                       f"billed demand from {i1['billing_demand_kva']:,.0f} to {r1['billing_demand_kva']:,.0f} kVA, nets Rs "
                       f"{r1['net_saving_lakh_vs_B2']:.1f} lakh a year against Galai's Rs {i1['net_saving_lakh_vs_B2']:.1f} "
                       "lakh, and breaks the moulding line.",
                 readme="rule", video=V["v03"], code="`sim/src/galai/baselines.py`, `sim/src/galai/rules.py`",
                 test=f"`{T}test_results.py::test_baseline_obeys_the_shop_floor_in_every_sweep`", val="6"),
        ],
        "architecture": [
            dict(claim=f"Three layers, as Schneider's EcoStruxure names them: an energy meter on Schneider's published "
                       f"EM6400NG register list ({len(registers.MAP)} registers, each checked against the list), a Modbus "
                       "gateway on the shop floor, and Galai in the apps and analytics layer. The meter is simulated.",
                 readme="how", video=V["v04"], code="`sim/src/galai/rig/registers.py`, `sim/src/galai/rig/gateway.py`",
                 test=f"`{T}test_rig.py::test_map_follows_the_list`, `{T}test_rig.py::test_gateway_reads_equal_simulator_truth`",
                 val="11"),
            dict(claim=f"The hosted demo plans live: the same planner on Modal answers Plan it live and Something changed "
                       f"for the five demo units. Measured from India, a cold start took {secs(ls['cold_plan']['median'])} "
                       f"(p90 {secs(ls['cold_plan']['p90'])}, n={ls['cold_plan']['n']}) and a warm re-plan "
                       f"{secs(ls['warm_replan']['median'])} (p90 {secs(ls['warm_replan']['p90'])}, n={ls['warm_replan']['n']}, the "
                       f"three scripted faults re-planned at their scripted times), {ls['same']} of {ls['warm_replan']['n']} "
                       "at the precomputed demo's cost.",
                 readme="phone", doc="m-planner", video="", code="`deploy/modal_app.py`, `sim/src/galai/live.py`, `web/src/views/supervisor/live.ts`",
                 test=f"`{T}test_live.py::test_live_replan_of_a_scripted_fault_is_the_demos_replan_when_proven`, "
                      "`web/e2e/static.spec.ts` (Plan it live, late solver)",
                 val="25"),
            dict(claim=f"A MILP planner (PuLP and HiGHS) whose plans are priced by a separate evaluator and checked by "
                       f"separate shop-floor rules: {proven} of {len(plans)} scenario plans proven optimal"
                       f"{', with and without the energy guard' if 'I1p' in d.row else ''}, and the "
                       "solver's objective equals the evaluator's price.",
                 readme="how", video=V["v05"], code="`sim/src/galai/milp.py`, `sim/src/galai/evaluate.py`, `sim/src/galai/rules.py`",
                 test=f"`{T}test_planning.py::test_solver_plans_pass_the_independent_rules`, `{T}test_planning.py::test_solver_objective_matches_the_evaluator`",
                 val="2, 4, 5, 10"),
            dict(claim=f"On a live day: at {al['now']} the demand alert prices a start at Rs {inr(al['rs_month'])} "
                       f"this month and says wait {al['wait_min']} minutes; a furnace trip is re-planned, proven, and "
                       f"{rp['heats'] - rp['shortfall']} of {rp['heats']} heats still tap.",
                 readme="live", video=V["v08"], code="`sim/src/galai/planning.py` (`replan`, `md_alert`), `sim/src/galai/rig/driver.py`",
                 test=f"`{T}test_rig.py::test_fault_replans_within_3s`, `{T}test_rig.py::test_demo_scenario_alert_on_cue`",
                 val="11, 13"),
            dict(claim="One command rebuilds every data file, and the same inputs give the same files to the byte.",
                 readme="regen", video="", code="`scripts/reproduce.sh`",
                 test=f"`{T}test_fleet.py::test_fleet_build_is_reproducible`", val="8"),
            published_outputs(),
        ],
        "feasibility": [
            dict(claim=f"Galai starts from what a unit already has (its bills, nameplates, shifts and tonnage) and no new "
                       f"sensors. One bill is enough to start (tested: melt energy per tonne within 4% of the known setting), "
                       f"and given a year of bills calibration recovers the settings inside its stated range on {inside} "
                       f"of {n} units.",
                 readme="how", video="", code="`sim/src/galai/calibrate.py`, `sim/src/galai/bill.py`",
                 test=f"`{T}test_calibrate.py::test_recovers_known_settings`, `{T}test_fleet.py::test_year_and_calibration`",
                 val="3"),
            dict(claim=f"Starting costs Rs {inr(lm['start'])}: Galai works from a unit's bills, nameplates, shifts and "
                       "tonnage, with no new sensors. A live meter for the demand alert costs Rs "
                       f"{inr(lm['lo'])} to {inr(lm['hi'])} at Indian online list prices, each line with its source "
                       f"([install_costs.json](install_costs.json)). Counting only the daily plan's saving, after a "
                       f"{lm['share']:.0%} share of it, at the high cost it pays back "
                       + ", ".join(f"{lm['within'](m)} on {UNIT_NAME[k]}" for k, m, _ in lm["pb"])
                       + ("" if not lm["none"] else
                          f"; {names_list(lm['none'])}'s measured saving interval does not clear zero, so no payback "
                          "is claimed there") + ". " + fee_payback_basis(d, lm),
                 readme="", video="", code="`docs/install_costs.json`, `docs/readme_numbers.py` (`live_meter`)",
                 test=f"`{T}test_readme_numbers.py::test_install_costs_add_up_and_pay_back`", val="",
                 check=f"`{T}test_readme_numbers.py`"),
            dict(claim=f"Bill photos and scanned PDFs are read by Superlinked SIE, and a bill is accepted only when "
                       f"it rebuilds to the paisa: {rc['accepted']} of {rc['good']} public sample bills accepted, a bill "
                       f"with a wrong page flagged, at USD {rc['usd']:.3f} a bill.",
                 readme="beyond", video="", code="`sim/src/galai/bill_reader.py`, `sim/src/galai/sie.py`",
                 test=f"`{T}test_bill_reader.py::test_sie_input_verdict`, `{T}test_bill_reader.py::test_data_file_is_what_the_fixture_gives`",
                 val="26"),
            dict(claim=f"A supervisor can say the change (Chrome's speech service, in Hindi, Marathi or English) or type "
                       f"it; a fixed parser, no language model, fills the form and asks for any field it cannot fill: "
                       f"{d.voice['phrases_passed']} of {d.voice['phrases']} phrases read right and "
                       f"{d.voice['refusals_passed']} of {d.voice['refusals']} unclear ones refused, on a table written "
                       "alongside the parser.",
                 readme="", doc="m-planner", video="", code="`web/src/views/supervisor/voice/parse.ts`",
                 test="`web/src/test/voice-parse.test.ts`, `web/e2e/static.spec.ts` (typed sentence)", val="27"),
            dict(claim="The supervisor's screens run on a phone, from a share link with no login, in English, Hindi and "
                       "Marathi, and print as a sheet for the shop floor.",
                 readme="phone", video=V["v05"], code="`web/src/views/supervisor/`, `web/src/locales/`",
                 test="`web/e2e/static.spec.ts`", val="23, 24"),
            dict(claim="Open source end to end and free to run: the public demo is a static site with a hosted solver on free "
                       "credits, and the live system runs from one Docker Compose file. The one paid service, Superlinked "
                       "SIE for bill photos, is optional, and the demo replays its recorded answers offline.",
                 readme="local", video="", code="`deploy/compose.yaml`",
                 test=f"`{T}test_deploy.py::test_site_serves_web_and_api`", val="26",
                 check="`test_deploy.py` (the Compose site serves the web app and the API)"),
            dict(claim=f"The foundry pays only from the saving measured on its bills: {inv['share']:.0%} of the lower bound "
                       f"of the {tot['confidence']:.0%} interval, not of the point estimate, so Rs {inr(inv['amount_due_rs'])} "
                       f"for the year on Kolhapur medium ({inv['share']:.0%} of Rs {tot['avoided_rs_low'] / 1e5:.2f} lakh); "
                       f"{fee_rate_words(d)}.",
                 readme="", doc="m-mv", video="", code="`sim/src/galai/mv.py`",
                 test=f"`{T}test_mv.py::test_invoice_at_any_share`", val="20"),
            auditor_checks(d),
            who_pays_row(d),
        ],
        "sustainability": [
            dict(claim=f"Galai finds each unit's retrofits, ranks them by payback and drafts the pre-DPR for ADEETIE "
                       f"finance: the package clears ADEETIE's {adeetie}% energy test on {passes} of {n} units. On the model "
                       f"foundry its three retrofits ({retrofit_names(d)}) cut energy and CO₂ per tonne "
                       f"{pct(i3['kwh_t_vs_B2_pct'])}; the cut is the equipment's, not the plan's.",
                 readme="results", video=V["v10"], code="`sim/src/galai/views.py`, `sim/src/galai/evaluate.py`",
                 test=f"`{T}test_views.py::test_audit_package_and_adeetie`", val="29"),
            co2_timing_row(d),
            prompts_kwh_row(d),
            dict(claim=(f"Stated plainly: the plan alone moves cost, not energy (kWh per tonne {chg(kwh_change(i1))}), "
                        "so the energy and CO₂ cut is claimed for the retrofits only." if adds_energy(i1) else
                        f"Stated plainly: the plan alone adds no energy per tonne (kWh per tonne {chg(kwh_change(i1))}), "
                        "and the energy and CO₂ cut is claimed for the retrofits only."),
                 readme="results", video="", code="`sim/src/galai/evaluate.py`",
                 test=f"`{T}test_results.py::test_every_plan_in_results_obeys_the_shop_floor`", val="6"),
            dict(claim=f"Kolhapur-Sangli, scaled bottom-up: {c['evening_peak_mw']['low']:.1f} to "
                       f"{c['evening_peak_mw']['high']:.1f} MW moved out of the evening peak, worth Rs {g['low']:.1f} to "
                       f"{g['high']:.1f} crore a year to the grid at the rates MERC allowed; not a cut in the state peak.",
                 readme="beyond", doc="m-cluster", video="", code="`sim/src/galai/grid.py`, `sim/src/galai/views.py`",
                 test=f"`{T}test_grid.py::test_the_same_load_is_worth_nothing`", val="16"),
            dict(claim=f"Rooftop solar is credited to the roof: {kwp:,} kWp saves Rs "
                       f"{sr['attribution_lakh']['rooftop_pv']:.1f} lakh a year, and Galai credits itself "
                       + ("nothing" if sr["attribution_lakh"]["galai_melts_into_sun"] == 0 else
                          f"Rs {sr['attribution_lakh']['galai_melts_into_sun']:.1f} lakh") + " for melting into it.",
                 readme="beyond", video="", code="`sim/src/galai/solar.py`",
                 test=f"`{T}test_solar.py::test_attribution_adds_up_and_credits_the_sun`", val="19"),
        ],
    }


PHASE1_CLAIM = "7 to 14%"   # the idea-round deck as submitted (4 Oct 2026), slides 9 and 10: a claim, not a result


def changed(d: D) -> list[str]:
    """README: what changed since the idea round. The first shop model on today's tariff (results.json v1_fixture)
    against today's model, cost only (I1p, or I1 before the energy guard), and the energy guard's figure (I1)."""
    v1 = next(x for x in d.r["v1_fixture"] if x["code"] == "I1")["cost_t_vs_B2_pct"]
    i1, po = d.row["I1"], d.row.get("I1p")
    now = (po or i1)["cost_t_vs_B2_pct"]
    if not v1 > now:
        sys.exit("the first shop model no longer saves more than today's; reword What changed since the idea round")
    return [
        f"The idea-round deck claimed {PHASE1_CLAIM} from scheduling alone. The tariff did not "
        f"cause the drop: that first model on today's bill-checked tariff still saves {pct(v1)} (`results.json` "
        "`v1_fixture`). Correcting the shop from published audits (casting yield, mould wait, cold starts, holding on "
        f"open baths, and a usual day that keeps the same rules) brought it to {pct(now)}"
        + (f"; the energy guard, which keeps a plan's energy per tonne at the usual day's, takes it to "
           f"{pct(i1['cost_t_vs_B2_pct'])}." if po else ".")]


def rubric(d: D) -> list[str]:
    """README: the five judging criteria as cards, one figure each; the evidence is in docs/RUBRIC.md."""
    links = " · ".join(f"[{name.split(' and ')[0]}](docs/RUBRIC.md#{rubric_anchor(name)})" for _, name in CRITERIA)
    return [*picture("judges", pictures(d)["judges"]["alt"]), "",
            f"Evidence for each card, with the video chapter, the code and the test: {links}."]


def how(d: D) -> list[str]:
    """README: the four steps as a picture; the full architecture is in docs/ARCHITECTURE.md."""
    return [*picture("how", pictures(d)["how"]["alt"]), "",
            "The full architecture, in the three layers of Schneider's EcoStruxure: "
            "[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)."]


def rubric_anchor(name: str) -> str:
    """GitHub's anchor for a criterion's heading in docs/RUBRIC.md."""
    return name.lower().replace(" ", "-")


def rubric_doc(d: D) -> list[str]:
    """docs/RUBRIC.md: every claim, criterion by criterion; code and tests listed under each table."""
    rows = rubric_rows(d)
    out = []
    for key, name in CRITERIA:
        out += [f"## {name}", "",
                "| # | Evidence | See it | Checked in |", "|---|---|---|---|"]
        code = []
        for i, r in enumerate(rows[key], 1):
            see = [section_link(r["readme"], "docs/RUBRIC.md") if r["readme"] else "",
                   section_link(r["doc"], "docs/RUBRIC.md") if r.get("doc") else "",
                   f"video {at(r['video'])}" if r["video"] else ""]
            val = " · ".join(x for x in [f"[VALIDATION](VALIDATION.md) {r['val']}" if r["val"] else "",
                                         r.get("check", "")] if x)
            out.append(f"| {i} | {r['claim']} | {' · '.join(x for x in see if x)} | {val} |")
            code.append(f"{i}. Code: {r['code']}. Tests: {r['test']}.")
        out += ["", "Code and tests, by row:", "", *code, ""]
    return out[:-1]


# ---------------------------------------------------------------- the README's pictures
# docs/readme_images.py draws docs/img/*.png from docs/img/pictures.json, which --write writes from here; the alt
# text below and the drawn text come from the same dicts, so the README, the picture and its alt cannot disagree.
PICTURES = ROOT / "docs" / "img" / "pictures.json"


def picture(name: str, alt: str, img: str = "docs/img") -> list[str]:
    """A picture with a phone variant (GitHub keeps <picture> and its media query); img is the folder as seen
    from the file the picture goes in."""
    a = alt.replace("&", "&amp;").replace('"', "&quot;").replace("<", "&lt;")
    return ["<picture>", f'<source media="(max-width: 700px)" srcset="{img}/{name}.phone.png">',
            f'<img alt="{a}" src="{img}/{name}.png" width="100%">', "</picture>"]


def fee_payback_basis(d: D, lm: dict) -> str:
    """The fee example's base beside the paybacks' (live_meter: the daily plan's saving on the unit's typical day,
    views.json audit.scheduler, less Galai's share of it): Impact 7's fee is the share of the low end the bills show
    (mv.json), larger because the year before Galai had no demand guard."""
    km, mv = d.v["units"]["kolhapur_medium"]["audit"]["scheduler"]["saving_lakh_yr"], d.unit_mv("kolhapur_medium")
    low = mv["total"]["avoided_rs_low"] / 1e5
    if low <= km or mv_split(mv)["demand_rs"] <= 0:
        sys.exit("the bills' low end no longer reads above the daily plan's saving from a lower peak; reword fee_payback_basis")
    return (f"The fee example (Impact 7) has a different base, {mv['invoice']['share']:.0%} of the low end the bills show "
            f"(Rs {low:.1f} lakh), larger than the daily plan's saving (Rs {km:.1f} lakh a year on Kolhapur medium) "
            "because the year before Galai had no demand guard.")


def live_meter(d: D) -> dict:
    """The install cost (docs/install_costs.json, its lines adding up to its totals) and the live meter's payback on
    each unit: the high install cost over what the shop keeps of the plan-alone saving after Galai's share
    (views.json audit.scheduler.saving_lakh_yr x (1 - mv.json invoice.share)); a unit whose bill-measured interval
    does not clear zero (mv.json total.avoided_rs_low) gets none."""
    ic = d.install
    for end in ("low", "high"):
        if sum(x[f"{end}_rs"] for x in ic["lines"]) != ic[f"{end}_rs"]:
            sys.exit(f"docs/install_costs.json: the {end} lines no longer add up to {end}_rs")
    pb, none = [], []
    for k in UNIT_ORDER:
        mv = d.unit_mv(k)
        if mv["total"]["avoided_rs_low"] <= 0:
            none.append(k)
            continue
        keep = d.v["units"][k]["audit"]["scheduler"]["saving_lakh_yr"] * 1e5 * (1 - mv["invoice"]["share"]) / 12
        pb.append((k, ic["high_rs"] / keep, mv["invoice"]["share"]))
    if not pb:
        sys.exit("no unit's live meter pays back; reword the feasibility card")
    within = lambda mo: f"within {math.ceil(mo * 30.4 / 7)} weeks" if mo < 1 else f"within {math.ceil(mo)} months"
    kind = lambda mo: "weeks" if mo < 1 else "months"
    a, b = kind(min(m for _, m, _ in pb)), kind(max(m for _, m, _ in pb))
    return dict(start=ic["start_rs"], lo=ic["low_rs"], hi=ic["high_rs"], pb=pb, none=none, within=within,
                span=a if a == b else f"{a} to {b}", share=pb[0][2])


def about(lo: int, hi: int) -> str:
    """Install costs rounded to the thousand for a card: 8019, 26424 -> "about Rs 8,000 to 26,000"."""
    return f"about Rs {inr(round(lo, -3))} to {inr(round(hi, -3))}"


def cards(d: D) -> list[dict]:
    """One card per judging criterion: one figure and a sentence. `galai` marks a figure that is
    Galai's result (drawn in the plan colour); the problem's figure is drawn in ink."""
    i1, i3 = d.row["I1"], d.row["I3"]
    h = hero(d)
    plans, proven = scenario_plans(d)
    if i1["co2_t_vs_B2_pct"] <= 0:
        sys.exit("I1 no longer cuts CO2 per tonne on the hourly grid shape; drop 'moves melting into solar hours' from the card")
    if round(i3["kwh_t_vs_B2_pct"], 1) != round(i3["co2_flat_t_vs_B2_pct"], 1):
        sys.exit("I3: kWh and CO2 per tonne no longer fall by the same share; reword the sustainability card")
    units = d.f["units"]
    lm = live_meter(d)
    if not all(d.package(k)["passes_adeetie_energy_test"] for k in units):
        sys.exit("a unit's retrofit package no longer clears ADEETIE's energy test; reword the sustainability card")
    c = {
        "impact": (h["pct"], "lower energy charges per tonne",
                   f"From the plan alone: Rs {h['lakh']} lakh a year, same shifts, no new equipment"
                   + (f", {h['energy']}." if h["energy"] else "."), True),
        "problem": (pct(-d.row["B1"]["cost_t_vs_B2_pct"]), "dearer per tonne",
                    "The night melting pattern shops built for the old tariff, under Maharashtra's new one.", False),
        "architecture": (f"{proven} of {len(plans)}", "scenario plans proven optimal for the model",
                         "The solver's objective equals the independent evaluator's price. The simulated meter serves "
                         "Schneider's EM6400NG map over Modbus.", True),
        "feasibility": (f"Rs {inr(lm['start'])}", "to start",
                        f"A live meter, {about(lm['lo'], lm['hi'])}, pays back in {lm['span']} on "
                        f"{len(lm['pb'])} of {len(lm['pb']) + len(lm['none'])} units.", True),
        "sustainability": (pct(i3["kwh_t_vs_B2_pct"]), "less energy and CO₂ per tonne",
                           "Galai finds, ranks and readies the retrofits behind it for ADEETIE finance, and moves melting "
                           "into solar hours.", True),
    }
    out = []
    for key, name in CRITERIA:
        fig, unit, sentence, galai = c[key]
        if len(f"{unit} {sentence}".split()) > 24:
            sys.exit(f"the {key} card is over 24 words; shorten it")
        out.append(dict(key=key, name=name, figure=fig, unit=unit, sentence=sentence, galai=galai))
    return out


# the four steps of "How it works": (title, line, boxes as (name, detail, style), note); no figures
HOW = [
    ("Bill to model", "Every line checked to the paisa",
     [("Bill", "PDF, photo or typed", ""), ("Bill engine", "rebuilds every line", ""),
      ("Shop model", "calibrated from bills", "")],
     "Photos and scans are read by Superlinked SIE (optional)."),
    ("Plan", "Tomorrow's heats, timed to the tariff",
     [("Tariff library", "state orders, page cited", ""), ("MILP planner", "PuLP + HiGHS, says when proven", "galai"),
      ("Supervisor's phone", "English, Hindi, Marathi", "")], ""),
    ("Live day", "Warn before a costly start, re-plan after a trip",
     [("EM6400NG meter", "simulated in the demo", "schneider"), ("Modbus gateway", "on the shop floor", "schneider"),
      ("Alert, re-plan", "change said or typed", "")],
     "The public demo plans live on a hosted solver (Modal)."),
    ("Proof", "One evaluator for every number",
     [("Evaluator", "prices every plan", "ink"), ("Savings check", "from later bills", ""),
      ("Owner, auditor", "card, pre-DPR", "")], ""),
]
# docs/METHODOLOGY.md section 1: the model's pipeline, in two rows; no figures
PIPELINE = [
    ("Bill to model", "The shop's settings, each with a range",
     [("Bill", "PDF, photo or manual entry", ""), ("Bill reader", "one bill record", ""),
      ("Calibration", "the shop model (ShopProfile)", "")],
     "The bill engine rebuilds each bill from the tariff library (orders, page cited) and checks the reader's record."),
    ("Plan and price", "Heats placed, then priced",
     [("MILP planner", "15-minute slots", "galai"), ("Evaluator", "the single source", "ink"),
      ("Every number shown", "rupees, kWh, CO₂", "")],
     "The shop simulator's disturbed days feed both the planner and the evaluator, to judge how plans and re-plans hold up."),
]


def steps_part(rows: list, eco: tuple | None, intro: str) -> dict:
    return dict(steps=[dict(title=t, line=ln, boxes=[dict(name=a, detail=b, style=s) for a, b, s in bx], note=n)
                       for t, ln, bx, n in rows], eco=list(eco) if eco else [],
                alt=intro + " " + " ".join(
                    f"{i}. {t}: {ln}. " + ", then ".join(f"{a} ({b})" for a, b, _ in bx) + "." + (f" {n}" if n else "")
                    for i, (t, ln, bx, n) in enumerate(rows, 1)) + (" " + " ".join(eco) if eco else ""))


def pipeline(d: D) -> list[str]:
    return picture("pipeline", pictures(d)["pipeline"]["alt"], img="img")


ECO = ("Where it sits in Schneider's EcoStruxure:",
       "the meter is a connected product, the gateway is edge control, and Galai is an app in the apps, analytics "
       "and services layer. Galai advises; the supervisor starts every heat.")


def live_day(d: D) -> dict:
    """The scripted demo day on the simulated meter: kVA every frame, the tariff's cheap and dear hours, the
    demand alert and the furnace trip."""
    al = d.rig["md_alerts"][0]
    st = d.rig["frames"][-1]["state"]
    fl, rp = st["faults"][0], st["replans"][0]
    if not (fl["proven"] and rp["proven"]) or rp["shortfall"]:
        sys.exit("the demo day's re-plan is no longer proven or loses a heat; reword the README's live day")
    tariff = load(ROOT / "sim" / "src" / "galai" / "tariffs" / (st["tariff_id"] + ".json"))
    month = int(d.rig["date"][5:7])
    season = next(x for x in tariff["tod"]["seasons"] if month in x["months"])
    bands = [dict(start_h=b["start_h"], end_h=b["end_h"], kind="cheap" if b["value"] < 0 else "dear")
             for b in season["bands"] if b["value"]]
    return dict(
        date=d.rig["date"], unit=d.rig["unit"], every_min=d.rig["frame_every_min"],
        kva=[[f["state"]["clock"], round(f["state"]["meter"]["kva"], 1)] for f in d.rig["frames"]],
        bands=bands,
        alert=dict(now=al["now"], furnace=al["furnace"], start_now_kva=al["start_now_kva"],
                   md_so_far_kva=al["md_so_far_kva"], floor_kva=al["floor_kva"], rs_month=al["rs_month"],
                   wait_min=al["wait_min"], start_at=al["start_at"], wait_rs=al["wait_rs"]),
        trip=dict(clock=fl["clock"], furnace=fl["furnace"], change_rs=fl["change_rs"], heats=rp["heats"],
                  tapped=rp["heats"] - rp["shortfall"]),
    )


def pictures(d: D) -> dict:
    """Everything the README's pictures draw, with the alt text that says the same."""
    cs = cards(d)
    day = live_day(d)
    al, fl = day["alert"], day["trip"]
    local, hosted = replan_secs(d)
    if al["wait_rs"]:
        sys.exit("waiting at the demo alert is no longer free; reword the live-day card")
    hrs = lambda b: f"{b['start_h']:02d}:00 to " + ("midnight" if b["end_h"] == 24 else f"{b['end_h']:02d}:00")
    events = [
        dict(clock=al["now"], title="Demand alert",
             text=f"Starting furnace {al['furnace']} now would add Rs {inr(al['rs_month'])} this month. Galai says "
                  f"wait {al['wait_min']} minutes; it starts at {al['start_at']} at no extra cost."),
        dict(clock=fl["clock"], title=f"Furnace {fl['furnace']} trips",
             text=f"Galai re-plans the rest of the day and proves it best: {fl['tapped']} of {fl['heats']} heats still "
                  f"tap, Rs {inr(fl['change_rs'])} more for the day. A re-plan takes a median {local:.1f} s, "
                  f"{hosted:.1f} s on the hosted demo."),
    ]
    legend = dict(floor=f"billed on {al['floor_kva']:,.0f} kVA (contract demand floor)",
                  md=f"highest load this month so far, {al['md_so_far_kva']:,.0f} kVA",
                  start=f"start furnace {al['furnace']} at {al['now']}: {al['start_now_kva']:,.0f} kVA",
                  bands={b["kind"]: f"{b['kind']} hours, {hrs(b)}" for b in day["bands"]},
                  title="kVA on the scripted demo day (simulated meter)")
    return {
        "judges": dict(cards=cs, alt="For the judges, one card per criterion. " + " ".join(
            f"{c['name']}: {c['figure']} {c['unit']}. {c['sentence']}" for c in cs)),
        "how": steps_part(HOW, ECO, "How Galai works, in four steps."),
        "pipeline": steps_part(PIPELINE, None, "The model's pipeline, in two rows."),
        "live": dict(day=day, legend=legend, events=events,
                     alt=f"Chart: {legend['title']}, 06:00 to midnight, with the {' and the '.join(legend['bands'].values())} "
                         f"shaded. Lines: {legend['floor']}; {legend['md']}; {legend['start']}. " + " ".join(
                         f"{e['clock']}, {e['title']}: {e['text']}" for e in events)),
    }


# ---------------------------------------------------------------- METHODOLOGY.md and VALIDATION.md
# Each block below is written into both files, so the method and its check can never quote different figures.
def of(share: float, n: int, what: str) -> int:
    """A share of n as a whole count; stop if it is not one (the data file's rounding hides a case)."""
    k = round(share * n)
    if abs(k - share * n) > 0.01:
        sys.exit(f"{what}: {share} of {n} is not a whole number; reword the block")
    return k


def live_solver(d: D) -> list[str]:
    """The hosted live solver as measured by deploy/live_latency.py (data/live_latency.json)."""
    lv, s = d.live, d.live["summary"]
    c, w, r = s["cold_plan"], s["warm_plan"], s["warm_replan"]
    n = lambda k: k["round_trip_ms"]["n"]
    rt = lambda k: f"{secs(k['round_trip_ms']['median'])} ({secs(k['round_trip_ms']['p90'])})"
    sv = lambda k: secs(k["server_ms"]["median"])
    pv = lambda k, what: f"{of(k['proven_share'], n(k), what)} of {n(k)}"
    day = lv["measured_at"][:10]
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    when = f"{int(day[8:10])} {months[int(day[5:7]) - 1]} {day[:4]}"
    return [
        f"Measured on {when} by `deploy/live_latency.py` from {lv['client']}, against the hosted solver "
        f"(Modal, {lv['region'].split(' (')[0]}, running code {public_commit(lv['code'])[0]}): {n(c)} cold starts, {n(w)} warm plans and {n(r)} warm re-plans "
        f"(the demo's scripted faults at their scripted times), {lv['errors']} errors "
        "(`data/live_latency.json`).",
        "",
        f"- **Wait seen by the client**, median (p90): cold start and plan {rt(c)}, warm plan {rt(w)}, warm re-plan {rt(r)}.",
        f"- **Time inside the server** (the {lv['budget_s']:.1f} s budget for the whole call), median: cold {sv(c)}, "
        f"warm plan {sv(w)}, warm re-plan {sv(r)}. The rest of the wait is the network and, on a cold start, the "
        "container starting.",
        f"- **Proven optimal**: {pv(c, 'cold plans')} cold plans, {pv(w, 'warm plans')} warm plans and "
        f"{pv(r, 'warm re-plans')} warm re-plans; the rest are the best plan found inside the budget, labelled so on "
        f"screen. At the precomputed demo's cost: {w['same_cost_as_precomputed']} of {n(w)} warm plans and "
        f"{r['same_cost_as_precomputed']} of {n(r)} warm re-plans.",
    ]


def bill_reader_lines(d: D) -> list[str]:
    """The bill reader on the public sample bills (data/bill_reader.json, from the recorded SIE calls)."""
    rc, s = d.reader_counts(), d.reader["summary"]
    sie, tl = s["sie"], s["text_layer"]
    bad = next(x for x in d.reader["inputs"] if x["reader"] == "sie" and x["expect"] == "flagged")
    en = next(ln for ln in bad["verdict"]["lines"] if ln["line"] == "energy")
    if tl["sie_calls"] or tl["accepted"] != tl["read"] or rc["accepted"] != rc["good"] or rc["flagged"] != rc["bad"]:
        sys.exit("the bill reader no longer accepts every good bill and flags every bad one; reword the block")
    return [
        f"On {sie['read']} bills read through SIE ({sie['pages']} pages, {sie['calls']} calls, replayed from the "
        "recording in `sim/tests/fixtures/sie/`; `data/bill_reader.json`):",
        "",
        f"- **Good bills**: {rc['accepted']} of {rc['good']} accepted to the paisa ({sie['repaired_accepted']} after the "
        f"one repair, a thousands comma read as a point; {sie['second_look_accepted']} after the second look at the "
        "ToD chart).",
        f"- **The deliberate mistake** (pages from two different bills): {rc['flagged']} of {rc['bad']} flagged, with "
        f"the lines that differ named; its energy charge prints Rs {inr(en['printed'], 2)} and rebuilds to Rs "
        f"{inr(en['model'], 2)}.",
        f"- **PDFs with a text layer**: {tl['accepted']} of {tl['read']} accepted with no SIE call.",
        f"- **Time and cost**: a median {sie['median_ms_per_bill'] / 1000:.0f} s a bill (OCR "
        f"{sie['median_ms_ocr_page'] / 1000:.1f} s a page, extraction {sie['median_ms_extract'] / 1000:.1f} s) and USD "
        f"{sie['usd_per_bill']:.3f} a bill (USD {sie['usd_per_page']:.4f} a page), as the gateway recorded them.",
    ]


def voice_lines(d: D) -> list[str]:
    """The voice parser on its phrase table (data/voice_parser.json, written by the web unit test)."""
    v = d.voice
    name = {"en": "English", "hinglish": "Hinglish", "hi": "Hindi", "mr": "Marathi"}
    by = ", ".join(f"{name[k]} {x['passed']} of {x['cases']}" for k, x in v["by_language"].items())
    return [
        f"On the phrase table written alongside the parser (`web/src/fixtures/voice/phrases.json`; "
        f"`data/voice_parser.json`): {v['phrases_passed']} of {v['phrases']} sentences read into the change meant, "
        f"{v['asking']} of them by asking for the field the sentence leaves out, and {v['refusals_passed']} of "
        f"{v['refusals']} sentences that are not one clear change refused. By language, refusals included: {by}.",
    ]


def floor_slack_lines(d: D) -> list[str]:
    """The recorded hosted re-plan the static demo replays (web/src/fixtures/live/kolhapur_medium.replan.json)."""
    rp = d.live_replan
    p, sv = rp["plan"], rp["plan"]["solver"]
    ch = p["changes"][0]
    if not sv["proven_optimal"] or p["shortfall"]:
        sys.exit("the recorded live re-plan is no longer proven, or loses a heat; reword the block")
    return [
        f"On Kolhapur medium's demo re-plan (now {p['now']}, furnace {ch['furnace']} down {ch['from']} to "
        f"{ch['until']}), recorded from the hosted solver and replayed by the static demo "
        "(`web/src/fixtures/live/kolhapur_medium.replan.json`): the solver's plan stands, proven optimal (gap "
        f"{sv['mip_gap']:.0f}), Rs {inr(p['numbers']['total_rs'], 2)} for the day, {len(p['heats'])} heats, none short.",
    ]


def retrofit_lines(d: D) -> list[str]:
    """The retrofit package's energy cut on its two bases: the model foundry's scenario and each fleet unit's audit."""
    i3 = d.row["I3"]
    pk = {k: d.package(k) for k in d.f["units"]}
    cuts = sorted(p["kwh_t_cut_pct"] for p in pk.values())
    test = {p["adeetie_energy_pct"] for p in pk.values()}
    if len(test) != 1 or not all(p["passes_adeetie_energy_test"] for p in pk.values()):
        sys.exit("the package no longer clears ADEETIE's test on every unit; reword the block")
    if {p["basis"]["code"] for p in pk.values()} != {"nominal_uncalibrated"}:
        sys.exit("a unit's package now runs on a calibrated basis; reword the block")
    names = {k: short(d.f["units"][k]["profile"]["name"]).removesuffix(" unit") for k in pk}
    each = ", ".join(f"{names[k]} {pct(p['kwh_t_cut_pct'])}" for k, p in pk.items())
    return [
        f"- **The model foundry** (`results.json` `msedcl[I3].kwh_t_vs_B2_pct`): {pct(i3['kwh_t_vs_B2_pct'])} less "
        "energy per tonne. Scenario I3 is Galai's plan with the shifts moved an hour earlier and the package fitted, "
        "against the usual day (B2) with neither: the plan, the shift move and the package together, on the archetype.",
        f"- **Each fleet unit's audit** (`views.json` `units.<unit>.audit.package.kwh_t_cut_pct`): {pct(cuts[0])} to "
        f"{pct(cuts[-1])} ({each}). Here the package's planned day is compared with the same unit's planned day "
        "without it, both on the profile's sourced (nominal) energy: the package alone, with Galai's plan on both sides.",
        f"- ADEETIE's energy test asks for a cut of at least {next(iter(test))}%; the package clears it on "
        f"{len(pk)} of {len(pk)} units on the second basis, which is the one the test is applied to.",
    ]


# ---------------------------------------------------------------- the energy guard (row X13)
GUARDED = ("I1", "I2", "I2c")          # the guarded plans without the retrofit, each against the usual day (B2)
SCHED = ("scheduler", "scheduler+ecm")


def _guard_in_data(d: D) -> bool:
    """The guard's figures are in the data once results.json has the price-only row (I1p). Until the data is
    regenerated on the guard's code, its blocks are empty, so the docs can merge before or after the regen."""
    return "I1p" in d.row


def _guard_fleet(d: D) -> tuple[list, dict] | None:
    """Fleet standing plans' guard records and each unit's re-planned disturbed days (headline reading), or None
    while fleet.json predates the guard."""
    us = d.f["units"]
    ks = [k for k in UNIT_ORDER if k in us]
    plans = [pl["solver"].get("energy_guard") for k in ks for pl in us[k]["standing_plans"].values()]
    days = {k: us[k]["disturbed_days"][us[k]["headline_guard"]]["policies"]["replan"] for k in ks}
    if not all(plans) or not all("energy_guard_over_share_pct" in r for r in days.values()):
        return None
    return plans, days


def energy_guard_lines(d: D) -> list[str]:
    """Methodology 5: the energy guard on the model foundry and the fleet (results.json, fleet.json)."""
    if not _guard_in_data(d):
        return []
    b2, i1, i1p, i2 = (d.row[c] for c in ("B2", "I1", "I1p", "I2"))
    cap = b2["kwh_holding"] + b2["kwh_cold_start"]
    if b2["kwh_holding"] > 1e-6 or b2["cold_starts"] != len({h[0] for h in b2["heats"]}):
        sys.exit("the usual day now holds metal or starts a furnace cold more than once; reword the energy-guard block")
    for c in GUARDED:
        r = d.row[c]
        if r["kwh_t_vs_B2_pct"] < -1e-9 or len(r["heats"]) != len(b2["heats"]):
            sys.exit(f"guarded {c} now uses more kWh per tonne than the usual day, or melts other heats; reword the block")
    if i1["kwh_holding"] + i1["kwh_cold_start"] > cap + 1e-6 or i1p["kwh_t_vs_B2_pct"] >= 0:
        sys.exit("guarded I1 is over its cap, or price only no longer uses more energy; reword the energy-guard block")
    given = i1p["cost_t_vs_B2_pct"] - i1["cost_t_vs_B2_pct"]          # saving the guard gives up, in points
    if given < -1e-9:
        sys.exit("the guarded plan is now cheaper than price only; reword the energy-guard block")
    # kWh per tonne, and price only's own saving, are worded in Methodology 14 (scheduling-energy); not repeated here
    out = [
        f"On the model foundry (`results.json` `msedcl`), the cap is the usual day's {cap:.0f} kWh: "
        f"{word(b2['cold_starts'])} cold starts, one per furnace, and no holding (`B2.kwh_cold_start`, `.kwh_holding`). "
        f"With the energy guard, the plan on existing shifts (`I1`) cuts energy charges per tonne by "
        f"{pct(i1['cost_t_vs_B2_pct'])}, "
        + (f"{given:.1f} points less than the same plan on cost alone (`I1p`), which spends "
           f"{i1p['kwh_holding']:.0f} kWh a day holding metal for cheaper hours" if round(given, 1) > 0 else
           "as much as the same plan on cost alone (`I1p`)")
        + f"; with the shift moved an hour earlier (`I2`), by {pct(i2['cost_t_vs_B2_pct'])}. What this does to kWh "
        "per tonne is in section 14.",
    ]
    fl = _guard_fleet(d)
    if fl:
        plans, days = fl
        out += ["", f"On the fleet (`fleet.json`): {sum(g['held'] for g in plans)} of {len(plans)} standing plans keep the "
                "cap (`units.<unit>.standing_plans.<month>.solver.energy_guard.held`). On the re-planned disturbed days "
                "(headline reading), the share of re-plans over the cap, with the cold starts over it a day in brackets: "
                + ", ".join(f"{UNIT_NAME[k]} {pct(r['energy_guard_over_share_pct'])} ({r['energy_guard_cold_over_per_day']:.2f})"
                            for k, r in days.items())
                + " (`disturbed_days.<headline_guard>.policies.replan.energy_guard_over_share_pct`, "
                "`.energy_guard_cold_over_per_day`)."]
    return out


def energy_guard_check(d: D) -> list[str]:
    """Validation 30: how many plans the guard test checks, and the cost-only reproduction (results.json, fleet.json)."""
    if not _guard_in_data(d):
        return []
    codes = sorted({r["code"] for k in STATE for r in d.r[k] if r["group"] in SCHED and r["code"] != "I1p"})
    n = sum(1 for k in STATE for r in d.r[k] if r["group"] in SCHED and r["code"] != "I1p")
    i1p = d.row["I1p"]
    if i1p["kwh_t_vs_B2_pct"] >= 0:
        sys.exit("price only no longer uses more energy than the usual day; reword Validation 30")
    fl = _guard_fleet(d)
    return [
        f"- **Every plan within its cap:** {n} guarded scenario plans in `results.json` ({', '.join(codes)} on "
        f"{word(len(STATE))} tariffs)" + (f" and {len(fl[0])} fleet standing plans in `fleet.json`" if fl else "") + ".",
        f"- **Cost only is the plan before the energy guard:** `msedcl[I1p]` is {i1p['cost_t_vs_B2_pct']:.4f}% lower energy "
        f"cost per tonne and {-i1p['kwh_t_vs_B2_pct']:.4f}% more kWh per tonne than the usual day; the test holds both to "
        "the unguarded I1 of `results.json` at 4a07315 within 1e-9.",
    ]


UNIT_ORDER = ["kolhapur_medium", "kolhapur_small", "rajkot_shared3", "belagavi_changeover", "agra_night"]
UNIT_NAME = {"kolhapur_medium": "Kolhapur medium", "kolhapur_small": "Kolhapur small", "rajkot_shared3": "Rajkot shared",
             "belagavi_changeover": "Belagavi changeover", "agra_night": "Agra night"}


def and_list(n: list[str]) -> str:
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1]


def names_list(keys: list[str]) -> str:
    return and_list([UNIT_NAME[k] for k in keys])


def heats_short(d: D) -> dict[str, tuple[float, float]]:
    """Heats not melted per day on the fleet's disturbed days, (re-planned, usual day), headline guard reading."""
    us = d.f["units"]
    pol = lambda k, p: us[k]["disturbed_days"]["guard"]["policies"][p]["heats_short_per_day"]
    return {k: (pol(k, "replan"), pol(k, "usual")) for k in UNIT_ORDER if k in us}


HEATS_TOL = 0.01    # heats a day: a shortfall up to this is printed as one bound, the detail stays in VALIDATION 7


def melts_fewer(d: D) -> str:
    """README evidence: whether re-planning ever melts fewer heats than the usual day (heats_short). Within HEATS_TOL
    on every unit it prints one bound, the largest shortfall rounded up to 0.01 (one-sided: a unit where re-planning
    melts more heats is not a shortfall); past it, it names the units and the extra heats a day not melted."""
    s = heats_short(d)
    worse = [k for k in s if s[k][0] > s[k][1]]
    if not worse:
        return "and no unit melts fewer heats"
    over = [k for k in worse if s[k][0] - s[k][1] > HEATS_TOL]
    if not over:
        most = math.ceil(max(s[k][0] - s[k][1] for k in worse) * 100 - 1e-9) / 100
        return f"and on no unit does re-planning melt more than {most:.2f} heats a day fewer than the usual day"
    return (f"and re-planning melts fewer heats than the usual day on {names_list(over)} ("
            + and_list([f"{s[k][0] - s[k][1]:.2f}" for k in over]) + " more a day not melted)")


MOULD_STOP_SAYS = {
    "push_all": "every heat due to pour at or after the stop's start pours later by the stop's length (`push_all`)",
    "catch_up": "no heat is moved by a rule; each goes when the floor's moulding line will have its moulds, so the "
                "floor pours from the moulds already waiting and then catches up no faster than the line makes them "
                "(`catch_up`)"}


def _fleet_range(vals: list[float]) -> str:
    return f"{pct(min(vals))[:-1]} to {pct(max(vals))}"


def mould_stop_lines(d: D) -> list[str]:
    """Methodology 7: what a shop with no re-plan does after a moulding stop (simulator.Disturbances.
    usual_on_mould_stop, ASSUMPTION) and, from fleet.json mould_stop_sweep, what the other rule does to the fleet."""
    us = d.f["units"]
    ks = [k for k in UNIT_ORDER if k in us]
    rules = {us[k]["disturbances"].get("usual_on_mould_stop", "push_all") for k in ks}
    if len(rules) != 1:
        sys.exit("the fleet's units use different moulding-stop rules; reword mould_stop_lines")
    rule = rules.pop()
    other = next(r for r in MOULD_STOP_SAYS if r != rule)
    text = (f"**After a moulding stop, with no re-plan** (ASSUMPTION, not found; `simulator.Disturbances."
            f"usual_on_mould_stop`). The usual day and the plan run as written follow one rule here: {MOULD_STOP_SAYS[rule]}. "
            f"The other rule: {MOULD_STOP_SAYS[other]}. Re-plans use neither: Galai re-plans the rest of the day at the stop.")
    sw = {k: us[k].get("mould_stop_sweep") for k in ks}
    if not any(sw.values()):
        return [text]
    if not all(sw.values()) or any(x["other_rule"] != other for x in sw.values()):
        sys.exit("fleet.json's mould_stop_sweep is missing on a unit or names another rule; regenerate fleet.json")
    head = {k: us[k]["disturbed_days"]["guard"]["policies"] for k in ks}
    alt = {k: sw[k]["other"]["policies"] for k in ks}
    e = lambda P: P["replan"]["energy_rs_t_saving_pct"]["mean"]
    b = lambda P: P["replan"]["bill_rs_t_saving_pct"]["mean"]
    lose = [k for k in ks if alt[k]["replan"]["heats_short_per_day"] > alt[k]["usual"]["heats_short_per_day"]]
    return [text + f" Under `{other}`, re-planned against the usual day on the fleet's disturbed days (headline reading, "
            f"`fleet.json` `units.<unit>.mould_stop_sweep`), energy charges per tonne fall "
            f"{_fleet_range([e(alt[k]) for k in ks])} and the whole bill {_fleet_range([b(alt[k]) for k in ks])} a month, "
            f"against {_fleet_range([e(head[k]) for k in ks])} and {_fleet_range([b(head[k]) for k in ks])} under `{rule}` "
            "(energy lines, then whole bill: " + "; ".join(
                f"{UNIT_NAME[k]} {pct(e(alt[k]))} and {pct(b(alt[k]))} against {pct(e(head[k]))} and {pct(b(head[k]))}"
                for k in ks) + "). "
            + ("Re-planning then loses more heats than the usual day on " + and_list([
                f"{UNIT_NAME[k]} ({alt[k]['replan']['heats_short_per_day']:.3f} against "
                f"{alt[k]['usual']['heats_short_per_day']:.3f} a day)" for k in lose]) + "." if lose else
               "Re-planning still loses fewer heats than the usual day on every unit.")]


def cold_gap_lines(d: D) -> list[str]:
    """Methodology 7: the cold-start gap (ASSUMPTION) and, once results.json and fleet.json carry it, its sweep:
    the model foundry (sensitivity) and the fleet's re-planned disturbed days (units.<unit>.cold_gap_sweep)."""
    import re
    base = d.r["shop"]["cold_gap_slots"] / 4
    text = (f"**Cold-start gap** (ASSUMPTION, not found): a furnace idle {base:g} h or more restarts cold, with the "
            "cold-start energy and draw time of section 4.")
    rows = {float(m.group(1)): s for s in d.r["sensitivity"]
            if (m := re.fullmatch(r"Cold start after ([0-9.]+) h idle", s["case"])) and s["feasible"]}
    us = d.f["units"]
    ks = [k for k in UNIT_ORDER if k in us]
    sw = {k: us[k].get("cold_gap_sweep") for k in ks}
    if not rows and not any(sw.values()):
        return [text]
    hs = [base] + sorted(rows)
    if not all(sw.values()) or any(sorted(map(float, x["by_gap_h"])) != hs for x in sw.values()):
        sys.exit("results.json and fleet.json disagree on the cold-start gaps swept; regenerate both")
    rows[base] = next(s for s in d.r["sensitivity"] if s["case"].startswith("Base case"))
    at = lambda f: ", ".join(f(h) for h in hs[:-1]) + " and " + f(hs[-1])
    gaps = at(lambda h: f"{h:g}") + " h"
    fig = lambda k, h: sw[k]["by_gap_h"][f"{h:g}"]["policies"]
    e = lambda k, h: fig(k, h)["replan"]["energy_rs_t_saving_pct"]["mean"]
    b = lambda k, h: fig(k, h)["replan"]["bill_rs_t_saving_pct"]["mean"]
    kwh = max(abs(fig(k, h)["replan"]["kwh_t_saving_pct"]["mean"]) for k in ks for h in hs)
    return [text + f" Swept at {gaps}. On the model foundry Galai's saving on existing shifts is "
            + at(lambda h: pct(rows[h]["I1_cost_pct"]))
            + f" of energy charges per tonne at {gaps} (`results.json` `sensitivity`), and the night pattern shops built "
            "for the old tariff costs " + at(lambda h: pct(-rows[h]["B1_cost_pct"])) + " more than the two-shift day. "
            f"On the fleet's re-planned disturbed days (headline reading, `fleet.json` `units.<unit>.cold_gap_sweep`), at "
            f"{gaps}, energy charges per tonne fall: " + "; ".join(f"{UNIT_NAME[k]} " + at(lambda h: pct(e(k, h))) for k in ks)
            + ". The whole bill: " + "; ".join(f"{UNIT_NAME[k]} " + at(lambda h: pct(b(k, h))) for k in ks)
            + f". The mean kWh per tonne moves by less than {math.ceil(kwh * 10) / 10:.1f}% at every gap."]


def fleet_days(d: D) -> list[str]:
    """Validation 7: the fleet's 1,000 disturbed days (data/fleet.json), guard reading first."""
    us = d.f["units"]
    ks = [k for k in UNIT_ORDER if k in us]
    pol = lambda k, g, p: us[k]["disturbed_days"][g]["policies"][p]
    e = lambda k: pol(k, "guard", "replan")["energy_rs_t_saving_pct"]
    bill = lambda k, g: pct(pol(k, g, "replan")["bill_rs_t_saving_pct"]["mean"])
    kwh = max(abs(pol(k, "guard", "replan")["kwh_t_saving_pct"]["mean"]) for k in ks)
    short = heats_short(d)
    more = [k for k in ks if short[k][0] >= short[k][1]]
    rigid = [k for k in ks if pol(k, "guard", "plan")["heats_short_per_day"] > pol(k, "guard", "usual")["heats_short_per_day"]]
    months = {us[k]["disturbed_days"]["guard"]["months"] for k in ks}
    if len(months) != 1:
        sys.exit("the units' disturbed days span different months; reword Validation 7")
    return [
        f"{d.f['n_days']:,} operating days per unit, every policy meeting the same disturbances, Galai's re-plans "
        "against the usual day (headline \"guard\" reading). Saving in energy charges per tonne, mean (5th to 95th "
        "percentile): " + ", ".join(f"{UNIT_NAME[k]} {pct(e(k)['mean'])} ({e(k)['p5']:.1f} to {e(k)['p95']:.1f})"
                                    for k in ks) + ".",
        "",
        f"Whole bill, mean over the {months.pop()} months: " + ", ".join(bill(k, "guard") for k in ks)
        + " (without the demand guard: " + ", ".join(bill(k, "no_guard") for k in ks) + "). The mean kWh per tonne moves by "
        f"less than {math.ceil(kwh * 10) / 10:.1f}% on every unit. Heats not melted per day, re-planned against the "
        "usual day: " + ", ".join(f"{short[k][0]:.3f} against {short[k][1]:.3f}" for k in ks)
        + (": re-planning loses fewer heats on every unit." if not more else
           f": re-planning loses fewer heats on {names_list([k for k in ks if k not in more])}"
           + f" and {'as many or more' if any(short[k][0] == short[k][1] for k in more) else 'more'} on "
           + f"{names_list(more)}." if len(more) < len(ks) else ": re-planning loses no fewer heats on any unit."),
        "",
        (f"The plan followed as written, with no re-plan, loses more than the usual day on {names_list(rigid)} ("
         + ", ".join(f"{pol(k, 'guard', 'plan')['heats_short_per_day']:.3f}" for k in rigid) + "). " if rigid else
         "The plan followed as written loses no more heats than the usual day on any unit. ")
        + "Benefit as Galai states it up front: " + ", ".join(us[k]["benefit"]["level"] for k in ks) + ".",
    ]


def _ci(x: dict) -> str:
    return f"{x['pct']:+.2f}% [{x['pct_ci95'][0]:+.2f}, {x['pct_ci95'][1]:+.2f}]".replace("+0.00]", "+0.00]")


def replan_vs_rigid(ks: list[str], l0: dict, rg: dict) -> str:
    """Level 0 against the plan as written (the pilot's third table), by unit, and where re-planning bills more, why:
    both arms keep the same moulding line and supply on the floor, but a re-plan places the rest of the day in
    15-minute slots with a slot's margin between heats on a furnace, while the plan as written starts each late heat
    as soon as its furnace and its moulds allow. Within 0.1 point is level."""
    vs = {k: l0[k]["rs_t"]["pct"] - rg[k]["rs_t"]["pct"] for k in ks}
    parts = [(w, [k for k in ks if f(vs[k])]) for w, f in (
        ("less on", lambda v: v <= -0.1), ("more on", lambda v: v >= 0.1), ("the same within 0.1 point on", lambda v: -0.1 < v < 0.1))]
    parts = [f"{w} {names_list(us)}" for w, us in parts if us]
    said = ", ".join(parts[:-1]) + ", and " + parts[-1] if len(parts) > 1 else parts[0]
    text = f"- Against the plan as written, live re-planning (Level 0) bills {said}."
    if not any(vs[k] >= 0.1 for k in ks):
        return text
    return text + (" Both keep the same moulding line and supply on the floor. Where re-planning bills more, it is mainly "
                   "because a re-plan places the rest of the day in 15-minute slots with a slot's margin between heats on a "
                   "furnace ([section 5](METHODOLOGY.md#5-the-planner-keeps-every-shop-floor-rule-and-never-does-worse-than-"
                   "the-usual-day)), while the plan as written starts each late heat as soon as its furnace and its moulds "
                   "allow.")


def pilot_results(d: D) -> list[str]:
    """Methodology 7 and Validation 18: the simulated pilot's re-run (data/pilot.json), by the rule fixed before it."""
    p = d.raw_pilot
    ds, reg = p["design"], p["registered_run"]
    code, _ = public_commit(ds["code"])
    rcode, old = public_commit(reg["design"]["code"])
    rnote = ", recorded there under its earlier private hash, see [COMMIT_MAP.md](COMMIT_MAP.md)" if old else ""
    ks = [k for k in UNIT_ORDER if k in p["units"]]
    head = {k: p["units"][k]["level1_prompts"]["mid|0.6"] for k in ks}
    hreg = {k: reg["units"][k]["level1_prompts"]["mid|0.6"] for k in ks}
    g = {k: p["units"][k]["by_guard_wait"]["60"] for k in ks}
    l0 = {k: g[k]["level0_plan_and_replan"] for k in ks}
    rg = {k: g[k]["rigid_plan"] for k in ks}
    seeds = ds["seeds"]
    days = len(seeds) * ds["days_per_period"]
    row = lambda *c: "| " + " | ".join(c) + " |"
    out = [
        f"Results of the re-run (`data/pilot.json`, `design.code` {code}; seeds {seeds[0]}-{seeds[-1]}, {days:,} "
        "observed and as many Galai days per unit). Change of the Galai period against the observed period, 95% "
        "interval in brackets; Level 1 at the headline setting; Level 0 and the plan run as written with a 60-min demand guard. "
        f"The registered column is the same seeds on the code as registered ({rcode}, kept under "
        f"`registered_run`{rnote}): the difference between the two Rs/t columns is what the later code changes moved, among "
        "them the fast-heat fix below and the floor's slack (section 5).",
        "",
        row("Unit", "Rs/t, Level 1 (headline)", "Rs/t, registered run", "Heats tapped, Level 1 (observed)"),
        row(*["---"] * 4),
        *[row(UNIT_NAME[k], _ci(head[k]["rs_t"]), _ci(hreg[k]["rs_t"]),
              f"{head[k]['throughput']['tapped']:,} ({head[k]['throughput']['observe_tapped']:,})") for k in ks],
        "",
        row("Unit", "kWh/t, Level 1", "tCO2/t, Level 1"), row(*["---"] * 3),
        *[row(UNIT_NAME[k], _ci(head[k]["kwh_t"]), _ci(head[k]["tco2_t"])) for k in ks],
        "",
        row("Unit", "Rs/t, Level 0", "Rs/t, plan as written"), row(*["---"] * 3),
        *[row(UNIT_NAME[k], _ci(l0[k]["rs_t"]), _ci(rg[k]["rs_t"])) for k in ks],
        "",
    ]
    clear = lambda x: x["excludes_zero"] and x["effect"] < 0
    if not all(clear(head[k]["rs_t"]) for k in ks):
        sys.exit("the pilot's headline no longer falls clear of zero on every unit; reword the pilot block")
    kf = [k for k in ks if clear(head[k]["kwh_t"])]
    kn = [k for k in ks if not head[k]["kwh_t"]["excludes_zero"]]
    if set(kf) | set(kn) != set(ks):
        sys.exit("kWh/t now rises clear of zero on a unit; reword the pilot block")
    kp = [head[k]["kwh_t"]["pct"] for k in kf]
    out.append(f"- At the headline setting Rs/t falls on every unit and every interval excludes zero. kWh/t and tCO2/t "
               f"fall {-max(kp):.1f} to {-min(kp):.1f}% on {names_list(kf)}"
               + (f"; on {names_list(kn)} the change is inside the noise." if kn else "."))
    if not all(l0[k]["rs_t"]["effect"] < 0 for k in ks):
        sys.exit("Level 0 no longer lowers Rs/t on every unit; reword the pilot block")
    touch = [k for k in ks if l0[k]["rs_t"]["pct_ci95"][1] >= 0]
    lf = [k for k in ks if clear(l0[k]["kwh_t"])]
    lr = [k for k in ks if l0[k]["kwh_t"]["excludes_zero"] and l0[k]["kwh_t"]["effect"] > 0]
    if len(lf) > 1:
        sys.exit("Level 0 now cuts kWh/t on more than one unit; reword the pilot block")
    out.append("- Level 0 (plans and live re-plans, no meter) lowers Rs/t on every unit"
               + (f", {names_list(touch)}'s interval reaching zero" if touch else "") + ". Its kWh/t falls "
               + (f"only on {names_list(lf)} ({lf and l0[lf[0]]['kwh_t']['pct']:+.2f}%)" if lf else "on no unit")
               + ("" if not lr else " and rises on " + ", ".join(f"{UNIT_NAME[k]} ({l0[k]['kwh_t']['pct']:+.2f}%)" for k in lr))
               + ": moving heats in time cuts the bill, and the energy saving comes from the prompts.")
    out.append(replan_vs_rigid(ks, l0, rg))
    a = "agra_night"
    if a in ks and round(l0[a]["rs_t"]["effect"], 1) == round(rg[a]["rs_t"]["effect"], 1):
        gap = rg[a]["kwh_t"]["effect"] - l0[a]["kwh_t"]["effect"]
        out.append(f"- On Agra, Level 0 and the plan as written cost the same per tonne ({l0[a]['rs_t']['pct']:+.2f}% "
                   f"each), though Level 0 uses {gap:.2f} kWh/t less ({l0[a]['kwh_t']['effect']:+.2f} against "
                   f"{rg[a]['kwh_t']['effect']:+.2f} kWh/t over the observed period): the energy saved is offset by a "
                   "smaller off-peak rebate.")
    tp = lambda x, k: f"{UNIT_NAME[k]} ({x[k]['throughput']['tapped']:,} against {x[k]['throughput']['observe_tapped']:,})"
    behind = {lvl: [k for k in ks if x[k]["throughput"]["tapped"] <= x[k]["throughput"]["observe_tapped"]]
              for lvl, x in (("Level 1", head), ("Level 0", l0))}
    fewer = [k for k in ks if rg[k]["throughput"]["tapped"] < rg[k]["throughput"]["observe_tapped"]]
    if not any(behind.values()):
        taps = "Level 1 and Level 0 tap more heats than the observed period on every unit. "
    else:
        x = {"Level 1": head, "Level 0": l0}
        taps = " ".join(
            (f"{lvl} taps more heats than the observed period on every unit." if not ks_ else
             f"{lvl} taps more heats than the observed period on {names_list([k for k in ks if k not in ks_])}"
             f" and no more on " + and_list([tp(x[lvl], k) for k in ks_]) + "."
             if len(ks_) < len(ks) else f"{lvl} taps no more heats than the observed period on any unit.")
            for lvl, ks_ in behind.items()) + " "
    out.append("- Heats tapped: " + taps
               + ("The plan run as written, with no re-plan, taps fewer on " + and_list([tp(rg, k) for k in fewer]) + "."
                  if fewer else "So does the plan run as written." if not any(behind.values()) else
                  "The plan run as written taps no fewer on any unit."))
    if not all(head[k]["replans_ok_share"] == 1 and head[k]["replans_rejected_share"] == 0 for k in ks):
        sys.exit("a headline re-plan was refused or failed; reword the pilot block")
    per = {k: head[k]["replans_per_day"] for k in ks}
    pr = {k: head[k]["replans_proven_share"] for k in ks}
    lo, hi = min(per, key=per.get), max(per, key=per.get)
    plo, phi = min(pr, key=pr.get), max(pr, key=pr.get)
    out.append(f"- Re-plans: {per[lo]:.2f} ({UNIT_NAME[lo]}) to {per[hi]:.2f} ({UNIT_NAME[hi]}) a day; every one gave "
               f"a plan (none refused by the rules check, none failed), and {100 * pr[plo]:.1f}% ({UNIT_NAME[plo]}) to "
               f"{100 * pr[phi]:.1f}% ({UNIT_NAME[phi]}) were proven within the node limit.")
    sw = {k: head[k]["split_kwh_t"] for k in ks}
    sep = [k for k in ks if sw[k]["switchback"]["prompts_ci95"][1] < 0]
    wide = [k for k in ks if sw[k]["switchback"]["prompts_ci95"][1] >= 0]
    out.append("- Switchback against the simulator's own split, prompts' part of the kWh/t change at the headline: "
               + "; ".join(f"{UNIT_NAME[k]} {sw[k]['switchback']['prompts']:.1f} [{sw[k]['switchback']['prompts_ci95'][0]:.1f}, "
                           f"{sw[k]['switchback']['prompts_ci95'][1]:.1f}] against {sw[k]['simulator']['prompts']:.1f}"
                           for k in sep)
               + (f"; on {names_list(wide)} the interval reaches zero." if wide else "."))
    refused = []
    for k in ks:
        r0 = 1 - reg["units"][k]["by_guard_wait"]["60"]["level0_plan_and_replan"]["replans_ok_share"]
        r1 = 1 - hreg[k]["replans_ok_share"]
        if r0 > 0 or r1 > 0:
            refused.append(f"{UNIT_NAME[k]} {100 * r0:.1f}% at Level 0 and {100 * r1:.1f}% at Level 1")
    if refused:
        out.append("- In the registered run some re-plans gave no plan and the old plan was kept: "
                   + "; ".join(refused) + ". The defect behind them is described below; on this run none is refused.")
    return out


def mv_results(d: D) -> list[str]:
    """Methodology 12 and Validation 20: the 12-month savings report per unit (web/public/demo/units/<unit>.mv.json)."""
    ks = [k for k in UNIT_ORDER if k in d.f["units"]]
    mv = {k: load(DEMO / "units" / f"{k}.mv.json") for k in ks}
    card = {k: d.v["units"][k]["owner"]["benefit"]["bill_saving_pct"] for k in ks}
    t = {k: mv[k]["total"] for k in ks}
    tr = {k: mv[k]["truth"] for k in ks}
    L = lambda v: f"{v / 1e5:.1f}"
    held = [k for k in ks if t[k]["avoided_rs_low"] <= tr[k]["avoided_rs"] <= t[k]["avoided_rs_high"]]
    lost = [k for k in ks if k not in held]
    conf = {t[k]["confidence"] for k in ks}
    share = {mv[k]["invoice"]["share"] for k in ks}
    if len(conf) != 1 or len(share) != 1:
        sys.exit("the units' reports differ in confidence or share; reword the savings block")
    c, sh = conf.pop(), share.pop()
    row = lambda *x: "| " + " | ".join(x) + " |"
    err = {k: 100 * (t[k]["avoided_rs"] - tr[k]["avoided_rs"]) / tr[k]["avoided_rs"] for k in ks}
    far = max(ks, key=lambda k: abs(err[k]))
    up = max(ks, key=lambda k: err[k])
    kin = lambda k: t[k]["avoided_kwh_low"] <= tr[k]["avoided_kwh"] <= t[k]["avoided_kwh_high"]
    miss = [k for k in ks if not kin(k)]
    zero = [k for k in ks if t[k]["avoided_rs_low"] < 0]
    comp = {k: {x["code"]: x for x in mv[k]["compliance"]} for k in ks}
    if not all(not comp[k]["savings_fraction"]["ok"] for k in ks):
        sys.exit("a unit now passes FEMP's savings-fraction check; reword the savings block")
    cv = [comp[k]["cv_rmse"]["value"] for k in ks]
    nm = max(abs(comp[k]["nmbe"]["value"]) for k in ks)
    fsu = {k: t[k]["fsu_pct"] for k in ks}
    good = [k for k in ks if fsu[k] <= 25]
    maybe = [k for k in ks if 25 < fsu[k] <= 50]
    poor = [k for k in ks if fsu[k] > 50]
    above = [k for k in ks if t[k]["avoided_pct"] > card[k]]
    meth = mv[ks[0]]["method"]
    if any(mv[k]["method"]["reporting_period"] != meth["reporting_period"] for k in ks):
        sys.exit("the units' savings reports cover different months; reword the savings block")
    mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    ym = lambda x: f"{mon[int(x[5:7]) - 1]} {x[:4]}"
    per = lambda r: f"{ym(r[0])} to {ym(r[1])}"
    out = [
        "Report against the owner card, % of the bill: " + ", ".join(
            f"{UNIT_NAME[k].split(' ')[0] if k.startswith(('rajkot', 'agra', 'belagavi')) else UNIT_NAME[k]} "
            f"{t[k]['avoided_pct']:.2f}% against {card[k]:.2f}%" for k in sorted(ks, key=lambda k: k not in above))
        + f". The report reads above the card on {word(len(above))} units and below it on {word(len(ks) - len(above))}.",
        "",
        f"Twelve reporting months, {per(meth['reporting_period'])}, against the baseline {per(meth['baseline_period'])}, "
        "re-planned with each unit's headline demand guard (`web/public/demo/units/<unit>.mv.json`, written by "
        "`demo_data.mv_file`). The true "
        "saving is known here because the bills are simulated: it is the same months, days and disturbances run the "
        "usual way and billed alike (`truth`). L = lakh.",
        "",
        row("Unit", "Avoided, % of baseline bill (point estimate)", f"Avoided Rs ({c:.0%} interval)", "True saving"),
        row(*["---"] * 4),
        *[row(UNIT_NAME[k], f"{t[k]['avoided_pct']:.2f}%",
              f"{L(t[k]['avoided_rs'])} L ({L(t[k]['avoided_rs_low'])} to {L(t[k]['avoided_rs_high'])})",
              f"{L(tr[k]['avoided_rs'])} L") for k in ks],
        "",
        row("Unit", f"Invoice, {sh:.0%} of the lower bound", f"Uncertainty at {c:.0%} (FSU)"), row(*["---"] * 3),
        *[row(UNIT_NAME[k], f"Rs {inr(mv[k]['invoice']['amount_due_rs'])}", f"{fsu[k]:.1f}%") for k in ks],
        "",
        (f"- The true saving lies inside the {c:.0%} interval on all {word(len(ks))} units; " if not lost else
         f"- The true saving lies inside the {c:.0%} interval on {word(len(held))} of {word(len(ks))} units and outside "
         "it on " + "; ".join(f"{UNIT_NAME[k]} (true Rs {L(tr[k]['avoided_rs'])} L, interval {L(t[k]['avoided_rs_low'])} "
                              f"to {L(t[k]['avoided_rs_high'])} L)" for k in lost) + "; ")
        + "the point estimates are "
        f"{min(abs(x) for x in err.values()):.1f} to {abs(err[far]):.1f}% from it ({UNIT_NAME[up]} "
        f"{err[up]:.1f}% above" + (f", {UNIT_NAME[far]} {-err[far]:.1f}% below" if far != up else "") + ").",
        "- Avoided rupees in parts, from timing heats, from a lower monthly peak (the baseline bills had no demand guard) "
        "and from volume and the rest, rounded so they add up to the total (`docs/readme_numbers.py` `split_parts`): "
        + "; ".join(f"{UNIT_NAME[k]} {p[0]:.1f}, {p[1]:.1f} and {p[2]:.1f} L"
                    for k, p in ((k, split_parts(mv[k])) for k in ks)) + ".",
    ]
    o, cu, n = coverage(d), d.cov["units"], len(d.cov["seeds"])
    km = cu["kolhapur_medium"]
    if min(cu, key=lambda k: cu[k]["coverage_rs"]) != "kolhapur_medium" or km["median_bias_rs"] <= 0:
        sys.exit("Kolhapur medium is no longer the weak unit over simulated years, or its baseline no longer reads high; "
                 "reword the coverage lines in mv_results")
    out.append(f"- Over simulated years (`data/mv_coverage.json`, written by `galai mv-coverage`: {n} years a unit, each the "
               "year before Galai and its reporting months run the usual way, so the true saving is zero): the "
               f"{c:.0%} interval holds the true saving in {pct(100 * o['coverage_rs'])} of {o['n']:,} years, "
               + ("within" if o["within_two_se"] else "more than") + f" two standard errors ({100 * o['se']:.1f} points) of "
               f"{c:.0%}; by unit " + ", ".join(f"{UNIT_NAME[k]} {pct(100 * cu[k]['coverage_rs'], 0)}" for k in ks)
               + f". The lower bound, which the invoice rests on, sits above the true saving in "
               f"{round(o['lower_above_truth_rs'] * 100)} of 100 years over the fleet and in "
               f"{round(km['lower_above_truth_rs'] * n)} of {n} on Kolhapur medium.")
    out.append(f"- Kolhapur medium is the weak unit. Its demand charge turns on whether a month has a day when two "
               f"furnaces overlap: {pct(100 * km['low_md_month_share'])} of its reporting months have none (peak below "
               f"{d.cov['low_md']:.0%} of the baseline median). The demand part's spread comes from 12 baseline months "
               "that often hold no such month, so its interval is too narrow, and on a year with no saving its report "
               f"reads Rs {km['median_bias_rs'] / 1e5:.2f} lakh high at the median (the baseline takes the median month's peak). A shop's own bills would show the same.")
    if miss:
        out.append("- The kWh interval misses the truth on " + "; ".join(
            f"{UNIT_NAME[k]}: {t[k]['avoided_kwh']:,.0f} kWh avoided ({t[k]['avoided_kwh_low']:,.0f} to "
            f"{t[k]['avoided_kwh_high']:,.0f}) against {tr[k]['avoided_kwh']:,.0f} true" for k in miss)
            + f". On the other {word(len(ks) - len(miss))} units it holds it. The invoice is on rupees, not kWh.")
    for k in zero:
        out.append(f"- {UNIT_NAME[k].split(' ')[0]}'s interval spans zero (its baseline CV(RMSE) is "
                   f"{comp[k]['cv_rmse']['value']:.2f}%" + (", the fleet's highest" if comp[k]['cv_rmse']['value'] == max(cv) else "")
                   + f", on a saving of {t[k]['avoided_pct']:.1f}%), so its invoice on the lower bound is Rs "
                   f"{inr(mv[k]['invoice']['amount_due_rs'])}; on the point estimate it would be Rs "
                   f"{inr(mv[k]['invoice']['on_point_estimate_rs'])}.")
    out.append(f"- Every unit fails FEMP's savings-fraction check (savings below about 10 to 15% of use), and the "
               f"report says so. CV(RMSE) is {min(cv):.2f} to {max(cv):.2f}% and NMBE within "
               f"{math.ceil(nm * 100) / 100:.2f}% on every unit. Uncertainty at {c:.0%} is within LBNL's 25% \"good\""
               + (f" on {names_list(good)}" if good else " on no unit")
               + (f", 25 to 50% \"possibly acceptable\" on {names_list(maybe)}" if maybe else "")
               + (f", and above 50% on {names_list(poor)}" if poor else "") + ".")
    return out


def scheduling_energy(d: D) -> list[str]:
    """Methodology 14, the plan's energy: what a plan does to kWh per tonne against the usual day, worded by the
    data (adds_energy): a plan that uses more says so and where the extra goes; one that uses none says that."""
    b2, rows = d.row["B2"], [(d.row["I1"], "existing shifts"), (d.row["I2"], "the shift moved")]
    us = d.f["units"]
    fleet = max(abs(us[k]["disturbed_days"]["guard"]["policies"]["replan"]["kwh_t_saving_pct"]["mean"]) for k in us)
    tail = (f"over the fleet's re-planned disturbed days the mean moves by less than {math.ceil(fleet * 10) / 10:.1f}% "
            "(`fleet.json` `units.<unit>.disturbed_days.guard.policies.replan.kwh_t_saving_pct.mean`). The energy cut "
            f"comes from the retrofit package. Hourly CO2 is a sensitivity, never the claim: timing alone "
            f"{co2_span(d.co2h['change_pct']['I1'])} across three public hourly shapes (section 10).")
    adds = [x for x, _ in rows if adds_energy(x)]
    for x in adds:
        extra, held = x["kwh"] - b2["kwh"], x["kwh_holding"] - b2["kwh_holding"]
        if abs(extra - held) > 0.01 * abs(extra):
            sys.exit(f"{x['code']}: the plan's extra energy is no longer all holding; reword Methodology 14")
    src = "`results.json` `msedcl[I1|I2].kwh_t_vs_B2_pct`"
    if len(adds) == len(rows):
        (i1, _), (i2, _) = rows
        return [f"- **Scheduling saves money, not energy.** On the archetype a plan uses {kwh_change(i1):.1f}% more kWh "
                f"per tonne than the usual day with existing shifts and {kwh_change(i2):.1f}% more with the shift moved; "
                f"all of the extra is holding metal on open baths ({src}, `.kwh_holding`); {tail}"]
    po = d.row.get("I1p")            # the same plan without the energy guard, priced on cost alone
    without = (f" Without the energy guard, on cost alone, the plan would cut energy charges per tonne by "
               f"{pct(po['cost_t_vs_B2_pct'])} with kWh per tonne {chg(kwh_change(po))} (`msedcl[I1p]`)." if po else "")
    if not adds:
        return [f"- **Scheduling saves money and adds no energy.** On the archetype a plan uses no more kWh per tonne "
                "than the usual day: " + " and ".join(f"{chg(kwh_change(x))} with {w}" for x, w in rows)
                + f" ({src}). The energy guard lets a plan hold metal or add a cold start only as far as the usual day "
                "does, so scheduling cannot raise energy per tonne; if keeping to it would cost a heat, the plan keeps "
                f"the heat and reports how far over it went.{without} Over the fleet's re-planned disturbed days the "
                + tail.removeprefix("over the fleet's re-planned disturbed days the ")]
    return ["- **Scheduling saves money; energy depends on the shifts.** Against the usual day a plan's kWh per tonne "
            "moves " + " and ".join(f"{chg(kwh_change(x))} with {w}" for x, w in rows)
            + f"; any extra is holding metal on open baths ({src}, `.kwh_holding`); {tail}"]


# ---------------------------------------------------------------- METHODOLOGY 9-11, VALIDATION 4, 16, 19


def proven_plans(d: D) -> list[str]:
    """Validation 4: every optimised scenario plan in results.json is proven, and the largest gap left."""
    rows, proven = scenario_plans(d)
    codes = sorted({r["code"] for r in rows}, key=lambda c: (c.rstrip("cp"), c))
    if proven != len(rows):
        sys.exit("a scenario plan in results.json is no longer proven; reword Validation 4")
    gap = max(r["mip_gap"] or 0 for r in rows) * 100
    return [f"All {len(rows)} optimised scenario plans in `results.json` ({', '.join(codes)} under {word(len(SCHED_TARIFFS))} "
            f"tariffs) are proven; the largest final gap is {gap:.3f}%. Optimality is read from HiGHS's status, because "
            "PuLP labels a time-limit stop \"Optimal\"."]


def cluster_lines(d: D) -> list[str]:
    """Methodology 9: Kolhapur-Sangli scaled up (views.json cluster)."""
    c = d.v["cluster"]
    rs, mw, co2 = c["rs_cr_yr"], c["evening_peak_mw"], c["tco2_yr_flat"]

    def t(v):
        return f"{abs(v):,.0f} t a year {'less' if v >= 0 else 'more'}"
    more = [(k, u["kwh_t_saving"]) for k, u in c["units"].items() if round(u["kwh_t_saving"], 1) < 0]
    why = ("; ".join(f"{UNIT_NAME.get(k, k)}'s plan uses {-v:.1f} kWh per tonne more than its usual day "
                     f"(`cluster.units.{k}.kwh_t_saving`)" for k, v in more))
    return [f"Result: Rs {rs['low']:.1f} to {rs['high']:.1f} crore a year off energy charges (disturbed days, re-planned) and "
            f"{mw['low']:.1f} to {mw['high']:.1f} MW out of the evening peak (`views.json` `cluster.rs_cr_yr`, "
            f"`cluster.evening_peak_mw`). At the flat CO2 factor the range runs from {t(co2['low'])} to {t(co2['high'])} "
            "(`cluster.tco2_yr_flat`)" + (f": {why}." if more and co2["low"] < 0 else ".")]


def grid_lines(d: D) -> list[str]:
    """Methodology 10 and Validation 16: the energy a plan moves, priced at MERC's figures (views.json cluster.grid)."""
    g = d.v["cluster"]["grid"]
    al, mcp = g["rs_cr_yr_by_price_set"]["allowed"], g["rs_cr_yr_by_price_set"]["mcp"]
    ev, rw, bc = g["evening_mwh_yr"], g["reserve_window_mw"], g["basis_check"]

    def h(x):
        return f"{int(x):02d}:{int(round(x % 1 * 60)):02d}"
    sh, win = rw["share_of_usual_pct"], f"{h(rw['start_h'])}-{h(rw['end_h'])}"
    if rw["low"] < 0:   # the low end of the range draws more in the window than the usual day does
        window = (f"in {win}, from {-rw['low']:.1f} MW more to {rw['high']:.1f} MW less than the usual day draws then "
                  f"({-sh['low']:.0f}% more to {sh['high']:.0f}% less)")
    else:
        window = (f"{rw['low']:.1f} to {rw['high']:.1f} MW out of {win}, {sh['low']:.0f}% to {sh['high']:.0f}% of what "
                  "the usual day draws then")
    return [f"**Result** (`views.json` `cluster.grid`): at MERC's allowed rates, the headline, Rs {al['low']:.1f} to "
            f"{al['high']:.1f} crore a year (`rs_cr_yr_by_price_set.allowed`); at exchange prices, the sensitivity, Rs "
            f"{mcp['low']:.1f} to {mcp['high']:.1f} crore (`.mcp`); {ev['low']:,.0f} to {ev['high']:,.0f} MWh a year moved "
            f"out of {h(ev['start_h'])}-{h(ev['end_h'])} (`evening_mwh_yr`); {window} (`reserve_window_mw`). Basis check "
            "(`basis_check`): the disturbed days keep "
            + " and ".join(f"{b['ratio']:.0%} ({UNIT_NAME.get(k, k)})" for k, b in bc.items())
            + " of the typical day's saving per tonne."]


def solar_split(d: D) -> list[str]:
    """Methodology 11 and Validation 19: rooftop PV alone and Galai on top (results.json solar.msedcl)."""
    s = d.r["solar"]["msedcl"]
    kwp = s["recommended_kwp"]["btm_zero_export"]
    z, n = _solar_row(s, kwp), _solar_row(s, kwp, "net_metering")
    u = s["base"]["usual"]
    mid = sorted({x["kwp"] for x in s["rows"] if x["kwp"] > kwp})[0]
    m = _solar_row(s, mid)
    same = all(abs(m["pv_aware"][k] - m["pv_blind"][k]) < 1e-6 for k in ("grid_mwh", "curtailed_mwh"))
    sun = [(x["kwp"], x["attribution_lakh"]["galai_melts_into_sun"]) for x in sorted(s["rows"], key=lambda x: x["kwp"])
           if x["arrangement"] == "btm_zero_export" and x["kwp"] > mid]
    if not s["plans_proven"]:
        sys.exit("a solar plan is no longer proven; reword Methodology 11 and Validation 19")
    za, ma = z["attribution_lakh"], m["attribution_lakh"]
    return [
        f"**Result** (Kolhapur archetype, MSEDCL; `results.json` `solar.msedcl.rows[]`). The roof holds {kwp:,} kWp. "
        f"Rooftop PV alone, zero export: Rs {za['rooftop_pv']:.1f} lakh a year, payback {z['invest']['payback_yr']:.2f} years, "
        f"NPV Rs {z['invest']['npv_lakh']:.1f} lakh; grid kWh/t {z['pv_usual']['grid_kwh_t']:,.0f} and tCO2/t "
        f"{z['pv_usual']['tco2_t']:.3f} against the usual day's {u['kwh_t']:,.1f} and {u['tco2_t']:.3f}. Net metering: Rs "
        f"{n['attribution_lakh']['rooftop_pv']:.1f} lakh a year after Rs {n['pv_usual']['gsc_rs'] / 1e5:.1f} lakh of grid "
        f"support charge, payback {n['invest']['payback_yr']:.2f} years. Galai on top: Rs {za['galai_scheduling']:.1f} lakh of "
        f"scheduling and Rs {za['galai_melts_into_sun']:.1f} lakh of melting into the sun "
        "(`attribution_lakh.galai_melts_into_sun`). Every plan behind these figures is proven (`plans_proven`).",
        "",
        f"At {mid:,} kWp the same split is Rs {ma['galai_scheduling']:.1f} lakh and Rs {ma['galai_melts_into_sun']:.1f} lakh."
        + (f" The reason: up to {mid:,} kWp the plan made with PV is the plan made without it (the same import and the same "
           "curtailed energy: `pv_aware` equals `pv_blind`). Under MSEDCL the solar hours (zone C) are already the cheapest, "
           "so the plan made without PV already melts there, and no heat can be moved to use more of the sun at a gain."
           if same else "")
        + (" Melting into the sun starts to count only past that size: "
           + ", ".join(f"Rs {v:.2f} lakh at {k:,} kWp" for k, v in sun) + " (zero export)." if sun else ""),
    ]


def heading_claims(d: D) -> None:
    """Stop the build if the data no longer supports a heading that states a finding (the headings are typed)."""
    us = d.f["units"]
    bill = {k: us[k]["benefit"]["bill_saving_pct"] for k in us}
    replan = {k: us[k]["disturbed_days"][us[k]["headline_guard"]]["policies"]["replan"]["energy_rs_t_saving_pct"]["mean"]
              for k in us}
    if min(bill.values()) <= 0:
        sys.exit("RESULTS heading 'The plan lowers the bill on every unit, and the pilot agrees': a unit's bill no "
                 f"longer falls ({bill}); reword it")
    if min(replan.values()) <= 0:
        sys.exit("METHODOLOGY 7 heading 'The saving holds on bad days and in a simulated pilot': a unit's re-planned "
                 f"saving is no longer above zero ({replan}); reword it")
    if d.pilot:
        down, clear, n = d.pilot_counts()
        if down != n or clear != n:
            sys.exit("the RESULTS and METHODOLOGY 7 headings say the pilot agrees, but its saving no longer falls clear of "
                     "zero on every unit; reword them")


# ---------------------------------------------------------------- PRODUCT.md, the current claims
def _clock(slot: int) -> str:
    return f"{slot // 4:02d}:{slot % 4 * 15:02d}"


def product_result(d: D) -> list[str]:
    """PRODUCT 7.1, the current figures that close the result paragraph (results.json msedcl, utilisation_power)."""
    b2, i1, i2, i3 = (d.row[c] for c in ("B2", "I1", "I2", "I3"))
    po = d.row.get("I1p")                     # cost only, beside the guarded plan; absent before the energy guard
    if b2["kwh_holding"] > 1e-6:
        sys.exit("the usual day now holds metal; reword PRODUCT 7.1's result")
    hold = (f"the plans hold metal for {i1['hold_slots']} and {i2['hold_slots']} slots"
            if i1["hold_slots"] or i2["hold_slots"] else "neither plan holds metal")
    if adds_energy(i1) or adds_energy(i2):
        kwh = f"kWh/t {chg(kwh_change(i1))} and {chg(kwh_change(i2))} against the usual day ({hold})"
    else:
        kwh = (f"kWh/t no higher than the usual day ({chg(kwh_change(i1))} and {chg(kwh_change(i2))}; {hold}, as the "
               "energy guard of 7.3 allows)")
    util = sorted((u for u in d.r["utilisation_power"] if u["feasible"]), key=lambda u: u["util_pct"])
    return [
        f"Current figures (`results.json` `msedcl`), with holding without a lid costed with the open bath's radiation "
        f"({d.r['shop']['hold_kw']:.1f} kW, 7.3): scheduling saves {pct(i1['cost_t_vs_B2_pct'])} of energy cost "
        f"(Rs {i1['net_saving_lakh_vs_B2']:.1f} lakh/yr) with existing shifts and {pct(i2['cost_t_vs_B2_pct'])} (Rs "
        f"{i2['net_saving_lakh_vs_B2']:.1f} lakh/yr) with the shift one hour earlier, {kwh}"
        + (f"; on cost alone, without the energy guard (`I1p`), existing shifts would save {pct(po['cost_t_vs_B2_pct'])} (Rs "
           f"{po['net_saving_lakh_vs_B2']:.1f} lakh/yr) at kWh/t {chg(kwh_change(po))}" if po else "")
        + f". The retrofit package cuts kWh/t by {pct(i3['kwh_t_vs_B2_pct'])} at a {i3['payback_yr']:.1f}-year payback; "
        "B2 holds no metal. Across furnace sizes (`results.json` `utilisation_power`, existing shifts), saving at "
        "melt-capacity utilisation: " + ", ".join(f"{pct(u['I1_cost_pct'])} at {u['util_pct']:.0f}%" for u in util) + ".",
    ]


def product_story(d: D) -> list[str]:
    """PRODUCT 7.1, "How we tell it" (results.json msedcl)."""
    r1, i1, i2, i3 = (d.row[c] for c in ("R1", "I1", "I2", "I3"))
    first = min(s for _f, s in r1["starts"])
    if sum(1 for _f, s in r1["starts"] if s == first) < 2:
        sys.exit("the naive rule no longer starts both furnaces together; reword PRODUCT's How we tell it")
    return [
        f"**How we tell it:** the scheduler cuts energy cost by {pct(i1['cost_t_vs_B2_pct'])} with today's shifts and "
        f"{pct(i2['cost_t_vs_B2_pct'])} with the shift an hour earlier, with no capital"
        + ("" if adds_energy(i1) or adds_energy(i2) else " and no extra energy per tonne")
        + f"; the retrofit plan cuts energy per tonne by about {i3['kwh_t_vs_B2_pct']:.0f}%; Galai measures both from "
        f"the bill. Show the naive rule next to Galai: \"melt from {_clock(first)}\" saves "
        f"{pct(r1['cost_t_vs_B2_pct'])} on energy but runs both furnaces together and lifts billed demand to "
        f"{r1['billing_demand_kva']:,.0f} kVA, netting Rs {r1['net_saving_lakh_vs_B2']:.1f} lakh/yr against Galai's "
        f"Rs {i1['net_saving_lakh_vs_B2']:.1f} lakh, and it ignores the moulding line, so the shop could not run it. "
f"Hourly CO2 is a sensitivity, never the claim: timing alone {co2_span(d.co2h['change_pct']['I1'])} across "
        "three public hourly shapes (`data/co2_hourly.json`); the claim uses the CEA flat factor. It is also not unique: "
        "several plans tie on "
        "cost and kWh, and their hourly CO2 differs by up to 0.5 points (row 3 measured 2.8% and 2.4% for two "
        "equal-cost I1 plans against the old baseline). The decisive uncertainty is moulding-line flexibility under a "
        "1 h mould wait: ask the Challenge 4 expert at the webinar.",
    ]


def _solar_row(s: dict, kwp: int, arr: str = "btm_zero_export") -> dict:
    return next(x for x in s["rows"] if x["kwp"] == kwp and x["arrangement"] == arr)


def product_solar(d: D) -> list[str]:
    """PRODUCT 7.8, rooftop solar on the archetype: the result line, the table and how to read it (results.json solar)."""
    s = d.r["solar"]["msedcl"]
    kwp = s["recommended_kwp"]["btm_zero_export"]
    if s["recommended_kwp"]["net_metering"] != kwp or not s["plans_proven"]:
        sys.exit("the two arrangements' recommended sizes differ, or a solar plan is not proven; reword PRODUCT 7.8")
    u, z, n = s["base"]["usual"], _solar_row(s, kwp), _solar_row(s, kwp, "net_metering")
    big = max(x["kwp"] for x in s["rows"])
    zb, nb = _solar_row(s, big), _solar_row(s, big, "net_metering")
    mid = sorted({x["kwp"] for x in s["rows"] if x["kwp"] > kwp})[0]
    sun = [(x["kwp"], x["attribution_lakh"]["galai_melts_into_sun"]) for x in sorted(s["rows"], key=lambda x: x["kwp"])
           if x["arrangement"] == "btm_zero_export" and round(x["attribution_lakh"]["galai_melts_into_sun"], 1) > 0]
    a = z["attribution_lakh"]

    def line(label, x, extra=""):
        at, inv, pu = x["attribution_lakh"], x["invest"], x["pv_usual"]
        return (f"| {label} | Rs {at['rooftop_pv']:.1f} L/yr{extra} | {inv['payback_yr']:.2f} yr | Rs {inv['npv_lakh']:.1f} L "
                f"| {pu['grid_kwh_t']:,.0f} | {pu['tco2_t']:.3f} | Rs {at['galai_scheduling']:.1f} L + "
                f"{at['galai_melts_into_sun']:.1f} L |")
    out = [
        "**Results (results.json `solar`; the archetype, a year of twelve proven monthly plans per case).** Kolhapur, "
        f"MSEDCL HT-I(A): the usual day costs Rs {u['annual_rs'] / 1e5:.1f} L a year at {u['kwh_t']:,.0f} kWh/t and "
        f"{u['tco2_t']:.3f} tCO2/t; Galai's plan alone saves Rs {a['galai_without_pv']:.1f} L. The roof holds "
        f"{s['roof']['kwp']:,.0f} kWp ({s['roof']['m2']:,.0f} m2).",
        "",
        f"| {kwp:,} kWp, Kolhapur | Rooftop PV alone (ECM) | Payback | NPV, 25 yr | Grid kWh/t | tCO2/t | Galai on top: "
        "scheduling + melting into the sun |",
        "|---|---|---|---|---|---|---|",
        line("Zero export", z),
        line("Net metering", n, f" (after Rs {n['pv_usual']['gsc_rs'] / 1e5:.1f} L GSC)"),
        "",
        "How to read it:",
        f"- Total kWh/t stays {u['kwh_t']:,.0f} (Challenge 4's SEC); grid kWh/t and CO2 fall by the solar used on site. "
        f"Under zero export {z['pv_usual']['curtailed_mwh']:.0f} of {z['pv_usual']['pv_mwh']:.0f} MWh a year are "
        f"curtailed ({z['pv_aware']['curtailed_mwh']:.0f} under Galai's plan), mostly on days off, when the plant draws "
        "only standby.",
        (f"- Under MSEDCL, Galai gains nothing from melting into its own sun: the solar hours (zone C) are already the "
         f"cheapest, so the plan made without PV already melts there. The {a['galai_scheduling']:.1f} L is about the "
         f"scheduling saving without PV ({a['galai_without_pv']:.1f} L)."
         if round(a["galai_melts_into_sun"], 1) == 0 else
         f"- Under MSEDCL, melting into its own sun adds Rs {a['galai_melts_into_sun']:.1f} L to Galai's "
         f"{a['galai_scheduling']:.1f} L of scheduling at {kwp:,} kWp (without PV: {a['galai_without_pv']:.1f} L)."),
        f"- Bigger systems pay more in total ({big:,} kWp, the largest size run: NPV Rs {zb['invest']['npv_lakh']:.1f} L "
        f"zero export, Rs {nb['invest']['npv_lakh']:.1f} L net metering) but do not fit on the roof; the open-access "
        "route is named instead. "
        + ("As PV grows past the midday load, melting into the sun starts to count under zero export: "
           + ", ".join(f"Rs {v:.1f} L at {k:,} kWp" for k, v in sun) + ". " if sun else
           "Melting into the sun counts for nothing under zero export at any size run. ")
        + f"At {mid:,} kWp grid kWh/t is {_solar_row(s, mid)['pv_usual']['grid_kwh_t']:,.0f} and tCO2/t "
        f"{_solar_row(s, mid)['pv_usual']['tco2_t']:.3f}.",
    ]
    return out


TARIFF_SITE = [("gerc", "GERC"), ("kerc", "KERC"), ("tnerc", "TNERC"), ("uppcl", "UPPCL")]


def product_solar_tariffs(d: D) -> list[str]:
    """PRODUCT 7.8, rooftop solar under the other four tariffs (results.json solar.other_tariffs)."""
    o = d.r["solar"]["other_tariffs"]
    kwp = d.r["solar"]["msedcl"]["recommended_kwp"]["btm_zero_export"]
    at = {k: _solar_row(o[k], kwp) for k, _ in TARIFF_SITE}
    top = max(x["kwp"] for x in o["gerc"]["rows"])
    big = {k: _solar_row(o[k], top)["attribution_lakh"]["galai_melts_into_sun"] for k, _ in TARIFF_SITE}
    lab = dict(TARIFF_SITE)
    slow = max(at, key=lambda k: at[k]["invest"]["payback_yr"])
    each = []
    for i, (k, L) in enumerate(TARIFF_SITE):
        x = at[k]
        site = o[k]["site"].capitalize()
        if i == 0:
            each.append(f"{L} {site} Rs {x['attribution_lakh']['rooftop_pv']:.1f} L/yr, payback "
                        f"{x['invest']['payback_yr']:.1f} yr" + (f" (cheap {L} energy)" if k == slow else ""))
        else:
            each.append(f"{L} {site} {x['attribution_lakh']['rooftop_pv']:.1f} L, {x['invest']['payback_yr']:.1f} yr"
                        + (f" (cheap {L} energy)" if k == slow else ""))
    neg = [(lab[k], x["attribution_lakh"]["galai_melts_into_sun"]) for k, x in at.items()
           if round(x["attribution_lakh"]["galai_melts_into_sun"], 2) < 0]
    order = sorted(big, key=lambda k: -big[k])
    roofmax = max(x["attribution_lakh"]["galai_melts_into_sun"] for x in at.values())
    return [
        f"- Other tariffs, {kwp:,} kWp, zero export (each at its own site's yield): " + "; ".join(each) + ". "
        f"Melting into the sun is worth at most Rs {roofmax:.2f} L at roof size; at {top:,} kWp it is worth "
        + ", ".join(f"{'Rs ' if j == 0 else ''}{big[k]:.1f} L ({lab[k]})" for j, k in enumerate(order[:-1]))
        + f" and {big[order[-1]]:.1f} L ({lab[order[-1]]}). "
        + (f"It can be slightly negative ({' and '.join(n for n, _ in neg)} at {kwp:,} kWp, Rs "
           + " and ".join(f"{v:.2f}" for _, v in neg) + " L): plans are made on the cloudy p10 day and priced on the "
           "mean day, so a heat kept out of an uncertain sun costs a little on an average day. " if neg else "")
        + f"Galai's increment at {kwp:,} kWp: "
        + ", ".join(f"{L} {at[k]['attribution_lakh']['galai_increment']:.1f} L" for k, L in TARIFF_SITE) + ".",
    ]


def product_grid(d: D) -> list[str]:
    """PRODUCT 7.12: the cluster's value to the grid, as Methodology 10 writes it, and the foundries' saving for scale."""
    c = d.v["cluster"]["rs_cr_yr"]
    return grid_lines(d) + ["", f"For scale, the foundries' energy-line saving on the same cluster is Rs {c['low']:.1f} to "
                                f"{c['high']:.1f} crore a year (disturbed days, re-planned; `cluster.rs_cr_yr`)."]


def short_s(v: float) -> str:
    """Seconds, short: two decimals under 0.1 s, one above (0.052 -> "0.05", 0.371 -> "0.4")."""
    return f"{v:.2f}" if v < 0.1 else f"{v:.1f}"


def product_node_limit(d: D) -> list[str]:
    """PRODUCT 7.3: offline runs stop on a node count; the re-plan medians print from `fleet_timing.json`."""
    med = [g["replan"]["replan_wall_s"]["p50"] for u in d.timing["units"].values() for g in u["disturbed_days"].values()]
    return [
        "- **Reproducible offline runs.** `plan_day`/`replan(node_limit=)`, `run_day`/`disturbed_days(replan_node_limit=)`, "
        "`fleet.build` and `galai fleet --replan-node-limit`: HiGHS stops after a number of branch-and-bound nodes, not at "
        "a time limit, so a run gives the same plans on any machine load (PuLP's HiGHS status table has no entry for that "
        "stop; `milp._HiGHS` reports it as an iteration-limit stop). "
        f"`galai fleet` uses {d.f['replan_node_limit']:,} nodes per re-plan (median {short_s(min(med))} to {short_s(max(med))} s "
        "per unit and guard setting, `fleet_timing.json`; 500 and 2,000 nodes prove no more) and "
        f"{d.f['standing_node_limit']:,} per standing plan. Wall-clock times leave `fleet.json` for `fleet_timing.json`; "
        "two full runs give byte-identical `fleet.json` (7.7). The live API keeps its 3 s wall-clock budget."]


PRODUCT_BLOCKS = {"product-result": product_result, "product-story": product_story, "product-solar": product_solar,
                  "product-solar-tariffs": product_solar_tariffs, "product-grid": product_grid,
                  "product-node-limit": product_node_limit}

METHOD_BLOCKS = {"pipeline": pipeline, "pilot-results": pilot_results, "mv-results": mv_results, "live-solver": live_solver, "bill-reader": bill_reader_lines,
                 "voice": voice_lines, "floor-slack": floor_slack_lines,
                 "scheduling-energy": scheduling_energy, "energy-guard": energy_guard_lines,
                 "cluster": cluster_lines, "grid-value": grid_lines, "solar-split": solar_split,
                 "co2-hourly": co2_hourly_lines, "mould-stop": mould_stop_lines, "cold-gap": cold_gap_lines}
VALIDATION_BLOCKS = {"fleet-days": fleet_days, "pilot-results": pilot_results, "mv-results": mv_results,
                     "retrofit": retrofit_lines, "live-solver": live_solver, "bill-reader": bill_reader_lines, "voice": voice_lines,
                     "floor-slack": floor_slack_lines, "energy-guard-check": energy_guard_check,
                     "proven-plans": proven_plans, "grid-value": grid_lines, "solar-split": solar_split}

BLOCKS = {"top": top, "rubric": rubric, "how": how, "problem": problem, "live": live, "evidence": evidence,
          "changed": changed}
TARGETS = {ROOT / "README.md": BLOCKS,
           ROOT / "docs" / "RESULTS.md": {"results-brief": results_brief, "results": results, "who-pays": who_pays_lines,
                                            "beyond": beyond},
           ROOT / "docs" / "RUBRIC.md": {"rubric-map": rubric_doc},
           ROOT / "docs" / "METHODOLOGY.md": METHOD_BLOCKS,
           ROOT / "docs" / "VALIDATION.md": VALIDATION_BLOCKS,
           ROOT / "docs" / "PRODUCT.md": PRODUCT_BLOCKS}


def main() -> None:
    d = D()
    heading_claims(d)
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
    pj = json.dumps(pictures(d), indent=1, ensure_ascii=False) + "\n"
    if check:
        if not PICTURES.exists() or PICTURES.read_text() != pj:
            sys.exit("docs/img/pictures.json is out of date: run docs/readme_numbers.py --write, then docs/readme_images.py")
        print("docs/img/pictures.json matches the data files")
    elif write:
        PICTURES.parent.mkdir(exist_ok=True)
        PICTURES.write_text(pj)
        print("docs/img/pictures.json written; redraw with docs/readme_images.py")
    if printed:
        print("\n\n".join(printed))


if __name__ == "__main__":
    main()

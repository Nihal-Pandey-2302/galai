import math
"""docs/readme_numbers.py words the plan's energy from the data: a plan that uses more kWh per tonne than the usual
day says so, and one that uses none (an energy guard on) says it adds none. The guard-on and price-only paths are
tested on patched data in memory; no data file is read for writing or changed."""

import copy
import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("readme_numbers", ROOT / "docs" / "readme_numbers.py")
rn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rn)

ADDS, NONE = "moves cost, not energy", "adds no energy per tonne"


@pytest.fixture(scope="module")
def data():
    return rn.D()


def patched(d, **kwh_cut):
    """A copy of the data with scenarios' kWh per tonne set against B2 (a cut, as results.json keeps it); the
    holding energy follows, so a plan's extra stays all holding."""
    e = copy.copy(d)
    e.r = copy.deepcopy(d.r)
    e.row = {x["code"]: x for x in e.r["msedcl"]}
    b2 = e.row["B2"]
    for code, cut in kwh_cut.items():
        x = e.row[code]
        x["kwh_t_vs_B2_pct"] = cut
        x["kwh_t"] = b2["kwh_t"] * (1 - cut / 100)
        extra = (x["kwh_t"] - b2["kwh_t"]) * e.r["shop"]["good_t_day"]
        x["kwh"], x["kwh_holding"] = b2["kwh"] + extra, b2["kwh_holding"] + max(extra, 0)
    return e


def text(lines):
    return "\n".join(lines)


def impact(d):
    return next(c for c in rn.cards(d) if c["key"] == "impact")["sentence"]


def test_todays_data_keeps_todays_wording(data):
    assert rn.adds_energy(data.row["I1"]) == (round(-data.row["I1"]["kwh_t_vs_B2_pct"], 1) > 0)
    if rn.adds_energy(data.row["I1"]):
        assert ADDS in text(rn.rubric_doc(data)) and NONE not in text(rn.rubric_doc(data))
        assert impact(data).endswith("same shifts, no new equipment.")
        assert "not energy" in text(rn.scheduling_energy(data))


def test_guard_on_says_the_plan_adds_no_energy(data):
    e = patched(data, I1=0.0, I2=0.0)
    rub = text(rn.rubric_doc(e))
    assert NONE in rub and ADDS not in rub
    assert impact(e).endswith("no extra energy per tonne.")
    assert "no extra energy per tonne" in rn.pictures(e)["judges"]["alt"]
    m = text(rn.scheduling_energy(e))
    assert "adds no energy" in m and "holding metal" not in m and "0% with existing shifts" in m


def test_a_tiny_cut_or_rise_reads_as_the_tables_print_it(data):
    assert not rn.adds_energy({"kwh_t_vs_B2_pct": -0.04})     # +0.04% prints as 0%
    assert rn.adds_energy({"kwh_t_vs_B2_pct": -0.06})         # prints as +0.1%
    assert not rn.adds_energy({"kwh_t_vs_B2_pct": 0.3})       # a plan that saves energy adds none


def test_mixed_shifts_say_which(data):
    m = text(rn.scheduling_energy(patched(data, I1=0.0, I2=-1.0)))
    assert "depends on the shifts" in m and "+1.0% with the shift moved" in m


def test_extra_energy_that_is_not_holding_stops_the_build(data):
    e = patched(data, I1=-0.6, I2=-1.0)
    e.row["I1"]["kwh_holding"] = e.row["B2"]["kwh_holding"]
    with pytest.raises(SystemExit):
        rn.scheduling_energy(e)


def test_price_only_row_only_when_the_data_has_it(data):
    label = "cost only (no energy guard)"
    if "I1p" not in data.row:
        assert label not in text(rn.results(data))
    e = patched(data)
    if "I1p" not in e.row:
        po = copy.deepcopy(e.row["I1"])
        po["code"] = "I1p"
        e.r["msedcl"].append(po)
        e.row["I1p"] = po
    out = text(rn.results(e))
    assert out.count(label) == 2     # the scenario table and the CO2 table
    g = patched(e, I1=0.0, I2=0.0)
    g.row["I1p"] = e.row["I1p"]
    assert "Without the energy guard, on cost alone" in text(rn.scheduling_energy(g))


def test_install_costs_add_up_and_pay_back(data):
    """docs/install_costs.json: each end's lines add up to its total, every priced line names its source or says
    ASSUMPTION, and the live meter's payback is the high cost over the plan-alone saving the shop keeps."""
    ic = data.install
    for end in ("low", "high"):
        assert sum(x[f"{end}_rs"] for x in ic["lines"]) == ic[f"{end}_rs"]
        for x in ic["lines"]:
            assert x[f"{end}_rs"] == 0 or x["sources"] or x[end].startswith("ASSUMPTION"), x["line"]
    lm = rn.live_meter(data)
    for k, months, share in lm["pb"]:
        keep = data.v["units"][k]["audit"]["scheduler"]["saving_lakh_yr"] * 1e5 * (1 - share) / 12
        assert months == pytest.approx(ic["high_rs"] / keep)
        assert data.unit_mv(k)["total"]["avoided_rs_low"] > 0
    assert all(data.unit_mv(k)["total"]["avoided_rs_low"] <= 0 for k in lm["none"])
    assert lm["within"](0.3) == "within 2 weeks" and lm["within"](1.02) == "within 2 months"
    card = next(c for c in rn.cards(data) if c["key"] == "feasibility")
    assert card["figure"] == "Rs 0" and f"on {len(lm['pb'])} of 5 units" in card["sentence"]
    assert len(f"{card['unit']} {card['sentence']}".split()) <= 22


def test_fee_and_payback_bases_are_said_in_one_place(data):
    row = next(r for r in rn.rubric_rows(data)["feasibility"] if "pays back" in r["claim"])["claim"]
    km = data.v["units"]["kolhapur_medium"]["audit"]["scheduler"]["saving_lakh_yr"]
    low = data.unit_mv("kolhapur_medium")["total"]["avoided_rs_low"] / 1e5
    assert "Counting only the daily plan's saving, after a 20% share of it" in row
    assert f"low end the bills show (Rs {low:.1f} lakh)" in row and f"(Rs {km:.1f} lakh a year on Kolhapur medium)" in row
    assert "no demand guard" in row


def test_a_broken_install_total_stops_the_build(data):
    e = copy.copy(data)
    e.install = copy.deepcopy(data.install)
    e.install["high_rs"] += 1
    with pytest.raises(SystemExit):
        rn.live_meter(e)


def test_no_weights_on_the_cards_or_the_rubric(data):
    assert all("points" not in c for c in rn.cards(data))
    assert "points)" not in text(rn.rubric_doc(data)) and "-points" not in text(rn.rubric(data))


def test_mv_split_adds_up_and_is_quoted_with_the_figure(data):
    sp = rn.mv_split(data.mv)
    assert sp["timing_rs"] + sp["demand_rs"] + sp["volume_rs"] == pytest.approx(sp["total_rs"], abs=1)
    ev = text(rn.evidence(data))
    assert f"Rs {data.mv['total']['avoided_rs_low'] / 1e5:.1f} to {data.mv['total']['avoided_rs_high'] / 1e5:.1f} lakh" in ev
    assert "lower monthly peak" in ev and "from the demand alert" not in ev
    rub = text(rn.rubric_doc(data))
    assert f"Rs {sp['total_rs'] / 1e5:.1f} lakh avoided" in rub and "lakh from timing heats" in rub and "from a lower monthly peak" in rub
    # the parts as printed add up to the total as printed
    words = rn.split_words(data.mv)
    nums = [float(x) for x in re.findall(r"Rs (-?[0-9.]+) lakh", words)]
    if len(nums) == 3 and "less Rs" in words:
        nums[2] = -nums[2]
    assert sum(nums) == pytest.approx(round(sp["total_rs"] / 1e5, 1), abs=1e-9)
    timing, demand, volume, total = rn.split_parts(data.mv)
    assert timing + demand + volume == pytest.approx(total, abs=1e-9) and total == round(sp["total_rs"] / 1e5, 1)
    assert nums[:2] == [timing, demand]
    # the per-unit bullet in Methodology 12 and Validation 20 prints the same parts as the README
    assert f"Kolhapur medium {timing:.1f}, {demand:.1f} and {volume:.1f} L" in text(rn.mv_results(data))
    e = copy.copy(data)
    e.mv = copy.deepcopy(data.mv)
    e.mv["total"]["avoided_rs"] += 1e5
    with pytest.raises(SystemExit):
        rn.mv_split(e.mv)


def test_what_changed_follows_the_energy_guard(data):
    out = text(rn.changed(data))
    v1 = next(x for x in data.r["v1_fixture"] if x["code"] == "I1")["cost_t_vs_B2_pct"]
    assert rn.PHASE1_CLAIM in out and rn.pct(v1) in out
    if "I1p" not in data.row:
        assert "energy guard" not in out
    e = patched(data)
    po = copy.deepcopy(e.row["I1"])
    po["code"] = "I1p"
    e.row["I1p"] = po
    e.row["I1"] = dict(e.row["I1"], cost_t_vs_B2_pct=3.16)
    out = text(rn.changed(e))
    assert f"brought it to {rn.pct(po['cost_t_vs_B2_pct'])}" in out and "takes it to 3.2%" in out


def test_one_proven_count_on_the_card_the_rubric_and_validation_4(data):
    rows, proven = rn.scenario_plans(data)
    figure = f"{proven} of {len(rows)}"
    card = next(c for c in rn.cards(data) if c["key"] == "architecture")
    assert card["figure"] == figure
    assert f"{figure} scenario plans proven optimal" in text(rn.rubric_doc(data))
    assert f"All {len(rows)} optimised scenario plans" in text(rn.proven_plans(data)) and proven == len(rows)
    if "I1p" in data.row:
        assert "with and without the energy guard" in text(rn.rubric_doc(data))


def test_hero_screenshots_show_the_figures_the_data_gives(data):
    """The README's hero pictures are screenshots, so they cannot be redrawn from the data. The shot script records each
    picture's source commit and the rupee figures on its tiles (docs/screenshots/shots.json); this fails when the demo
    data has moved on and the pictures have not. Retake them with `cd web && npm run shots`."""
    import json
    shots = json.loads((ROOT / "docs" / "screenshots" / "shots.json").read_text())
    plan = json.loads((ROOT / "web" / "public" / "demo" / "units" / "kolhapur_medium.json").read_text())["tomorrow"]["plan"]
    want = {f"Rs {rn.inr(plan['vs_usual']['saving_rs'])}", f"Rs {rn.inr(plan['numbers']['total_rs'])}"}
    for name in ("readme_hero", "readme_hero.phone"):
        assert not shots[name]["uncommitted"], f"{name} was shot from uncommitted code or data"
        missing = want - set(shots[name]["figures"])
        assert not missing, f"{name} (shot at {shots[name]['commit']}) lacks {missing}; retake it"
    assert f"Rs {rn.inr(plan['vs_usual']['saving_rs'])} cheaper" in rn.hero_caption(data)   # the caption under them


def test_readme_shows_the_cluster_scale_from_views_and_never_a_negative_range(data):
    c = data.v["cluster"]
    line = rn.cluster_bullet(data)
    assert f"Rs {c['rs_cr_yr']['low']:.1f} to {c['rs_cr_yr']['high']:.1f} crore" in line
    assert f"{c['evening_peak_mw']['low']:.1f} to {c['evening_peak_mw']['high']:.1f} MW moved out of the evening peak" in line
    assert line in text(rn.evidence(data))
    e = copy.copy(data)
    e.v = copy.deepcopy(data.v)
    e.v["cluster"]["evening_peak_mw"]["low"] = -7.4
    with pytest.raises(SystemExit):
        rn.cluster_bullet(e)


def test_audit_checks_are_feasibility_checks_not_impact(data):
    rows = rn.rubric_rows(data)
    assert not any("contract demand" in r["claim"] or "power factor" in r["claim"] for r in rows["impact"])
    claim = rn.auditor_checks(data)["claim"]
    assert claim in [r["claim"] for r in rows["feasibility"]]
    cd = data.v["units"]["kolhapur_medium"]["audit"]["contract_demand"]
    assert ("costs Rs" in claim) == (cd["saving_rs_year"] < 0) and "not a measured gain" in claim


def test_contract_demand_revision_is_said_only_as_the_data_has_it(data):
    cd = data.v["units"]["kolhapur_medium"]["audit"]["contract_demand"]
    claim = rn.auditor_checks(data)["claim"]
    assert rn.revision_words(cd) in claim and "months_over" not in claim

    def with_revision(**r):
        c = copy.deepcopy(cd)
        c["current"]["revision"] = dict(c["current"]["revision"] or {}, worst_year="FY2025-26", trigger_overruns=3, **r)
        return rn.revision_words(c)
    hit = with_revision(worst_overruns=3, triggered=True, one_more_triggers=False)
    assert hit == ", after 3 overruns in FY2025-26, enough for the utility to revise it anyway"
    short = with_revision(worst_overruns=2, triggered=False, one_more_triggers=True)
    assert short == ", after 2 overruns in FY2025-26, one short of the 3 that let the utility revise it to the year's highest"
    assert with_revision(worst_overruns=1, triggered=False, one_more_triggers=False) == ""
    assert "revise it anyway" not in claim or cd["current"]["revision"]["triggered"]


def test_bill_measured_saving_is_reconciled_with_the_planned_day_wherever_both_appear(data):
    ev = text(rn.evidence(data))
    assert "larger than the headline because it also counts a lower monthly peak against a year with no demand guard" in ev
    assert "docs/RUBRIC.md#impact-and-measurability" in ev     # the full reconciliation is one click away
    assert rn.mv_vs_plan(data) in text(rn.rubric_doc(data))
    assert "not of the point estimate" in text(rn.rubric_doc(data))


def test_bills_check_is_judged_on_coverage_over_simulated_years_and_says_this_years_miss(data, monkeypatch):
    ev = text(rn.evidence(data))
    cov, km = rn.coverage(data), data.cov["units"]["kolhapur_medium"]
    assert f"Over {cov['n']:,} simulated years such intervals hold the true saving {rn.pct(100 * cov['coverage_rs'])}" in ev
    assert f"({rn.pct(100 * km['coverage_rs'])} on Kolhapur medium, whose demand charge is lumpy)" in ev
    assert f"lakh, falls {rn.truth_side(data.mv)}." in ev        # this year's truth, inside or not, said plainly
    bad = copy.deepcopy(data.cov)
    bad["overall"]["within_two_se"] = False
    monkeypatch.setattr(data, "cov", bad)
    monkeypatch.setattr(rn, "coverage", lambda d: d.cov["overall"])
    with pytest.raises(SystemExit):
        rn.evidence(data)


def test_sustainability_leads_with_what_galai_does_and_credits_the_equipment(data):
    card = next(c for c in rn.cards(data) if c["key"] == "sustainability")
    # Galai finds, ranks and readies the retrofits for finance; the kWh cut itself stays the equipment's
    assert card["sentence"].startswith("Galai finds, ranks and readies the retrofits behind it") and "ADEETIE" in card["sentence"]
    assert "cuts" not in card["sentence"] and "the cut is the equipment's" in text(rn.rubric_doc(data))


def test_who_pays_is_a_feasibility_limit(data):
    w = rn.who_pays(data)
    claim = rn.who_pays_row(data)["claim"]
    assert claim in [r["claim"] for r in rn.rubric_rows(data)["feasibility"]]
    assert f"Above {w['u_ok']:.0f}%" in claim and f"({w['weak_under']} of {w['weak_n']} such cases" in claim
    assert "the docs suggest" in claim and "start with the audit" not in claim
    assert "#who-galai-pays-for" in text(rn.rubric_doc(data))


def test_published_outputs_say_untested_with_pme(data):
    from galai.rig import outputs
    row = rn.published_outputs()
    assert row["claim"] in [r["claim"] for r in rn.rubric_rows(data)["architecture"]]
    n = outputs.OUTPUTS[-1].register
    assert f"({n} registers" in row["claim"] and "Untested with Power Monitoring Expert" in row["claim"]
    readme = (rn.ROOT / "README.md").read_text()
    assert "untested with PME" in readme and "connects to no Schneider software" not in readme


def test_co2_timing_is_a_sensitivity_beside_the_flat_claim(data):
    row = rn.co2_timing_row(data)
    assert row["claim"] in [r["claim"] for r in rn.rubric_rows(data)["sustainability"]]
    assert rn.co2_span(data.co2h["change_pct"]["I1"]) in row["claim"]
    assert "sensitivity" in row["claim"] and "The claim stays on CEA's flat factor" in row["claim"]
    assert "not marginal" in row["claim"] and "no peak benefit" in row["claim"]


def test_fee_basis_multiplies_out_at_the_printed_precision(data):
    import re
    row = next(r for r in rn.rubric_rows(data)["feasibility"] if "lower bound" in r["claim"])
    fee, share, low = re.search(r"so Rs ([\d,]+) .*\((\d+)% of Rs ([\d.]+) lakh\)", row["claim"]).groups()
    assert abs(int(share) / 100 * float(low) * 1e5 - int(fee.replace(",", ""))) < 500


def test_prompts_kwh_share_per_unit(data):
    x = rn.prompts_kwh(data)
    p = data.raw_pilot["units"]
    for k, v in x["pct"].items():
        m = p[k]["level1_prompts"][rn.PROMPTS_AT]
        assert abs(v + 100 * m["split_kwh_t"]["simulator"]["prompts"] / m["kwh_t"]["before"]) < 1e-9
    claim = rn.prompts_kwh_row(data)["claim"]
    assert claim in [r["claim"] for r in rn.rubric_rows(data)["sustainability"]]
    assert f"{x['lo']:.1f} to {x['hi']:.1f}% in the simulated pilot at the middle setting" in claim
    assert f"{x['swept'][0]:.1f} to {x['swept'][1]:.1f}% across the swept settings (ASSUMPTION" in claim
    assert x["swept"][0] <= x["lo"] and x["hi"] <= x["swept"][1]
    assert x["eff_hold_part"] != x["eff_overshoot"] and "of tap overshoot" in claim
    assert "The plan alone adds no energy per tonne." in claim
    assert all(rn.UNIT_NAME[k] in claim for k in x["cross"])


def test_prompts_kwh_fails_on_a_missing_unit(data):
    import copy
    import pytest
    d = copy.copy(data)
    d.raw_pilot = copy.deepcopy(data.raw_pilot)
    del d.raw_pilot["units"]["agra_night"]["level1_prompts"][rn.PROMPTS_AT]["split_kwh_t"]
    with pytest.raises(SystemExit):
        rn.prompts_kwh(d)


def test_melts_fewer_is_a_one_sided_bound_within_the_tolerance_and_names_units_past_it(data, monkeypatch):
    real = rn.heats_short(data)
    most = max(r - u for r, u in real.values())
    if 0 < most <= rn.HEATS_TOL:     # today's data: the bound is the largest shortfall, rounded up to 0.01
        assert f"more than {math.ceil(most * 100 - 1e-9) / 100:.2f} heats a day fewer" in rn.melts_fewer(data)
    near = {"kolhapur_small": (0.166, 0.165), "agra_night": (0.121, 0.114), "kolhapur_medium": (0.046, 0.074)}
    monkeypatch.setattr(rn, "heats_short", lambda d: near)
    assert rn.melts_fewer(data) == "and on no unit does re-planning melt more than 0.01 heats a day fewer than the usual day"
    far = dict(near, agra_night=(0.15, 0.114))
    monkeypatch.setattr(rn, "heats_short", lambda d: far)
    said = rn.melts_fewer(data)
    assert "Agra night (0.04 more a day not melted)" in said and "Kolhapur small" not in said
    monkeypatch.setattr(rn, "heats_short", lambda d: {"agra_night": (0.1, 0.2)})
    assert rn.melts_fewer(data) == "and no unit melts fewer heats"


def test_coverage_rule_is_rechecked_from_the_counts(data, monkeypatch):
    import copy
    assert rn.bills_check(data) == (data.mv["total"]["avoided_rs_low"] > 0 and data.cov["overall"]["within_two_se"])
    words = rn.coverage_words(data)
    assert f"over {data.cov['overall']['n']:,} simulated years" in words and "(nominal 90%" in words
    fee = rn.fee_rate_words(data)
    assert "over the fleet" in fee and "on Kolhapur medium" in fee
    bad = copy.deepcopy(data.cov)
    bad["overall"]["within_two_se"] = not bad["overall"]["within_two_se"]
    monkeypatch.setattr(data, "cov", bad)
    with pytest.raises(SystemExit):
        rn.coverage(data)


def test_one_hero_figure_on_the_card_the_problem_and_the_evidence(data):
    h = rn.hero(data)
    i1 = data.row["I1"]
    assert h["pct"] == rn.pct(i1["cost_t_vs_B2_pct"]) and h["lakh"] == f"{i1['net_saving_lakh_vs_B2']:.1f}"
    card = next(c for c in rn.cards(data) if c["key"] == "impact")
    assert card["figure"] == h["pct"] and f"Rs {h['lakh']} lakh a year" in card["sentence"]
    ev, prob = text(rn.evidence(data)), text(rn.problem(data))
    assert ev.startswith(f"**The headline: the plan alone cuts energy charges per tonne by {h['pct']}, Rs {h['lakh']} lakh a year**")
    assert f"{h['pct']} less: Rs {h['lakh']} lakh a year." in prob and "Galai is measured against the plain day" in prob
    # one basis: the night pattern to the plain day is the shift change, the plain day to the plan is Galai's
    assert f"Moving to the plain day is worth Rs {-data.row['B1']['net_saving_lakh_vs_B2']:.1f} lakh a year and needs no software" in prob
    e = patched(data)
    e.row["I1"] = dict(e.row["I1"], ecm_capex_lakh=10.0)
    with pytest.raises(SystemExit):
        rn.hero(e)


def test_evidence_checks_are_pass_or_fail_not_rival_percentages(data):
    ev = text(rn.evidence(data))
    checks = ev[ev.index("Three checks that it holds"):ev.index("The rest of the evidence")]
    assert "**On bad days**" in checks and "**In a simulated pilot**" in checks and "**On the bills**" in checks
    assert not re.search(r"\d% to \d", checks)            # no range of percentages competes with the headline
    assert "Measured from bills" not in ev and "rebuilt from a simulated year" in ev


def test_evidence_and_problem_keep_the_shape_the_handout_reads(data):
    """The A4 handout (kept outside the repo) builds from these: the headline's basis, where the rest of the
    evidence starts, and a two-paragraph problem. Change them only together with the handout."""
    ev = rn.evidence(data)
    assert "against its usual day" in ev[0]
    assert ", on the same shifts with no new equipment" in ev[0].split(" Three checks")[0]   # the clause a short form drops
    rest = ev[ev.index("The rest of the evidence:") + 2]
    assert rest.startswith("- **A real bill")
    assert len([p for p in rn.problem(data) if p.strip()]) == 2


def test_video_links_point_at_scenes_the_video_shows(data):
    secs = [60 * int(t.split(":")[0]) + int(t.split(":")[1]) for t in rn.V.values()]
    assert secs == sorted(secs) and len(set(secs)) == len(secs) and secs[0] == 0   # chapter order, first at 0:00
    rows = [r for rs in rn.rubric_rows(data).values() for r in rs]
    assert {r["video"] for r in rows} - {""} <= set(rn.V.values())
    # the v3 video shows no calibration screen, no owner's savings report and no cluster: those rows link no time
    for code in ("calibrate.py", "mv.py", "grid.py"):
        assert all(r["video"] == "" for r in rows if code in r["code"]), code


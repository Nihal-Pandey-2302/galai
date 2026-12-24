"""docs/readme_numbers.py words the plan's energy from the data: a plan that uses more kWh per tonne than the usual
day says so, and one that uses none (an energy guard on) says it adds none. The guard-on and price-only paths are
tested on patched data in memory; no data file is read for writing or changed."""

import copy
import importlib.util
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
        assert impact(data) == "From the plan alone, on the shop's own shifts, with no new equipment."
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

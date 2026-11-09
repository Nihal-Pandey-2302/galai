"""Every saving is measured against a day the shop could run.

Each baseline (B1, B2) and every scheduler plan in data/results.json must obey
the shop-floor rules, read independently of the MILP (rules.violations). R1,
the naive rule, ignores the moulding line by design: it is labelled so in its
name and in its `breaks_rules` field, and breaks nothing else.
"""

import json
from pathlib import Path

import pytest

from galai.baselines import as_moulds_come
from galai.profile import archetype
from galai.rules import violations
from galai.scenarios import CASES, SENSITIVITY, TARIFF_IDS, UTILISATION_KW_PER_T, UTILISATION_TPA, _f
from galai.shop import Heat, WINDOWS, from_profile, shifted_window

RESULTS = json.loads((Path(__file__).parents[2] / "data" / "results.json").read_text())
ECM = {c.code: c.ecm for c in CASES}
ROWS = [(k, r) for k in TARIFF_IDS for r in RESULTS[k]]


@pytest.mark.parametrize("key, row", ROWS, ids=[f"{k}-{r['code']}" for k, r in ROWS])
def test_every_plan_in_results_obeys_the_shop_floor(key, row):
    shop = from_profile(archetype(), ecm=ECM[row["code"]])
    window = [tuple(w) for w in row["window"]]
    found = sorted({v.code for v in violations([Heat(*h) for h in row["heats"]], shop, window)})
    assert row["breaks_rules"] == found
    if row["code"] == "R1":
        assert found == ["moulds"] and "ignores the moulding line" in row["name"]
    else:
        assert found == []


SWEEP = ([("archetype", archetype())] + [(label, kw["profile"]) for label, kw in SENSITIVITY if "profile" in kw]
         + [(f"{t} t/yr", _f(good_castings_tpa=t)) for t in UTILISATION_TPA]
         + [(f"{k} kW/t", _f(furnace_kw_per_t=k, supply_kw=None)) for k in UTILISATION_KW_PER_T])


@pytest.mark.parametrize("label, profile", SWEEP, ids=[s[0][:40] for s in SWEEP])
def test_baseline_obeys_the_shop_floor_in_every_sweep(label, profile):
    """B2 on every shift a scenario can use, with and without the retrofit. A
    shop the scheduler reports infeasible (1,500 t/yr, mould wait 15 min) has
    no rule-compliant baseline either, and says so."""
    for ecm in (False, True):
        shop = from_profile(profile, ecm=ecm)
        for win in (WINDOWS["day_07_23"], *(shifted_window(h) for h in (-2, -1, 1, 2))):
            try:
                sched = as_moulds_come(shop, win)
            except RuntimeError as e:
                assert label in ("1500 t/yr", "Mould wait 15 min") and "no rule-compliant slot" in str(e)
                continue
            assert violations(sched, shop, win) == []

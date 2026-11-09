"""The v1 archetype is a regression fixture: through the generalised model
(ShopProfile, supplies, grades, holding, cold-start rule) it must reproduce
the numbers row 1 left in results.json, to the rupee.
"""

import json
from pathlib import Path

import pytest

from galai import params
from galai.profile import archetype
from galai.scenarios import run_tariff

FROZEN = json.loads((Path(__file__).parent / "fixtures" / "v1_archetype_msedcl.json").read_text())["msedcl"]


@pytest.fixture(scope="module")
def rows():
    return {r["code"]: r for r in run_tariff("msedcl", profile=archetype(params.ARCHETYPE_V1), catalogue=params.ECM_V1)}


@pytest.mark.parametrize("code", list(FROZEN))
def test_v1_numbers_reproduced(rows, code):
    r, f = rows[code], FROZEN[code]
    for k in ("cost", "kwh", "cost_t", "kwh_t", "annual_cost_lakh", "net_saving_lakh_vs_B2", "ecm_capex_lakh"):
        assert r[k] == pytest.approx(f[k], abs=0.01), k
    assert r["shift_offset_h"] == f["shift_offset_h"]
    if f["payback_yr"] is None:
        assert r["payback_yr"] is None
    else:
        assert r["payback_yr"] == pytest.approx(f["payback_yr"], abs=1e-4)

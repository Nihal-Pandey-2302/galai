"""Synthetic monthly bills from a known profile, for the calibration recovery test.

A month mixes days of floor(H) and ceil(H) heats (H = the month's average heats
a day), each day run as the shop runs today (baselines.as_moulds_come) or by a
given scheduler, so the tonnage moves smoothly. Zone kWh are summed from the
evaluator's 15-minute profile, a multiplicative noise is put on each zone
(meter, day-to-day spread, loads the model does not have), the zone MD is the
largest 15-minute kVA in the zone, and the charges come from tariff.bill().
Labelled synthetic. Row 5's simulator replaces this for the fleet.
"""

import calendar
import math
import random
from dataclasses import replace

from galai import tariff as tariffs
from galai.baselines import as_moulds_come
from galai.bill import bill_record
from galai.evaluate import energy_profile, kwh_breakdown, load_kw
from galai.profile import ShopProfile
from galai.shop import from_profile, window_of, window_slots
from galai.tariff import SLOTS


def day_shop(p: ShopProfile, heats: int):
    """The shop on a day of exactly `heats` heats (single grade, identical furnaces)."""
    cap = p.furnaces[0].capacity_t
    good_day = heats * cap / p.metal_per_good_t - 1e-6
    q = replace(p, good_t_month=good_day * p.operating_days / 12)
    shop = from_profile(q)
    assert shop.heats == heats, (shop.heats, heats)
    return shop


def synth_bill(p: ShopProfile, tariff_id: str, month: str, good_t: float, noise: float = 0.01,
               seed: int = 0, schedule_fn=None, days: int | None = None) -> tuple[dict, dict]:
    """One month's Bill and the truth behind it."""
    rng = random.Random(f"{seed}-{month}")
    t = tariffs.load(tariff_id)
    y, m = (int(v) for v in month.split("-"))
    ndays = calendar.monthrange(y, m)[1]
    d = days if days is not None else round(p.operating_days * ndays / 365)
    window = [tuple(w) for w in window_of(p.shifts)]
    cap = p.furnaces[0].capacity_t
    H = good_t / d * p.metal_per_good_t / cap
    lo = math.floor(H)
    n_hi = round((H - lo) * d)
    zl = tariffs.zones(t, m)
    E: dict[str, float] = {}
    melt_z: dict[str, float] = {}
    md: dict[str, float] = {}
    furnace_kwh = melt_kwh = good = 0.0
    for heats, n in ((lo, d - n_hi), (lo + 1, n_hi)):
        if n == 0:
            continue
        shop = day_shop(p, heats)
        sched = (schedule_fn or as_moulds_come)(shop, window)
        kwh = energy_profile(sched, shop, window)
        kw = load_kw(sched, shop, window)
        for s, k in enumerate(kwh):
            E[zl[s]] = E.get(zl[s], 0.0) + n * k
            md[zl[s]] = max(md.get(zl[s], 0.0), kw[s] / p.pf)
        inside = set(window_slots(window))
        for s, k in enumerate(kw):
            other = shop.base_kw if s in inside else shop.off_shift_kw
            melt_z[zl[s]] = melt_z.get(zl[s], 0.0) + n * (k - other) * 0.25
        br = kwh_breakdown(sched, shop, window)
        furnace_kwh += n * (br["melt"] + br["cold_start"] + br["holding"])
        melt_kwh += n * br["melt"]
        good += n * heats * cap / p.metal_per_good_t
    for s in range(SLOTS):         # standby runs on days off too
        E[zl[s]] = E.get(zl[s], 0.0) + (ndays - d) * p.off_shift_kw * 0.25
    for z in sorted(set(zl)):
        E.setdefault(z, 0.0)
        md.setdefault(z, 0.0)
        E[z] *= 1 + rng.gauss(0, noise)
    kwh = sum(E.values())
    kvah_tariff = t["billing_unit"] == "kVAh"
    units = {z: round(e / p.pf if kvah_tariff else e) for z, e in E.items()}
    md = {z: round(v) for z, v in md.items()}
    bd, _ = tariffs.billing_demand(t, md, p.contract_demand_kva)
    charges = tariffs.bill(t, m, units, kwh=round(kwh), billing_demand_kva=bd,
                           contract_demand_kva=p.contract_demand_kva, hours=24 * ndays)
    excl = set(t["billing_demand"].get("md_excluded_zones", []))
    b = bill_record(month, round(kwh), units, bd, p.contract_demand_kva, tariff_id=tariff_id,
                    kvah=sum(units.values()) if kvah_tariff else None, zone_md_kva=md,
                    charges={k: round(v, 2) for k, v in charges.items()}, tonnage=round(good, 2),
                    operating_days=d, synthetic=True, md_kva=max(md.values()),
                    billing_demand_inputs={"md_counted_kva": max(v for z, v in md.items() if z not in excl),
                                           "ratchet_kva": None, "cd_floor_kva":
                                               t["billing_demand"]["cd_floor_pct"] / 100 * p.contract_demand_kva})
    truth = {"melt_kwh_per_good_t": melt_kwh / good, "furnace_kwh_per_good_t": furnace_kwh / good, "base_kw": p.base_load_kw, "off_shift_kw": p.off_shift_kw,
             "good_t": good, "days": d, "zone_kwh": E, "melt_kwh_zone": melt_z}
    return b, truth

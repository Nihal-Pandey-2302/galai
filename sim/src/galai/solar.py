"""On-site solar (P7, docs/PRODUCT.md 7.8): PV profiles, import and export,
settlement, grid kWh and CO2, and sizing.

PV profiles come from PVGIS 5.3 (EU JRC; PVGIS-ERA5, 2005-2023 hourly, no
account): c-Si, 1 kWp, 14% system loss, 10 degree tilt facing south, horizon
from the DEM. `galai pv-profiles` turns a downloaded series into
data/pv/<site>.json; the URL it came from is stored with it.

Each PVGIS hour is an average over a UTC hour (time stamp hh:30); IST is
UTC + 5:30, so it covers four IST 15-minute slots exactly, and the profile
keeps the energy of every hour. Per month:
    mean   the average day over every day of that month in 2005-2023 (kW per kWp
           per slot): the day the evaluator prices
    p10    the mean day's shape scaled to the 10th percentile of daily energy in
           that month: the day a plan is made on, so no heat is put on sun that
           may not come (ASSUMPTION: a cloudy day keeps the clear day's shape)
"""

import calendar
import json
import math
from pathlib import Path

from .tariff import SLOTS

ROOT = Path(__file__).resolve().parents[3]
PV_DIR = ROOT / "data" / "pv"

# PVGIS-ERA5 sites (lat, lon), one per tariff in the fleet
SITES = {
    "kolhapur": (16.705, 74.243),       # MSEDCL
    "rajkot": (22.304, 70.802),         # GERC (PGVCL)
    "belagavi": (15.850, 74.498),       # KERC (HESCOM)
    "coimbatore": (11.017, 76.956),     # TNERC (TNPDCL)
    "agra": (27.177, 78.008),           # UPPCL (DVVNL; Torrent franchise)
}
PVGIS_URL = ("https://re.jrc.ec.europa.eu/api/v5_3/seriescalc?lat={lat}&lon={lon}&peakpower=1&loss=14&angle=10"
             "&aspect=0&pvcalculation=1&startyear=2005&endyear=2023&outputformat=json")
IST_OFFSET_SLOTS = 22                   # 5 h 30 min


def _quantile(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    i = (len(xs) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def derive_profiles(series: dict, site: str) -> dict:
    """data/pv/<site>.json from a PVGIS seriescalc JSON (P in W per kWp)."""
    import datetime as dt
    days: dict[dt.date, list[float]] = {}
    seen: dict[dt.date, int] = {}
    for row in series["outputs"]["hourly"]:
        t = row["time"]                                        # "YYYYMMDD:HH30", UTC
        start = dt.datetime(int(t[:4]), int(t[4:6]), int(t[6:8]), int(t[9:11])) + dt.timedelta(hours=5, minutes=30)
        kw = float(row["P"]) / 1000.0
        for q in range(4):                                     # four IST quarter hours
            s = start + dt.timedelta(minutes=15 * q)
            day = days.setdefault(s.date(), [0.0] * SLOTS)
            day[s.hour * 4 + s.minute // 15] = kw
            seen[s.date()] = seen.get(s.date(), 0) + 1
    # only days whose 96 IST slots all came from the series (the first IST day starts at 05:30 and the
    # last UTC hours spill into the next day)
    full = {d: v for d, v in days.items() if seen[d] == SLOTS}
    years = {d.year for d in full}
    months = {}
    annual = 0.0
    for m in range(1, 13):
        ds = [v for d, v in full.items() if d.month == m] or [[0.0] * SLOTS]
        mean = [sum(v[s] for v in ds) / len(ds) for s in range(SLOTS)]
        e = [sum(v) * 0.25 for v in ds]
        e_mean, e_p10 = sum(e) / len(e), _quantile(e, 0.10) if e else 0.0
        months[str(m)] = {"mean": [round(x, 6) for x in mean],
                     "p10": [round(x * e_p10 / e_mean, 6) for x in mean] if e_mean else mean,
                     "kwh_per_kwp_day": round(e_mean, 4), "p10_kwh_per_kwp_day": round(e_p10, 4), "days": len(ds)}
        annual += e_mean * calendar.monthrange(2023, m)[1]       # a 365-day year
    lat, lon = series["inputs"]["location"]["latitude"], series["inputs"]["location"]["longitude"]
    return {"site": site, "lat": lat, "lon": lon,
            "source": PVGIS_URL.format(lat=lat, lon=lon),
            "database": series["inputs"]["meteo_data"]["radiation_db"],
            "years": [min(years), max(years)],
            "system": {"peak_power_kwp": 1.0, "loss_pct": series["inputs"]["pv_module"]["system_loss"],
                       "tilt_deg": series["inputs"]["mounting_system"]["fixed"]["slope"]["value"],
                       "azimuth_deg": series["inputs"]["mounting_system"]["fixed"]["azimuth"]["value"],
                       "technology": series["inputs"]["pv_module"]["technology"]},
            "method": "IST quarter hours from UTC hourly averages (each hour = 4 slots); mean day per month over "
                      "all years; p10 = mean shape x 10th percentile of daily energy (ASSUMPTION: same shape)",
            "kwh_per_kwp_year": round(annual, 1),
            "months": months}


def load_profile(site: str) -> dict:
    return json.loads((PV_DIR / f"{site}.json").read_text())


def pv_kw(site_profile: dict, kwp: float, month: int, kind: str = "mean", derate: float = 1.0) -> list[float]:
    """kW in each clock slot of a typical day of `month` (mean, or p10 for planning)."""
    return [v * kwp * derate for v in site_profile["months"][str(month)][kind]]


# ---------------------------------------------------------------- the day: PV, import, export
def derate(solar) -> float:
    return (1 - solar.degradation_pct_yr / 100) ** (solar.year - 1) * solar.yield_scale


def pv_day(shop, month: int | None, kind: str = "mean") -> list[float] | None:
    """PV kW per clock slot on a typical day of `month` (None: the year's
    typical day, months weighted by their days). None if the shop has no PV."""
    s = getattr(shop, "solar", None)
    if s is None or not s.kwp or shop.pv_site is None:
        return None
    months = range(1, 13) if month is None else [month]
    weights = [calendar.monthrange(2023, m)[1] for m in months]
    out = [0.0] * SLOTS
    for m, w in zip(months, weights):
        for i, v in enumerate(pv_kw(shop.pv_site, s.kwp, m, kind, derate(s))):
            out[i] += v * w / sum(weights)
    return out


def flows(kwh: list[float], pv: list[float], arrangement: str) -> dict:
    """Per clock slot (kWh): grid import, export, self-consumed and curtailed PV."""
    gen = [p * 0.25 for p in pv]
    imp = [max(c - g, 0.0) for c, g in zip(kwh, gen)]
    selfc = [min(c, g) for c, g in zip(kwh, gen)]
    spill = [max(g - c, 0.0) for c, g in zip(kwh, gen)]
    exp = spill if arrangement == "net_metering" else [0.0] * SLOTS
    cut = [0.0] * SLOTS if arrangement == "net_metering" else spill
    return {"import": imp, "export": exp, "self": selfc, "curtailed": cut, "generation": gen}


# ---------------------------------------------------------------- prices and settlement
def unit_prices(t: dict, pf: float, month: int | None, energy_charge: float | None = None):
    """Per slot: (Rs per billed unit, Rs per kWh, billed units per kWh). A kWh
    drawn costs per_unit x units_per_kwh + per_kwh (tariff.kwh_price); export
    credit offsets billed units (kVAh on MSEDCL HT) one for one with kWh
    (ASSUMPTION: the conversion is NOT FOUND in the regulations)."""
    from .tariff import bills_kvah, kwh_price
    p_pf = kwh_price(t, pf, energy_charge, month)
    if not bills_kvah(t) or abs(pf - 1) < 1e-9:
        return p_pf, [0.0] * SLOTS, 1.0
    p_1 = kwh_price(t, 1.0, energy_charge, month)
    per_unit = [(a - b) / (1 - 1 / pf) for a, b in zip(p_1, p_pf)]
    return per_unit, [a - u for a, u in zip(p_1, per_unit)], 1 / pf


# MSEDCL HT-I(A) net metering, FY2026-27 (until the tariff JSON carries its own block):
#   same ToD zone first (MERC Rooftop RE Regs 2019, Reg 11.4(d), p.13);
#   leftover export moves only to a slot of the same or lower tariff (C75 para 18.21-18.22, p.79, applying
#   DOA Reg 20.3): solar (C, 09-17) to C only; night (A, B, 00-09) to A, B, C; peak (D, 17-24) anywhere.
#   Order across zones: dearest allowed zone first (ASSUMPTION; the bill shows only net units).
#   Credit left at 31 March is paid at the Generic Tariff, Rs 2.82/kWh FY27 (RT19 Reg 11.4(c); GT26 para 13).
#   Grid support charge Rs 1.42/kWh on all generation, HT FY27 (C75 Table 9, p.83; para 21.14, p.84); it
#   replaces the 7.5% in-kind banking charge on export (C75 para 21.13, p.84), whose revision APTEL stayed
#   (SECONDARY): kept as the alternative reading, `banking`.
MSEDCL_NET_METERING = {
    "moves": {"C": ["C"], "A": ["A", "B", "C"], "B": ["A", "B", "C"], "D": ["A", "B", "C", "D"]},
    "gsc_rs_kwh": 1.42, "surplus_rs_kwh": 2.82, "banking_pct": 7.5,
}


def net_meter(t: dict, month: int | None, import_by_zone: dict, export_by_zone: dict, credit_in: dict | None = None,
              rules: dict | None = None, price_by_zone: dict | None = None) -> dict:
    """Settle a month's export against import by ToD zone (signature agreed for tariff.net_meter)."""
    rules = rules or t.get("net_metering") or MSEDCL_NET_METERING
    need = {z: float(v) for z, v in import_by_zone.items()}
    credit = {z: float(v) for z, v in export_by_zone.items()}
    for z, v in (credit_in or {}).items():
        credit[z] = credit.get(z, 0.0) + v
    applied = []
    order = lambda zs: sorted(zs, key=lambda z: -(price_by_zone or {}).get(z, 0.0))
    for src in list(credit):
        targets = [src] + order([z for z in rules["moves"].get(src, [src]) if z != src])
        for dst in targets:
            use = min(credit[src], need.get(dst, 0.0))
            if use > 0:
                credit[src] -= use
                need[dst] -= use
                applied.append((src, dst, use))
    return {"billed_units": need, "credit_out": {z: v for z, v in credit.items() if v > 1e-12}, "applied": applied}


def day_cost(shop, t: dict, month: int | None, kwh: list[float], pv: list[float], energy_charge=None,
             banking: bool = False) -> dict:
    """The day's energy lines with PV: Rs and the flows. btm_zero_export pays
    for import only; net_metering settles export by zone (net_meter), pays GSC
    on generation (or, `banking`, loses 7.5% of export in kind instead) and
    is paid for credit left over at the year's end."""
    from .tariff import zones
    arr = shop.solar.arrangement
    f = flows(kwh, pv, arr)
    per_unit, per_kwh, units_per_kwh = unit_prices(t, shop.pf, month, energy_charge)
    out = {"flows": f, "gsc_rs": 0.0, "surplus_rs": 0.0, "credit_left_units": 0.0}
    if arr != "net_metering":
        out["cost"] = sum(i * (u * units_per_kwh + k) for i, u, k in zip(f["import"], per_unit, per_kwh))
        return out
    rules = t.get("net_metering") or MSEDCL_NET_METERING
    z = zones(t, month or 1)
    imp_z, exp_z, price_z = {}, {}, {}
    for i, zz in enumerate(z):
        imp_z[zz] = imp_z.get(zz, 0.0) + f["import"][i] * units_per_kwh
        exp_z[zz] = exp_z.get(zz, 0.0) + f["export"][i] * (1 - (rules["banking_pct"] / 100 if banking else 0.0))
        price_z.setdefault(zz, per_unit[i])
    r = net_meter(t, month, imp_z, exp_z, rules=rules, price_by_zone=price_z)
    unit_rs = {zz: per_unit[z.index(zz)] for zz in imp_z}
    billed = sum(r["billed_units"][zz] * unit_rs[zz] for zz in imp_z)
    credited = sum(u for _s, _d, u in r["applied"])
    net_kwh = max(0.0, sum(f["import"]) - credited)               # per-kWh lines on net units (ASSUMPTION)
    kwh_rate = sum(per_kwh) / SLOTS
    left = sum(r["credit_out"].values())
    out["gsc_rs"] = 0.0 if banking else rules["gsc_rs_kwh"] * sum(f["generation"])
    out["surplus_rs"] = left * rules["surplus_rs_kwh"]
    out["credit_left_units"] = left
    out["settlement"] = r
    out["cost"] = billed + net_kwh * kwh_rate + out["gsc_rs"] - out["surplus_rs"]
    return out


# ---------------------------------------------------------------- the year and the investment (sizing ECM)
CAPEX_RS_KWP = 40000          # ASSUMPTION, swept 32,000-48,000: installer quotes Rs 30-50k/kW (2025-26, SECONDARY);
                              # REIL RESCO tender NIT 17 Oct 2025 Rs 45,000/kWp general category (SECONDARY)
OM_RS_KWP_YR = 600            # MERC RE Tariff Regs 2019 Reg 67 (p.27): Rs 6 lakh/MW year 1, utility-scale, used as proxy
LIFE_YR = 25                  # MERC RE Tariff Regs 2019 Reg 6.1(d)
DISCOUNT = 0.10               # ASSUMPTION, swept 0.08-0.12: for the net present value that picks a size
SIZES_KWP = (100, 250, 500, 750, 1000, 1500)   # plus the unit's roof cap; never above min(5 MW, CD) (RT23 Reg 2.1(j))
M2_PER_KWP = 10.0             # "Typically, 1(one) kWp RTS plant requires about 10 sq. m area": MNRE, Guidelines on
                              # implementation of Phase-II of Grid Connected Rooftop Solar Programme (20 Aug 2019),
                              # para 1.2, p.1 (copy hosted by JBVNL); PIB 2022: 10-12 sq m. Swept 10-12
ROOF_M2_PER_TPA = 1.0         # ASSUMPTION: usable roof per t/yr of good castings, swept 0.5-1.75. No source gives
                              # foundry floor area per tonne; built-up area anchors (SECONDARY): a Kolhapur foundry
                              # sale listing, 40,000 sq ft for 1,000 t/month (0.31 m2 per t/yr); the Kasturi Foundry
                              # Kagal expansion, 49,023 m2 for 28,000 t/yr (1.75)
OPEN_ACCESS = {               # the alternative when the best size does not fit on the roof
    "msedcl": "Captive or group-captive green open access (MERC GEOA Regs 2023): contract demand >= 100 kW; "
              "wheeling Rs 0.81/kVAh; losses 3.26% transmission + 7.5% wheeling at HT; banking 8% in kind, monthly, "
              "solar-hour credit drawable only 09:00-17:00 (Case 75 para 18.21; revised billing stayed by APTEL, "
              "SECONDARY); no cross-subsidy or additional surcharge for captive (SECONDARY). Cost of off-site "
              "capacity: NOT FOUND, so no payback is given.",
    "gerc": "Green open access banking Rs 1.00/kWh (to Mar 2027), 15-minute accounting, monthly lapse. Cost basis "
            "NOT FOUND.",
    "tnerc": "Green open access: banking 8% in kind, monthly; unused credit bought at 75% of the RE tariff. Cost "
             "basis NOT FOUND.",
    "kerc": "Open-access banking about 8% (SECONDARY). Cost basis NOT FOUND.",
    "uppcl": "Open-access banking rules not read (NOT FOUND); industry rooftop is gross metering only.",
}


def roof_kwp(profile) -> float:
    """Rooftop kWp the unit's roof holds: its usable roof (Solar.roof_m2, else ROOF_M2_PER_TPA x tonnage) over
    M2_PER_KWP, and never above the contract demand (net-metering cap min(5 MW, CD))."""
    s = getattr(profile, "solar", None)
    roof = s.roof_m2 if s is not None and s.roof_m2 is not None else ROOF_M2_PER_TPA * profile.good_t_month * 12
    return min(roof / M2_PER_KWP, profile.contract_demand_kva, 5000.0)


def _month_flows(shop, t: dict, month: int, parts, banking: bool = False) -> dict:
    """A month of days, settled once: parts = [(kWh per slot, PV kW per slot, number of days)].
    Zero export: import priced slot by slot. Net metering: zone totals of the month, net_meter,
    grid support charge on all generation (or 7.5% banking on export), credit left at the payout."""
    from .tariff import zones
    arr = shop.solar.arrangement if getattr(shop, "solar", None) is not None else "none"
    per_unit, per_kwh, units_per_kwh = unit_prices(t, shop.pf, month)
    price = [u * units_per_kwh + k for u, k in zip(per_unit, per_kwh)]
    z = zones(t, month)
    tot = {"import": 0.0, "export": 0.0, "self": 0.0, "curtailed": 0.0, "generation": 0.0}
    imp_z, exp_z = {}, {}
    cost = 0.0
    for kwh, pv, n in parts:
        f = flows(kwh, pv or [0.0] * SLOTS, arr if arr != "none" else "btm_zero_export")
        for k in tot:
            tot[k] += sum(f[k]) * n
        if arr != "net_metering":
            cost += n * sum(i * p for i, p in zip(f["import"], price))
        for i, zz in enumerate(z):
            imp_z[zz] = imp_z.get(zz, 0.0) + n * f["import"][i] * units_per_kwh
            exp_z[zz] = exp_z.get(zz, 0.0) + n * f["export"][i]
    out = {**tot, "gsc_rs": 0.0, "surplus_rs": 0.0, "credit_left_units": 0.0}
    if arr == "net_metering":
        rules = t.get("net_metering") or MSEDCL_NET_METERING
        keep = 1 - (rules["banking_pct"] / 100 if banking else 0.0)
        price_z = {zz: per_unit[z.index(zz)] for zz in imp_z}
        r = net_meter(t, month, imp_z, {k: v * keep for k, v in exp_z.items()}, rules=rules, price_by_zone=price_z)
        credited = sum(u for _s, _d, u in r["applied"])
        left = sum(r["credit_out"].values())
        out["gsc_rs"] = 0.0 if banking else rules["gsc_rs_kwh"] * tot["generation"]
        out["surplus_rs"] = left * rules["surplus_rs_kwh"]
        out["credit_left_units"] = left
        cost = (sum(r["billed_units"][zz] * price_z[zz] for zz in imp_z)
                + max(0.0, tot["import"] - credited) * sum(per_kwh) / SLOTS + out["gsc_rs"] - out["surplus_rs"])
    out["energy_rs"] = cost
    return out


def year_case(profile, t: dict, schedules: dict, banking: bool = False) -> dict:
    """A year: each month's operating days run that month's schedule (schedules[m]); days off draw
    the standby load all day. Energy lines per month (settled monthly), billing demand per month
    from the grid's MD by zone (two years, so a ratchet reaches steady state), grid kWh and CO2."""
    from . import params
    from .evaluate import energy_profile, load_kw
    from .shop import from_profile, window_of
    from .tariff import billing_demand, demand_rs, zones
    shop = from_profile(profile)
    window = [tuple(w) for w in window_of(profile.shifts)]
    n_op = profile.operating_days / 12
    off_kw = [profile.off_shift_kw] * SLOTS
    duty = 1 + t["duty"]["pct"] / 100 * ("demand" in t["duty"]["base"])
    months, md = {}, {}
    for m in range(1, 13):
        sched = schedules[m]
        kwh = energy_profile(sched, shop, window)
        kw = load_kw(sched, shop, window)
        pv = pv_day(shop, m, "mean")
        n_off = max(0.0, calendar.monthrange(2023, m)[1] - n_op)
        months[m] = _month_flows(shop, t, m, [(kwh, pv, n_op), ([k * 0.25 for k in off_kw], pv, n_off)], banking)
        g = [max(a - b, 0.0) for a, b in zip(kw, pv or [0.0] * SLOTS)]
        g_off = [max(a - b, 0.0) for a, b in zip(off_kw, pv or [0.0] * SLOTS)]
        zz = zones(t, m)
        md[m] = {}
        for i, z in enumerate(zz):
            md[m][z] = max(md[m].get(z, 0.0), g[i] / shop.pf, g_off[i] / shop.pf)
    history, bd = [], {}
    for m in list(range(1, 13)) * 2:
        b, basis = billing_demand(t, md[m], profile.contract_demand_kva, history)
        history.append(basis)
        bd[m] = b
    demand = sum(demand_rs(t, bd[m]) for m in bd) * duty
    s = lambda k: sum(months[m][k] for m in months)
    good_t = profile.good_t_month * 12
    grid = s("import")
    total_kwh = sum(sum(energy_profile(schedules[m], shop, window)) * n_op
                    + profile.off_shift_kw * 24 * max(0.0, calendar.monthrange(2023, m)[1] - n_op) for m in months)
    energy = s("energy_rs")
    return {"annual_rs": energy + demand, "energy_rs": energy, "demand_rs": demand, "gsc_rs": s("gsc_rs"),
            "surplus_rs": s("surplus_rs"), "billing_demand_kva": sum(bd.values()) / 12,
            "grid_mwh": grid / 1e3, "pv_mwh": s("generation") / 1e3, "self_mwh": s("self") / 1e3,
            "export_mwh": s("export") / 1e3, "curtailed_mwh": s("curtailed") / 1e3, "total_mwh": total_kwh / 1e3,
            "kwh_t": total_kwh / good_t, "grid_kwh_t": grid / good_t, "rs_t": (energy + demand) / good_t,
            "tco2_t": grid * params.CEA["weighted_avg_tco2_mwh"] / 1e3 / good_t,
            "tco2": grid * params.CEA["weighted_avg_tco2_mwh"] / 1e3}


def invest(kwp: float, saving_rs_yr1: float, capex_rs_kwp: float = CAPEX_RS_KWP, om_rs_kwp: float = OM_RS_KWP_YR,
           degradation_pct_yr: float = 0.8, discount: float = DISCOUNT, life: int = LIFE_YR) -> dict:
    """Capex, simple payback and net present value. Savings fall with output (degradation; ASSUMPTION:
    in proportion); O&M is not escalated (ASSUMPTION)."""
    capex = kwp * capex_rs_kwp
    om = kwp * om_rs_kwp
    net1 = saving_rs_yr1 - om
    npv = -capex + sum((saving_rs_yr1 * (1 - degradation_pct_yr / 100) ** (y - 1) - om) / (1 + discount) ** y
                       for y in range(1, life + 1))
    return {"capex_lakh": capex / 1e5, "om_lakh_yr": om / 1e5, "saving_lakh_yr1": saving_rs_yr1 / 1e5,
            "net_lakh_yr1": net1 / 1e5, "payback_yr": capex / net1 if net1 > 0 else None, "npv_lakh": npv / 1e5}


# ---------------------------------------------------------------- the study (results.json "solar")
def _with_pv(profile, kwp: float, arrangement: str, site: str, **kw):
    from dataclasses import replace
    from .profile import Solar
    return replace(profile, solar=Solar(kwp=kwp, arrangement=arrangement, site=site, **kw)) if kwp else profile


def _plans(profile_dict: dict, tariff_id: str, time_limit: float = 900.0) -> dict:
    """The proven plan for each month (solar-aware if the profile has PV, planned on the p10 day)."""
    from .milp import solve
    from .profile import ShopProfile
    from .shop import Day, from_profile, window_of
    from .tariff import load
    p = ShopProfile.from_dict(profile_dict)
    shop, t = from_profile(p), load(tariff_id)
    window = [tuple(w) for w in window_of(p.shifts)]
    out = {}
    for m in range(1, 13):
        pl = solve(shop, window, t, month=m, time_limit=time_limit, day=Day(pv="p10" if p.solar else "mean"))
        out[m] = {"schedule": [tuple(h) for h in pl.schedule], "proven": pl.proven_optimal, "gap": pl.mip_gap}
    return out


def _sched(plans: dict) -> dict:
    from .shop import Heat
    return {m: [Heat(*h) for h in v["schedule"]] for m, v in plans.items()}


def study(tariff_key: str, site: str, sizes=SIZES_KWP, arrangements=("btm_zero_export", "net_metering"),
          ex=None, profile=None) -> dict:
    """Every size and arrangement against the same plant without PV, a year each:
        usual        today's usual day (B2), no PV
        galai        Galai's plan, no PV
        pv_usual     B2 with PV: what rooftop PV alone does (the ECM; the sun's credit, not Galai's)
        pv_blind     Galai's no-PV plan with PV
        pv_aware     Galai's plan made with PV (melting into own solar)
    Attribution per row: ecm = usual - pv_usual (rooftop PV sized for this unit; the investment case);
    galai = pv_usual - pv_aware, Galai's increment on top, split into its usual scheduling
    (pv_usual - pv_blind) and melting into own solar (pv_blind - pv_aware). The recommended size is the
    best NPV of the ECM within the roof (roof_kwp)."""
    from .baselines import as_moulds_come
    from .profile import archetype
    from .scenarios import TARIFF_IDS
    from .shop import from_profile, window_of
    from .tariff import load
    profile = profile or archetype()
    tid = TARIFF_IDS[tariff_key]
    t = load(tid)
    roof = roof_kwp(profile)
    sizes = tuple(sorted({k for k in sizes if k <= min(profile.contract_demand_kva, 5000.0)} | {round(roof)}))
    window = [tuple(w) for w in window_of(profile.shifts)]
    usual = {m: as_moulds_come(from_profile(profile), window) for m in range(1, 13)}
    jobs = {"galai": (profile, tid)}
    for a in arrangements:
        for k in sizes:
            jobs[(a, k)] = (_with_pv(profile, k, a, site), tid)
    run = (lambda f, *a: ex.submit(f, *a)) if ex else (lambda f, *a: _Done(f(*a)))
    futs = {key: run(_plans, prof.to_dict(), tid) for key, (prof, tid) in jobs.items()}
    plans = {key: f.result() for key, f in futs.items()}
    galai = _sched(plans["galai"])
    base = {"usual": year_case(profile, t, usual), "galai": year_case(profile, t, galai)}
    rows = []
    for a in arrangements:
        for k in sizes:
            pv_prof = _with_pv(profile, k, a, site)
            aware = _sched(plans[(a, k)])
            row = {"kwp": k, "arrangement": a,
                   "pv_usual": year_case(pv_prof, t, usual), "pv_blind": year_case(pv_prof, t, galai),
                   "pv_aware": year_case(pv_prof, t, aware),
                   "proven": all(v["proven"] for v in plans[(a, k)].values())}
            u, pu, pb, pa = (base["usual"]["annual_rs"], row["pv_usual"]["annual_rs"], row["pv_blind"]["annual_rs"],
                             row["pv_aware"]["annual_rs"])
            row["fits_roof"] = k <= round(roof)
            row["attribution_lakh"] = {
                "rooftop_pv": (u - pu) / 1e5,                 # the ECM: PV on today's usual day
                "galai_increment": (pu - pa) / 1e5,           # Galai on top of PV
                "galai_scheduling": (pu - pb) / 1e5,          #   of which its usual ToD scheduling
                "galai_melts_into_sun": (pb - pa) / 1e5,      #   of which melting into own solar
                "galai_without_pv": (u - base["galai"]["annual_rs"]) / 1e5,   # for reference
            }
            row["invest"] = invest(k, u - pu)
            rows.append(row)
    best, unconstrained = {}, {}
    for a in arrangements:
        cand = [r for r in rows if r["arrangement"] == a]
        fit = [r for r in cand if r["fits_roof"]]
        best[a] = max(fit, key=lambda r: r["invest"]["npv_lakh"])["kwp"] if fit else None
        unconstrained[a] = max(cand, key=lambda r: r["invest"]["npv_lakh"])["kwp"] if cand else None
    beyond = any(unconstrained[a] is not None and best[a] is not None and unconstrained[a] > best[a]
                 for a in arrangements)
    return {"tariff": tariff_key, "tariff_id": tid, "site": site, "base": base, "rows": rows,
            "roof": {"kwp": roof, "m2": roof * M2_PER_KWP, "m2_per_kwp": M2_PER_KWP, "m2_per_tpa": ROOF_M2_PER_TPA},
            "recommended_kwp": best, "best_kwp_ignoring_roof": unconstrained,
            "open_access": OPEN_ACCESS.get(tariff_key) if beyond else None,
            "plans_proven": all(v["proven"] for p in plans.values() for v in p.values()),
            "_plans": plans}


class _Done:
    def __init__(self, v):
        self.v = v

    def result(self):
        return self.v


def sweeps(st: dict, profile=None) -> list[dict]:
    """At each arrangement's recommended size, the ASSUMPTIONs swept for the ECM (rooftop PV on the usual
    day; plans are not re-solved), and the recommended size under the roof ASSUMPTIONs."""
    from .baselines import as_moulds_come
    from .profile import archetype
    from .shop import from_profile, window_of
    from .tariff import load
    profile = profile or archetype()
    t = load(st["tariff_id"])
    window = [tuple(w) for w in window_of(profile.shifts)]
    usual = {m: as_moulds_come(from_profile(profile), window) for m in range(1, 13)}
    u = st["base"]["usual"]["annual_rs"]
    out = []
    for a, k in st["recommended_kwp"].items():
        if k is None:
            continue
        cases = [("base", {}, {}, False)]
        cases += [(f"yield {y} kWh/kWp", {"yield_scale": y / 1430.7}, {}, False) for y in (1350, 1560)]
        cases += [(f"capex Rs {c:,}/kWp", {}, {"capex_rs_kwp": c}, False) for c in (32000, 48000)]
        cases += [(f"degradation {d}%/yr", {}, {"degradation_pct_yr": d}, False) for d in (0.5, 2.0)]
        cases += [(f"discount {int(r * 100)}%", {}, {"discount": r}, False) for r in (0.08, 0.12)]
        if a == "net_metering":
            cases += [("7.5% banking on export, no GSC (APTEL stay reading)", {}, {}, True)]
        for name, pv_kw_, inv_kw, banking in cases:
            yc = year_case(_with_pv(profile, k, a, st["site"], **pv_kw_), t, usual, banking=banking)
            inv = invest(k, u - yc["annual_rs"], **inv_kw)
            out.append({"arrangement": a, "kwp": k, "case": name, "annual_lakh": yc["annual_rs"] / 1e5,
                        "grid_kwh_t": yc["grid_kwh_t"], "tco2_t": yc["tco2_t"], **inv})
        tpa = profile.good_t_month * 12
        for label, m2_tpa, m2_kwp in (("roof 0.5 m2 per t/yr", 0.5, M2_PER_KWP), ("roof 1.75 m2 per t/yr", 1.75, M2_PER_KWP),
                                      ("12 m2 per kWp", ROOF_M2_PER_TPA, 12.0)):
            cap = round(min(m2_tpa * tpa / m2_kwp, profile.contract_demand_kva))
            yc = year_case(_with_pv(profile, cap, a, st["site"]), t, usual)       # the ECM needs no new plan
            out.append({"arrangement": a, "case": label, "roof_kwp": cap, "kwp": cap,
                        "annual_lakh": yc["annual_rs"] / 1e5, "grid_kwh_t": yc["grid_kwh_t"], "tco2_t": yc["tco2_t"],
                        **invest(cap, u - yc["annual_rs"])})
    return out


OTHER_SITES = (("gerc", "rajkot"), ("kerc", "belagavi"), ("tnerc", "coimbatore"), ("uppcl", "agra"))


def section(ex) -> dict:
    """results.json "solar": MSEDCL (Kolhapur archetype) every size and arrangement, with sweeps; the
    other tariffs behind the meter at 500 and 1,000 kWp (their net-metering rules are not modelled)."""
    from concurrent.futures import ThreadPoolExecutor
    from .tariff import load, zones
    with ThreadPoolExecutor(len(OTHER_SITES) + 1) as th:
        jobs = {"msedcl": th.submit(study, "msedcl", "kolhapur", SIZES_KWP, ("btm_zero_export", "net_metering"), ex)}
        for k, site in OTHER_SITES:
            jobs[k] = th.submit(study, k, site, (500, 1000), ("btm_zero_export",), ex)
        res = {k: j.result() for k, j in jobs.items()}
    sw = sweeps(res["msedcl"])
    sites = {}
    for k, site in [("msedcl", "kolhapur"), *OTHER_SITES]:
        prof = load_profile(site)
        z = None
        from .scenarios import TARIFF_IDS
        t = load(TARIFF_IDS[k])
        tot = day = 0.0
        for m in range(1, 13):
            v = prof["months"][str(m)]["mean"]
            dm = calendar.monthrange(2023, m)[1]
            tot += sum(v) * 0.25 * dm
            day += sum(x for i, x in enumerate(v) if 36 <= i < 68) * 0.25 * dm
        sites[site] = {"tariff": k, "kwh_per_kwp_year": prof["kwh_per_kwp_year"], "share_09_17_pct": 100 * day / tot,
                       "source": prof["source"], "database": prof["database"], "years": prof["years"],
                       "system": prof["system"]}
        del z, t
    for st in res.values():
        st.pop("_plans", None)
        for r in st["rows"]:
            r["arrangement_label"] = {"btm_zero_export": "behind the meter, zero export",
                                      "net_metering": "net metering (MSEDCL)"}[r["arrangement"]]
    return {
        "msedcl": res["msedcl"], "sweeps": sw, "other_tariffs": {k: res[k] for k, _s in OTHER_SITES}, "sites": sites,
        "assumptions": {
            "capex_rs_kwp": [CAPEX_RS_KWP, "ASSUMPTION, swept 32,000-48,000; installer quotes 30-50k/kW, REIL tender 45,000"],
            "om_rs_kwp_yr": [OM_RS_KWP_YR, "MERC RE Tariff Regs 2019 Reg 67 (utility-scale proxy); not escalated (ASSUMPTION)"],
            "life_yr": [LIFE_YR, "MERC RE Tariff Regs 2019 Reg 6.1(d)"],
            "discount": [DISCOUNT, "ASSUMPTION, swept 0.08-0.12"],
            "degradation_pct_yr": [0.8, "ASSUMPTION, swept 0.5-2.0 (All-India PV module survey 2018: field mean 1.22, rooftop 1.99)"],
            "export_units": "export offsets billed kVAh one for one (ASSUMPTION: NOT FOUND in the regulations)",
            "per_kwh_lines": "per-kWh lines (tax on sale) on net units (ASSUMPTION)",
            "carry_forward": "credit left in a month is valued at the year-end payout, Rs 2.82/kWh (ASSUMPTION: carry-forward to later months not modelled)",
            "zero_export_charge": "no MSEDCL charge on behind-the-meter, zero-export systems found (ASSUMPTION: none)",
            "planning_day": "plans are made on the p10 (cloudy) day and priced on the mean day",
            "days_off": "days off draw the standby load all day; PV then exports (net metering) or is curtailed (zero export)",
            "co2": "grid import x CEA weighted average; solar used on site is zero-emission (BEE CCTS para 17(i)); export earns nothing",
        },
        "scope": "MSEDCL: net metering by ToD zone (same zone first; C75 para 18.21 slot moves), grid support charge "
                 "Rs 1.42/kWh on generation, payout Rs 2.82/kWh; zero export. GERC, KERC, TNERC, UPPCL: behind the "
                 "meter, zero export only (their net-metering, net-billing and gross-metering rules are not modelled; "
                 "UPPCL industry has gross metering only, which leaves grid kWh unchanged).",
    }


def build_profiles(raw_dir: str | Path, out_dir: Path = PV_DIR, fetch: bool = False) -> dict:
    """data/pv/<site>.json from <raw_dir>/<site>_series_2005_2023_t10.json (PVGIS seriescalc); with
    `fetch`, download any that are missing from PVGIS first (no account)."""
    import urllib.request
    raw_dir, out = Path(raw_dir), {}
    raw_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    for site, (lat, lon) in SITES.items():
        f = raw_dir / f"{site}_series_2005_2023_t10.json"
        if not f.exists() and fetch:
            with urllib.request.urlopen(PVGIS_URL.format(lat=lat, lon=lon), timeout=300) as r:
                f.write_bytes(r.read())
        if f.exists():
            prof = derive_profiles(json.loads(f.read_text()), site)
            (out_dir / f"{site}.json").write_text(json.dumps(prof, indent=1))
            out[site] = prof["kwh_per_kwp_year"]
    return out

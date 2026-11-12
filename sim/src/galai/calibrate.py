"""Calibration from the bill, and the monthly savings check (docs/PRODUCT.md 3.3, 5).

calibrate(profile, bills, tonnage) fits what the bill can tell about a unit:

    E[i,z] = d_i * (b * h[i,z] + b0 * o[i,z]) + (T_i + d_i * c) * sum(m[i,k] for clock block k in zone z of bill i)

E[i,z]  kWh in ToD zone z of bill i (zone units x the bill's PF on a kVAh tariff)
d_i     operating days in the month; T_i good tonnes (owner)
h, o    hours of zone z inside and outside the shifts (owner's shift times)
b       base load in the shift, kW (moulding, sand plant, compressors ...)
b0      load outside the shifts on an operating day, kW (standby)
m[i,k]  warm melt kWh per good tonne in clock block k of bill i. Blocks are
        the shift's slots with the same ToD zone in every bill (07:00-09:00,
        09:00-17:00, 17:00-23:00 for MSEDCL and a 07-23 shift); heats run
        inside the shifts (rules.py). K = sum_k m[i,k] is the same for every
        bill; the spread over blocks is each bill's own, since the usual day
        spaces 13 heats differently from 17.
c       the usual day's cold-start (and holding) kWh, in good tonnes of warm
        melt: once per furnace start, not per tonne, so a fit across months
        would otherwise book it as base load.

All linear in (b, b0, m), solved with PuLP + HiGHS (one thread):
1. the bills fix how well any setting can fit them: the smallest worst-case
   residual on each bill's kWh, then on each zone's kWh;
2. settings within eps_total of every bill's kWh and eps_zone of every
   zone's (TOLERANCE, ZONE_TOLERANCE, or 1.25 x the best fit) are "consistent";
3. point estimate: least squares on the zones with the owner's hint (the
   cluster archetype) as a prior (SD), kept inside the consistent set;
4. range of every reported value: its min and max over the consistent
   settings (a zone's share by the Charnes-Cooper transform).

Bounds: K between 550 and 700 kWh per liquid tonne (BEE_MAP p.36,
UNIDO_CBE p.19-20) over a yield of 0.75 and 0.55 (SAM_K K5), times the shop's
own factor F for grade mix, furnace type and lid, from the evaluator on the
hint profile. b and b0 are at most the MD of any zone their hours touch.
Only melt kWh / yield is identified; the split uses the hint's yield (or the
owner's, `yield_known`).

savings(calibration, bill) reprices the calibrated baseline at the month's
tonnage, days, tariff and printed rates with tariff.bill() (the bill engine
the evaluator uses) and compares it with the bill: IPMVP Option C, whole
facility from the bill. The range is the LP min and max of the baseline over
the consistent fits.
"""

from __future__ import annotations

import calendar
import math
import time
from dataclasses import replace

import numpy as np
import pulp

from . import tariff as tariffs
from .baselines import as_moulds_come
from .bill import bill_tariff
from .evaluate import FLAT_CI, cold_starts, kwh_breakdown
from .profile import ShopProfile
from .shop import from_profile, window_of, window_slots
from .tariff import SLOT_H, SLOTS

MELT_KWH_T_LIQUID = (550.0, 700.0)    # inside BEE_MAP p.36 (580-800 liquid) and p.92 (580-850); UNIDO_CBE p.19-20 (600-700); SAM_K K5 550
CASTING_YIELD = (0.55, 0.75)          # SAM_K K5 p.2 (0.65), spec 7.1 sweep
TOLERANCE = 0.015                     # ASSUMPTION: a bill's kWh is matched within 1.5% (meter class 0.5S, tonnage as reported, furnace kWh/t drifting ~1% with tonnage)
TONNAGE_TOLERANCE = 0.05             # ASSUMPTION: a month's good tonnage as reported is within 5% of what its melting made (rejections, stock, whole heats)
ZONE_TOLERANCE = 0.03                 # ASSUMPTION: a zone's kWh within 3% of itself (one PF for every zone, day-to-day spread)
# Point estimate = least squares with these standard deviations (a Gaussian
# posterior mean): data rows against the zone noise, the hint as a prior.
SD = {
    "zone": 0.01,      # ASSUMPTION: a zone's kWh scatters ~1% around the model (one PF for all zones, day-to-day spread)
    "K": 0.10,         # ASSUMPTION: furnace kWh per good t known to ~10% before the bills (melt 550-700 kWh/t, yield 0.55-0.75)
    "b": 0.25,         # ASSUMPTION: base load ~25% (non-melt share of SEC ~20% [SAM_KOL p.18; BEE_MAP p.36], varies by shop)
    "b0": 0.5,         # ASSUMPTION: standby load, in units of the base-load prior (the off-shift zones fix it)
    "share": 0.10,     # ASSUMPTION: melt share per clock block within 10 points of the usual day's
}
OVERTIME_SLOTS = 4                    # ASSUMPTION: late heats may run up to 1 h past a shift's end
CONFIDENCE = ((0.05, "high"), (0.15, "medium"))   # half-width of the melt kWh/t range


# ---------------------------------------------------------------- data from bills
def _zone_kwh(b: dict, t: dict, pf_default: float) -> tuple[dict[str, float], float, float]:
    """kWh per zone, the month's kWh and the PF used."""
    if any(v is None for v in b["zone_units"].values()):
        raise ValueError(f"bill {b['month']}: zone units missing for "
                         f"{[z for z, v in b['zone_units'].items() if v is None]}")
    if t["billing_unit"] == "kVAh":
        pf = b["kwh"] / b["kvah"] if b.get("kvah") else (b.get("pf") or pf_default)
        return {z: u * pf for z, u in b["zone_units"].items()}, b["kwh"], pf
    return dict(b["zone_units"]), b["kwh"], b.get("pf") or pf_default


def _default_days(profile: ShopProfile, month: str) -> float:
    y, m = (int(x) for x in month.split("-"))
    return profile.operating_days * calendar.monthrange(y, m)[1] / (366 if calendar.isleap(y) else 365)


def _overtime(window) -> list[int]:
    """The hour after each shift ends, outside every shift: late heats run into it."""
    inside = set(window_slots(window))
    out = []
    for _a, b in window:
        out += [s % SLOTS for s in range(b, b + OVERTIME_SLOTS) if s % SLOTS not in inside and s % SLOTS not in out]
    return out


def _standby_hours(z: list[str], inside: set[int], d: float, days: float) -> dict[str, float]:
    """Standby hours per zone in the month, per operating day: outside the shifts on
    operating days, all day on days off (lighting, security, idle auxiliaries)."""
    labels = sorted(set(z))
    off = max(0.0, days - d)
    return {zl: SLOT_H * (d * sum(1 for s in range(SLOTS) if s not in inside and z[s] == zl)
                          + off * sum(1 for s in range(SLOTS) if z[s] == zl)) / d for zl in labels}


def _rows(profile: ShopProfile, bills: list[dict], tonnage, operating_days):
    """Per bill: zone kWh, base-load and standby hours per zone, and which
    zone each clock block falls in. Blocks are the slots heats may melt in
    (the shifts and the hour after each) grouped by their zone in every bill."""
    window = window_of(profile.shifts)
    shift = window_slots(window)
    inside = set(shift)
    over = _overtime(window)
    zs = []
    rows = []
    for i, b in enumerate(bills):
        t = tariffs.load(b["tariff_id"])
        month = int(b["month"][5:])
        z = tariffs.zones(t, month)
        zs.append(z)
        T = (tonnage[i] if tonnage and tonnage[i] is not None else b.get("tonnage"))
        if not T:
            raise ValueError(f"bill {b['month']}: tonnage (good castings in the month) is needed")
        d = (operating_days[i] if operating_days and operating_days[i] is not None else b.get("operating_days")) \
            or _default_days(profile, b["month"])
        days = b.get("days") or _days_in(b["month"])
        E, kwh, pf = _zone_kwh(b, t, profile.pf)
        labels = sorted(E)
        rows.append({
            "month": b["month"], "tariff_id": b["tariff_id"], "T": float(T), "d": float(d), "days": float(days),
            "pf": pf, "kwh": kwh, "E": E,
            "h": {zl: SLOT_H * sum(1 for s in shift if z[s] == zl) for zl in labels},
            "o": _standby_hours(z, inside, d, days),
            "ot": {zl: sum(1 for s in over if z[s] == zl) / max(1, len(over)) for zl in labels},
            "md": {zl: v for zl, v in (b.get("zone_md_kva") or {}).items() if v is not None},
            "billing_demand_kva": b.get("billing_demand_kva"),
            "md_counted_kva": (b.get("billing_demand_inputs") or {}).get("md_counted_kva"),
            "contract_demand_kva": b.get("contract_demand_kva"),
        })
    blocks: dict[tuple, list[int]] = {}
    for s in shift + over:
        blocks.setdefault((s in inside,) + tuple(z[s] for z in zs), []).append(s)
    blist = [{"slots": sl, "zones": list(sig[1:]), "overtime": not sig[0],
              "label": _label(sl) + ("" if sig[0] else " (overtime)")} for sig, sl in blocks.items()]
    for r, z in zip(rows, zs):
        r["block_zone"] = [z[bk["slots"][0]] for bk in blist]
    return rows, blist, window


def _label(slots: list[int]) -> str:
    """Clock ranges of a set of slots, e.g. "07:00-09:00"."""
    out, run = [], [slots[0]]
    for s in slots[1:]:
        if s == (run[-1] + 1) % SLOTS:
            run.append(s)
        else:
            out.append(run)
            run = [s]
    out.append(run)
    clock = lambda s: f"{s % SLOTS // 4:02d}:{s % 4 * 15:02d}"
    return ", ".join(f"{clock(r[0])}-{clock(r[-1] + 1)}" for r in out)


# ---------------------------------------------------------------- the shop's own factor
def melt_factor(profile: ShopProfile) -> dict:
    """From the shop's usual day: K = warm melt kWh per good tonne (per tonne
    melted, so whole-heat rounding does not enter); F = K / (reference melt
    kWh per liquid t x metal per good t), the grade mix, furnace type and lid;
    cold_t_day = the day's cold-start (and holding) kWh in good tonnes of warm
    melt. Cold starts come once per furnace start, not per tonne: a fixed daily
    furnace energy that a fit across months would otherwise book as base load."""
    shop = from_profile(profile)
    window = [tuple(w) for w in window_of(profile.shifts)]
    sched = _usual_day(shop, window)
    br = kwh_breakdown(sched, shop, window)
    melted = sum(shop.kind(h).t for h in sched)
    k = br["melt"] / melted * profile.metal_per_good_t
    m_ref = profile.grades[0].kwh_per_t
    return {"K": k, "F": k / (m_ref * profile.metal_per_good_t), "m_ref": m_ref,
            "cold_t_day": (br["cold_start"] + br["holding"]) / k, "cold_starts_day": len(cold_starts(sched, shop))}


def _usual_day(shop, window):
    """The shop's usual day (B2). If no rule-compliant one exists (a profile
    whose heats no longer fit the moulding line), the even spacing alone:
    only its kWh per tonne and its spread over the day are used here."""
    try:
        return as_moulds_come(shop, window)
    except RuntimeError:
        return as_moulds_come(shop, window, legacy=True)


# ---------------------------------------------------------------- the LPs
def _lp_solver():
    """HiGHS on one thread, from milp.highs (the thread rule in milp.py)."""
    from .milp import highs
    return highs()

class _Fit:
    """The feasible set: range rows lo <= a.x <= hi over x = (b, b0, mu_0..mu_n)."""

    def __init__(self, names: list[str], rows: list[tuple[dict, float, float]]):
        self.names, self.rows = names, rows

    def opt(self, obj: dict[str, float], maximize: bool, den: dict[str, float] | None = None) -> tuple[float, dict]:
        """max/min obj.x, or obj.x / den.x (Charnes-Cooper: y = u x, den.y = 1)."""
        prob = pulp.LpProblem("fit", pulp.LpMaximize if maximize else pulp.LpMinimize)
        y = {n: pulp.LpVariable(n, lowBound=0) for n in self.names}
        u = pulp.LpVariable("u", lowBound=0) if den else None
        scale = u if den else 1
        for k, (a, lo, hi) in enumerate(self.rows):
            e = pulp.lpSum(c * y[n] for n, c in a.items())
            if lo is not None:
                prob += e >= lo * scale, f"lo{k}"
            if hi is not None:
                prob += e <= hi * scale, f"hi{k}"
        if den:
            prob += pulp.lpSum(c * y[n] for n, c in den.items()) == 1, "den"
        prob += pulp.lpSum(c * y[n] for n, c in obj.items())
        status = prob.solve(_lp_solver())
        if pulp.LpStatus[status] != "Optimal":
            raise RuntimeError(f"calibration LP: {pulp.LpStatus[status]}")
        x = {n: (y[n].value() or 0.0) for n in self.names}
        if den:
            uv = u.value() or 0.0
            x = {n: v / uv if uv > 1e-12 else 0.0 for n, v in x.items()}
        return pulp.value(prob.objective), x

    def range(self, obj: dict[str, float], den: dict[str, float] | None = None) -> tuple[float, float]:
        return self.opt(obj, False, den)[0], self.opt(obj, True, den)[0]


# Variables: b, b0, and m{i}_{k} = furnace kWh per good tonne of bill i in
# block k. Each bill has its own pattern (it moves with the month's tonnage:
# the usual day spaces 13 heats differently from 17), but the furnace kWh per
# good tonne, sum_k m{i}_{k}, is the same in every bill.
def _names(fit: dict) -> list[str]:
    return ["b", "b0", "ot"] + [f"m{i}_{k}" for i in range(len(fit["rows"])) for k in range(fit["n_blocks"])]


def _K(fit: dict, i: int = 0) -> dict[str, float]:
    return {f"m{i}_{k}": 1.0 for k in range(fit["n_blocks"])}


def _mean_mu(fit: dict, k: int) -> dict[str, float]:
    n = len(fit["rows"])
    return {f"m{i}_{k}": 1.0 / n for i in range(n)}


def _coeffs(fit: dict, i: int, z: str) -> dict[str, float]:
    """Bill i's kWh in zone z, as coefficients on the variables."""
    r = fit["rows"][i]
    a = {"b": r["d"] * r["h"][z], "b0": r["d"] * r["o"][z], "ot": r["d"] * r["ot"][z]}
    for k in range(fit["n_blocks"]):
        if r["block_zone"][k] == z:
            a[f"m{i}_{k}"] = r["T"] + r["d"] * fit["cold_t_day"]
    return {n: c for n, c in a.items() if c}


def _value(a: dict[str, float], x: dict[str, float]) -> float:
    return sum(c * x[n] for n, c in a.items())


def _bounds(fit: dict) -> list[tuple[dict, float | None, float | None]]:
    rows = [(_K(fit), fit["K_lo"], fit["K_hi"])]
    for i in range(1, len(fit["rows"])):          # one furnace kWh per good tonne for every bill
        a = _K(fit, i)
        a.update({n: -1.0 for n in _K(fit)})
        rows.append((a, 0.0, 0.0))
    if fit["b_max"] is not None:
        rows.append(({"b": 1.0}, None, fit["b_max"]))
    if fit["b0_max"] is not None:
        rows.append(({"b0": 1.0}, None, fit["b0_max"]))
    if not any(r["o"][z] for r in fit["rows"] for z in r["o"]):
        rows.append(({"b0": 1.0}, None, 0.0))
    # non-melt load in the overtime hour (base load kept on for a late heat): at most the base load all hour
    rows.append(({"ot": 1.0, "b": -fit["ot_h"]}, None, 0.0))
    return rows


def _total(fit: dict, i: int) -> dict[str, float]:
    """Bill i's kWh over all zones, as coefficients."""
    out: dict[str, float] = {}
    for z in fit["rows"][i]["E"]:
        for n, c in _coeffs(fit, i, z).items():
            out[n] = out.get(n, 0.0) + c
    return out


def _zone_scale(r: dict, z: str) -> float:
    """What a zone's tolerance is a share of: its own kWh, at least 2% of the bill's."""
    return max(r["E"][z], 0.02 * r["kwh"])


def _slack(fit: dict, i: int, z: str | None = None) -> dict[str, float]:
    """The tonnage tolerance x the reported tonnes x melt kWh/t in zone z (all zones if None):
    what an error in the month's tonnage moves that energy by."""
    r = fit["rows"][i]
    return {f"m{i}_{k}": fit["tonnage_tolerance"] * r["T"] for k in range(fit["n_blocks"])
            if z is None or r["block_zone"][k] == z}


def _minus(a: dict, b: dict, sign: float) -> dict:
    out = dict(a)
    for n, c in b.items():
        out[n] = out.get(n, 0.0) + sign * c
    return out


def _band(a: dict, slack: dict, lo: float, hi: float) -> list[tuple[dict, float | None, float | None]]:
    """lo - slack.x <= a.x <= hi + slack.x, as two rows."""
    return [(_minus(a, slack, -1.0), None, hi), (_minus(a, slack, +1.0), lo, None)]


def _feasible(fit: dict) -> _Fit:
    """Every fit within eps_total of each bill's kWh and eps_zone of each
    zone's (plus what a tonnage error could move), inside the bounds."""
    rows = _bounds(fit)
    for i, r in enumerate(fit["rows"]):
        tot = sum(r["E"].values())
        rows += _band(_total(fit, i), _slack(fit, i), tot * (1 - fit["eps_total"]), tot * (1 + fit["eps_total"]))
        for z, e in r["E"].items():
            tol = fit["eps_zone"] * _zone_scale(r, z)
            rows += _band(_coeffs(fit, i, z), _slack(fit, i, z), e - tol, e + tol)
    return _Fit(_names(fit), rows)


def _best_rho(fit: dict, stage: str) -> float:
    """Smallest max relative residual (beyond what a tonnage error explains):
    "total" over each bill's kWh; "zone" over each zone's kWh, with the
    totals held within eps_total."""
    prob = pulp.LpProblem("cheb", pulp.LpMinimize)
    x = {n: pulp.LpVariable(n, lowBound=0) for n in _names(fit)}
    rho = pulp.LpVariable("rho", lowBound=0)
    lin = lambda a: pulp.lpSum(c * x[n] for n, c in a.items())
    for k, (a, lo, hi) in enumerate(_bounds(fit)):
        if lo is not None:
            prob += lin(a) >= lo, f"blo{k}"
        if hi is not None:
            prob += lin(a) <= hi, f"bhi{k}"
    for i, r in enumerate(fit["rows"]):
        tot = sum(r["E"].values())
        m, sl = lin(_total(fit, i)), lin(_slack(fit, i))
        if stage == "total":
            prob += m - sl - tot <= rho * tot, f"tp{i}"
            prob += tot - m - sl <= rho * tot, f"tn{i}"
            continue
        prob += m - sl <= tot * (1 + fit["eps_total"]), f"th{i}"
        prob += m + sl >= tot * (1 - fit["eps_total"]), f"tl{i}"
        for z, e in r["E"].items():
            m, sl = lin(_coeffs(fit, i, z)), lin(_slack(fit, i, z))
            sc = _zone_scale(r, z)
            prob += m - sl - e <= rho * sc, f"p{i}{z}"
            prob += e - m - sl <= rho * sc, f"n{i}{z}"
    prob += rho
    status = prob.solve(_lp_solver())
    if pulp.LpStatus[status] != "Optimal":
        raise RuntimeError(f"calibration: no fit inside the bounds ({pulp.LpStatus[status]}); check tonnage and shifts")
    return rho.value()


def _point(fit: dict, prior: dict) -> dict[str, float]:
    """Least squares on the zones (each against its own kWh), with a
    light pull toward the hint for what the bills cannot separate, inside the
    consistent fits."""
    nb, nr = fit["n_blocks"], len(fit["rows"])
    names = _names(fit)
    ls: list[tuple[dict, float, float]] = []          # (coeffs, target, weight): rows in standard deviations
    for i, r in enumerate(fit["rows"]):
        for z, e in r["E"].items():
            # each zone against its own kWh, so a small zone still counts; a tonnage
            # error moves the zone's melt share of it too
            melt_part = min(1.0, prior["K"] * r["T"] / max(r["kwh"], 1.0)) * r["E"][z]
            sd = math.hypot(SD["zone"] * _zone_scale(r, z), fit["tonnage_tolerance"] / 2 * melt_part)
            ls.append(({n: c / sd for n, c in _coeffs(fit, i, z).items()}, e / sd, 1.0))
    bs = max(prior["b"], 1.0)
    Kp = prior["K"]
    ls.append(({n: 1 / (SD["K"] * Kp) for n in _K(fit)}, 1 / SD["K"], 1.0))
    ls.append(({"b": 1 / (SD["b"] * bs)}, prior["b"] / (SD["b"] * bs), 1.0))
    ls.append(({"b0": 1 / (SD["b0"] * bs)}, 0.0, 1.0))
    ls.append(({"ot": 1 / (SD["b0"] * bs * max(fit["ot_h"], SLOT_H))}, 0.0, 1.0))
    for i in range(nr):       # melt spread over the shift as the usual day spreads it
        for k in range(nb):
            a = {f"m{i}_{j}": -prior["share"][k] / (SD["share"] * Kp) for j in range(nb)}
            a[f"m{i}_{k}"] += 1 / (SD["share"] * Kp)
            ls.append((a, 0.0, 1.0))
    idx = {n: j for j, n in enumerate(names)}
    # in scaled variables (each about 1), so the system is well conditioned
    sc = np.array([bs, bs, bs * max(fit["ot_h"], SLOT_H)] + [Kp] * (nr * nb))
    Q = np.zeros((len(names), len(names)))
    c = np.zeros(len(names))
    for a, tgt, wt in ls:
        v = np.zeros(len(names))
        for n, cf in a.items():
            v[idx[n]] = cf * sc[idx[n]]
        Q += 2 * wt * np.outer(v, v)
        c -= 2 * wt * tgt * v
    feas = _feasible(fit)
    A = np.zeros((len(feas.rows), len(names)))
    for j, (a, _lo, _hi) in enumerate(feas.rows):
        for n, cf in a.items():
            A[j, idx[n]] = cf * sc[idx[n]]
    lo = [lo for _a, lo, _h in feas.rows]
    hi = [hi for _a, _l, hi in feas.rows]
    # least squares with the equality rows (one furnace kWh/t for every bill) through
    # its KKT system; kept if it is inside the bounds
    eq = [j for j, (_a, l, h) in enumerate(feas.rows) if l is not None and h is not None and l == h]
    E = A[eq]
    kkt = np.block([[Q, E.T], [E, np.zeros((len(eq), len(eq)))]])
    rhs = np.concatenate([-c, [lo[j] for j in eq]])
    x = np.linalg.lstsq(kkt, rhs, rcond=None)[0][:len(names)]
    ax = A @ x
    if (x < -1e-9).any() or any((l is not None and v < l - 1e-7) or (h is not None and v > h + 1e-7)
                                for v, l, h in zip(ax, lo, hi)):
        # else the consistent fit nearest to it (L1 in the scaled variables).
        # HiGHS's QP solver stalls on this ill-conditioned problem, so no QP.
        target = {n: float(v) * sc[idx[n]] for n, v in zip(names, x)}
        x = np.array([v / sc[idx[n]] for n, v in _project(feas, target, sc, idx).items()])
    return dict(zip(names, (np.array(x) * sc).tolist()))


def _project(feas: _Fit, target: dict[str, float], sc, idx) -> dict[str, float]:
    """The point of the feasible set nearest to `target` (L1, each variable over its scale)."""
    prob = pulp.LpProblem("proj", pulp.LpMinimize)
    x = {n: pulp.LpVariable(n, lowBound=0) for n in feas.names}
    for k, (a, lo, hi) in enumerate(feas.rows):
        e = pulp.lpSum(c * x[n] for n, c in a.items())
        if lo is not None:
            prob += e >= lo, f"lo{k}"
        if hi is not None:
            prob += e <= hi, f"hi{k}"
    dev = []
    for n in feas.names:
        p, q = pulp.LpVariable(n + "_p", lowBound=0), pulp.LpVariable(n + "_q", lowBound=0)
        prob += x[n] - target[n] == p - q, f"d_{n}"
        dev.append((p + q) / float(sc[idx[n]]))
    prob += pulp.lpSum(dev)
    status = prob.solve(_lp_solver())
    if pulp.LpStatus[status] != "Optimal":
        raise RuntimeError(f"calibration point: {pulp.LpStatus[status]}")
    return {n: x[n].value() or 0.0 for n in feas.names}


# ---------------------------------------------------------------- calibrate
def calibrate(profile: ShopProfile | dict, bills: list[dict], tonnage: list[float] | None = None,
              operating_days: list[float] | None = None, yield_known: bool = False,
              tolerance: float = TOLERANCE, zone_tolerance: float = ZONE_TOLERANCE,
              tonnage_tolerance: float = TONNAGE_TOLERANCE) -> dict:
    """Fit the unit from 1-12 pre-Galai bills. See the module docstring.

    profile: the owner's hint (furnaces, supplies, shifts, grades, yield);
    its energy figures (base load, melt kWh) are only priors.
    tonnage / operating_days: per bill, override the bills' own fields.
    yield_known: the owner knows the casting yield, so melt kWh per liquid
    tonne is bounded directly (550-700) and not through the yield range.
    tonnage_tolerance: how far a month's reported good tonnage may be from
    what its melting made (default 5%; 1-2% if tonnage is weighed per heat).
    """
    t0 = time.perf_counter()
    profile = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    if not bills:
        raise ValueError("calibration needs at least one bill")
    rows, blocks, window = _rows(profile, bills, tonnage, operating_days)
    mf = melt_factor(profile)
    F, y = mf["F"], 1 / profile.metal_per_good_t
    if yield_known:
        K_lo, K_hi = (m * F / y for m in MELT_KWH_T_LIQUID)
    else:
        K_lo, K_hi = MELT_KWH_T_LIQUID[0] * F / CASTING_YIELD[1], MELT_KWH_T_LIQUID[1] * F / CASTING_YIELD[0]
    # base load runs in every shift hour, so no zone the shift touches can show an MD below it
    # (MD is printed in whole kVA; kW <= kVA)
    b_max = min((r["md"][z] + 0.5 for r in rows for z in r["md"] if r["h"].get(z)), default=None)
    b0_max = min((r["md"][z] + 0.5 for r in rows for z in r["md"] if r["o"].get(z)), default=None)
    fit = {"rows": rows, "n_blocks": len(blocks), "block_slots": [bk["slots"] for bk in blocks],
           "cold_t_day": mf["cold_t_day"], "tonnage_tolerance": tonnage_tolerance,
           "ot_h": len(_overtime(window)) * SLOT_H,
           "K_lo": K_lo, "K_hi": K_hi, "b_max": b_max, "b0_max": b0_max}
    rho_t = _best_rho(fit, "total")
    fit["eps_total"] = max(tolerance, 1.25 * rho_t)
    rho = _best_rho(fit, "zone")
    fit["eps_zone"] = max(zone_tolerance, 1.25 * rho)

    # prior: the hint's base load and furnace kWh, spread over the blocks as its usual day spreads them
    prior_share = _prior_share(profile, blocks, window)
    prior = {"K": mf["K"], "b": profile.base_load_kw, "share": prior_share}
    x = _point(fit, prior)
    feas = _feasible(fit)
    nb = len(blocks)
    mu = _K(fit)
    K = _value(mu, x)

    def rng(obj, den=None, value=None):
        lo, hi = feas.range(obj, den)
        return {"value": value, "low": lo, "high": hi}

    T_mean = sum(r["T"] for r in rows) / len(rows)
    d_mean = sum(r["d"] for r in rows) / len(rows)
    sh = len(window_slots(window)) * SLOT_H
    base_obj = {"b": d_mean * sh / T_mean, "b0": d_mean * (24 - sh) / T_mean}
    furnace = 1 + d_mean * fit["cold_t_day"] / T_mean        # cold starts on top of the warm melt
    fitted = {
        "melt_kwh_per_good_t": rng(mu, value=K),
        "base_kw": rng({"b": 1.0}, value=x["b"]),
        "off_shift_kw": rng({"b0": 1.0}, value=x["b0"]),
        "overtime_kwh_day": rng({"ot": 1.0}, value=x["ot"]),
        "base_kwh_per_good_t": rng(base_obj, value=sum(c * x[n] for n, c in base_obj.items())),
    }
    kr = fitted["melt_kwh_per_good_t"]
    fitted["furnace_kwh_per_good_t"] = {k: v * furnace for k, v in kr.items()}
    fitted["melt_kwh_per_t_liquid"] = {   # at the hint's yield
        "value": K * y / F, "low": max(MELT_KWH_T_LIQUID[0], kr["low"] * y / F),
        "high": min(MELT_KWH_T_LIQUID[1], kr["high"] * y / F), "at_yield": y}
    fitted["casting_yield"] = {   # what the yield could be, at the fitted kWh/t and any melt SEC in bounds
        "value": y, "low": max(CASTING_YIELD[0], MELT_KWH_T_LIQUID[0] * F / K),
        "high": min(CASTING_YIELD[1], MELT_KWH_T_LIQUID[1] * F / K), "given": yield_known}

    # the pattern: melt share per block, and per zone of the latest bill
    blocks_out = []
    for k, bk in enumerate(blocks):
        mk = _mean_mu(fit, k)
        r = rng(mk, mu, value=_value(mk, x) / K if K else 0.0)
        blocks_out.append({"label": bk["label"], "slots": bk["slots"], "zones": bk["zones"], "mu": _value(mk, x),
                           "share": r})
    last = rows[-1]
    pattern = {}
    for z in sorted(last["E"]):
        ks: dict[str, float] = {}
        for k in range(nb):
            if last["block_zone"][k] == z:
                ks.update(_mean_mu(fit, k))
        pattern[z] = rng(ks, mu, value=_value(ks, x) / K) if ks and K else {"value": 0.0, "low": 0.0, "high": 0.0}
    by_bill = [{"month": r["month"], "share": {z: sum(x[f"m{i}_{k}"] for k in range(nb) if r["block_zone"][k] == z) / K
                                               for z in sorted(r["E"])}} for i, r in enumerate(rows)]

    residuals = []
    for i, r in enumerate(rows):
        res = {z: _value(_coeffs(fit, i, z), x) - e for z, e in r["E"].items()}
        residuals.append({"month": r["month"], "kwh": {z: round(v, 1) for z, v in res.items()},
                          "pct_of_bill": {z: 100 * v / r["kwh"] for z, v in res.items()}})
    resid_pct = max(abs(v) for rr in residuals for v in rr["pct_of_bill"].values())

    half = (kr["high"] - kr["low"]) / 2 / K
    reasons = [f"melt kWh per good tonne known to +/-{100 * half:.0f}% from {len(rows)} bill(s)"]
    level = next((name for lim, name in CONFIDENCE if half <= lim), "low")
    spread = max(r["T"] / r["d"] for r in rows) / min(r["T"] / r["d"] for r in rows) - 1
    if len(rows) > 1 and level == "low" and spread < 4 * tonnage_tolerance:
        reasons.append(f"tonnage per day varies {100 * spread:.0f}% across the bills, against a "
                       f"{100 * tonnage_tolerance:.0f}% tolerance on reported tonnage: the monthly totals cannot "
                       f"separate base load from melt; the point values lean on the cluster prior")
    if len({round(r["T"] / r["d"], 3) for r in rows}) < 2:
        reasons.append("one tonnage level only, so base load and furnace kWh cannot be told apart from the bills; "
                       "add bills from months with different tonnage")
    if rho_t > 0.03 or rho > 0.10:
        reasons.append(f"bills fit no better than {100 * rho_t:.1f}% (totals) and {100 * rho:.1f}% (zones): "
                       f"check shift times and tonnage")
        level = {"high": "medium"}.get(level, "low")
    checks = _checks(fit, x, profile)
    if any(not c["ok"] for c in checks):
        level = {"high": "medium"}.get(level, "low")
        reasons += [c["detail"] for c in checks if not c["ok"]]

    calibration = {
        "fitted": fitted, "pattern": pattern, "pattern_by_bill": by_bill, "blocks": [{k: v for k, v in b.items() if k != "slots"}
                                                         for b in blocks_out],
        "confidence": level, "reasons": reasons, "residual_pct": resid_pct,
        "tolerance_pct": {"total": 100 * fit["eps_total"], "zone": 100 * fit["eps_zone"]},
        "bills": [r["month"] for r in rows],
    }
    cal_profile = _calibrated_profile(profile, x, K, mf, rows, calibration)
    return {
        **calibration, "residuals": residuals, "checks": checks,
        "profile": cal_profile.to_dict(),
        "nominal_profile": _nominal_profile(cal_profile, profile).to_dict(),
        "baseline": {"fit": fit, "x": x, "blocks": blocks_out, "pf": sum(r["pf"] for r in rows) / len(rows),
                     "md_counted_kva": _mean([r["md_counted_kva"] or r["billing_demand_kva"] for r in rows]),
                     "shifts": [list(s) for s in profile.shifts]},
        "seconds": time.perf_counter() - t0,
    }


def _mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _prior_share(profile: ShopProfile, blocks, window) -> list[float]:
    """Share of furnace kWh per block on the hint's usual day (B2)."""
    from .evaluate import load_kw
    shop = from_profile(profile)
    sched = _usual_day(shop, [tuple(w) for w in window])
    kw = load_kw(sched, shop, window)
    base = shop.base_kw
    melt = [max(0.0, k - base) if s in set(window_slots(window)) else 0.0 for s, k in enumerate(kw)]
    tot = sum(melt) or 1.0
    return [sum(melt[s] for s in bk["slots"]) / tot for bk in blocks]


def _checks(fit: dict, x: dict, profile: ShopProfile) -> list[dict]:
    """Zone MD against the fit: a zone with melting should show at least one furnace's draw."""
    out = []
    smallest = min(f.rated_kw for f in profile.furnaces if f.available)
    nb = fit["n_blocks"]
    K = _value(_K(fit), x)
    for i, r in enumerate(fit["rows"]):
        for z, md in r["md"].items():
            share = sum(x[f"m{i}_{k}"] for k in range(nb) if r["block_zone"][k] == z) / max(K, 1e-9)
            kw = md * r["pf"]
            if share > 0.05 and kw < x["b"] + 0.5 * smallest:
                out.append({"code": "md_low", "ok": False, "month": r["month"], "zone": z,
                            "detail": f"{r['month']} zone {z}: the fit melts {100 * share:.0f}% there but its MD "
                                      f"({md:.0f} kVA) is below base load plus half a furnace"})
            elif share < 0.01 and r["h"].get(z) and kw > x["b"] + 0.8 * smallest:
                out.append({"code": "md_high", "ok": False, "month": r["month"], "zone": z,
                            "detail": f"{r['month']} zone {z}: MD {md:.0f} kVA shows a furnace drawing, the fit "
                                      f"puts no melting there"})
            else:
                out.append({"code": "md", "ok": True, "month": r["month"], "zone": z,
                            "detail": f"{r['month']} zone {z}: MD {md:.0f} kVA agrees with the fit"})
    return out


def _calibrated_profile(p: ShopProfile, x: dict, K: float, mf: dict, rows, calibration) -> ShopProfile:
    """The hint with the fitted base load, standby load and furnace kWh (every
    grade scaled alike), the bills' PF and contract demand and mean tonnage."""
    s = K / mf["K"]            # warm melt kWh is linear in each grade's kWh/t
    out = replace(p, grades=tuple(replace(g, kwh_per_t=g.kwh_per_t * s) for g in p.grades))
    T_month = sum(r["T"] * 365 / 12 / _days_in(r["month"]) for r in rows) / len(rows)
    cd = rows[-1]["contract_demand_kva"] or p.contract_demand_kva
    src = dict(p.sources)
    for k in ("base_load_kw", "off_shift_kw", "grades", "pf", "contract_demand_kva", "good_t_month"):
        src[k] = f"calibrated from bills {', '.join(r['month'] for r in rows)}"
    return replace(out, base_load_kw=x["b"], off_shift_kw=x["b0"], pf=sum(r["pf"] for r in rows) / len(rows),
                   contract_demand_kva=cd, good_t_month=T_month, sources=src,
                   calibration={k: calibration[k] for k in ("fitted", "pattern", "confidence", "reasons",
                                                            "residual_pct", "bills")})


def _nominal_profile(cal: ShopProfile, hint: ShopProfile) -> ShopProfile:
    """The calibrated unit (its furnaces, shifts, tonnage, PF and contract demand from the bills) with the
    hint's sourced energy priors in place of the fitted ones: furnace kWh per tonne, base load, standby load.
    Retrofit effects (IGBT 9%, lid 3%, VFD 6.5%) are sourced as cuts on nominal energy, so the audit applies
    them here, not to a measured energy that may sit above nominal for reasons a retrofit does not fix."""
    src = dict(cal.sources)
    for k in ("base_load_kw", "off_shift_kw", "grades"):
        src[k] = f"nominal: the hint's prior ({hint.sources.get(k, 'profile default')})"
    return replace(cal, grades=hint.grades, base_load_kw=hint.base_load_kw, off_shift_kw=hint.off_shift_kw,
                   calibration=None, sources=src)


def _days_in(month: str) -> int:
    y, m = (int(v) for v in month.split("-"))
    return calendar.monthrange(y, m)[1]


# ---------------------------------------------------------------- monthly savings check
def savings(calibration: dict, bill: dict, tonnage: float | None = None, operating_days: float | None = None,
            profile: ShopProfile | dict | None = None) -> dict:
    """This month's bill against the calibrated baseline, repriced at this
    month's tonnage, days, tariff and printed rates (docs/PRODUCT.md 3.3)."""
    prof = profile or calibration["profile"]
    prof = ShopProfile.from_dict(prof) if isinstance(prof, dict) else prof
    base = calibration["baseline"]
    T = tonnage if tonnage is not None else bill.get("tonnage")
    if not T:
        raise ValueError("savings: this month's tonnage (good castings) is needed")
    d = operating_days if operating_days is not None else (bill.get("operating_days")
                                                           or _default_days(prof, bill["month"]))
    t = bill_tariff(bill) if bill.get("rates") else tariffs.load(bill["tariff_id"])
    month = int(bill["month"][5:])
    zl = tariffs.zones(t, month)
    window = window_of([tuple(s) for s in base["shifts"]])
    inside = set(window_slots(window))
    labels = sorted(set(zl))
    h = {z: SLOT_H * sum(1 for s in inside if zl[s] == z) for z in labels}
    o = _standby_hours(zl, inside, d, bill.get("days") or _days_in(bill["month"]))
    blocks = base["blocks"]

    over = _overtime(window)

    def coeffs(z):     # this month's kWh in zone z, linear in the fit's variables
        a = {"b": d * h[z], "b0": d * o[z], "ot": d * sum(1 for s in over if zl[s] == z) / max(1, len(over))}
        for k, bk in enumerate(blocks):
            frac = sum(1 for s in bk["slots"] if zl[s] == z) / len(bk["slots"])
            if frac:
                for n, cf in _mean_mu(base["fit"], k).items():
                    a[n] = a.get(n, 0.0) + (T + d * base["fit"]["cold_t_day"]) * frac * cf
        return a

    x = base["x"]
    E = {z: sum(c * x[n] for n, c in coeffs(z).items()) for z in labels}
    pf_b = base["pf"]
    kvah = t["billing_unit"] == "kVAh"
    ec = (bill.get("rates") or {}).get("energy")
    cd = bill.get("contract_demand_kva") or prof.contract_demand_kva
    hours = 24 * (bill.get("days") or _days_in(bill["month"]))
    # baseline billed demand: the usual counted MD, with this month's ratchet and CD floor (the same history)
    bdi = bill.get("billing_demand_inputs") or {}
    rule = t["billing_demand"]
    floor = rule["cd_floor_pct"] / 100 * cd
    # the usual MD: the mean measured MD of the pre-Galai months whose usual day ran as many heats as
    # this month's (a month's MD is set by its heaviest day type, and one trip can lift it, so one
    # month is too noisy an anchor); with none, the nearest heat count's, moved by how the usual
    # day's modelled peak moves between the two (evaluator, calibrated profile).
    rows = [r for r in base["fit"]["rows"] if (r.get("md_counted_kva") or r.get("billing_demand_kva"))]
    if rows:
        heats = lambda tt, dd: from_profile(replace(prof, good_t_month=tt / dd * prof.operating_days / 12)).heats
        md_of = lambda r: r.get("md_counted_kva") or r["billing_demand_kva"]
        n_now = heats(T, d)
        by_n: dict[int, list] = {}
        for r in rows:
            by_n.setdefault(heats(r["T"], r["d"]), []).append(r)
        if n_now in by_n:
            grp, scale = by_n[n_now], 1.0
            md_base = sum(md_of(r) for r in grp) / len(grp)
        else:
            n_near = min(by_n, key=lambda n: abs(n - n_now))
            grp = by_n[n_near]
            r0 = min(grp, key=lambda r: abs(r["T"] / r["d"] - T / d))
            peak_near = _usual_peak_kva(prof, r0["T"], r0["d"], t, int(r0["month"][5:]))
            scale = _usual_peak_kva(prof, T, d, t, month) / peak_near if peak_near else 1.0
            md_base = sum(md_of(r) for r in grp) / len(grp) * scale
        md_lo, md_hi = min(md_of(r) for r in grp) * scale, max(md_of(r) for r in grp) * scale
    else:
        md_base = md_lo = md_hi = base["md_counted_kva"] or 0.0
    # billed as the actual bill is, in whole kVA where the tariff rounds, so rounding favours neither side
    bd_of = lambda md: tariffs.bill_kva(t, max(md, bdi.get("ratchet_kva") or 0.0, floor, rule.get("min_kva", 0.0)))
    bd_base = bd_of(md_base)
    # the comparable months' MD spread (one trip can set a month's MD), as a range on the demand charge
    duty = 1 + t["duty"]["pct"] / 100 * ("demand" in t["duty"]["base"])
    dem = lambda md: tariffs.demand_rs(t, bd_of(md)) * duty + tariffs.excess_demand_rs(t, md, cd, bd_of(md))
    md_spread = (dem(md_lo) - dem(md_base), dem(md_hi) - dem(md_base))

    def price(Ez):
        units = {z: (Ez[z] / pf_b if kvah else Ez[z]) for z in labels}
        return tariffs.bill(t, month, units, kwh=sum(Ez.values()), billing_demand_kva=bd_base,
                            energy_charge=ec, contract_demand_kva=cd, hours=hours, md_kva=md_base)

    bb = price(E)
    # cost per kWh in each zone (the bill is linear in the units, LF incentive aside)
    unit_rs = {}
    for z in labels:
        e2 = dict(E)
        e2[z] += 1000.0
        unit_rs[z] = (price(e2)["total"] - bb["total"]) / 1000.0
    feas = _feasible(base["fit"])
    obj: dict[str, float] = {}
    for z in labels:
        for n, c in coeffs(z).items():
            obj[n] = obj.get(n, 0.0) + c * unit_rs[z]
    lo, hi = feas.range(obj)
    shift_rs = bb["total"] - sum(obj.get(n, 0.0) * x.get(n, 0.0) for n in obj)   # demand and fixed lines

    actual_total = bill["charges"].get("total")
    if actual_total is None:
        raise ValueError("savings: the bill's total is needed")
    act_units = bill["zone_units"]
    act_total_units = sum(act_units.values())
    base_units = {z: (E[z] / pf_b if kvah else E[z]) for z in labels}
    base_total_units = sum(base_units.values())
    kwh_act, kwh_base = bill["kwh"], sum(E.values())
    bands = {b["zone"]: b for b in tariffs.season(t, month)["bands"]}
    zone_rows = {z: {"actual_pct": 100 * act_units.get(z, 0) / act_total_units,
                     "baseline_pct": 100 * base_units[z] / base_total_units,
                     "hours": _band_hours(t, month, z)} for z in labels}
    for z in labels:
        zone_rows[z]["shift_pp"] = zone_rows[z]["actual_pct"] - zone_rows[z]["baseline_pct"]
    saving = bb["total"] - actual_total
    out = {
        "month": bill["month"], "tariff_id": t["id"], "tonnage": T, "operating_days": d,
        "actual_rs": actual_total, "baseline_rs": bb["total"],
        "saving_rs": saving, "saving_pct": 100 * saving / bb["total"],
        "saving_range_rs": [lo + shift_rs + md_spread[0] - actual_total, hi + shift_rs + md_spread[1] - actual_total],
        "rs_t": {"actual": actual_total / T, "baseline": bb["total"] / T},
        "kwh_t": {"actual": kwh_act / T, "baseline": kwh_base / T},
        "tco2_t": {"actual": kwh_act * FLAT_CI / 1e3 / T, "baseline": kwh_base * FLAT_CI / 1e3 / T},
        "billing_demand_kva": {"actual": bill["billing_demand_kva"], "baseline": bd_base},
        "zones": zone_rows,
        "baseline_bill": {k: round(v, 2) for k, v in bb.items()},
        "normalised": ["tonnage (good castings)", "operating days", "tariff and printed rates of this month",
                       "ToD season", "ratchet and contract-demand floor (the same history for both)",
                       "peak demand: the mean MD of pre-Galai months with as many heats a day (else scaled by "
                       "the usual day's modelled peak)"],
        "not_normalised": ["product and grade mix", "casting yield changes", "new or removed equipment",
                           "power factor (a better PF lowers kVAh and counts as saving)",
                           "the month's mix of heavy and light days"],
        "confidence": calibration["confidence"],
    }
    if kvah and bill.get("kvah"):
        pf_act = bill["kwh"] / bill["kvah"]
        out["pf"] = {"actual": pf_act, "baseline": pf_b,
                     "effect_rs": (bill["kwh"] / pf_b - bill["kvah"]) * sum(unit_rs.values()) / len(unit_rs) * pf_b}
    # the recorded MD of every month at hand, for the contract-demand rule shared with the auditor's flag
    md_history = [max(r["md"].values()) for r in base["fit"]["rows"] if r.get("md")]
    out["action"] = _action(out, bill, t, month, bands, md_history)
    return out


def _usual_peak_kva(p: ShopProfile, good_t: float, days: float, t: dict, month: int) -> float:
    """Highest kVA outside the tariff's MD-excluded zones on the usual day of a
    month with this tonnage (its heavier day type: whole heats rounded up)."""
    from .evaluate import load_kw
    q = replace(p, good_t_month=good_t / days * p.operating_days / 12)
    shop = from_profile(q)
    window = [tuple(w) for w in window_of(q.shifts)]
    kw = load_kw(_usual_day(shop, window), shop, window)
    excl = set(t["billing_demand"].get("md_excluded_zones", []))
    return max((k / shop.pf for k, z in zip(kw, tariffs.zones(t, month)) if z not in excl), default=0.0)


def _band_hours(t: dict, month: int, zone: str) -> str:
    bands = [b for b in tariffs.season(t, month)["bands"] if b["zone"] == zone]
    return ", ".join(f"{b['start_h']:02.0f}:00-{b['end_h']:02.0f}:00" for b in bands)


def _action(out: dict, bill: dict, t: dict, month: int, bands: dict, md_history: list[float] = ()) -> dict:
    """One recommended action, in plain words, with its code and the numbers in
    the text as `params`, so the UI can word it in any language."""
    bdi = bill.get("billing_demand_inputs") or {}
    rule = t["billing_demand"]
    cd = bill.get("contract_demand_kva")
    md = bdi.get("md_counted_kva")
    bd = out["billing_demand_kva"]
    dear = max(bands, key=lambda z: bands[z]["value"])
    cheap = min(bands, key=lambda z: bands[z]["value"])
    zd = out["zones"].get(dear, {})
    if md is not None and bd["actual"] > bd["baseline"] + 1 and md >= bd["actual"] - 0.5:
        return {"code": "peak", "params": {"billing_demand_kva": bd["actual"]},
                "text": f"Billed demand rose to {bd['actual']:.0f} kVA, set by this month's peak: "
                        f"keep the furnaces from drawing full power together."}
    if zd and zd["shift_pp"] > -1 and zd["actual_pct"] > 5:
        return {"code": "move_heats",
                "params": {"dear_zone": dear, "dear_hours": zd["hours"], "dear_pct": zd["actual_pct"],
                           "cheap_zone": cheap, "cheap_hours": _band_hours(t, month, cheap)},
                "text": f"Zone {dear} ({zd['hours']}) still carries {zd['actual_pct']:.0f}% of "
                        f"units: move the heats that melt then into zone {cheap} "
                        f"({_band_hours(t, month, cheap)})."}
    if cd and md is not None and bd["actual"] <= rule["cd_floor_pct"] / 100 * cd + 0.5:
        # the auditor's rule (contract.py): the lowest contract demand whose cap, CD less the planning headroom,
        # keeps every month's recorded MD inside it; the saving is this month's demand charge at the new floor
        from .contract import safe_cd
        new_cd = max(safe_cd([x for x in (bill.get("md_kva") or md, *md_history) if x]),
                     (t.get("contract_demand_change") or {}).get("min_kva") or 0.0)
        bd_new = tariffs.bill_kva(t, max(md, bdi.get("ratchet_kva") or 0.0, rule["cd_floor_pct"] / 100 * new_cd,
                                         rule.get("min_kva", 0.0)))
        per_month = tariffs.demand_rs(t, bd["actual"]) - tariffs.demand_rs(t, bd_new)
        if new_cd < cd and per_month > 0:
            return {"code": "contract_demand",
                    "params": {"floor_pct": rule["cd_floor_pct"], "contract_demand_kva": cd, "md_kva": md,
                               "new_contract_demand_kva": new_cd, "rs_month_before_duty": per_month},
                    "text": f"Billed demand sits at {rule['cd_floor_pct']}% of the {cd:.0f} kVA contract demand while "
                            f"the peak was {md:.0f} kVA: ask the DISCOM to lower contract demand to about "
                            f"{new_cd:.0f} kVA (about Rs {per_month:,.0f} a month before duty)."}
    return {"code": "keep", "params": {}, "text": "Keep to the plan: this bill shows the shift is holding."}


# ---------------------------------------------------------------- end to end
def bill_to_plan(bill_src, profile: ShopProfile | dict, tonnage: float, operating_days: float | None = None,
                 date: str | None = None) -> dict:
    """Bill PDF (or its text, or a Bill record) to calibrated profile to the first plan, timed (P2)."""
    from .bill import read_bill
    from .planning import plan_day
    t0 = time.perf_counter()
    b = bill_src if isinstance(bill_src, dict) else read_bill(bill_src)
    t1 = time.perf_counter()
    cal = calibrate(profile, [b], tonnage=[tonnage], operating_days=[operating_days])
    t2 = time.perf_counter()
    plan = plan_day(cal["profile"], b["tariff_id"], date)
    t3 = time.perf_counter()
    return {"bill": b, "calibration": cal, "plan": plan,
            "seconds": {"read": t1 - t0, "calibrate": t2 - t1, "plan": t3 - t2, "total": t3 - t0}}

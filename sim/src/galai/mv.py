"""Measurement and verification of savings from the bills (docs/PRODUCT.md 3.3, P8).

Whole-facility measurement from the utility bill, in the manner of IPMVP Option C, with the savings
uncertainty of ASHRAE Guideline 14:

1. Baseline period: the pre-Galai bills (by default the ones the unit was calibrated on). Each is
   repriced with the reporting month's tariff and printed rates (tariff.bill), so a tariff change is a
   routine adjustment, not a saving.
2. Baseline model, fitted on those bills by least squares with no intercept (both terms scale):
       y = a x operating days + b x good tonnes
   once for the bill's kWh, once for its billed units (kVAh on a kVAh tariff) and once for its repriced
   cost in Rs, and once per ToD zone for the zone shares. Fit statistics: R2, CV(RMSE) and NMBE (with n - p
   degrees of freedom), lag-1 autocorrelation of the residuals.
3. Reporting months: the model at the month's tonnage and days is what the unit would have used and paid
   without Galai; the bill is what it did. Avoided = baseline - actual, per month and in total.
4. Uncertainty of the total (ASHRAE Guideline 14-2014, as restated by Touzani, Granderson, Jump and
   Rebello, LBNL, eq. 9 and 13; the 1.26 factor is Reddy and Claridge 2000's):
       dS = 1.26 t(1 - alpha/2, n - p) (E_post / (m E_pre_mean)) sqrt(MSE (n/n') (1 + 2/n') m)
   with n' = n (1 - rho) / (1 + rho) for lag-1 autocorrelation rho > 0 (else n' = n). FSU = dS / S.
5. Decomposition of each month's Rs saving: the ToD shift (this month's units at the baseline zone
   shares against its actual shares), the demand charge (the baseline billed demand against the
   actual) and the rest (energy volume). The ToD part is read from the zone shares, which vary much less
   month to month than total energy, so it is known far more tightly than the total.
6. Shared savings invoice: `share` of the avoided cost (team business model, Phase 1 deck, slide 10:
   "Foundry shares 20% of metered savings"), on the point estimate and on the lower bound.

Development check, before the floor's moulding line (Nov 2026; the fleet's coverage now is
data/mv_coverage.json, mv_coverage.py): synthetic bills (tests/test_mv.py: 12 baseline months, 3 months on
Galai's plan, 1% noise on each zone, the true saving known from the same months run the usual way), 40 draws:
    first version (days + tonnes; demand charge inside the cost regression): the 90% interval held the true
        saving 39 times, but the point estimate ran 6.8% of the saving high (Rs 23,199 over 3 months, 3.2
        standard errors). Two causes: a heavy pre month's demand spike above the contract-demand floor was
        spread over every month by the tonnage regression (about Rs 5,600 a month), and standby on days off
        had no term (about 144 kWh a month, seen noise-free).
    this version (days + tonnes + calendar days; energy lines regressed, demand from the median counted MD
        under the month's rule): 39 of 40 inside, mean error 1.4% of the saving (Rs 4,586, 0.8 standard
        errors, not distinguishable from zero); median FSU 43% at 90% confidence either way.
The invoice is billed on the lower bound by default, not on the point estimate. The lower bound can still sit
above the true saving; mv_coverage.py measures how often over simulated years.

Acceptance (stated, not enforced): FEMP M&V Guidelines 5.0 (2024) p. 25: Option C wants at least 12
baseline months and 9 reporting months, and savings above about 10-15% of monthly use, else they risk
being lost in the noise; LBNL M&V 2.0 guidance (2019): CV(RMSE) < 25%, NMBE < 0.5%, FSU <= 25% good
and 25-50% possibly acceptable at 80-90% confidence; Guideline 14: uncertainty below 50% of savings at
68% confidence.
"""

from __future__ import annotations

import calendar
import math

import numpy as np

from . import tariff as tariffs
from .bill import bill_tariff

SHARE = 0.20
SHARE_LABEL = "team business model (Phase 1 deck, slide 10: 'Foundry shares 20% of metered savings')"
CONFIDENCE = 0.90                 # LBNL M&V 2.0 guidance: 80-90%
P = 3                             # model parameters (operating days, good tonnes, calendar days)
SOURCES = {
    "IPMVP": "EVO, International Performance Measurement and Verification Protocol, Core Concepts (2016) and "
             "Vol. I (EVO 10000-1:2012): Option C, whole facility",
    "FEMP5": "US DOE FEMP, M&V Guidelines: Measurement and Verification for Federal Energy Projects, version 5.0 "
             "(2024), section 4.4, pp. 24-26 (https://www.energy.gov/sites/default/files/2024-10/mv_guide_5_0.pdf)",
    "G14": "ASHRAE Guideline 14-2014, Measurement of Energy, Demand and Water Savings, section 4.2.11 "
           "(with the 2019 and 2024 errata)",
    "LBNL_FSU": "Touzani, Granderson, Jump, Rebello, Evaluation of Methods to Assess the Uncertainty in Estimated "
                "Energy Savings, LBNL, eq. 9 and 13 "
                "(https://eta-publications.lbl.gov/sites/default/files/evaluation_of_methods_-_granderson.pdf)",
    "RC2000": "Reddy and Claridge, Uncertainty of 'measured' energy savings from statistical baseline models, "
              "HVAC&R Research 6(1), 2000, pp. 3-20 (the 1.26 factor)",
    "LBNL_MV2": "LBNL, M&V 2.0 acceptance criteria and documentation guidance, 2019 "
                "(https://bies.lbl.gov/sites/default/files/AcceptanceCriteriaAndDocumentation%202019%2006%2030.pdf)",
}


# ---------------------------------------------------------------- Student's t without scipy
def _betacf(a: float, b: float, x: float) -> float:
    """Continued fraction for the regularized incomplete beta (Lentz)."""
    tiny, eps = 1e-300, 1e-14
    c, d = 1.0, 1.0 - (a + b) * x / (a + 1)
    d = 1 / (d if abs(d) > tiny else tiny)
    h = d
    for m in range(1, 300):
        m2 = 2 * m
        aa = m * (b - m) * x / ((a + m2 - 1) * (a + m2))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > tiny else tiny)
        c = 1 + aa / c
        c = c if abs(c) > tiny else tiny
        h *= d * c
        aa = -(a + m) * (a + b + m) * x / ((a + m2) * (a + m2 + 1))
        d = 1 + aa * d
        d = 1 / (d if abs(d) > tiny else tiny)
        c = 1 + aa / c
        c = c if abs(c) > tiny else tiny
        delta = d * c
        h *= delta
        if abs(delta - 1) < eps:
            break
    return h


def _ibeta(a: float, b: float, x: float) -> float:
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    lb = math.lgamma(a + b) - math.lgamma(a) - math.lgamma(b) + a * math.log(x) + b * math.log(1 - x)
    if x < (a + 1) / (a + b + 2):
        return math.exp(lb) * _betacf(a, b, x) / a
    return 1 - math.exp(lb) * _betacf(b, a, 1 - x) / b


def t_cdf(t: float, df: float) -> float:
    p = 0.5 * _ibeta(df / 2, 0.5, df / (df + t * t))
    return 1 - p if t > 0 else p


def t_ppf(q: float, df: float) -> float:
    """Quantile of Student's t (bisection on the CDF)."""
    lo, hi = -1e3, 1e3
    for _ in range(200):
        mid = (lo + hi) / 2
        if t_cdf(mid, df) < q:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


# ---------------------------------------------------------------- the baseline model
def _x(b: dict) -> tuple[float, float, float]:
    """Operating days (base load), good tonnes (melting) and calendar days (standby runs on days off too)."""
    if not b.get("tonnage") or not b.get("operating_days"):
        raise ValueError(f"bill {b['month']}: tonnage and operating days are needed")
    y, m = (int(v) for v in b["month"].split("-"))
    return float(b["operating_days"]), float(b["tonnage"]), float(b.get("days") or calendar.monthrange(y, m)[1])


def fit(X: np.ndarray, y: np.ndarray) -> dict:
    """Least squares y = X beta, no intercept, with Guideline 14's fit statistics."""
    n, p = len(y), X.shape[1]
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    yhat = X @ beta
    r = y - yhat
    dof = max(n - p, 1)
    mse = float(r @ r) / dof
    ybar = float(y.mean())
    ss_tot = float(((y - ybar) ** 2).sum())
    rho = float(np.corrcoef(r[:-1], r[1:])[0, 1]) if n > 3 and r[:-1].std() > 0 and r[1:].std() > 0 else 0.0
    rho = 0.0 if math.isnan(rho) else rho
    return {"beta": beta.tolist(), "n": n, "p": p, "dof": dof, "mse": mse, "mean": ybar,
            "r2": 1 - float(r @ r) / ss_tot if ss_tot > 0 else None,
            "cv_rmse_pct": 100 * math.sqrt(mse) / ybar if ybar else None,
            "nmbe_pct": 100 * float(r.sum()) / (dof * ybar) if ybar else None,
            "rho": rho, "n_eff": n * (1 - rho) / (1 + rho) if rho > 0 else float(n), "residuals": r.tolist()}


def uncertainty(model: dict, predicted_total: float, m: int, confidence: float) -> float:
    """Guideline 14 (eq. 13 of the LBNL restatement): half-width of the interval on the total savings."""
    n, ne = model["n"], model["n_eff"]
    t = t_ppf(1 - (1 - confidence) / 2, model["dof"])
    ratio = predicted_total / (m * model["mean"]) if model["mean"] else 1.0
    return 1.26 * t * ratio * math.sqrt(model["mse"] * (n / ne) * (1 + 2 / ne) * m)


# ---------------------------------------------------------------- repricing
def _reprice(b: dict, t: dict, month: int, billing_demand_kva: float | None = None,
             md_kva: float | None = None) -> float:
    """What bill b would have cost under tariff t (and its printed rates) in `month`'s ToD season;
    billing_demand_kva=0 gives the energy lines alone (every line but the demand charge and its duty).
    md_kva, the recorded MD, adds the tariff's charge for demand above contract demand (and stops
    the load-factor incentive); None leaves it out."""
    bands = {x["zone"] for x in tariffs.season(t, month)["bands"]}
    m = month if set(b["zone_units"]) <= bands else int(b["month"][5:])
    days = b.get("days") or 30
    bd = b["billing_demand_kva"] if billing_demand_kva is None else billing_demand_kva
    return tariffs.bill(t, m, b["zone_units"], kwh=b["kwh"], billing_demand_kva=bd,
                        energy_charge=(t.get("_rates") or {}).get("energy"),
                        contract_demand_kva=b.get("contract_demand_kva"), hours=24 * days, md_kva=md_kva)["total"]


def _recorded_md(b: dict) -> float:
    """The month's recorded MD in all hours, what the excess-demand charge is measured on (else the counted MD)."""
    return float(b.get("md_kva") or _counted_md(b))


def _counted_md(b: dict) -> float:
    """The month's recorded MD in the zones the tariff counts (else its billed demand)."""
    return float((b.get("billing_demand_inputs") or {}).get("md_counted_kva") or b.get("md_kva")
                 or b["billing_demand_kva"])


def _billed_demand(t: dict, md: float, b: dict) -> float:
    """Billed demand for an MD under this month's rule: its floor on contract demand, its ratchet as printed."""
    rule = t["billing_demand"]
    cd = b.get("contract_demand_kva") or 0.0
    ratchet = (b.get("billing_demand_inputs") or {}).get("ratchet_kva") or 0.0
    return max(md, ratchet, rule["cd_floor_pct"] / 100 * cd, rule.get("min_kva", 0.0))


def _tariff_of(b: dict) -> dict:
    t = bill_tariff(b) if b.get("rates") else tariffs.load(b["tariff_id"])
    t["_rates"] = b.get("rates") or {}
    return t


def _units(b: dict) -> float:
    return float(sum(b["zone_units"].values()))


# ---------------------------------------------------------------- the report
def report(pre: list[dict], post: list[dict], share: float = SHARE, confidence: float = CONFIDENCE,
           synthetic: bool | None = None, invoice_on: str = "lower_bound") -> dict:
    """The M&V savings report: pre-period (baseline) bills and reporting-period bills, each a Bill record
    with tonnage and operating_days. Plain dict; see the module docstring for the method."""
    if len(pre) < P + 1:
        raise ValueError(f"the baseline needs at least {P + 1} bills with tonnage (12 or more for Option C)")
    if not post:
        raise ValueError("no reporting-period bill")
    pre = sorted(pre, key=lambda b: b["month"])
    post = sorted(post, key=lambda b: b["month"])
    X = np.array([_x(b) for b in pre])
    kwh_model = fit(X, np.array([float(b["kwh"]) for b in pre]))
    unit_model = fit(X, np.array([_units(b) for b in pre]))
    zones = sorted({z for b in pre for z in b["zone_units"]})
    zone_models = {z: fit(X, np.array([float(b["zone_units"].get(z, 0.0)) for b in pre])) for z in zones}
    if invoice_on not in ("lower_bound", "point"):
        raise ValueError("invoice_on is 'lower_bound' or 'point'")
    md_pre = [_counted_md(b) for b in pre]
    rec_pre = [_recorded_md(b) for b in pre]      # for the excess-demand charge, on both sides

    months, cost_models = [], {}
    for b in post:
        t = _tariff_of(b)
        mon = int(b["month"][5:])
        # the baseline cost model is refitted at this month's tariff: every pre bill repriced with it
        key = (t["id"], tuple(sorted((t["_rates"] or {}).items())), mon)
        if key not in cost_models:      # the energy lines only: demand is not linear in tonnage (a floor, spikes)
            cost_models[key] = fit(X, np.array([_reprice(p, t, mon, billing_demand_kva=0.0) for p in pre]))
        cm = cost_models[key]
        x = np.array(_x(b))
        base_kwh = float(x @ np.array(kwh_model["beta"]))
        base_units = float(x @ np.array(unit_model["beta"]))
        md_act = _recorded_md(b)
        act_rs = float(b["charges"]["total"]) if (b.get("charges") or {}).get("total") is not None \
            else _reprice(b, t, mon, md_kva=md_act)
        # demand: the baseline's billed demand is the median counted MD of the baseline months, put through this
        # month's rule (floor on contract demand, printed ratchet); the months' spread widens the interval.
        # Any charge for demand above contract demand is in the demand part on both sides: the baseline's at
        # the median recorded MD of the baseline months, the actual month's at its own recorded MD.
        dem = lambda md, rec: _reprice(b, t, mon, _billed_demand(t, md, b), md_kva=rec) - _reprice(b, t, mon, 0.0)
        bd_base = _billed_demand(t, float(np.median(md_pre)), b)
        dem_base = dem(float(np.median(md_pre)), float(np.median(rec_pre)))
        dem_act = _reprice(b, t, mon, md_kva=md_act) - _reprice(b, t, mon, 0.0)
        dem_pre = [dem(md, rec) for md, rec in zip(md_pre, rec_pre)]
        tq_d = t_ppf(1 - (1 - confidence) / 2, max(len(pre) - 1, 1))
        dem_half = tq_d * float(np.std(dem_pre, ddof=1)) * math.sqrt(1 + 1 / len(pre)) if len(pre) > 1 else 0.0
        base_rs = float(x @ np.array(cm["beta"])) + dem_base
        # decomposition, all through the bill engine on this month's tariff
        zu = {z: max(0.0, float(x @ np.array(zone_models[z]["beta"]))) for z in zones}
        tot = sum(zu.values()) or 1.0
        base_share = {z: v / tot for z, v in zu.items()}
        act_units = _units(b)
        act_share = {z: b["zone_units"].get(z, 0.0) / act_units for z in zones}
        days = b.get("days") or 30
        price = lambda units, bd: tariffs.bill(t, mon, units, kwh=b["kwh"], billing_demand_kva=bd,
                                               energy_charge=t["_rates"].get("energy"),
                                               contract_demand_kva=b.get("contract_demand_kva"), hours=24 * days)
        at_base_share = price({z: act_units * base_share[z] for z in zones}, b["billing_demand_kva"])
        as_billed = price({z: b["zone_units"].get(z, 0.0) for z in zones}, b["billing_demand_kva"])
        tod_rs = at_base_share["total"] - as_billed["total"]
        demand_rs = dem_base - dem_act
        avoided = base_rs - act_rs
        # the ToD part's spread: this month's units at each pre month's own zone shares
        spread = []
        for p in pre:
            u = _units(p)
            sh = {z: p["zone_units"].get(z, 0.0) / u for z in zones}
            spread.append(price({z: act_units * sh[z] for z in zones}, b["billing_demand_kva"])["total"]
                          - as_billed["total"])
        tq = t_ppf(1 - (1 - confidence) / 2, max(len(pre) - 1, 1))
        tod_half = tq * float(np.std(spread, ddof=1)) * math.sqrt(1 + 1 / len(pre)) if len(pre) > 1 else None
        months.append({
            "month": b["month"], "tariff_id": t["id"], "tonnage": float(b["tonnage"]),
            "operating_days": float(b["operating_days"]),
            "actual": {"kwh": float(b["kwh"]), "units": act_units, "rs": act_rs,
                       "billing_demand_kva": float(b["billing_demand_kva"]), "zone_share": act_share},
            "baseline": {"kwh": base_kwh, "units": base_units, "rs": base_rs, "billing_demand_kva": bd_base,
                         "zone_share": base_share},
            "avoided": {"kwh": base_kwh - float(b["kwh"]), "units": base_units - act_units, "rs": avoided,
                        "pct": 100 * avoided / base_rs if base_rs else None},
            "per_t": {"rs_actual": act_rs / b["tonnage"], "rs_baseline": base_rs / b["tonnage"],
                      "kwh_actual": b["kwh"] / b["tonnage"], "kwh_baseline": base_kwh / b["tonnage"]},
            "decomposition": {"tod_shift_rs": tod_rs, "tod_shift_rs_interval": tod_half,
                              "demand_rs": demand_rs, "demand_rs_interval": dem_half,
                              "volume_and_other_rs": avoided - tod_rs - demand_rs},
            "synthetic": bool(b.get("synthetic")),
        })

    m = len(months)
    # total: Guideline 14 on the cost model (the reporting months' tariffs differ only in rates; the model of
    # the last month stands for the period's fit), and on kWh
    cm_last = cost_models[next(reversed(cost_models))]
    tot_base_rs = sum(x["baseline"]["rs"] for x in months)
    tot_rs = sum(x["avoided"]["rs"] for x in months)
    # the energy lines' Guideline 14 interval, and the demand months' spread, combined in quadrature
    dem_sq = sum((x["decomposition"]["demand_rs_interval"] or 0.0) ** 2 for x in months)
    ratio68 = t_ppf(0.84, max(len(pre) - 1, 1)) / t_ppf(1 - (1 - confidence) / 2, max(len(pre) - 1, 1))
    tot_base_energy = sum(x["baseline"]["rs"] for x in months)
    half_rs = math.sqrt(uncertainty(cm_last, tot_base_energy, m, confidence) ** 2 + dem_sq)
    half_rs_68 = math.sqrt(uncertainty(cm_last, tot_base_energy, m, 0.68) ** 2 + dem_sq * ratio68 ** 2)
    tot_base_kwh = sum(x["baseline"]["kwh"] for x in months)
    tot_kwh = sum(x["avoided"]["kwh"] for x in months)
    half_kwh = uncertainty(kwh_model, tot_base_kwh, m, confidence)
    fsu = abs(half_rs / tot_rs) if tot_rs else None
    fsu68 = abs(half_rs_68 / tot_rs) if tot_rs else None
    tod_total = sum(x["decomposition"]["tod_shift_rs"] for x in months)
    tod_half = math.sqrt(sum((x["decomposition"]["tod_shift_rs_interval"] or 0.0) ** 2 for x in months))
    frac = 100 * tot_rs / tot_base_rs if tot_base_rs else None
    total = {
        "months": m, "baseline_rs": tot_base_rs, "actual_rs": tot_base_rs - tot_rs,
        "avoided_rs": tot_rs, "avoided_rs_low": tot_rs - half_rs, "avoided_rs_high": tot_rs + half_rs,
        "avoided_pct": frac, "avoided_kwh": tot_kwh, "avoided_kwh_low": tot_kwh - half_kwh,
        "avoided_kwh_high": tot_kwh + half_kwh, "confidence": confidence,
        "fsu_pct": None if fsu is None else 100 * fsu, "fsu_68_pct": None if fsu68 is None else 100 * fsu68,
        "tod_shift_rs": tod_total, "tod_shift_rs_low": tod_total - tod_half, "tod_shift_rs_high": tod_total + tod_half,
    }
    fit_stats = lambda md: {k: md[k] for k in ("n", "p", "dof", "r2", "cv_rmse_pct", "nmbe_pct", "rho", "n_eff")}
    compliance = [
        {"code": "baseline_months", "ok": len(pre) >= 12, "value": len(pre),
         "rule": "at least 12 baseline months (FEMP M&V 5.0, p. 25)"},
        {"code": "reporting_months", "ok": m >= 9, "value": m,
         "rule": "at least 9 reporting months for annual savings (FEMP M&V 5.0, p. 25)"},
        {"code": "savings_fraction", "ok": frac is not None and frac >= 10, "value": frac,
         "rule": "savings above about 10-15% of use, else at risk of being lost in the noise (FEMP M&V 5.0, "
                 "p. 25); the ToD shift is read from zone shares and is known more tightly"},
        {"code": "cv_rmse", "ok": (cm_last["cv_rmse_pct"] or 1e9) < 25, "value": cm_last["cv_rmse_pct"],
         "rule": "CV(RMSE) of the baseline model below 25% (LBNL M&V 2.0 guidance)"},
        {"code": "nmbe", "ok": abs(cm_last["nmbe_pct"] or 0) < 0.5, "value": cm_last["nmbe_pct"],
         "rule": "NMBE within 0.5% (LBNL M&V 2.0 guidance)"},
        {"code": "fsu_68", "ok": fsu68 is not None and fsu68 < 0.5, "value": None if fsu68 is None else 100 * fsu68,
         "rule": "savings uncertainty below 50% of savings at 68% confidence (ASHRAE Guideline 14)"},
        {"code": "fsu", "ok": fsu is not None and fsu <= 0.25, "value": None if fsu is None else 100 * fsu,
         "rule": f"fractional savings uncertainty at most 25% (good) at {100 * confidence:.0f}% confidence "
                 "(LBNL M&V 2.0 guidance; 25-50% may be acceptable)"},
    ]
    point = max(0.0, tot_rs) * share
    low = max(0.0, tot_rs - half_rs) * share
    invoice = {"share": share, "share_basis": SHARE_LABEL, "avoided_rs": tot_rs,
               "avoided_rs_lower_bound": tot_rs - half_rs, "invoice_on": invoice_on,
               "amount_due_rs": low if invoice_on == "lower_bound" else point,
               "on_point_estimate_rs": point, "on_lower_bound_rs": low,
               "lower_bound_confidence": confidence,
               "lines": [{"month": x["month"], "avoided_rs": x["avoided"]["rs"],
                          "share_rs": max(0.0, x["avoided"]["rs"]) * share} for x in months],
               "note": "Billed on the lower bound of the interval by default (ESCO practice), not on the point "
                       "estimate, which is shown alongside. The lower bound can still sit above the true saving; the "
                       "coverage figures over simulated years say how often."}
    synth = any(b.get("synthetic") for b in pre + post) if synthetic is None else synthetic
    return {
        "title": "Savings verification report",
        "method": {
            "name": "Whole-facility measurement from the utility bill (IPMVP Option C), Guideline 14 uncertainty",
            "baseline_period": [pre[0]["month"], pre[-1]["month"]], "baseline_months": [b["month"] for b in pre],
            "reporting_period": [post[0]["month"], post[-1]["month"]],
            "model": "y = a x operating days + b x good tonnes + c x calendar days (no intercept), least squares, "
                     "for kWh, billed units, each zone and the energy lines in Rs; the demand charge from the "
                     "baseline months' median counted MD under this month's billing-demand rule",
            "coefficients": {"kwh": kwh_model["beta"], "units": unit_model["beta"], "rs": cm_last["beta"]},
            "fit": {"kwh": fit_stats(kwh_model), "units": fit_stats(unit_model), "rs": fit_stats(cm_last)},
            "uncertainty": "1.26 t(1 - alpha/2, n - p) (E_post / (m E_pre_mean)) sqrt(MSE (n/n') (1 + 2/n') m), "
                           "n' = n (1 - rho) / (1 + rho) (ASHRAE Guideline 14; LBNL eq. 13; Reddy and Claridge "
                           "2000)",
            "adjustments": {
                "routine": ["good tonnes (production)", "operating days", "calendar days (standby on days off)",
                            "tariff and printed rates: every baseline bill repriced at the reporting month's"],
                "non_routine": [],
                "not_adjusted": ["product and grade mix", "casting yield", "new or removed equipment",
                                 "power factor (a better PF lowers kVAh and counts as saving)"],
            },
            "sources": SOURCES,
        },
        "months": months, "total": total, "compliance": compliance, "invoice": invoice,
        "synthetic": synth,
    }

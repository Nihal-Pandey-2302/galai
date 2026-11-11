"""Validation of the per-heat analytics (P10) against the simulator's hidden truth.

The only module that reads both sides: losses.run_day makes a month of heats with
hidden causes (rates drawn per unit from losses.RANGES with a seed, fixed before any
accuracy was looked at), heats.analyse reads the meter and the log only, and this
module scores one against the other.

Protocol (no circularity):
  - truth "cause present" on a heat: its true kWh for that cause above TRUE_PRESENT kWh/t;
    truth "abnormal": true excess over expected above TRUE_ABNORMAL kWh/t. Fixed definitions.
  - estimate thresholds (cause kWh/t, abnormal kWh/t) are chosen on DEVELOPMENT seeds and
    units only (best F1), then frozen;
  - the headline is reported on HOLDOUT seeds, all five fleet units, never used for tuning.
"""

import dataclasses
import datetime as dt
import functools
import math
import statistics as st

from . import heats as H
from . import losses as L
from .fleet import unit as fleet_unit

TRUE_PRESENT = 5.0       # kWh/t: a cause counts as present on a heat above this (about 1% of a 600 kWh heat)
TRUE_ABNORMAL = 30.0     # kWh/t: a heat is abnormal above this excess over expected (5% of a 600 kWh heat)
DEV = {"seeds": (1, 2, 3), "units": ("kolhapur_medium", "rajkot_shared3")}
HOLDOUT = {"seeds": (101, 102, 103, 104, 105),
           "units": ("kolhapur_medium", "kolhapur_small", "rajkot_shared3", "belagavi_changeover", "agra_night")}
MODES = {"1min_log": (1, True), "1min_nolog": (1, False), "15min_log": (15, True), "15min_nolog": (15, False),
         "1min_inferred": (1, None), "15min_inferred": (15, None),     # None: no heat log at all
         # the site meter at the incomer (furnaces + the rest of the works), split with the heat log
         "site_1min_log": (1, True, "site"), "site_1min_nolog": (1, False, "site"), "site_15min_log": (15, True, "site"),
         # the same units with lids fitted, left open on some heats (no fleet unit has one: the lid is a retrofit)
         "1min_log_lids": (1, True), "1min_nolog_lids": (1, False),
         "site_1min_log_lids": (1, True, "site"), "site_1min_nolog_lids": (1, False, "site")}


@functools.lru_cache(maxsize=64)
def month(unit_key: str, seed, days: int = 22, start: str = "2026-11-02", lids: bool = False) -> tuple:
    """A month of one unit: (profile, meter at 1 min with days back to back, log, truth)."""
    u = fleet_unit(unit_key)
    p = u["profile"]
    if lids:
        p = dataclasses.replace(p, furnaces=tuple(dataclasses.replace(f, has_lid=True) for f in p.furnaces))
    rates = L.draw_rates(seed, unit_key)
    heats = L.usual_heats(p)
    d0 = dt.date.fromisoformat(start)
    dates, d = [], d0
    while len(dates) < days:
        if d.weekday() != 6:
            dates.append(d)
        d += dt.timedelta(days=1)
    meter = {"interval_min": 1, "furnace_kw": {f.id: [] for f in p.furnaces}, "site_kw": []}
    log, truth = [], []
    prev = None
    for day in dates:
        r = L.run_day(p, day, [dict(h, id=f"{day:%m%d}-{h['id']}") for h in heats], rates, seed)
        if prev is None:
            meter["start"] = r["meter"]["start"]
        else:   # days are 24 h each from the shift start; fill a skipped Sunday with zeros
            gap = (dt.datetime.fromisoformat(r["meter"]["start"]) - prev).total_seconds() / 60 - 1440
            for fid in meter["furnace_kw"]:
                meter["furnace_kw"][fid] += [0.0] * int(gap)
            meter["site_kw"] += [p.off_shift_kw] * int(gap)
        prev = dt.datetime.fromisoformat(r["meter"]["start"])
        for fid, v in r["meter"]["furnace_kw"].items():
            meter["furnace_kw"][fid] += v
        meter["site_kw"] += r["meter"]["site_kw"]
        log += r["log"]
        truth += r["truth"]
    return p, meter, log, truth, rates


def coarse(meter: dict, step: int) -> dict:
    avg = lambda v: [sum(v[i:i + step]) / len(v[i:i + step]) for i in range(0, len(v), step)]   # noqa: E731
    out = {"start": meter["start"], "interval_min": step, "furnace_kw": {fid: avg(v) for fid, v in meter["furnace_kw"].items()}}
    if "site_kw" in meter:
        out["site_kw"] = avg(meter["site_kw"])
    return out


def overlapping(log: list[dict]) -> set:
    """Heats that draw at the same time as another heat (by the log), the hard cases for a site meter."""
    iv = [(dt.datetime.strptime(h["switch_on"], "%Y-%m-%d %H:%M"), dt.datetime.strptime(h["tap"], "%Y-%m-%d %H:%M"),
           h["heat_id"]) for h in log]
    out = set()
    for a0, a1, a in iv:
        for b0, b1, b in iv:
            if a != b and a0 < b1 and b0 < a1:
                out.add(a)
    return out


def _corr(a, b):
    if len(a) < 3 or st.pstdev(a) == 0 or st.pstdev(b) == 0:
        return None
    return st.correlation(a, b)


def pairs(unit_key, seed, mode, days=22, lids=False):
    """(estimate record, truth record) per heat, for one unit-month in one mode."""
    p, meter, log, truth, _r = month(unit_key, seed, days, lids=lids)
    step, with_log = mode[0], mode[1]
    m = meter if step == 1 else coarse(meter, step)
    if len(mode) > 2:                          # site meter: only the incomer's series reaches the analytics
        m = {"start": m["start"], "interval_min": step, "site_kw": m["site_kw"]}
    if with_log is None:                       # no log: heats inferred from the load, matched to the truth
        res = H.analyse(p, m, None)            # by furnace and switch-on (within one interval)
        by = {}
        for lg, tr in zip(log, truth):
            by.setdefault(tr["furnace"], []).append((dt.datetime.strptime(lg["switch_on"], "%Y-%m-%d %H:%M"), tr))
        out = []
        for h in res["heats"]:
            on = dt.datetime.fromisoformat(f"{h['date']} {h['times']['switch_on']}")
            cand = min(by.get(h["furnace"], []), key=lambda x: abs((x[0] - on).total_seconds()), default=None)
            if cand and abs((cand[0] - on).total_seconds()) <= step * 60:
                out.append((h, cand[1]))
        return out, res
    res = H.analyse(p, m, log, use_log_fields=with_log)
    tru = {t["heat_id"]: t for t in truth}
    over = overlapping(log)
    out = [(h, tru[h["heat_id"]]) for h in res["heats"] if not h.get("cut_short") and h["heat_id"] in tru]
    for h, _t in out:
        h["_overlap"] = h["heat_id"] in over
    return out, res


def score(rows: list, thresholds: dict | None = None) -> dict:
    """Accuracy over (estimate, truth) pairs; with thresholds=None, choose them (best F1) and return them."""
    est = lambda h, c: next((x["kwh_per_t"] for x in h["causes"] if x["cause"] == c), 0.0)   # noqa: E731
    out = {"heats": len(rows), "causes": {}}
    tuned = {}
    for c in L.CAUSES:
        e = [est(h, c) for h, _t in rows]
        t = [tr["causes"][c] / tr["tonnes"] for _h, tr in rows]
        truth_on = [x > TRUE_PRESENT for x in t]
        if thresholds is None:
            best = max(((th, _f1(e, truth_on, th)) for th in [0.5, 1, 2, 3, 5, 8, 12, 20]), key=lambda x: x[1][2])
            tuned[c] = best[0]
        th = (thresholds or tuned)[c]
        pr, rc, f1 = _f1(e, truth_on, th)
        out["causes"][c] = {"r": _corr(e, t), "mae_kwh_t": st.mean(abs(a - b) for a, b in zip(e, t)),
                            "true_kwh_t": st.mean(t), "est_kwh_t": st.mean(e), "precision": pr, "recall": rc,
                            "present_share": sum(truth_on) / len(t), "threshold_kwh_t": th}
    ex_e = [h["excess_kwh"] / h["tonnes"] for h, _t in rows]
    ex_t = [(tr["total_kwh"] - tr["expected_kwh"]) / tr["tonnes"] for _h, tr in rows]
    tot_e = [h["kwh_per_t"] for h, _t in rows]
    tot_t = [tr["total_kwh"] / tr["tonnes"] for _h, tr in rows]
    ab_on = [x > TRUE_ABNORMAL for x in ex_t]
    if thresholds is None:
        tuned["abnormal"] = max(((th, _f1(ex_e, ab_on, th)) for th in [15, 20, 25, 30, 35, 40, 50]), key=lambda x: x[1][2])[0]
    pr, rc, f1 = _f1(ex_e, ab_on, (thresholds or tuned)["abnormal"])
    out["abnormal"] = {"precision": pr, "recall": rc, "share": sum(ab_on) / len(ab_on), "threshold_kwh_t": (thresholds or tuned)["abnormal"]}
    out["kwh_per_t_error_pct"] = st.mean(abs(a / b - 1) for a, b in zip(tot_e, tot_t)) * 100
    out["excess_r"] = _corr(ex_e, ex_t)
    # the month's avoidable kWh/t by cause: estimate vs truth (sums)
    tn = sum(tr["tonnes"] for _h, tr in rows)
    out["monthly_avoidable"] = {c: {"est": sum(est(h, c) * h["tonnes"] for h, _t in rows) / tn,
                                    "true": sum(tr["causes"][c] for _h, tr in rows) / tn} for c in L.CAUSES}
    out["unexplained_kwh_t"] = sum(h["unexplained_kwh"] for h, _t in rows) / tn
    if thresholds is None:
        out["tuned"] = tuned
    return out


def _f1(est, truth_on, th):
    on = [x > th for x in est]
    tp = sum(a and b for a, b in zip(on, truth_on))
    fp = sum(a and not b for a, b in zip(on, truth_on))
    fn = sum(b and not a for a, b in zip(on, truth_on))
    pr = tp / (tp + fp) if tp + fp else math.nan
    rc = tp / (tp + fn) if tp + fn else math.nan
    f1 = 2 * pr * rc / (pr + rc) if tp else 0.0
    return pr, rc, f1


def run(days: int = 22) -> dict:
    """Tune on DEV, freeze, report on HOLDOUT, per mode."""
    report = {"definitions": {"true_present_kwh_t": TRUE_PRESENT, "true_abnormal_kwh_t": TRUE_ABNORMAL,
                              "dev": DEV, "holdout": HOLDOUT, "days_per_month": days}, "modes": {}}
    for name, mode in MODES.items():
        lids = name.endswith("_lids")
        dev = [row for k in DEV["units"] for s in DEV["seeds"] for row in pairs(k, s, mode, days, lids)[0]]
        tuned = score(dev)["tuned"]
        hold = {k: [row for s in HOLDOUT["seeds"] for row in pairs(k, s, mode, days, lids)[0]] for k in HOLDOUT["units"]}
        allrows = [r for v in hold.values() for r in v]
        report["modes"][name] = {"thresholds": tuned,
                                 "holdout_all": score(allrows, tuned),
                                 "holdout_by_unit": {k: score(v, tuned) for k, v in hold.items()}}
        ov = [r for r in allrows if r[0].get("_overlap")]
        if len(mode) > 2 and len(ov) >= 10:
            report["modes"][name]["holdout_overlap"] = score(ov, tuned)
            report["modes"][name]["holdout_no_overlap"] = score([r for r in allrows if not r[0].get("_overlap")], tuned)
    return report

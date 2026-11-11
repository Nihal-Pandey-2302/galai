"""Learning from the floor (P9): heat time, energy, holding and cold re-heat from measured heats.

Reads only the per-heat records of the analytics (heats.analyse: a furnace or site meter and the heat
log), never the simulator. For each furnace and grade it keeps a running estimate, with its uncertainty,
of four quantities against the unit's nominal heat (the profile the state was started from, so applying an
estimate never compounds):

    time_factor      melt minutes / nominal melt minutes                     (heat-time spread)
    melt_kwh_factor  melt kWh (after any lining re-heat, before holding) / nominal warm kWh
    hold_extra_min   holding minutes beyond the plan's                        (metal waiting for moulds)
    cold_factor      a cold heat's re-heat kWh / (cold_start_frac x nominal warm kWh)

Update: a weighted mean and variance (Welford) per quantity, started from a weak prior at the nominal
value (PRIOR_N pseudo-heats, PRIOR_SD; ASSUMPTION), each heat weighted by the analytics' quality grade
(1-min furnace meter and log: high 1; medium 0.5; low 0.25), with exponential forgetting (half-life
HALF_LIFE_HEATS) so a reline or a new scrap supplier shows within weeks. Heats cut short are left out.
The mean's interval is Student's t on the effective number of heats, or on the effective number of days
from the spread of daily means when that is wider (heats of one day share conditions); a heat's
predictive spread adds the heat-to-heat variance. Melt time, melt kWh and holding are learned only from
meters of PHASE_MAX_METER_MIN minutes or finer: a 15-minute series cannot place the phases (it stays at
the nominal values, and the summary shows the prior).

Feeds back three ways, each a small, explicit hook:
    apply(profile, state)  the profile with each grade's kWh/t and the cold-start fraction scaled by the
                           learned factors (once a key has MIN_HEATS effective heats): calibration's
                           prior and every plan then use them
    margins(state)         the 90th-percentile heat time (planning's slack: inputs "heat_time_p90") and
                           the 5-95% heat-time range for the disturbance runs (simulator.Disturbances)
"""

from __future__ import annotations

import copy
import math

from .profile import ShopProfile
from .shop import from_profile

QUANTITIES = ("time_factor", "melt_kwh_factor", "hold_extra_min", "cold_factor")
UNITS = {"time_factor": "x", "melt_kwh_factor": "x", "hold_extra_min": "min", "cold_factor": "x"}
CHANGE_CODES = ("kwh_per_t", "cold_start_frac")      # proposed[].code; params name the grade where there is one
PRIOR = {                             # (prior mean, prior sd of one heat); ASSUMPTION, weak (PRIOR_N heats)
    "time_factor": (1.0, 0.13),       # docs/PRODUCT.md 7.3: heat time x0.85-1.3 (uniform sd 0.13)
    "melt_kwh_factor": (1.0, 0.06),   # heat-to-heat spread a few % [BEE_MAP p.93], plus loss causes
    "hold_extra_min": (0.0, 10.0),    # minutes metal waits beyond the plan
    "cold_factor": (1.0, 0.25),       # cold-start cycle up to 120% [TERI14]: the re-heat itself varies
}
PRIOR_N = 2.0
HALF_LIFE_HEATS = 300.0               # ASSUMPTION: about 3-4 weeks of a 15-heat day
QUALITY_W = {"high": 1.0, "medium": 0.5, "low": 0.25}
# The heat's phases (melt end, holding) cannot be placed from a 15-minute series: on synthetic months its
# melt time, melt kWh and holding minutes carry a bias that more data does not remove (learn_validate: the
# errors stop shrinking at about 0.025, 0.03 and 1.5 min, and the 90% intervals stop holding the truth).
# Those quantities are learned only from meters this fine or finer (ASSUMPTION: 5 min; 1 min validated).
PHASE_MAX_METER_MIN = 5
MIN_HEATS = 20.0                      # effective heats before a factor changes the profile
CONF = 0.90


def _t(q: float, df: float) -> float:
    from .stats import t_ppf
    return t_ppf(q, max(df, 1.0))


def _key(furnace: str, grade: str) -> str:
    return f"{furnace}|{grade}"


def init(profile: ShopProfile | dict) -> dict:
    """A fresh state for a unit: the nominal heat of each furnace and grade (the reference every factor is
    measured against) and the prior of each quantity."""
    p = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    shop = from_profile(p)
    keys = {}
    for i, f in enumerate(p.furnaces):
        for j, g in enumerate(p.grades):
            k = shop.kinds[i][j]
            if k is None:
                continue
            keys[_key(f.id, g.name)] = {
                "nominal": {"melt_minutes": k.kwh / max(k.kw_slots) * 60, "kwh_warm": k.kwh,
                            "cold_kwh": p.cold_start_frac * k.kwh},
                "q": {q: {"n": PRIOR_N, "mean": m, "m2": PRIOR_N * sd ** 2,
                          # daily means, for the interval: heats of one day share conditions (charge, crew)
                          "days": {"n": 0.0, "mean": m, "m2": 0.0}, "cur": {"date": None, "w": 0.0, "sum": 0.0}}
                      for q, (m, sd) in PRIOR.items()},
                "heats": 0,
            }
    return {"profile_name": p.name, "half_life_heats": HALF_LIFE_HEATS, "keys": keys, "seen": []}


def observations(rec: dict, nominal: dict) -> dict[str, float]:
    """The quantities one analysed heat measures, against the state's nominal heat."""
    m, e = rec["minutes"], rec["kwh"]
    out = {}
    if m.get("melt"):
        out["time_factor"] = m["melt"] / nominal["melt_minutes"]
    if e.get("melt"):
        out["melt_kwh_factor"] = e["melt"] / nominal["kwh_warm"]
    out["hold_extra_min"] = float(m.get("holding") or 0) - float(rec.get("hold_planned_min") or 0)
    if rec.get("cold") and nominal["cold_kwh"] > 0 and e.get("cold_reheat") is not None:
        out["cold_factor"] = e["cold_reheat"] / nominal["cold_kwh"]
    return out


def update(state: dict, records: list[dict]) -> dict:
    """A new state after these analysed heats (heats.analyse()["heats"]), taken in time order. Records
    already seen (same date and heat id) are skipped, so a day can be re-sent."""
    s = copy.deepcopy(state)
    lam = 0.5 ** (1.0 / s["half_life_heats"])
    seen = set(s["seen"])
    order = sorted(records, key=lambda r: (r.get("date") or "", (r.get("times") or {}).get("switch_on") or ""))
    for r in order:
        rid = f"{r.get('date')}|{r.get('heat_id')}"
        if rid in seen or r.get("cut_short") or r.get("status", "tapped") != "tapped":
            continue
        k = s["keys"].get(_key(r["furnace"], r.get("grade") or ""))
        if k is None:
            continue
        quality = r.get("quality") or "medium"
        w = QUALITY_W.get(quality, 0.5)
        meter_min = float((r.get("inputs") or {}).get("meter_min") or 1)
        for name, x in observations(r, k["nominal"]).items():
            if name != "cold_factor" and meter_min > PHASE_MAX_METER_MIN:
                continue
            st = k["q"][name]
            n = lam * st["n"] + w
            d = x - st["mean"]
            mean = st["mean"] + w * d / n
            st["m2"] = lam * st["m2"] + w * d * (x - mean)
            st["n"], st["mean"] = n, mean
            cur = st["cur"]
            if cur["date"] != r.get("date"):
                _close_day(st, lam_day=lam ** HEATS_PER_DAY)
                cur.update(date=r.get("date"), w=0.0, sum=0.0)
            cur["w"] += w
            cur["sum"] += w * x
        k["heats"] += 1
        seen.add(rid)
    s["seen"] = sorted(seen)
    return s


HEATS_PER_DAY = 15.0                  # forgetting per day of the daily-means record (the archetype's heats)


def _close_day(st: dict, lam_day: float, into: dict | None = None) -> dict:
    """Fold the open day's mean into the daily-means record (into `into`, or in place)."""
    days = st["days"] if into is None else into
    cur = st["cur"]
    if cur["date"] is None or cur["w"] <= 0:
        return days
    x = cur["sum"] / cur["w"]
    n = lam_day * days["n"] + 1.0
    d = x - days["mean"]
    mean = days["mean"] + d / n
    days["m2"] = lam_day * days["m2"] + d * (x - mean)
    days["n"], days["mean"] = n, mean
    if into is None:
        cur.update(date=None, w=0.0, sum=0.0)
    return days


def summary(state: dict, conf: float = CONF) -> dict:
    """Per furnace|grade and quantity: mean with its interval, a heat's predictive 5-95% range, effective
    heats. `informed`: past MIN_HEATS effective heats, so apply() uses it."""
    out = {}
    for key, k in state["keys"].items():
        row = {"heats": k["heats"]}
        for q, st in k["q"].items():
            n = st["n"]
            var = st["m2"] / max(n - 1.0, 1.0)
            sd = math.sqrt(max(var, 0.0))
            half = _t(1 - (1 - conf) / 2, n - 1) * sd / math.sqrt(n)
            # clustered by day: the spread of daily means, once there are enough days, if it is wider
            lam_day = (0.5 ** (1.0 / state["half_life_heats"])) ** HEATS_PER_DAY
            dd = _close_day(st, lam_day, into=dict(st["days"]))
            if dd["n"] >= 3:
                sd_day = math.sqrt(max(dd["m2"] / (dd["n"] - 1.0), 0.0))
                half = max(half, _t(1 - (1 - conf) / 2, dd["n"] - 1) * sd_day / math.sqrt(dd["n"]))
            pred = _t(0.95, n - 1) * sd * math.sqrt(1 + 1 / n)
            row[q] = {"mean": st["mean"], "low": st["mean"] - half, "high": st["mean"] + half, "sd": sd,
                      "p05": st["mean"] - pred, "p95": st["mean"] + pred, "p90": st["mean"] + _t(0.90, n - 1) * sd *
                      math.sqrt(1 + 1 / n), "n_eff": n, "days": dd["n"], "informed": n >= MIN_HEATS}
        out[key] = row
    return out


def _pooled(state: dict, q: str, grade: str | None = None) -> tuple[float, float] | None:
    """Mean of a quantity over the furnaces (each weighted by its effective heats), over informed keys."""
    num = den = 0.0
    for key, k in state["keys"].items():
        if grade is not None and key.split("|", 1)[1] != grade:
            continue
        st = k["q"][q]
        if st["n"] >= MIN_HEATS:
            num += st["n"] * st["mean"]
            den += st["n"]
    return (num / den, den) if den else None


def apply(profile: ShopProfile | dict, state: dict) -> tuple[ShopProfile, list[dict]]:
    """The profile with learned energy: each grade's kWh/t times its melt_kwh_factor, the cold-start
    fraction times the cold_factor, where the estimate rests on MIN_HEATS or more effective heats. Returns
    (profile, changes [{code, params, field, before, after, factor, heats}])."""
    from dataclasses import replace
    p = ShopProfile.from_dict(profile) if isinstance(profile, dict) else profile
    changes, grades = [], []
    for g in p.grades:
        pooled = _pooled(state, "melt_kwh_factor", g.name)
        if pooled:
            f, n = pooled
            changes.append({"code": "kwh_per_t", "params": {"grade": g.name}, "field": f"grades[{g.name}].kwh_per_t", "before": g.kwh_per_t, "after": g.kwh_per_t * f,
                            "factor": f, "heats": n})
            g = replace(g, kwh_per_t=g.kwh_per_t * f)
        grades.append(g)
    p = replace(p, grades=tuple(grades))
    pooled = _pooled(state, "cold_factor")
    if pooled and p.cold_start_frac > 0:
        f, n = pooled
        changes.append({"code": "cold_start_frac", "params": {}, "field": "cold_start_frac", "before": p.cold_start_frac, "after": p.cold_start_frac * f,
                        "factor": f, "heats": n})
        p = replace(p, cold_start_frac=p.cold_start_frac * f)
    if changes:
        src = dict(p.sources)
        for c in changes:
            src[c["field"]] = f"learned from {c['heats']:.0f} effective measured heats (learn.py)"
        p = replace(p, sources=src)
    return p, changes


def margins(state: dict) -> dict:
    """What the learned spread means for planning and the disturbance runs: the 90th-percentile heat time
    (planning inputs "heat_time_p90"; None until informed), the 5-95% range of one heat's time factor
    (simulator.Disturbances.heat_time) and the 90th-percentile extra holding."""
    s = summary(state)
    tf = [(r["time_factor"], r["time_factor"]["n_eff"]) for r in s.values() if r["time_factor"]["informed"]]
    hx = [r["hold_extra_min"] for r in s.values() if r["hold_extra_min"]["informed"]]
    if not tf:
        return {"heat_time_p90": None, "heat_time_range": None, "hold_extra_p90_min": None, "informed": False}
    wsum = sum(n for _, n in tf)
    avg = lambda f: sum(r[f] * n for r, n in tf) / wsum
    return {"heat_time_p90": avg("p90"), "heat_time_range": (avg("p05"), avg("p95")),
            "hold_extra_p90_min": max((r["p90"] for r in hx), default=None), "informed": True}

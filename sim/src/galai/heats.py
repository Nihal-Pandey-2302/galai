"""Per-heat energy analytics from meter data (P10): where each heat's kWh went.

Reads only what a unit has: its profile (the nominal heat for each furnace and grade:
warm kWh, rated kW, holding kW, lining re-heat), a meter series per furnace (1 to
15-minute kW; a furnace panel meter or a clamp-on meter) and, when there is one,
the heat log (switch-on and tap times; optional tap temperature, lid, charge). It
never reads the simulator's truth: tests/test_heats.py fails if it imports it.

Each heat is cut into phases from its own kW: lining re-heat (a cold furnace: the
nominal re-heat minutes), melt (until the draw falls below a quarter of rated), and
holding (to the tap). What the meter shows directly is measured: re-heat kWh,
holding minutes and kW, minutes the melt ran below rated, whether the whole melt ran
low. How much melt energy each of those costs is not assumed: it is fitted across
the month's heats (non-negative least squares, one coefficient per feature), so the
attribution comes from the data, physics only choosing the features:

  feature                                  cause         seen with
  minutes x (1 - kW/rated) below rated     part_power    meter only
  whole melt below rated                   slow_charge   meter only
  melt minutes, top open                   lid_open      log "lid", or holding kW well above nominal
  degrees above target x tonnes            overshoot     log "tap_temp_c" only
  holding beyond the plan, at nominal kW   holding       meter (+ the plan's holding)
  re-heat kWh of a cold heat               cold_start    meter (+ the gap since the last tap)

What the fitted features do not explain stays "unexplained" (without the log fields
that is mostly overshoot and an open lid on heats that did not hold).
"""

import datetime as dt
import hashlib
import json
import statistics as st

from .profile import ShopProfile
from .shop import from_profile

MELT_FLOOR = 0.25       # below a quarter of rated the melt is over (holding draws ~5-15%)
BELOW_RATED = 0.08      # a minute counts as below rated when 8 points under the reference level
SLOW_MEDIAN = 0.9       # a melt whose median level is under 90% of rated ran low throughout
LID_HOLD = 1.5          # holding at 1.5x the nominal holding kW or more: the top is open
TAP_TARGET_C = 1450     # the shop's tapping target for grey iron (an input the shop gives; ASSUMPTION default)
FEATURES = ("part_power", "slow_charge", "lid_open", "overshoot")


def _minutes(series: list[float], interval: int) -> list[float]:
    return [v for v in series for _ in range(interval)] if interval > 1 else list(series)


def _t(s: str) -> dt.datetime:
    return dt.datetime.strptime(s, "%Y-%m-%d %H:%M")


def infer_log(meter: dict, profile: ShopProfile) -> list[dict]:
    """No heat log: heats are the runs of non-zero draw on each furnace (the furnace is off while it
    is tapped and recharged). Switch-on and tap to the minute (to the interval on a coarse meter)."""
    start = dt.datetime.fromisoformat(meter["start"])
    step = meter.get("interval_min", 1)
    out = []
    for fid, series in meter["furnace_kw"].items():
        kw = _minutes(series, step)
        fur = next(f for f in profile.furnaces if f.id == fid)
        on = [v > 0.02 * fur.rated_kw for v in kw]
        gap = max(1, 5 // step) * step                       # bridge dips under 5 min (a last part-minute
        k = 0                                                # of melt); a tap and recharge is longer
        while k < len(on):
            if not on[k]:
                e = k
                while e < len(on) and not on[e]:
                    e += 1
                if 0 < k and e < len(on) and e - k < gap:
                    on[k:e] = [True] * (e - k)
                k = e
            else:
                k += 1
        i, n = 0, 0
        while i < len(on):
            if on[i]:
                j = i
                while j < len(on) and on[j]:
                    j += 1
                if j - i >= 15:                               # a real heat, not a blip
                    n += 1
                    out.append({"heat_id": f"{fid}{n}", "furnace": fid, "grade": profile.grades[0].name,
                                "tonnes": fur.capacity_t, "switch_on": (start + dt.timedelta(minutes=i)).strftime("%Y-%m-%d %H:%M"),
                                "tap": (start + dt.timedelta(minutes=j)).strftime("%Y-%m-%d %H:%M"),
                                "hold_planned_min": 0, "status": "tapped", "inferred": True})
                i = j
            else:
                i += 1
    return out


def _features(h: dict, kw: list[float], i0: int, i1: int, kind, cold: bool, rated: float, use: set) -> dict:
    """Measure one heat from its furnace's minute kW between switch-on (i0) and tap (i1)."""
    reheat = len(kind.cold_pre_kw) * 15 if cold else 0
    seg = kw[i0:i1]
    cold_kwh = sum(seg[:reheat]) / 60
    rest = seg[reheat:]
    end = max((j for j, v in enumerate(rest) if v >= MELT_FLOOR * rated), default=-1) + 1
    melt, hold = rest[:end], rest[end:]
    body = melt[:-1] or melt                                  # the last minute draws what is left
    levels = [v / rated for v in body]
    med = st.median(levels) if levels else 1.0
    slow = med < SLOW_MEDIAN
    ref = med if slow else 1.0
    part = sum(ref - x for x in levels if x < ref - BELOW_RATED)
    part_n = sum(1 for x in levels if x < ref - BELOW_RATED)
    hold_min = len(hold)
    hold_kw = sum(hold) / hold_min if hold_min else 0.0
    lid = None
    if "lid" in use and h.get("lid") in ("open", "closed"):
        lid = h["lid"] == "open"
    elif hold_min >= 3:
        lid = hold_kw >= LID_HOLD * kind.hold_kw
    over = None
    if "tap_temp_c" in use and h.get("tap_temp_c") is not None:
        over = max(0.0, h["tap_temp_c"] - TAP_TARGET_C) * kind.t
    return {"cold_kwh": cold_kwh, "melt_kwh": sum(melt) / 60, "melt_min": len(melt), "hold_kwh": sum(hold) / 60,
            "hold_min": hold_min, "hold_kw": hold_kw, "total_kwh": sum(seg) / 60, "x": {
                "part_power": part, "slow_charge": 1.0 if slow else 0.0,
                "lid_open": len(melt) if lid else 0.0, "overshoot": over or 0.0},
            "lid_known": lid is not None, "over_known": over is not None, "level": med, "part_min": part_n}


def nnls(rows: list[list[float]], y: list[float], iters: int = 3000) -> list[float]:
    """Non-negative least squares by projected coordinate descent (a handful of features)."""
    n = len(rows[0]) if rows else 0
    b = [0.0] * n
    col2 = [sum(r[j] ** 2 for r in rows) for j in range(n)]
    res = list(y)
    for _ in range(iters):
        moved = 0.0
        for j in range(n):
            if col2[j] <= 1e-12:
                continue
            g = sum(r[j] * e for r, e in zip(rows, res))
            nb = max(0.0, b[j] + g / col2[j])
            d = nb - b[j]
            if d:
                for r_i, r in enumerate(rows):
                    res[r_i] -= d * r[j]
                b[j] = nb
                moved = max(moved, abs(d))
        if moved < 1e-9:
            break
    return b


def analyse(profile: ShopProfile, meter: dict, log: list[dict] | None = None, use_log_fields: bool = True,
            min_heats_fit: int = 20) -> dict:
    """Per-heat records and the month's roll-up. `meter`: {"start", "interval_min", "furnace_kw": {id: [kW]}}
    (one or more days back to back); `log`: the heat log (None: heats inferred from the load)."""
    shop = from_profile(profile)
    step = meter.get("interval_min", 1)
    start = dt.datetime.fromisoformat(meter["start"])
    series = {fid: _minutes(v, step) for fid, v in meter["furnace_kw"].items()}
    inferred = log is None
    log = infer_log(meter, profile) if inferred else log
    use = {"lid", "tap_temp_c"} if use_log_fields and not inferred else set()
    fi = {f.id: i for i, f in enumerate(profile.furnaces)}
    gi = {g.name: i for i, g in enumerate(profile.grades)}
    cold_gap = shop.cold_gap_slots * 15
    recharge = profile.tap_recharge_min
    prev_tap: dict[str, dt.datetime] = {}
    rows = []
    for h in sorted(log, key=lambda h: (h["switch_on"], h["furnace"])):
        if h.get("status", "tapped") != "tapped":
            rows.append({"log": h, "cut": True})
            continue
        f, g = fi[h["furnace"]], gi.get(h.get("grade"), 0)
        kind = shop.kinds[f][g]
        on, tap = _t(h["switch_on"]), _t(h["tap"])
        last = prev_tap.get(h["furnace"])
        cold = last is None or (on - last).total_seconds() / 60 - recharge >= cold_gap
        prev_tap[h["furnace"]] = tap
        i0, i1 = int((on - start).total_seconds() // 60), int((tap - start).total_seconds() // 60)
        rated = max(kind.kw_slots)
        m = _features(h, series[h["furnace"]], i0, i1, kind, cold, rated, use)
        rows.append({"log": h, "cut": False, "kind": kind, "cold": cold, "m": m, "rated": rated})
    ok = [r for r in rows if not r["cut"]]
    feats = [c for c in FEATURES if any(r["m"]["x"][c] for r in ok)]
    beta = dict.fromkeys(FEATURES, 0.0)
    if len(ok) >= min_heats_fit and feats:
        b = nnls([[r["m"]["x"][c] for c in feats] for r in ok], [r["m"]["melt_kwh"] - r["kind"].kwh for r in ok])
        beta.update(zip(feats, b))
    quality = ("high" if step == 1 else "medium") if not inferred else "low"
    rev = hashlib.sha256(json.dumps(profile.to_dict(), sort_keys=True, default=str).encode()).hexdigest()[:12]
    heats = []
    for r in rows:
        h = r["log"]
        if r["cut"]:
            heats.append({"heat_id": h["heat_id"], "furnace": h["furnace"], "status": h.get("status"), "cut_short": True})
            continue
        k, m = r["kind"], r["m"]
        planned = h.get("hold_planned_min", 0) or 0
        hold_nom = min(m["hold_kw"], k.hold_kw) if m["hold_min"] else 0.0
        causes = {
            "cold_start": m["cold_kwh"] if r["cold"] else 0.0,
            "holding": max(0, m["hold_min"] - planned) * hold_nom / 60,
            **{c: beta[c] * m["x"][c] for c in FEATURES},
        }
        if m["x"]["lid_open"] and m["hold_min"]:                 # an open top also shows in holding
            causes["lid_open"] += max(0.0, m["hold_kw"] - k.hold_kw) * m["hold_min"] / 60
        expected = k.kwh + k.hold_kw * planned / 60
        excess = m["total_kwh"] - expected
        unexplained = excess - sum(causes.values())
        t = h.get("tonnes") or k.t
        conf = {"cold_start": "high", "holding": "high" if planned or not h.get("inferred") else "medium",
                "part_power": "high" if step == 1 else "low", "slow_charge": "high" if step == 1 else "low",
                "lid_open": "high" if "lid" in use else ("medium" if m["lid_known"] else "low"),
                "overshoot": "high" if m["over_known"] else "low"}
        nominal = {"melt_minutes": k.kwh / max(k.kw_slots) * 60, "kwh_warm": k.kwh, "rated_kw": max(k.kw_slots),
                   "hold_kw": k.hold_kw}
        on, tap = _t(h["switch_on"]), _t(h["tap"])
        reheat = len(k.cold_pre_kw) * 15 if r["cold"] else 0
        clock = lambda x: x.strftime("%H:%M")              # noqa: E731
        heats.append({
            "unit": profile.name, "date": on.date().isoformat(), "heat_id": h["heat_id"], "plan_heat_id": h.get("plan_heat_id"),
            "furnace": h["furnace"], "grade": h.get("grade"), "tonnes": t, "status": "tapped", "cold": r["cold"],
            "times": {"switch_on": clock(on), "start": clock(on + dt.timedelta(minutes=reheat)),
                      "melt_end": clock(on + dt.timedelta(minutes=reheat + m["melt_min"])), "tap": clock(tap)},
            "minutes": {"cold_reheat": reheat, "melt": m["melt_min"], "melt_full": m["melt_min"] - m["part_min"],
                        "melt_part": m["part_min"], "holding": m["hold_min"], "total": int((tap - on).total_seconds() // 60)},
            "hold_planned_min": planned,
            "kwh": {"total": m["total_kwh"], "cold_reheat": m["cold_kwh"], "melt": m["melt_kwh"], "holding": m["hold_kwh"]},
            "nominal": nominal, "profile_rev": rev, "expected_kwh": expected, "excess_kwh": excess,
            "kwh_per_t": m["total_kwh"] / t, "expected_kwh_per_t": expected / t,
            "causes": [{"cause": c, "kwh": v, "kwh_per_t": v / t, "confidence": conf[c]} for c, v in causes.items() if v > 0.05],
            "unexplained_kwh": unexplained,
            "inputs": {"meter_min": step, "inferred_times": inferred, "log_fields": sorted(use)},
            "quality": quality,
        })
    return {"heats": heats, "coefficients": beta, "features_fitted": feats, "quality": quality}


def flag(heats: list[dict], abnormal_kwh_t: float, cause_kwh_t: dict[str, float]) -> list[dict]:
    """Abnormal heats: excess over expected above `abnormal_kwh_t`; each cause flagged where its kWh/t
    passes its threshold. Thresholds are chosen on development seeds, then frozen (see VALIDATION)."""
    for h in heats:
        if h.get("cut_short"):
            continue
        ex = h["excess_kwh"] / h["tonnes"]
        h["flags"] = []
        if ex > abnormal_kwh_t:
            h["flags"].append("abnormal")
        top = max(h["causes"], key=lambda c: c["kwh"], default=None)
        h["likely_cause"] = top["cause"] if top and "abnormal" in h["flags"] else None
        h["cause_flags"] = [c["cause"] for c in h["causes"] if c["kwh_per_t"] > cause_kwh_t.get(c["cause"], 1e9)]
    return heats


def monthly(heats: list[dict]) -> dict:
    """kWh per tonne and the avoidable kWh per tonne by cause, over the heats given."""
    ok = [h for h in heats if not h.get("cut_short")]
    t = sum(h["tonnes"] for h in ok) or float("nan")
    per = sorted(h["kwh_per_t"] for h in ok)
    q = lambda p: per[min(len(per) - 1, int(p * (len(per) - 1)))] if per else None   # noqa: E731
    avoid: dict[str, float] = {}
    for h in ok:
        for c in h["causes"]:
            avoid[c["cause"]] = avoid.get(c["cause"], 0.0) + c["kwh"]
    return {"heats": len(ok), "kwh_per_t": sum(h["kwh"]["total"] for h in ok) / t, "kwh_per_t_p10": q(0.1),
            "kwh_per_t_p90": q(0.9), "expected_kwh_per_t": sum(h["expected_kwh"] for h in ok) / t,
            "avoidable_kwh_per_t": {c: v / t for c, v in sorted(avoid.items())},
            "unexplained_kwh_per_t": sum(h["unexplained_kwh"] for h in ok) / t}


def trend(previous: dict, current: dict) -> dict:
    """This month against the last (two monthly() results): kWh/t and each cause's avoidable kWh/t,
    with the change. A cause that appears in only one month counts as 0 in the other."""
    causes = sorted(set(previous["avoidable_kwh_per_t"]) | set(current["avoidable_kwh_per_t"]))
    a, b = previous["avoidable_kwh_per_t"], current["avoidable_kwh_per_t"]
    return {"kwh_per_t": {"previous": previous["kwh_per_t"], "current": current["kwh_per_t"],
                          "change": current["kwh_per_t"] - previous["kwh_per_t"]},
            "avoidable_kwh_per_t": {c: {"previous": a.get(c, 0.0), "current": b.get(c, 0.0),
                                        "change": b.get(c, 0.0) - a.get(c, 0.0)} for c in causes}}

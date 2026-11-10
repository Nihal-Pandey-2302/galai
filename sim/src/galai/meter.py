"""Meter import (docs/PRODUCT.md 3.1, 4): 15-minute energy from a CSV.

Optional: a unit onboards from its bills alone. A meter export sharpens the
model: it gives the month's bill lines without a bill (evaluate.month_bill),
and it shows the base load and how heats are spread over the day today.

Accepted CSV, one row per reading, header row required:
    timestamp    "2026-04-01 00:15", "2026-04-01T00:15:00", "01-04-2026 00:15" or "01/04/2026 00:15"
                 (column names: timestamp, time, datetime, date_time, date + time)
    kwh          energy in the interval (kwh, active_energy_kwh, energy_kwh, import_kwh, wh)
    kvah         optional, apparent energy in the interval (kvah, apparent_energy_kvah, vah)
Interval values or cumulative register readings (a meter's Wh/VAh import
registers, as an EM6400NG export gives them) are both accepted: a column
that never falls and ends far above its typical step is read as cumulative
and differenced. Wh/VAh columns are divided by 1,000. Intervals finer than
15 min are summed into 15-min slots; coarser ones are split evenly (and
the maximum demand per zone then reads low: a warning says so).

A timestamp marks the END of its interval (meter convention), unless
`stamp="start"`. Times are local (IST). Readings missing for a slot are
left as gaps; a month with gaps is billed from what is there, with a warning.
"""

import csv
import datetime as dt
import io
import math
from pathlib import Path

from .evaluate import month_bill
from .profile import ShopProfile
from .shop import window_of, window_slots
from .tariff import SLOT_H, SLOTS, zones

_TS = ("timestamp", "time", "datetime", "date_time", "datetimestamp", "reading_time")
_KWH = ("kwh", "active_energy_kwh", "energy_kwh", "import_kwh", "kwh_import", "wh", "active_energy_wh", "import_wh")
_KVAH = ("kvah", "apparent_energy_kvah", "kvah_import", "vah", "apparent_energy_vah")
_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M",
            "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M")


def _key(name: str) -> str:
    return name.strip().lower().replace(" ", "_").replace("(", "").replace(")", "").replace("-", "_")


def _time(s: str) -> dt.datetime:
    s = s.strip()
    for f in _FORMATS:
        try:
            return dt.datetime.strptime(s, f)
        except ValueError:
            pass
    try:
        return dt.datetime.fromisoformat(s).replace(tzinfo=None)
    except ValueError:
        raise ValueError(f"cannot read time {s!r}") from None


def _cumulative(xs: list[float]) -> bool:
    steps = [b - a for a, b in zip(xs, xs[1:])]
    if len(steps) < 4 or any(d < -1e-9 for d in steps):
        return False
    pos = sorted(d for d in steps if d > 0)
    if len(pos) < len(steps) / 2:
        return False                    # a register that rarely moves is a flat interval series
    typical = pos[len(pos) // 2]
    return xs[0] > 10 * max(typical, 1e-9) or xs[-1] > 50 * max(typical, 1e-9)


def read_csv(src: str | Path, stamp: str = "end") -> dict:
    """A MeterSeries: {"start", "interval_min": 15, "kwh": [...], "kvah": [... or None], "warnings"}.
    `src` is a path or the CSV text."""
    text = Path(src).read_text() if isinstance(src, Path) or (isinstance(src, str) and "\n" not in src) else src
    rows = list(csv.reader(io.StringIO(text)))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if len(rows) < 2:
        raise ValueError("meter CSV has no readings")
    head = [_key(c) for c in rows[0]]
    warnings: list[str] = []

    def col(names):
        return next((head.index(n) for n in names if n in head), None)

    it = col(_TS)
    if it is None and "date" in head and "time" in head:
        idate, itime = head.index("date"), head.index("time")
        times = [_time(f"{r[idate]} {r[itime]}") for r in rows[1:]]
    elif it is None:
        raise ValueError(f"no timestamp column (want one of {', '.join(_TS)})")
    else:
        times = [_time(r[it]) for r in rows[1:]]
    ik, iv = col(_KWH), col(_KVAH)
    if ik is None:
        raise ValueError(f"no energy column (want one of {', '.join(_KWH)})")

    def values(i):
        out = []
        for r in rows[1:]:
            v = r[i].strip() if i < len(r) else ""
            out.append(float(v.replace(",", "")) if v else math.nan)
        scale = 1e-3 if head[i] in ("wh", "active_energy_wh", "import_wh", "vah", "apparent_energy_vah") else 1.0
        out = [x * scale for x in out]
        good = [x for x in out if not math.isnan(x)]
        if _cumulative(good):
            warnings.append(f"{head[i]}: cumulative register, differenced")
            prev, d = None, []
            for x in out:
                d.append(math.nan if math.isnan(x) or prev is None else x - prev)
                if not math.isnan(x):
                    prev = x
            out = d
        return out

    kwh = values(ik)
    kvah = values(iv) if iv is not None else None
    lead = next((i for i, x in enumerate(kwh) if not math.isnan(x)), len(kwh))   # a register's first reading
    times, kwh = times[lead:], kwh[lead:]
    kvah = kvah[lead:] if kvah else None
    order = sorted(range(len(times)), key=lambda i: times[i])
    times = [times[i] for i in order]
    kwh = [kwh[i] for i in order]
    kvah = [kvah[i] for i in order] if kvah else None
    steps = sorted((b - a).total_seconds() / 60 for a, b in zip(times, times[1:]) if b > a)
    if not steps:
        raise ValueError("meter CSV needs at least two distinct times")
    step = steps[len(steps) // 2]
    if step not in (1, 5, 10, 15, 30, 60):
        raise ValueError(f"interval of {step:g} min is not supported (1, 5, 10, 15, 30 or 60)")
    if step > 15:
        warnings.append(f"{step:g}-min readings split evenly into 15-min slots: maximum demand reads low")
    starts = [t - dt.timedelta(minutes=step) if stamp == "end" else t for t in times]
    t0 = starts[0].replace(minute=starts[0].minute // 15 * 15, second=0, microsecond=0)
    t0 = t0.replace(hour=0, minute=0)              # series start at midnight of the first day
    n = math.ceil(((starts[-1] - t0).total_seconds() / 60 + step) / 15)
    n = math.ceil(n / SLOTS) * SLOTS
    out_k = [math.nan] * n
    out_v = [math.nan] * n if kvah else None
    seen = [0.0] * n
    for i, s in enumerate(starts):
        parts = max(1, int(step // 15))
        for p in range(parts):
            j = int(((s - t0).total_seconds() / 60 + p * 15) // 15)
            if not 0 <= j < n or math.isnan(kwh[i]):
                continue
            share = 1 / parts
            out_k[j] = (0.0 if math.isnan(out_k[j]) else out_k[j]) + kwh[i] * share
            if out_v is not None and not math.isnan(kvah[i]):
                out_v[j] = (0.0 if math.isnan(out_v[j]) else out_v[j]) + kvah[i] * share
            seen[j] += min(step, 15) * share if step <= 15 else 15
    gaps = sum(1 for j in range(n) if seen[j] < 15 - 1e-6 and (t0 + dt.timedelta(minutes=15 * j)) <= starts[-1])
    if gaps:
        warnings.append(f"{gaps} of {n} 15-min slots missing or incomplete")
    neg = sum(1 for x in out_k if not math.isnan(x) and x < 0)
    if neg:
        warnings.append(f"{neg} negative readings (meter reset or export?) set to gaps")
        out_k = [math.nan if not math.isnan(x) and x < 0 else x for x in out_k]
    return {"start": t0.isoformat(timespec="minutes"), "interval_min": 15, "tz": "Asia/Kolkata",
            "kwh": out_k, "kvah": out_v, "warnings": warnings, "synthetic": False}


def write_csv(series: dict, path: str | Path | None = None) -> str:
    """The series as a CSV the importer reads back (timestamp = interval end)."""
    t0 = dt.datetime.fromisoformat(series["start"])
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["timestamp", "kwh", "kvah"])
    kv = series.get("kvah")
    for j, k in enumerate(series["kwh"]):
        t = t0 + dt.timedelta(minutes=15 * (j + 1))
        w.writerow([t.strftime("%Y-%m-%d %H:%M"), f"{k:.3f}", f"{kv[j]:.3f}" if kv else ""])
    text = buf.getvalue()
    if path is not None:
        Path(path).write_text(text)
    return text


def days(series: dict) -> dict[dt.date, list[float]]:
    """kW in each 15-min slot, per calendar day (gaps stay NaN)."""
    t0 = dt.datetime.fromisoformat(series["start"])
    out: dict[dt.date, list[float]] = {}
    for j, k in enumerate(series["kwh"]):
        d = (t0 + dt.timedelta(minutes=15 * j)).date()
        out.setdefault(d, [math.nan] * SLOTS)[j % SLOTS] = k / SLOT_H
    return out


def monthly_bills(series: dict, tariff: dict, contract_demand_kva: float, pf: float | None = None,
                  tonnage: dict[str, float] | None = None, operating_days: dict[str, int] | None = None) -> list[dict]:
    """One bill record per whole calendar month in the series (evaluate.month_bill).
    PF is read from kVAh when the series has it, else `pf`. Partial months are left out."""
    import calendar
    by_month: dict[str, list[tuple[dt.date, list[float]]]] = {}
    for d, kw in sorted(days(series).items()):
        by_month.setdefault(f"{d.year:04d}-{d.month:02d}", []).append((d, kw))
    kv = series.get("kvah")
    t0 = dt.datetime.fromisoformat(series["start"])
    out, history = [], []
    for mkey, rows in by_month.items():
        y, m = int(mkey[:4]), int(mkey[5:])
        if len(rows) < calendar.monthrange(y, m)[1]:
            continue
        kw_days = [[0.0 if math.isnan(v) else v for v in kw] for _d, kw in rows]
        gaps = sum(math.isnan(v) for _d, kw in rows for v in kw)
        p = pf
        if kv is not None:
            a = (dt.datetime(y, m, 1) - t0).total_seconds() / 900
            idx = range(int(a), int(a) + len(rows) * SLOTS)
            k_sum = sum(series["kwh"][i] for i in idx if not math.isnan(series["kwh"][i]))
            v_sum = sum(kv[i] for i in idx if not math.isnan(kv[i]))
            p = k_sum / v_sum if v_sum else pf
        if p is None:
            raise ValueError("no kVAh in the series: give pf")
        op = (operating_days or {}).get(mkey, sum(1 for kw in kw_days if max(kw) > 0))
        rec, basis = month_bill(tariff, mkey, kw_days, p, contract_demand_kva, history,
                                tonnage=(tonnage or {}).get(mkey), operating_days=op,
                                synthetic=bool(series.get("synthetic")))
        rec["source"] = {"all": "meter series"}
        rec["warnings"] = ([f"{gaps} missing 15-min readings billed as zero"] if gaps else []) + list(series.get("warnings", []))
        history.append(basis)
        out.append(rec)
    return out


def profile_hints(series: dict, profile: ShopProfile, tariff: dict | None = None) -> dict:
    """What a meter says about the shop that a bill cannot:

    base_kw       in-shift load when no furnace draws: the 2nd percentile of in-shift slots,
                  after dropping slots near zero (outages); base_kw_quiet_pct says what share of
                  in-shift slots sit within 10% of it (below 1%: the furnaces rarely all stop, so
                  the estimate is weak and calibration's bill fit should lead)
    off_shift_kw  median load outside the shift
    heats_per_day_min  furnaces drawing, counted as the load above base in units of the
                  smallest furnace's rated kW (rounded); each step up is a heat starting. A lower
                  bound: at 15-min resolution one furnace's last part-power slot can hide the
                  other's start on a shared supply
    furnace_kwh_per_day   in-shift load above base, plus off-shift load above standby
    start_hist    share of heat starts per hour of the day (the baseline pattern a bill shows only by zone)
    pattern       furnace kWh share per ToD zone (if a tariff is given)
    """
    win = window_of(profile.shifts)
    ins = {s % SLOTS for s in window_slots(win)}
    rated = min(f.rated_kw for f in profile.furnaces)
    dd = days(series)
    op = {d: kw for d, kw in dd.items() if not all(math.isnan(v) for v in kw)
          and max((v for v in kw if not math.isnan(v)), default=0) > 0.5 * rated}
    if not op:
        raise ValueError("no day in the series shows a furnace drawing")
    in_vals = sorted(v for kw in op.values() for s, v in enumerate(kw) if s in ins and not math.isnan(v))
    off_vals = sorted(v for kw in dd.values() for s, v in enumerate(kw) if s not in ins and not math.isnan(v))
    med = in_vals[len(in_vals) // 2]
    in_vals = [v for v in in_vals if v >= 0.05 * med] or in_vals
    base = in_vals[int(0.02 * (len(in_vals) - 1))]
    quiet = sum(1 for v in in_vals if abs(v - base) <= 0.1 * base) / len(in_vals)
    standby = off_vals[len(off_vals) // 2] if off_vals else 0.0
    starts = [0] * 24
    n_heats, fkwh = 0, 0.0
    zone_kwh: dict[str, float] = {}
    for d, kw in op.items():
        z = zones(tariff, d.month) if tariff else None
        on_prev = 0
        for s, v in enumerate(kw):
            if math.isnan(v):
                on_prev = 0
                continue
            extra = max(0.0, v - (base if s in ins else standby))
            fkwh += extra * SLOT_H
            if z:
                zone_kwh[z[s]] = zone_kwh.get(z[s], 0.0) + extra * SLOT_H
            on = min(len(profile.furnaces), round(extra / rated))
            if on > on_prev:
                n_heats += on - on_prev
                starts[s // 4] += on - on_prev
            on_prev = on
    tot = sum(starts) or 1
    out = {"days": len(op), "base_kw": base, "base_kw_quiet_pct": 100 * quiet, "off_shift_kw": standby, "heats_per_day_min": n_heats / len(op),
           "furnace_kwh_per_day": fkwh / len(op), "start_hist": [c / tot for c in starts]}
    if zone_kwh:
        zt = sum(zone_kwh.values()) or 1.0
        out["pattern"] = {k: v / zt for k, v in sorted(zone_kwh.items())}
    return out

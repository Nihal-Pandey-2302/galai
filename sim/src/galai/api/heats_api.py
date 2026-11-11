"""Per-heat energy analytics over HTTP (P10): a unit's meter series and heat log in, where each heat's
kWh went out.

    POST /units/{id}/heats/data      {meter?, log, replace?}: store a meter series and its heat log
    GET  /units/{id}/heats           ?date=&month=: the day's heats, the day line, the month, the trend
    GET  /share/{token}/heats        ?date=: the same, for the supervisor's link

No data for the unit, or for the day and month asked, is a 200 with status "no_heat_data" (heats [], the
rest null), not an error. A seeded demo unit gets the static demo's day the first time it is asked for.

The meter is a furnace panel or clamp-on meter ({"furnace_kw": {id: [kW]}}) or the incomer
({"site_kw": [kW]}), 1 to 15-minute. Without one, the unit's stored billing meter export (15-min kWh,
POST /units/{id}/meter) is read as the incomer. Every figure is heats.analyse, flag, day_summary,
monthly and trend; the response states which meter, which interval and which flag thresholds.

Cause costs are fitted across the heats of the month asked for and the month before it (heats.analyse
needs 20 heats or more), so a day's figures can move a little as more of its month comes in.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from pydantic import Field as PField
from sqlalchemy import JSON, Column
from sqlmodel import Field, Session, SQLModel, select

from .. import heats as H
from . import routes
from .db import MeterSeries, now

THRESHOLDS = routes.REPO / "data" / "heats_validation.json"
DEMO_DIR = routes.REPO / "web" / "public" / "demo"
MAX_DAYS = 100                    # one upload, and one analysis window, at most this many days
_FMT = "%Y-%m-%d %H:%M"


class HeatData(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    start: str = Field(index=True)              # first minute of the meter series, "YYYY-MM-DDTHH:MM"
    end: str                                    # the minute after its last reading
    meter: dict[str, Any] = Field(default={}, sa_column=Column(JSON))
    log: list[dict[str, Any]] = Field(default=[], sa_column=Column(JSON))
    source: str = "upload"                      # "upload" | "billing meter" (the stored 15-min export)
    created: dt.datetime = Field(default_factory=now)


class HeatDataIn(BaseModel):
    meter: dict[str, Any] | None = PField(
        None, description="{start: 'YYYY-MM-DDTHH:MM', interval_min: 1..15, furnace_kw: {id: [kW]} | site_kw: [kW]}; "
                          "omitted: the unit's stored billing meter export, read as the incomer")
    log: list[dict[str, Any]] = PField(
        description="The heat log: {heat_id, furnace, switch_on, tap ('YYYY-MM-DD HH:MM'), grade?, tonnes?, "
                    "status? ('tapped'), hold_planned_min?, plan_heat_id?, lid? ('open'|'closed'), tap_temp_c?}")
    replace: bool = PField(False, description="Replace stored data that overlaps this series (else 409)")


class HeatDataOut(BaseModel):
    id: int
    unit_id: int
    start: str
    end: str
    days: int
    heats_logged: int
    meter: str = PField(description="'furnace' (per-furnace meters) or 'site' (the incomer, split with the log)")
    meter_min: int
    source: str
    replaced: int = PField(0, description="Stored series this one replaced")


class HeatsOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    unit_id: int
    status: str = PField(description="'ok' | 'no_heat_data' (nothing stored for the unit, or for this day and month: "
                                     "heats [], the rest null; `reason` says which)")
    date: str | None = PField(description="The day of `heats` and `heats_day` (default: the latest day with heats)")
    month: str | None
    level: str | None = PField(description="What the analytics read, in words: meter, interval, log")
    meter: str | None = PField(description="'furnace' | 'site'")
    meter_min: int | None
    log_fields: list[str] = PField(description="Optional log fields present (lid, tap_temp_c): causes they reveal")
    heats: list[dict[str, Any]] = PField(description="heats.analyse + flag, one per heat of the day")
    heats_day: dict[str, Any] | None = PField(description="heats.day_summary of the day")
    month_summary: dict[str, Any] | None = PField(
        description="heats.monthly of the month: kWh/t, p10/p90, expected, avoidable kWh/t by cause, unexplained")
    trend: dict[str, Any] | None = PField(description="heats.trend against the month before (null without its heats)")
    thresholds: dict[str, Any] | None = PField(
        description="{mode, values}: flag thresholds frozen on development seeds (data/heats_validation.json)")
    fitted_on: dict[str, Any] | None = PField(description="{from, to, heats}: the heats the cause costs were fitted on")
    coefficients: dict[str, float] | None
    sources: dict[str, Any] = PField(
        description="Where expected_kwh_per_t (per grade), the cause coefficients and the thresholds come from")


# ---------------------------------------------------------------- helpers
def _dt(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace(" ", "T"))


def _iso(t: dt.datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M")


def _span(meter: dict) -> tuple[dt.datetime, dt.datetime]:
    step = int(meter.get("interval_min", 1))
    n = len(meter["site_kw"]) if "furnace_kw" not in meter else len(next(iter(meter["furnace_kw"].values()), []))
    t0 = _dt(meter["start"])
    return t0, t0 + dt.timedelta(minutes=step * n)


def _check_meter(meter: dict, furnaces: set[str]) -> None:
    if "start" not in meter:
        raise ValueError("meter.start is missing")
    _dt(meter["start"])
    step = meter.get("interval_min", 1)
    if not isinstance(step, int) or not 1 <= step <= 15 or 60 % step:
        raise ValueError("meter.interval_min must be 1, 2, 3, 4, 5, 6, 10, 12 or 15")
    if "furnace_kw" in meter:
        fk = meter["furnace_kw"]
        if not isinstance(fk, dict) or set(fk) != furnaces:
            raise ValueError(f"meter.furnace_kw needs one series per furnace: {sorted(furnaces)}")
        if len({len(v) for v in fk.values()}) != 1:
            raise ValueError("meter.furnace_kw series differ in length")
        series = list(fk.values())
    elif "site_kw" in meter:
        series = [meter["site_kw"]]
    else:
        raise ValueError("meter needs furnace_kw or site_kw")
    if not series[0] or any(not isinstance(x, (int, float)) or x < 0 for v in series for x in v):
        raise ValueError("meter readings must be kW, zero or more")


def _check_log(log: list[dict], furnaces: set[str], grades: set[str], t0: dt.datetime, t1: dt.datetime) -> None:
    if not log:
        raise ValueError("the heat log is empty")
    ids = set()
    for i, h in enumerate(log):
        where = f"log[{i}]"
        for k in ("heat_id", "furnace", "switch_on", "tap"):
            if not h.get(k):
                raise ValueError(f"{where}.{k} is missing")
        if h["heat_id"] in ids:
            raise ValueError(f"{where}: heat_id {h['heat_id']} repeats")
        ids.add(h["heat_id"])
        if h["furnace"] not in furnaces:
            raise ValueError(f"{where}: furnace {h['furnace']} is not one of {sorted(furnaces)}")
        if h.get("grade") is not None and h["grade"] not in grades:
            raise ValueError(f"{where}: grade {h['grade']} is not one of {sorted(grades)}")
        try:
            on, tap = dt.datetime.strptime(h["switch_on"], _FMT), dt.datetime.strptime(h["tap"], _FMT)
        except ValueError:
            raise ValueError(f"{where}: switch_on and tap are 'YYYY-MM-DD HH:MM'") from None
        if tap <= on:
            raise ValueError(f"{where}: tap is not after switch_on")
        if on < t0 or tap > t1:
            raise ValueError(f"{where}: {h['switch_on']} to {h['tap']} is outside the meter series")


def _from_billing(s: Session, unit_id: int, t0: dt.datetime, t1: dt.datetime) -> dict:
    """The stored billing meter export (15-min kWh) covering t0..t1, as the incomer's kW."""
    for ms in sorted(s.exec(select(MeterSeries).where(MeterSeries.unit_id == unit_id)).all(), key=lambda m: -m.id):
        sr = ms.series
        a = _dt(sr["start"])
        b = a + dt.timedelta(minutes=15 * len(sr["kwh"]))
        if a <= t0 and t1 <= b:
            i0, i1 = int((t0 - a).total_seconds() // 900), -(-int((t1 - a).total_seconds()) // 900)
            return {"start": _iso(a + dt.timedelta(minutes=15 * i0)), "interval_min": 15,
                    "site_kw": [k * 4 for k in sr["kwh"][i0:i1]]}
    raise ValueError("no meter given, and no stored billing meter export covers the heat log "
                     "(POST /units/{id}/meter first, or send meter)")


def _rows(s: Session, unit_id: int) -> list[HeatData]:
    return sorted(s.exec(select(HeatData).where(HeatData.unit_id == unit_id)).all(), key=lambda r: r.start)


def _kind(m: dict) -> str:
    return "furnace" if "furnace_kw" in m else "site"


def _join(rows: list[HeatData], kind: str, step: int, profile) -> tuple[dict, list[dict]]:
    """Back-to-back meter series of one kind and interval as one; gaps read as the shop off shift."""
    pad = {"site": profile.off_shift_kw, "furnace": 0.0}[kind]
    t0 = _dt(rows[0].start)
    out: dict = {"start": _iso(t0), "interval_min": step}
    if kind == "furnace":
        out["furnace_kw"] = {f.id: [] for f in profile.furnaces}
    else:
        out["site_kw"] = []
    t, log = t0, []
    for r in rows:
        a, b = _span(r.meter)
        gap = int((a - t).total_seconds() // 60 // step)
        if kind == "furnace":
            for fid, v in out["furnace_kw"].items():
                v += [pad] * gap + list(r.meter["furnace_kw"][fid])
        else:
            out["site_kw"] += [pad] * gap + list(r.meter["site_kw"])
        t, log = b, log + r.log
    return out, log


def _month_bounds(month: str) -> tuple[dt.date, dt.date]:
    a = dt.date.fromisoformat(month + "-01")
    return a, (a.replace(day=28) + dt.timedelta(days=4)).replace(day=1)


def _thresholds(kind: str, step: int, profile) -> dict | None:
    try:
        modes = json.loads(THRESHOLDS.read_text())["modes"]
    except (OSError, ValueError, KeyError):
        return None
    mode = f"{'site_' if kind == 'site' else ''}{1 if step <= 5 else 15}min_log"
    if any(f.has_lid for f in profile.furnaces) and mode + "_lids" in modes:
        mode += "_lids"
    if mode not in modes:
        return None
    dev = json.loads(THRESHOLDS.read_text())["definitions"]["dev"]
    return {"mode": mode, "values": modes[mode]["thresholds"],
            "source": f"chosen on development seeds {dev['seeds']} of the synthetic fleet, then frozen "
                      "(data/heats_validation.json, tests/test_heats.py); ASSUMPTION until a real unit's heats "
                      "set them"}


def nominal(u, p):
    """The profile the analytics measure against: the unit's onboarded profile (its form and the sourced
    defaults, fleet.onboard), not the bill-calibrated one. Calibration fits kWh/t to the bills and so takes in
    the shop's habitual losses (an open top, long holding); measured against it those losses would shrink out
    of sight as the fit improves (heats.py, spec 7.9). Planning keeps the calibrated profile: it is what the
    shop draws. Where the furnaces or grades were changed after onboarding (PUT /units/{id}/profile), the
    current profile with each grade's onboarded kWh/t, said so in its sources."""
    from dataclasses import replace

    from ..fleet import onboard
    try:
        q, _used = onboard(u.form) if u.form else (None, None)
    except (KeyError, TypeError, ValueError):
        q = None
    if q is None:
        return p
    if [f.id for f in q.furnaces] == [f.id for f in p.furnaces] and [g.name for g in q.grades] == [g.name for g in p.grades]:
        src = dict(q.sources)
        for g in q.grades:
            src[f"grades[{g.name}].kwh_per_t"] = (f"the onboarded profile ({q.sources.get('grades', 'the form')}), "
                                                  "not the bill-calibrated kWh/t, which takes in habitual losses")
        return replace(q, sources=src)
    ref = {g.name: g.kwh_per_t for g in q.grades}
    src = dict(p.sources)
    for g in p.grades:
        if g.name in ref:
            src[f"grades[{g.name}].kwh_per_t"] = ("the onboarded kWh/t (furnaces or grades changed since onboarding), "
                                                  "not the bill-calibrated kWh/t, which takes in habitual losses")
    return replace(p, grades=tuple(replace(g, kwh_per_t=ref.get(g.name, g.kwh_per_t)) for g in p.grades), sources=src)


def _sources(p, th: dict | None, grades) -> dict:
    return {"expected_kwh_per_t": {g: p.sources.get(f"grades[{g}].kwh_per_t") or p.sources.get("grades")
                                   or "ASSUMPTION: the profile's nominal kWh per tonne" for g in sorted(grades)},
            "coefficients": "fitted on the heats in fitted_on (heats.analyse, non-negative least squares)",
            "thresholds": th["source"] if th else None}


def _empty(u, p, date: str | None, month: str | None, reason: str) -> dict:
    """No heats to show: a 200 the screens read as 'no measured heats yet' (no error in the browser)."""
    return {"unit_id": u.id, "status": "no_heat_data", "reason": reason, "date": date,
            "month": month or (date[:7] if date else None), "level": None, "meter": None, "meter_min": None,
            "log_fields": [], "heats": [], "heats_day": None, "month_summary": None, "trend": None,
            "thresholds": None, "fitted_on": None, "coefficients": None,
            "sources": {**_sources(p, None, [g.name for g in p.grades]), "coefficients": None}}


_demo_lock = threading.Lock()


def _demo_rows(s: Session, u) -> list[HeatData]:
    """A seeded fleet unit (synthetic) gets the static demo's measured heats the first time they are asked
    for: the site meter and heat log demo_data.heats_data makes from the demo's plan for the day (web/public/
    demo/units/<key>.json), stored as this unit's data, so the live demo shows the day the static demo
    shows. Nothing for a real unit, or where the static demo's files are not present (the API image)."""
    key = getattr(u, "fleet_key", None)
    plan_file = DEMO_DIR / "units" / f"{key}.json"
    if not (key and u.synthetic and plan_file.exists()):
        return []
    with _demo_lock:
        rows = _rows(s, u.id)
        if rows:
            return rows
        from .. import demo_data
        plan = json.loads(plan_file.read_text())["today"]["plan"]
        _p, meter, log = demo_data.heats_data(key, demo_data.DEMO_DATE, plan)
        t0, t1 = _span(meter)
        s.add(HeatData(unit_id=u.id, start=_iso(t0), end=_iso(t1), meter=meter, log=log,
                       source="synthetic: demo_data.heats_data (simulated shop, fixed seed)"))
        s.commit()
        return _rows(s, u.id)


def report(s: Session, u, date: str | None = None, month: str | None = None) -> dict:
    """The unit's measured heats: one day, its month and the trend (plain dict, the shape of HeatsOut)."""
    p = nominal(u, routes._profile(u))
    rows = _rows(s, u.id) or _demo_rows(s, u)
    if not rows:
        return _empty(u, p, date, month, "no meter data and heat log stored for this unit (POST /units/{id}/heats/data)")
    if date is None:
        ons = [h["switch_on"][:10] for r in rows for h in r.log if h.get("status", "tapped") == "tapped"]
        if month is not None:
            ons = [d for d in ons if d.startswith(month)]
        if not ons:
            return _empty(u, p, None, month, f"no tapped heats{' in ' + month if month else ''}")
        date = max(ons)
    month = month or date[:7]
    try:
        d = dt.date.fromisoformat(date)
        m0, m1 = _month_bounds(month)
    except ValueError:
        raise HTTPException(422, "date is YYYY-MM-DD and month YYYY-MM") from None
    prev0 = _month_bounds(f"{(m0 - dt.timedelta(days=1)):%Y-%m}")[0]
    w0 = dt.datetime.combine(min(prev0, d), dt.time())
    w1 = dt.datetime.combine(max(m1, d + dt.timedelta(days=1)), dt.time())
    if (w1 - w0).days > MAX_DAYS:
        raise HTTPException(422, f"the day and the month are more than {MAX_DAYS} days apart")
    near = [r for r in rows if _dt(r.end) > w0 and _dt(r.start) < w1]
    here = [r for r in near if _dt(r.start) <= dt.datetime.combine(d, dt.time()) < _dt(r.end)] or near
    if not here:
        return _empty(u, p, date, month, f"no meter data for {date} or {month}")
    ref = here[-1]
    kind, step = _kind(ref.meter), int(ref.meter.get("interval_min", 1))
    use = [r for r in near if _kind(r.meter) == kind and int(r.meter.get("interval_min", 1)) == step]
    meter, log = _join(use, kind, step, p)
    log = [h for h in log if w0 <= dt.datetime.strptime(h["switch_on"], _FMT) < w1]
    try:
        return {"unit_id": u.id, "status": "ok", "synthetic": any(r.source.startswith("synthetic") for r in use),
                **view(p, meter, log, date, month)}
    except (KeyError, ValueError, ZeroDivisionError) as e:
        raise HTTPException(422, f"analytics: {e}") from None


def view(p, meter: dict, log: list[dict], date: str, month: str) -> dict:
    """Measured heats of one day and its month, and the trend against the month before, from one meter
    series and its heat log (the HeatsOut shape without unit_id). Cause costs are fitted on all the
    heats given. Also writes the static demo's heats files (demo_data.heats_file)."""
    kind, step = _kind(meter), int(meter.get("interval_min", 1))
    m0, _m1 = _month_bounds(month)
    prev0 = _month_bounds(f"{(m0 - dt.timedelta(days=1)):%Y-%m}")[0]
    res = H.analyse(p, meter, log)
    th = _thresholds(kind, step, p)
    allh = res["heats"]
    if th:
        H.flag(allh, th["values"]["abnormal"], {c: v for c, v in th["values"].items() if c != "abnormal"})
    dated = [h for h in allh if not h.get("cut_short")]
    by_id = {h["heat_id"]: h["switch_on"][:10] for h in log}
    on = lambda h: h.get("date") or by_id.get(h["heat_id"], "")
    day_all = [h for h in allh if on(h) == date]                           # cut-short heats count in the day line
    day = [h for h in day_all if not h.get("cut_short")]
    cur = [h for h in dated if on(h).startswith(month)]
    prv = [h for h in dated if on(h).startswith(f"{prev0:%Y-%m}")]
    ms = H.monthly(cur) if cur else None
    fields = sorted({k for h in log for k in ("lid", "tap_temp_c") if h.get(k) is not None})
    words = {"furnace": "furnace meters", "site": "the incomer's meter, split with the heat log"}[kind]
    grades = {h.get("grade") or p.grades[0].name for h in log}
    return {
        "date": date, "month": month,
        "level": f"{words}, {step}-minute readings, heat log" + (f" with {', '.join(fields)}" if fields else ""),
        "meter": kind, "meter_min": step, "log_fields": fields,
        "heats": day, "heats_day": H.day_summary(day_all) if day else None,
        "month_summary": ms, "trend": {**H.trend(H.monthly(prv), ms), "heats": {"previous": len(prv), "current": len(cur)}}
        if prv and ms else None,
        "thresholds": th,
        "fitted_on": {"from": min(map(on, dated), default=None), "to": max(map(on, dated), default=None),
                      "heats": len(dated)},
        "coefficients": res["coefficients"],
        "sources": _sources(p, th, grades),
    }


# ---------------------------------------------------------------- endpoints
def post_data(unit_id: int, body: HeatDataIn, user: routes.CurrentUser, s: routes.S):
    """Store a meter series and its heat log (validated); overlapping data is replaced only on request."""
    u = routes._unit(s, unit_id, user)
    p = routes._profile(u)
    furnaces, grades = {f.id for f in p.furnaces}, {g.name for g in p.grades}
    source = "upload"
    try:
        meter = body.meter
        if meter is None:
            ons = [dt.datetime.strptime(h["switch_on"], _FMT) for h in body.log if h.get("switch_on")]
            taps = [dt.datetime.strptime(h["tap"], _FMT) for h in body.log if h.get("tap")]
            if not ons or not taps:
                raise ValueError("the heat log needs switch_on and tap times")
            t0 = dt.datetime.combine(min(ons).date(), dt.time())
            meter = _from_billing(s, u.id, t0, dt.datetime.combine(max(taps).date(), dt.time()) + dt.timedelta(days=1))
            source = "billing meter"
        _check_meter(meter, furnaces)
        t0, t1 = _span(meter)
        if (t1 - t0).days > MAX_DAYS:
            raise ValueError(f"one upload is at most {MAX_DAYS} days")
        _check_log(body.log, furnaces, grades, t0, t1)
    except (KeyError, TypeError, ValueError) as e:
        raise HTTPException(422, str(e)) from None
    over = [r for r in _rows(s, u.id) if _dt(r.end) > t0 and _dt(r.start) < t1]
    if over and not body.replace:
        raise HTTPException(409, f"overlaps stored data {over[0].start} to {over[0].end}; send replace: true")
    for r in over:
        s.delete(r)
    row = HeatData(unit_id=u.id, start=_iso(t0), end=_iso(t1), meter=meter, log=body.log, source=source)
    s.add(row)
    s.commit()
    s.refresh(row)
    return {"id": row.id, "unit_id": u.id, "start": row.start, "end": row.end, "days": -(-(t1 - t0) // dt.timedelta(days=1)),
            "heats_logged": len(body.log), "meter": _kind(meter), "meter_min": int(meter.get("interval_min", 1)),
            "source": source, "replaced": len(over)}


def get_heats(unit_id: int, user: routes.CurrentUser, s: routes.S,
              date: str | None = Query(None, description="YYYY-MM-DD; default the latest day with heats"),
              month: str | None = Query(None, description="YYYY-MM; default the month of `date`")):
    """Measured heats (P10): each heat's kWh/t against plan and its causes, the day, the month's
    avoidable kWh/t by cause and the trend against the month before."""
    return report(s, routes._unit(s, unit_id, user), date, month)


def share_heats(token: str, s: routes.S,
                date: str | None = Query(None, description="YYYY-MM-DD; default the latest day with heats")):
    """Supervisor: the day's measured heats (as GET /units/{id}/heats)."""
    return report(s, routes._by_token(s, token), date)


def register(app: FastAPI) -> None:
    app.post("/units/{unit_id}/heats/data", response_model=HeatDataOut, status_code=201, tags=["heats"])(post_data)
    app.get("/units/{unit_id}/heats", response_model=HeatsOut, tags=["heats"])(get_heats)
    app.get("/share/{token}/heats", response_model=HeatsOut, tags=["share"])(share_heats)

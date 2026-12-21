"""Route handlers: thin wrappers over the model's plain-dict functions.

Rules (docs/PRODUCT.md 8):
- every number returned comes from the evaluator (planning, evaluate) or the
  bill engine (tariff.bill via bill.reconcile and calibrate.savings);
- live calls (plan, re-plan, what-if) run under one wall-clock deadline for
  the whole call (LIVE_BUDGET_S), because they answer a person waiting on a
  phone; the solver gets what is left after a per-unit margin learned from
  its overshoot, and the answer carries proven_optimal and mip_gap, since a
  time limit can stop HiGHS before it proves the plan;
- standing plans are proven offline in a one-worker process pool (jobs.py),
  so a long HiGHS solve never holds this process;
- HiGHS runs on one thread everywhere (milp.py, calibrate.py).
"""

from __future__ import annotations

import atexit
import datetime as dt
import hashlib
import hmac
import json
import os
import secrets
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.request
from dataclasses import replace
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlmodel import Session, select

from .. import contract, params, planning
from .. import tariff as tariffs
from ..baselines import as_moulds_come
from ..bill import bill_record, read_bill, reconcile, tariff_for
from ..calibrate import calibrate, savings
from ..profile import ShopProfile, validate, with_ecm
from ..shop import from_profile, window_of
from . import db, jobs
from .db import AuthToken, Bill, Calibration, Job, MeterSeries, MonthState, Plan, ShareToken, Tap, Unit, User
from .schemas import (BillIn, BillPatch, CalibrateIn, LoginIn, MonthStateIn, OnboardIn, PlanIn, ProfileIn, ReplanIn,
                      RigFaultIn, StandingIn, TapIn, WhatIfIn)

LIVE_BUDGET_S = float(os.environ.get("GALAI_LIVE_BUDGET_S", "2.8"))   # the whole call, under the 3 s target
MIN_SOLVE_S = 0.3
MARGIN_START_S = 1.0          # a unit's first live call: room for everything around the solve
REPO = Path(__file__).resolve().parents[4]
FLEET_JSON = REPO / "data" / "fleet.json"
IST = ZoneInfo("Asia/Kolkata")

_state: dict[str, Any] = {"engine": None}
_margin: dict[int, float] = {}                 # unit id -> seconds the solver call overshoots its limit by
_margin_lock = threading.Lock()


# ---------------------------------------------------------------- setup, session, auth
def setup(app: FastAPI, database_url: str | None, seed: bool | None, reset: bool = False) -> None:
    _state["engine"] = db.engine_for(database_url if database_url is not None else os.environ.get("DATABASE_URL"))
    if reset:
        reset_demo(_state["engine"])
    elif seed:
        from .seed import seed_demo
        with Session(_state["engine"]) as s:
            seed_demo(s)
    atexit.register(jobs.shutdown)


def reset_demo(engine) -> None:
    """Drop every table and seed the demo again (galai-api --reset-demo, or GALAI_RESET_DEMO=1 at start):
    the public demo can be reset on a schedule. Everything stored is lost."""
    from sqlmodel import SQLModel

    from .seed import seed_demo
    SQLModel.metadata.drop_all(engine)
    SQLModel.metadata.create_all(engine)
    with Session(engine) as s:
        seed_demo(s)
    _rate.clear()
    with _margin_lock:
        _margin.clear()


def session():
    with Session(_state["engine"]) as s:
        yield s


S = Annotated[Session, Depends(session)]
bearer = HTTPBearer(auto_error=False, description="Token from POST /auth/login")


def hash_password(pw: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    return f"pbkdf2_sha256$200000${salt.hex()}${h.hex()}"


def check_password(pw: str, stored: str) -> bool:
    _algo, n, salt, h = stored.split("$")
    got = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(n)).hex()
    return hmac.compare_digest(got, h)


def current_user(s: S, cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None) -> User:
    if cred is None:
        raise HTTPException(401, "log in first (POST /auth/login)", headers={"WWW-Authenticate": "Bearer"})
    tok = s.get(AuthToken, cred.credentials)
    if tok is not None and _expired(tok):
        s.delete(tok)
        s.commit()
        raise HTTPException(401, "token expired: log in again", headers={"WWW-Authenticate": "Bearer"})
    user = s.get(User, tok.user_id) if tok else None
    if user is None:
        raise HTTPException(401, "token not valid", headers={"WWW-Authenticate": "Bearer"})
    return user


TOKEN_DAYS = float(os.environ.get("GALAI_TOKEN_DAYS", "7"))


def _expired(tok: AuthToken) -> bool:
    created = tok.created if tok.created.tzinfo else tok.created.replace(tzinfo=dt.timezone.utc)   # SQLite drops tz
    return db.now() - created > dt.timedelta(days=TOKEN_DAYS)


# ---- per-IP rate limit on the endpoints that run the solver (the public demo shares one login)
RATE_PER_MIN = int(os.environ.get("GALAI_RATE_PER_MIN", "30"))
TRUST_PROXY = os.environ.get("GALAI_TRUST_PROXY", "") == "1"      # behind a host's proxy: X-Forwarded-For
TRUSTED_HOPS = int(os.environ.get("GALAI_TRUSTED_HOPS", "1"))     # proxies in front of the API that append to it
_rate: dict[str, list[float]] = {}
_rate_lock = threading.Lock()


def rate_limit(request: Request) -> None:
    """At most RATE_PER_MIN solver calls per client IP in any 60 s window; 429 with Retry-After beyond it."""
    ip = request.client.host if request.client else "?"
    if TRUST_PROXY and request.headers.get("x-forwarded-for"):
        # the client writes the leading entries; each trusted proxy appends the address it saw, so the
        # client's real address is the TRUSTED_HOPS-th entry from the right
        hops = [x.strip() for x in request.headers["x-forwarded-for"].split(",") if x.strip()]
        if len(hops) >= TRUSTED_HOPS:
            ip = hops[-TRUSTED_HOPS]
    t = time.monotonic()
    with _rate_lock:
        hits = [x for x in _rate.get(ip, []) if t - x < 60]
        if len(hits) >= RATE_PER_MIN:
            _rate[ip] = hits
            raise HTTPException(429, f"too many solver calls: at most {RATE_PER_MIN} a minute",
                                headers={"Retry-After": str(int(60 - (t - hits[0])) + 1)})
        hits.append(t)
        _rate[ip] = hits


CurrentUser = Annotated[User, Depends(current_user)]


def _user_out(u: User) -> dict:
    return {"id": u.id, "username": u.username, "name": u.name, "role": u.role, "synthetic": u.synthetic}


def login(body: LoginIn, s: S):
    """Owner or auditor login. Demo accounts: auditor@demo and owner@demo (password: GALAI_DEMO_PASSWORD,
    default 'galai-demo')."""
    u = s.exec(select(User).where(User.username == body.username)).first()
    if u is None or not check_password(body.password, u.password_hash):
        raise HTTPException(401, "wrong username or password")
    tok = AuthToken(token=secrets.token_urlsafe(24), user_id=u.id)
    s.add(tok)
    s.commit()
    return {"token": tok.token, "user": _user_out(u)}


def me(user: CurrentUser):
    return _user_out(user)


def health(s: S):
    return {"ok": True, "version": _version(), "db": s.get_bind().dialect.name, "highs_threads": 1}


def _version() -> str:
    from .app import VERSION
    return VERSION


# ---------------------------------------------------------------- helpers
def _unit(s: Session, unit_id: int, user: User) -> Unit:
    u = s.get(Unit, unit_id)
    if u is None or user.id not in (u.owner_id, u.auditor_id):
        raise HTTPException(404, f"no unit {unit_id} for this account")
    return u


def _profile(u: Unit) -> ShopProfile:
    return ShopProfile.from_dict(u.profile)


@lru_cache(maxsize=64)
def _tariff(tariff_id: str) -> str:
    return json.dumps(tariffs.load(tariff_id))


def tariff(tariff_id: str) -> dict:
    try:
        return json.loads(_tariff(tariff_id))
    except FileNotFoundError:
        raise HTTPException(404, f"no tariff {tariff_id}") from None


def today() -> dt.date:
    return dt.datetime.now(IST).date()


def _furnaces_text(p: ShopProfile) -> str:
    kinds: dict[tuple, int] = {}
    for f in p.furnaces:
        kinds[(f.capacity_t, f.rated_kw)] = kinds.get((f.capacity_t, f.rated_kw), 0) + 1
    t = lambda c: f"{c:g} t" if c >= 1 else f"{c * 1000:g} kg"
    return ", ".join(f"{n} x {t(c)}, {kw:g} kW" + (" each" if n > 1 else "") for (c, kw), n in kinds.items())


def usual_numbers(profile: ShopProfile, t: dict, month: int | None = None) -> tuple[dict, Any]:
    """The usual day's numbers (heats evenly spaced, rule-compliant), from the evaluator, in plan_day's shape."""
    _p, shop, window = planning._context(profile, {})       # noqa: SLF001 (same numbers as a plan's)
    try:
        sched = as_moulds_come(shop, window)
    except RuntimeError:
        sched = as_moulds_come(shop, window, legacy=True)
    return planning._numbers(sched, shop, window, t, month, None), shop   # noqa: SLF001


def _summary(u: Unit, s: Session) -> dict:
    if not u.summary:
        try:
            n, shop = usual_numbers(_profile(u), tariff(u.tariff_id))
            u.summary = {"rs_t": n["rs_t"], "kwh_t": n["kwh_t"],
                         "melt_utilisation_pct": 100 * shop.melt_utilisation()}
        except Exception as e:         # noqa: BLE001 (a portfolio row must not fail the list)
            u.summary = {"rs_t": None, "kwh_t": None, "melt_utilisation_pct": None, "error": str(e)}
        s.add(u)
        s.commit()
        s.refresh(u)
    cal = s.exec(select(Calibration).where(Calibration.unit_id == u.id).order_by(Calibration.id.desc())).first()
    nbills = len(s.exec(select(Bill.id).where(Bill.unit_id == u.id)).all())
    has_plan = s.exec(select(Plan.id).where(Plan.unit_id == u.id)).first() is not None
    p = _profile(u)
    return {
        "id": u.id, "name": u.name, "cluster": u.cluster, "tariff_id": u.tariff_id, "synthetic": u.synthetic,
        "owner_id": u.owner_id, "auditor_id": u.auditor_id, "planning_mode": u.planning_mode,
        "furnaces": _furnaces_text(p), "good_t_month": p.good_t_month,
        "rs_t": u.summary.get("rs_t"), "kwh_t": u.summary.get("kwh_t"),
        "melt_utilisation_pct": u.summary.get("melt_utilisation_pct"),
        "calibration_confidence": cal.result.get("confidence") if cal else None,
        "bills": nbills, "status": "planning" if has_plan else ("calibrated" if cal else "needs bills"),
        "fleet_key": u.fleet_key,
    }


def _unit_out(u: Unit, s: Session) -> dict:
    tok = s.exec(select(ShareToken).where(ShareToken.unit_id == u.id, ShareToken.active)).first()
    return {**_summary(u, s), "profile": u.profile, "provenance": u.provenance,
            "share_token": tok.token if tok else None}


# ---------------------------------------------------------------- units
def list_units(user: CurrentUser, s: S):
    """The caller's units: an auditor's portfolio, or an owner's own units."""
    col = Unit.auditor_id if user.role == "auditor" else Unit.owner_id
    return [_summary(u, s) for u in s.exec(select(Unit).where(col == user.id).order_by(Unit.id)).all()]


def create_unit(body: OnboardIn, user: CurrentUser, s: S):
    """Onboard a unit from the wizard's answers (fleet.onboard). Returns the profile and where each value came from."""
    from ..fleet import onboard
    form = body.model_dump(exclude={"planning_mode", "owner_id"}, exclude_none=True)
    form["unit"] = dict(form["unit"])
    t_id = form["unit"].get("tariff_id")
    if not t_id:
        raise HTTPException(422, "unit.tariff_id is needed (GET /tariffs)")
    tariff(t_id)
    try:
        profile, used = onboard(form)
    except (KeyError, ValueError, TypeError) as e:
        raise HTTPException(422, f"onboarding: {e}") from None
    owner = body.owner_id if body.owner_id is not None else (user.id if user.role == "owner" else None)
    u = Unit(name=form["unit"]["name"], cluster=form["unit"].get("cluster", ""), tariff_id=t_id,
             planning_mode=body.planning_mode, owner_id=owner,
             auditor_id=user.id if user.role == "auditor" else None,
             profile=profile.to_dict(), provenance=used, form=form)
    s.add(u)
    s.commit()
    s.refresh(u)
    s.add(ShareToken(token=secrets.token_urlsafe(16), unit_id=u.id))
    s.commit()
    return _unit_out(u, s)


def get_unit(unit_id: int, user: CurrentUser, s: S):
    return _unit_out(_unit(s, unit_id, user), s)


def put_profile(unit_id: int, body: ProfileIn, user: CurrentUser, s: S):
    """Replace the unit's ShopProfile (auditor's advanced settings)."""
    u = _unit(s, unit_id, user)
    try:
        p = ShopProfile.from_dict(body.profile)
        validate(p)
    except (KeyError, TypeError, ValueError) as e:
        raise HTTPException(422, f"profile: {e}") from None
    u.profile, u.summary = p.to_dict(), {}
    s.add(u)
    s.commit()
    s.refresh(u)
    return _unit_out(u, s)


def new_share(unit_id: int, user: CurrentUser, s: S):
    """A new supervisor share token (the old one stops working)."""
    u = _unit(s, unit_id, user)
    for t in s.exec(select(ShareToken).where(ShareToken.unit_id == u.id)).all():
        t.active = False
        s.add(t)
    s.add(ShareToken(token=secrets.token_urlsafe(16), unit_id=u.id))
    s.commit()
    return _unit_out(u, s)


def _month_state(s: Session, unit_id: int, month: str) -> MonthState | None:
    return s.exec(select(MonthState).where(MonthState.unit_id == unit_id, MonthState.month == month)).first()


def get_month(unit_id: int, month: str, user: CurrentUser, s: S):
    """This month's highest demand so far (passed to every plan as md_so_far_kva)."""
    _unit(s, unit_id, user)
    m = _month_state(s, unit_id, month)
    return {"unit_id": unit_id, "month": month, "md_so_far_kva": m.md_so_far_kva if m else 0.0,
            "source": m.source if m else "none"}


def put_month(unit_id: int, month: str, body: MonthStateIn, user: CurrentUser, s: S):
    _unit(s, unit_id, user)
    m = _month_state(s, unit_id, month) or MonthState(unit_id=unit_id, month=month)
    m.md_so_far_kva, m.source, m.updated = body.md_so_far_kva, body.source, db.now()
    s.add(m)
    s.commit()
    return {"unit_id": unit_id, "month": month, "md_so_far_kva": m.md_so_far_kva, "source": m.source}


# ---------------------------------------------------------------- tariffs
def list_tariffs():
    out = []
    for tid in tariffs.library():
        t = tariff(tid)
        out.append({"id": tid, "name": t["name"], "discom": t["discom"], "state": t["state"],
                    "effective_from": t["effective_from"], "billing_unit": t["billing_unit"]})
    return out


def get_tariff(tariff_id: str):
    t = tariff(tariff_id)
    return {**t, "bands": tariffs.bands_summary(t)}


def tod_block(t: dict, month: int) -> dict:
    ec = t["energy_charge"]
    bands = []
    for b in tariffs.season(t, month)["bands"]:
        adder = tariffs.tod_adder(t, b, ec)
        bands.append({"zone": b["zone"], "start_h": b["start_h"], "end_h": b["end_h"], "value": b["value"],
                      "adder_rs": adder, "kind": "cheap" if adder < 0 else ("dear" if adder > 0 else "normal")})
    return {"tariff_id": t["id"], "name": t["name"], "month": month, "tod_kind": t["tod"]["kind"],
            "energy_charge": ec, "billing_unit": t["billing_unit"], "bands": bands}


# ---------------------------------------------------------------- bills
def _bill_out(b: Bill) -> dict:
    r = b.record
    return {"id": b.id, "unit_id": b.unit_id, "month": b.month, "source": b.source, "synthetic": b.synthetic,
            "record": r, "missing": _missing(r), "warnings": r.get("warnings", []), "reconcile": b.reconcile}


def _missing(r: dict) -> list[str]:
    out = [k for k in ("kwh", "billing_demand_kva", "contract_demand_kva") if r.get(k) is None]
    out += [f"zone_units.{z}" for z, v in (r.get("zone_units") or {}).items() if v is None]
    out += [f"zone_md_kva.{z}" for z, v in (r.get("zone_md_kva") or {}).items() if v is None]
    out += [k for k in ("tonnage", "operating_days") if not r.get(k)]
    return out


def verified(r: dict) -> bool:
    """A bill counts for calibration and the M&V baseline unless the photo reader flagged it: a bill read by
    SIE counts only once every printed line is rebuilt to the paisa (typed and PDF bills as before)."""
    read = r.get("read") or {}
    return read.get("reader") != "sie" or bool(read.get("verified"))


def _reconcile(r: dict) -> dict | None:
    if not r.get("charges") or r["charges"].get("total") is None or not r.get("tariff_id"):
        return None
    try:
        return reconcile(r)
    except Exception as e:             # noqa: BLE001 (a bill that cannot be rebuilt is still stored)
        return {"ok": False, "error": str(e), "lines": {}}


def read_only(file: Annotated[UploadFile, File(description="MSEDCL HT bill PDF")]):
    """Read a bill PDF without storing it: the Bill record with warnings and missing fields (wizard preview)."""
    r = _read_pdf(file)
    return {"record": r, "missing": _missing(r), "warnings": r.get("warnings", []), "reconcile": _reconcile(r)}


def _read_pdf(file: UploadFile) -> dict:
    data = file.file.read()
    if not data.startswith(b"%PDF"):
        raise HTTPException(422, "not a PDF")
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "bill.pdf"
        path.write_bytes(data)
        try:
            return read_bill(path)
        except (ValueError, RuntimeError) as e:
            raise HTTPException(422, f"bill reader: {e}") from None


def list_bills(unit_id: int, user: CurrentUser, s: S):
    _unit(s, unit_id, user)
    return [_bill_out(b) for b in s.exec(select(Bill).where(Bill.unit_id == unit_id).order_by(Bill.month)).all()]


def _store_bill(s: Session, u: Unit, r: dict, source: str, filename: str | None = None) -> Bill:
    b = Bill(unit_id=u.id, month=r["month"], source=source, record=r, reconcile=_reconcile(r), filename=filename,
             synthetic=bool(r.get("synthetic")))
    s.add(b)
    s.commit()
    s.refresh(b)
    return b


def add_bill(unit_id: int, body: BillIn, user: CurrentUser, s: S):
    """Manual entry; the same record as the PDF reader."""
    u = _unit(s, unit_id, user)
    f = body.model_dump(exclude_none=True)
    tid = f.pop("tariff_id", None) or tariff_for(u.tariff_id.rsplit("/", 1)[0], body.month)
    try:
        r = bill_record(f.pop("month"), f.pop("kwh"), f.pop("zone_units"), f.pop("billing_demand_kva"),
                        f.pop("contract_demand_kva"), tariff_id=tid, kvah=f.pop("kvah", None),
                        zone_md_kva=f.pop("zone_md_kva", None), **f)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    r["source"] = {"*": "manual entry"}
    return _bill_out(_store_bill(s, u, r, "manual"))


def upload_bill(unit_id: int, user: CurrentUser, s: S,
                file: Annotated[UploadFile, File(description="MSEDCL HT bill PDF")],
                tonnage: Annotated[float | None, Form(description="Good castings in the bill's month, t")] = None,
                operating_days: Annotated[float | None, Form()] = None):
    """Upload the bill PDF: read, store, reconcile every printed line against the tariff engine."""
    u = _unit(s, unit_id, user)
    r = _read_pdf(file)
    if tonnage is not None:
        r["tonnage"] = tonnage
    if operating_days is not None:
        r["operating_days"] = operating_days
    return _bill_out(_store_bill(s, u, r, "pdf", file.filename))


def patch_bill(unit_id: int, bill_id: int, body: BillPatch, user: CurrentUser, s: S):
    """Fill what the reader could not read (tonnage, operating days, zone MD)."""
    _unit(s, unit_id, user)
    b = s.get(Bill, bill_id)
    if b is None or b.unit_id != unit_id:
        raise HTTPException(404, f"no bill {bill_id} on unit {unit_id}")
    r = dict(b.record)
    if body.tonnage is not None:
        r["tonnage"] = body.tonnage
    if body.operating_days is not None:
        r["operating_days"] = body.operating_days
    if body.zone_md_kva:
        r["zone_md_kva"] = {**(r.get("zone_md_kva") or {}), **body.zone_md_kva}
        for z in body.zone_md_kva:
            r.setdefault("source", {})[f"zone_md_kva.{z}"] = "entered by the user"
    if body.zone_units:
        from ..bill_reader import complete
        done = complete(r, {"zone_units": body.zone_units})
        r = done["record"]
        b.reconcile = done["reconcile"] if done["reconcile"] is not None else _reconcile(r)
    r["missing"] = _missing(r)
    b.record = r
    s.add(b)
    s.commit()
    s.refresh(b)
    return _bill_out(b)


# ---------------------------------------------------------------- meter series
def upload_meter(unit_id: int, user: CurrentUser, s: S,
                 file: Annotated[UploadFile, File(description="15-min meter export, CSV (meter.read_csv formats)")],
                 stamp: Annotated[str, Form(description="'end' (meter convention) or 'start'")] = "end"):
    """Import a meter export (meter.read_csv): stored per unit; its month MD feeds every plan's
    md_so_far_kva, and whole calendar months come back as Bill records (evaluate.month_bill) to review
    and add as bills."""
    from ..meter import monthly_bills, read_csv
    u = _unit(s, unit_id, user)
    try:
        series = read_csv(file.file.read().decode("utf-8-sig"), stamp=stamp)
    except (ValueError, UnicodeDecodeError) as e:
        raise HTTPException(422, f"meter CSV: {e}") from None
    ms = MeterSeries(unit_id=u.id, series=series, filename=file.filename)
    s.add(ms)
    s.commit()
    s.refresh(ms)
    t, p = tariff(u.tariff_id), _profile(u)
    start = dt.datetime.fromisoformat(series["start"])
    end = start + dt.timedelta(minutes=15 * len(series["kwh"]))
    months, m = [], dt.date(start.year, start.month, 1)
    while m <= end.date():
        key = m.strftime("%Y-%m")
        months.append({"month": key, "md_counted_kva": counted_md(series, t, key, pf=p.pf)})
        m = (m.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    try:
        bills = monthly_bills(series, t, p.contract_demand_kva, pf=p.pf)
    except ValueError as e:
        bills, series["warnings"] = [], series.get("warnings", []) + [str(e)]
    return {"id": ms.id, "unit_id": u.id, "start": series["start"], "slots": len(series["kwh"]),
            "has_kvah": series.get("kvah") is not None, "warnings": series.get("warnings", []),
            "months": months, "bills": bills}


# ---------------------------------------------------------------- calibration
def _cal_out(c: Calibration) -> dict:
    r = {k: v for k, v in c.result.items() if k not in ("baseline", "profile")}
    return {"id": c.id, "unit_id": c.unit_id, **r}


def calibrate_unit(unit_id: int, body: CalibrateIn, user: CurrentUser, s: S):
    """Fit the unit from its bills and update its profile (calibrate.calibrate)."""
    u = _unit(s, unit_id, user)
    q = select(Bill).where(Bill.unit_id == unit_id).order_by(Bill.month)
    bills = [b for b in s.exec(q).all() if body.bill_ids is None or b.id in body.bill_ids]
    usable = [b for b in bills if b.record.get("tonnage") and verified(b.record)]
    if not usable:
        raise HTTPException(422, "no bill with tonnage: add bills and fill their tonnage (PATCH the bill)")
    try:
        res = calibrate(u.profile, [b.record for b in usable], yield_known=body.yield_known,
                        tonnage_tolerance=body.tonnage_tolerance)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422, f"calibration: {e}") from None
    c = Calibration(unit_id=u.id, bill_ids=[b.id for b in usable], result=res)
    u.profile, u.summary = res["profile"], {}
    s.add(c)
    s.add(u)
    s.commit()
    s.refresh(c)
    return _cal_out(c)


def _latest_cal(s: Session, unit_id: int) -> Calibration | None:
    return s.exec(select(Calibration).where(Calibration.unit_id == unit_id).order_by(Calibration.id.desc())).first()


def get_calibration(unit_id: int, user: CurrentUser, s: S):
    _unit(s, unit_id, user)
    c = _latest_cal(s, unit_id)
    if c is None:
        raise HTTPException(404, "not calibrated yet (POST /units/{id}/calibrate)")
    return _cal_out(c)


# ---------------------------------------------------------------- plans (live)
def _live(unit_id: int, t_call: float, call):
    """Run a solve inside the call's deadline. The solver gets what is left of LIVE_BUDGET_S after a
    per-unit margin for everything around it (model build, the greedy reserve, why-this-time, a loaded
    machine). After each call the margin moves by how far the call's wall time missed or beat the budget."""
    with _margin_lock:
        margin = _margin.get(unit_id, MARGIN_START_S)
    limit = max(MIN_SOLVE_S, LIVE_BUDGET_S - margin - (time.perf_counter() - t_call))
    out = call(limit)
    wall = time.perf_counter() - t_call
    with _margin_lock:
        m = _margin.get(unit_id, MARGIN_START_S)
        m = m + 0.9 * (wall - LIVE_BUDGET_S) if wall > LIVE_BUDGET_S else m - 0.2 * (LIVE_BUDGET_S - wall)
        _margin[unit_id] = min(2.5, max(0.2, m))
    return out


def _md_so_far(s: Session, unit_id: int, date: str | None, given: float | None) -> float | None:
    """The month's highest counted demand before `date`: the caller's value, else the unit's meter
    series when one covers that month, else the stored month state."""
    if given is not None:
        return given
    if not date:
        return None
    u = s.get(Unit, unit_id)
    for ms in s.exec(select(MeterSeries).where(MeterSeries.unit_id == unit_id).order_by(MeterSeries.id.desc())):
        md = counted_md(ms.series, tariff(u.tariff_id), date[:7], before=date, pf=_profile(u).pf)
        if md is not None:
            return md
    m = _month_state(s, unit_id, date[:7])
    return m.md_so_far_kva if m else None


def counted_md(series: dict, t: dict, month: str, before: str | None = None, pf: float = 0.95) -> float | None:
    """Highest kVA over the month's 15-min slots in zones the tariff counts for billing demand (zone A
    is not counted on MSEDCL), up to `before` (YYYY-MM-DD, exclusive). None if the series has no slot
    in that month."""
    start = dt.datetime.fromisoformat(series["start"])
    zl = tariffs.zones(t, int(month[5:]))
    excl = set(t["billing_demand"].get("md_excluded_zones", []))
    kv = series.get("kvah")
    stop = dt.datetime.fromisoformat(before) if before else None
    best = None
    for i, kwh in enumerate(series["kwh"]):
        ts = start + dt.timedelta(minutes=15 * i)
        if ts.strftime("%Y-%m") != month or (stop and ts >= stop) or kwh != kwh:     # kwh != kwh: a gap (NaN)
            continue
        if zl[(ts.hour * 60 + ts.minute) // 15] in excl:
            continue
        kva = 4 * (kv[i] if kv is not None and kv[i] == kv[i] else kwh / pf)
        best = kva if best is None else max(best, kva)
    return best


def with_load_kva(numbers: dict, pf: float) -> dict:
    """A plan's numbers with load_kva: kVA per 15-min slot, load_kw / pf, the division the evaluator makes
    for peak_kva (evaluate.score) and counted_md_kva (evaluate.counted_md_kva), so the web never divides."""
    return {**numbers, "load_kva": [v / pf for v in numbers["load_kw"]]}


def plan_body(body: dict) -> dict:
    """A day plan (planning.plan_day / replan output) as served: numbers with load_kva on the power factor of
    the shop the plan was scored on (planning._context, as planning.md_alert rebuilds it). The stored body
    is not changed."""
    _p, shop, _w = planning._context(ShopProfile.from_dict(body["profile"]),        # noqa: SLF001
                                     dict(body.get("inputs") or {}))
    return {**body, "numbers": with_load_kva(body["numbers"], shop.pf)}


def _plan_out(p: Plan, t: dict | None = None) -> dict:
    body = p.body
    t = t or tariff(body.get("tariff_id"))
    month = body.get("month") or (int(p.date[5:7]) if p.date else 1)
    return {"id": p.id, "unit_id": p.unit_id, "date": p.date, "parent_id": p.parent_id, "kind": p.kind,
            "synthetic": p.synthetic, "wall_s": p.wall_s, "tod": tod_block(t, month), "md_alert": _md_alert(p),
            "plan": plan_body(body)}


def _md_alert(p: Plan, now: str | None = None, meter_kva: float | None = None) -> dict | None:
    """planning.md_alert (row 3b) for a plan of today: would starting the next heat now lift the month's
    billed demand? From the plan's own load at `now` (default: the clock), or the meter's reading."""
    if p.date != today().isoformat():
        return None
    now = now or p.body.get("now") or dt.datetime.now(IST).strftime("%H:%M")
    try:
        return planning.md_alert(p.body, now, meter_kva, p.body.get("md_so_far_kva"),
                                 tariff=tariff(p.body.get("tariff_id")))
    except Exception:                  # noqa: BLE001 (an alert must never fail the plan)
        return None


def _make_plan(s: Session, u: Unit, body: PlanIn, t_call: float) -> dict:
    date = body.date or (today() + dt.timedelta(days=1)).isoformat()
    t = tariff(u.tariff_id)
    kw: dict[str, Any] = {}
    md = _md_so_far(s, u.id, date, body.md_so_far_kva)
    if md is not None:
        kw["md_so_far_kva"] = md
    try:
        out = _live(u.id, t_call, lambda lim: planning.plan_day(u.profile, t, date, body.inputs, time_limit=lim, **kw))
    except (ValueError, KeyError) as e:
        raise HTTPException(422, f"plan: {e}") from None
    except RuntimeError as e:
        raise HTTPException(409, f"no plan: {e}") from None
    if md is not None:
        out["md_so_far_kva"] = md
    p = Plan(unit_id=u.id, date=date, kind="live", body=out, synthetic=u.synthetic,
             wall_s=round(time.perf_counter() - t_call, 3))
    s.add(p)
    s.commit()
    s.refresh(p)
    return _plan_out(p, t)


def make_plan(unit_id: int, body: PlanIn, user: CurrentUser, s: S):
    """The day's plan, live: the whole call stays inside the 3 s budget; proven_optimal and mip_gap say how good."""
    t_call = time.perf_counter()
    return _make_plan(s, _unit(s, unit_id, user), body, t_call)


def list_plans(unit_id: int, user: CurrentUser, s: S,
               date: Annotated[str | None, Query(description="YYYY-MM-DD")] = None):
    _unit(s, unit_id, user)
    q = select(Plan).where(Plan.unit_id == unit_id)
    if date:
        q = q.where(Plan.date == date)
    return [_plan_out(p) for p in s.exec(q.order_by(Plan.id)).all()]


def _plan(s: Session, plan_id: int) -> Plan:
    p = s.get(Plan, plan_id)
    if p is None:
        raise HTTPException(404, f"no plan {plan_id}")
    return p


def get_plan(plan_id: int, user: CurrentUser, s: S):
    p = _plan(s, plan_id)
    _unit(s, p.unit_id, user)
    return _plan_out(p)


def _replan(s: Session, u: Unit, parent: Plan, body: ReplanIn, t_call: float) -> dict:
    if parent.kind != "live":
        raise HTTPException(409, "re-plan a day's plan (POST /units/{id}/plans first)")
    t = tariff(parent.body.get("tariff_id") or u.tariff_id)
    kw: dict[str, Any] = {}
    md = _md_so_far(s, u.id, parent.date, None)
    if md is not None:
        kw["md_so_far_kva"] = md
    changes = list(body.changes)
    if body.moulds_ready is not None:      # row 3b: a change kind, credited to the heats already started
        changes.append({"kind": "moulds_ready", "tonnes": body.moulds_ready})
    try:
        out = _live(u.id, t_call, lambda lim: planning.replan(parent.body, body.now, changes, tariff=t,
                                                               time_limit=lim, **kw))
    except (ValueError, KeyError) as e:
        raise HTTPException(422, f"re-plan: {e}") from None
    except RuntimeError as e:
        raise HTTPException(409, f"no plan: {e}") from None
    if md is not None:
        out["md_so_far_kva"] = md
    p = Plan(unit_id=u.id, date=parent.date, kind="live", parent_id=parent.id, body=out, synthetic=u.synthetic,
             wall_s=round(time.perf_counter() - t_call, 3))
    s.add(p)
    s.commit()
    s.refresh(p)
    return _plan_out(p, t)


def replan_plan(plan_id: int, body: ReplanIn, user: CurrentUser, s: S):
    """Something changed: plan the rest of the day from `now`. Heats already started stay as they ran."""
    t_call = time.perf_counter()
    parent = _plan(s, plan_id)
    return _replan(s, _unit(s, parent.unit_id, user), parent, body, t_call)


def _tap(s: Session, p: Plan, body: TapIn) -> dict:
    heats = p.body.get("heats", [])
    h = next((x for x in heats if x["id"] == body.heat_id), None) if body.heat_id else None
    if body.heat_id and h is None:
        raise HTTPException(404, f"no heat {body.heat_id} in plan {p.id}")
    furnace = body.furnace or (h["furnace"] if h else None)
    if furnace is None:
        raise HTTPException(422, "give heat_id or furnace")
    if not _hhmm(body.start):
        raise HTTPException(422, "start must be HH:MM")
    tap = Tap(plan_id=p.id, heat_id=body.heat_id, furnace=furnace, start=body.start,
              grade=body.grade or (h["grade"] if h else None), hold_min=body.hold_min,
              planned_start=h["start"] if h else None)
    s.add(tap)
    s.commit()
    s.refresh(tap)
    return _tap_out(tap)


def _hhmm(x: str) -> bool:
    try:
        h, m = x.split(":")
        return 0 <= int(h) < 24 and 0 <= int(m) < 60
    except ValueError:
        return False


def _tap_out(t: Tap) -> dict:
    late = None
    if t.planned_start:
        mins = lambda x: int(x[:2]) * 60 + int(x[3:])
        late = (mins(t.start) - mins(t.planned_start) + 720) % 1440 - 720
    return {"id": t.id, "plan_id": t.plan_id, "heat_id": t.heat_id, "furnace": t.furnace, "start": t.start,
            "grade": t.grade, "hold_min": t.hold_min, "planned_start": t.planned_start, "late_min": late}


def add_tap(plan_id: int, body: TapIn, user: CurrentUser, s: S):
    """Log a heat's actual start (the tap log). It does not re-plan: send {kind: actual} to re-plan from the log."""
    p = _plan(s, plan_id)
    _unit(s, p.unit_id, user)
    return _tap(s, p, body)


def list_taps(plan_id: int, user: CurrentUser, s: S):
    p = _plan(s, plan_id)
    _unit(s, p.unit_id, user)
    return [_tap_out(t) for t in s.exec(select(Tap).where(Tap.plan_id == plan_id).order_by(Tap.id)).all()]


# ---------------------------------------------------------------- standing plans (offline)
def _job_out(j: Job) -> dict:
    r = j.result
    if j.kind == "standing" and isinstance(r, dict) and isinstance(r.get("patterns"), dict):   # plan_week output
        r = {**r, "patterns": {k: plan_body(v) for k, v in r["patterns"].items()}}
    return {"id": j.id, "unit_id": j.unit_id, "kind": j.kind, "status": j.status, "error": j.error,
            "result": r}


def start_standing(unit_id: int, body: StandingIn, user: CurrentUser, s: S):
    """Queue a standing (weekly) plan, proven offline by the background worker."""
    u = _unit(s, unit_id, user)
    j = Job(unit_id=u.id, kind="standing", request=body.model_dump())
    s.add(j)
    s.commit()
    s.refresh(j)
    jobs.submit(_state["engine"], j.id, u.profile, u.tariff_id, body.patterns, body.days, body.month)
    return _job_out(j)


def get_standing(unit_id: int, user: CurrentUser, s: S):
    """The unit's latest standing-plan job and, when done, the proven plan."""
    _unit(s, unit_id, user)
    j = s.exec(select(Job).where(Job.unit_id == unit_id, Job.kind == "standing").order_by(Job.id.desc())).first()
    if j is None:
        raise HTTPException(404, "no standing plan yet (POST /units/{id}/standing)")
    return _job_out(j)


def get_job(job_id: int, user: CurrentUser, s: S):
    j = s.get(Job, job_id)
    if j is None:
        raise HTTPException(404, f"no job {job_id}")
    _unit(s, j.unit_id, user)
    return _job_out(j)


# ---------------------------------------------------------------- savings, audit, what-if
def _views():
    """Row 9's view functions (sim/src/galai/views.py) once that branch is merged; None before."""
    try:
        from .. import views
        return views
    except ImportError:
        return None


def get_mv(unit_id: int, user: CurrentUser, s: S,
           share: Annotated[float, Query(ge=0, le=1, description="Shared-savings share of the avoided cost "
                                                                   "(team business model, Phase 1 deck slide 10)")] = 0.20,
           confidence: Annotated[float, Query(gt=0.5, lt=1, description="Two-sided confidence of the interval")] = 0.90,
           invoice_on: Annotated[str, Query(pattern="^(lower_bound|point)$",
                                            description="Bill the share on the interval's lower bound (default, "
                                                        "conservative) or on the point estimate")] = "lower_bound",
           baseline_from: Annotated[str | None, Query(description="YYYY-MM; default: the calibration's first bill")] = None,
           baseline_to: Annotated[str | None, Query(description="YYYY-MM; default: the calibration's last bill")] = None,
           reporting_from: Annotated[str | None, Query(description="YYYY-MM; default: the month after the baseline")] = None,
           reporting_to: Annotated[str | None, Query(description="YYYY-MM; default: the unit's last bill")] = None):
    """Savings verification report (mv.report): a tonnage- and days-normalised baseline from the pre-Galai bills,
    each reporting month's avoided cost and energy with the uncertainty of the total, the ToD-shift part,
    acceptance against the published criteria, and the shared-savings invoice. Printable as a page."""
    from .. import mv
    u = _unit(s, unit_id, user)
    bills = [b for b in s.exec(select(Bill).where(Bill.unit_id == unit_id).order_by(Bill.month)).all()
             if b.record.get("tonnage") and b.record.get("operating_days") and verified(b.record)]
    if not bills:
        raise HTTPException(422, "no bill with tonnage and operating days")
    c = _latest_cal(s, unit_id)
    cal_months = sorted(b.month for b in bills if c and b.id in c.bill_ids)
    b0 = baseline_from or (cal_months[0] if cal_months else bills[0].month)
    b1 = baseline_to or (cal_months[-1] if cal_months else None)
    if b1 is None:
        raise HTTPException(422, "give baseline_to (no calibration to take the baseline period from)")
    r0, r1 = reporting_from or "0000-00", reporting_to or "9999-99"
    pre = [b.record for b in bills if b0 <= b.month <= b1]
    post = [b.record for b in bills if b.month > b1 and r0 <= b.month <= r1]
    if not post:
        raise HTTPException(404, f"no reporting-period bill after {b1}: add the bills of the months on Galai")
    try:
        out = mv.report(pre, post, share=share, confidence=confidence, invoice_on=invoice_on)
    except (ValueError, KeyError) as e:
        raise HTTPException(422, f"M&V: {e}") from None
    return {**out, "unit_id": u.id, "unit_name": u.name, "synthetic": out["synthetic"] or u.synthetic}


def get_savings(unit_id: int, user: CurrentUser, s: S, month: Annotated[str, Query(description="YYYY-MM")]):
    """Monthly check: this month's bill against the calibrated baseline (IPMVP Option C idea). With row 9's
    views.owner_card, the response also carries the owner card (`card`)."""
    u = _unit(s, unit_id, user)
    c = _latest_cal(s, unit_id)
    if c is None:
        raise HTTPException(409, "calibrate the unit from its pre-Galai bills first")
    b = s.exec(select(Bill).where(Bill.unit_id == unit_id, Bill.month == month).order_by(Bill.id.desc())).first()
    if b is None:
        raise HTTPException(404, f"no bill for {month}")
    if not b.record.get("tonnage"):
        raise HTTPException(422, f"the {month} bill needs its tonnage (PATCH the bill)")
    v = _views()
    try:
        if v is not None and hasattr(v, "owner_card"):
            base = [x.record for x in s.exec(select(Bill).where(Bill.id.in_(c.bill_ids))).all()]
            # row 9b: a fleet unit's benefit block (fleet.json) goes on its owner card; onboarded units have none
            benefit = _fleet()["units"].get(u.fleet_key, {}).get("benefit") if u.fleet_key and FLEET_JSON.exists() \
                else None
            card = v.owner_card(u.profile, u.tariff_id, base, b.record, calibration=c.result, benefit=benefit)
            out = {**card["savings"], "card": card}
        else:
            out = savings(c.result, b.record)
    except (ValueError, RuntimeError) as e:
        raise HTTPException(422, f"savings: {e}") from None
    return {**out, "measured": not (u.synthetic or b.synthetic), "bill_id": b.id, "calibration_id": c.id,
            "synthetic": u.synthetic or b.synthetic}


SEC_RANGE = (1000, 1200)        # kWh per good tonne, Kolhapur cluster [SAM_KOL p.19; UNIDO_CBE p.19-20]


def _audit(u: Unit, s: Session) -> dict:
    p, t = _profile(u), tariff(u.tariff_id)
    base, shop = usual_numbers(p, t)
    yr_days = p.operating_days
    benchmark = {
        "kwh_t": base["kwh_t"], "rs_t": base["rs_t"], "tco2_t": base["tco2_t"],
        "sec_range_kwh_t": list(SEC_RANGE), "sec_source": "SAM_KOL p.19; UNIDO_CBE p.19-20",
        "melt_utilisation_pct": 100 * shop.melt_utilisation(),
        "position": "below" if base["kwh_t"] < SEC_RANGE[0] else ("above" if base["kwh_t"] > SEC_RANGE[1] else "inside"),
        "model": True,
    }
    flags = []
    bills = [b.record for b in s.exec(select(Bill).where(Bill.unit_id == u.id).order_by(Bill.month)).all()]
    if bills:
        last = bills[-1]
        rule = t["billing_demand"]
        cd = last.get("contract_demand_kva") or p.contract_demand_kva
        # the contract-demand optimiser (contract.py), the same rule as the full audit's flag
        try:
            r = contract.recommend(bills, cd, profile=p)
        except (ValueError, KeyError, TypeError):      # a bill without the fields to re-bill it
            r = None
        if r and r["direction"] != "keep":
            lower = r["direction"] == "lower"
            flags.append({
                "code": "over_contracted" if lower else "under_contracted", "rs_month": r["saving_rs_year"] / 12,
                "recommended_kva": r["recommended_kva"],
                "text": (f"Billed demand sits at the {rule['cd_floor_pct']}% floor of {cd:.0f} kVA in "
                         f"{r['current']['months_at_floor']} of {r['months']} months" if lower else
                         f"In {r['current']['months_over_with_margin']} of {r['months']} months MD passed the {cd:.0f} kVA "
                         f"contract demand less its {r['headroom_pct']:.1f}% headroom")
                        + f": {r['recommended_kva']:.0f} kVA keeps the highest MD ({r['max_md_kva']:.0f} kVA) inside its cap, "
                          f"{r['saving_rs_year']:+,.0f} Rs a year on these bills"})
        lf = [100 * (b.get("kvah") or b["kwh"]) / (cd * 24 * (b.get("days") or 30)) for b in bills if b.get("kwh")]
        if lf and t.get("lf_incentive") and max(lf) < t["lf_incentive"]["from_pct"]:
            flags.append({"code": "load_factor", "text": f"Load factor {max(lf):.0f}%: the incentive starts at "
                                                         f"{t['lf_incentive']['from_pct']}%"})
    # retrofits on the lower of nominal and measured energy (views._ecm_basis, the same rule)
    c = _latest_cal(s, u.id)
    p_e, base_e = p, base
    basis = {"code": "nominal_uncalibrated", "measured_above_nominal_pct": None,
             "text": "applied to nominal energy: the profile's sourced priors (no calibration)"}
    nd = (c.result or {}).get("nominal_profile") if c else None
    if nd:
        nom = ShopProfile.from_dict(nd)
        nbase, _ = usual_numbers(nom, t)
        gap = 100 * (base["kwh_t"] / nbase["kwh_t"] - 1)
        if gap >= 0:
            p_e, base_e = nom, nbase
            basis = {"code": "nominal", "measured_above_nominal_pct": gap,
                     "text": f"applied to nominal energy (conservative): the unit's measured energy is {gap:.1f}% "
                             f"above nominal"}
        else:
            basis = {"code": "measured", "measured_above_nominal_pct": gap,
                     "text": f"applied to the unit's measured energy (conservative): it is {-gap:.1f}% below nominal"}
    ecm = []
    yr = lambda n: (n["total_rs"]) * yr_days / 1e5
    for m in params.ECM:
        q, capex = with_ecm(p_e, (m["name"],))
        n, _ = usual_numbers(q, t)
        saving = yr(base_e) - yr(n)
        ecm.append({"name": m["name"], "capex_lakh": capex, "saving_lakh_yr": saving,
                    "payback_yr": capex / saving if saving > 0 else None,
                    "kwh_t_cut_pct": 100 * (1 - n["kwh_t"] / base_e["kwh_t"]), "basis": basis})
    ecm.sort(key=lambda e: e["payback_yr"] if e["payback_yr"] is not None else 1e9)
    return {"unit_id": u.id, "benchmark": benchmark, "flags": flags, "ecm": ecm, "synthetic": u.synthetic,
            "sources": {k: params.SOURCES[k] for k in ("SAM_KOL", "UNIDO_CBE", "SAM_K")}}


def _profile_key(u: Unit) -> str:
    return hashlib.sha256(json.dumps([u.profile, u.tariff_id], sort_keys=True, default=str).encode()).hexdigest()[:16]


def get_audit(unit_id: int, user: CurrentUser, s: S):
    """Benchmark, free-money flags and the retrofit ranking for this unit (evaluator on the unit's profile).

    With row 9's views.audit (five plan_day solves, up to ~30 s) the full audit runs once per profile
    version in the background worker; until it is done this returns the quick evaluator audit with
    status "computing", then the full one with status "done"."""
    u = _unit(s, unit_id, user)
    quick = {**_audit(u, s), "status": "quick"}
    v = _views()
    if v is None or not hasattr(v, "audit"):
        return quick
    key = _profile_key(u)
    j = s.exec(select(Job).where(Job.unit_id == u.id, Job.kind == "audit").order_by(Job.id.desc())).first()
    if j is not None and j.request.get("profile_key") == key:
        if j.status == "done":
            return {**j.result, "unit_id": u.id, "status": "done", "synthetic": u.synthetic}
        if j.status in ("queued", "running"):
            return {**quick, "status": "computing", "job_id": j.id}
        return {**quick, "error": j.error}            # failed for this profile: do not retry each request
    bills = [b.record for b in s.exec(select(Bill).where(Bill.unit_id == u.id).order_by(Bill.month)).all()]
    c = _latest_cal(s, u.id)
    j = Job(unit_id=u.id, kind="audit", request={"profile_key": key})
    s.add(j)
    s.commit()
    s.refresh(j)
    jobs.run(_state["engine"], j.id, "audit", u.profile, u.tariff_id, bills, c.result if c else None)
    return {**quick, "status": "computing", "job_id": j.id}


def get_dpr(unit_id: int, user: CurrentUser, s: S):
    """Everything the printable pre-DPR for the auditor needs, from the unit's own profile and bills."""
    u = _unit(s, unit_id, user)
    c = _latest_cal(s, unit_id)
    bills = s.exec(select(Bill).where(Bill.unit_id == unit_id).order_by(Bill.month)).all()
    return {"title": "pre-DPR for the auditor", "unit": _unit_out(u, s), "audit": _audit(u, s),
            "calibration": _cal_out(c) if c else None,
            "bills": [{"month": b.month, "kwh": b.record.get("kwh"), "kvah": b.record.get("kvah"),
                       "tonnage": b.record.get("tonnage"), "total_rs": (b.record.get("charges") or {}).get("total"),
                       "reconciled": (b.reconcile or {}).get("ok")} for b in bills],
            "sources": params.SOURCES, "synthetic": u.synthetic,
            "note": "BEE-empanelled auditors write the DPR; this page carries the unit's own evidence for it"}


def whatif(body: WhatIfIn, user: CurrentUser, s: S):
    """Change the profile and compare Galai's plan with the usual day."""
    t_call = time.perf_counter()
    if body.unit_id is not None:
        u = _unit(s, body.unit_id, user)
        base, tid = dict(u.profile), body.tariff_id or u.tariff_id
    elif body.profile is not None:
        base, tid, u = dict(body.profile), body.tariff_id, None
    else:
        raise HTTPException(422, "give unit_id or profile")
    if not tid:
        raise HTTPException(422, "tariff_id is needed with a bare profile")
    known = set(ShopProfile.__dataclass_fields__)
    bad = set(body.overrides) - known - {"mould_buffer_h", "mould_cap_factor"}
    if bad:
        raise HTTPException(422, f"unknown profile fields {sorted(bad)}")
    d = {**base, **{k: v for k, v in body.overrides.items() if k in known}}
    for k in ("mould_buffer_h", "mould_cap_factor"):
        if k in body.overrides:
            d["moulding"] = {**d["moulding"], k.replace("mould_", ""): body.overrides[k]}
    try:
        p = ShopProfile.from_dict(d)
        validate(p)
    except (KeyError, TypeError, ValueError) as e:
        raise HTTPException(422, f"profile: {e}") from None
    t = tariff(tid)
    usual, shop = usual_numbers(p, t, body.month)
    try:
        plan = _live(u.id if u else -1, t_call,
                     lambda lim: planning.plan_day(p, t, None, {}, time_limit=lim, why=False, month=body.month))
    except RuntimeError as e:
        raise HTTPException(409, f"no plan: {e}") from None
    n = plan["numbers"]
    usual, n = with_load_kva(usual, shop.pf), with_load_kva(n, shop.pf)
    return {"usual": usual, "plan": n, "saving_rs_day": usual["total_rs"] - n["total_rs"],
            "saving_pct": 100 * (usual["total_rs"] - n["total_rs"]) / usual["total_rs"],
            "melt_utilisation_pct": 100 * shop.melt_utilisation(), "solver": plan["solver"],
            "heats": plan["heats"], "wall_s": round(time.perf_counter() - t_call, 3), "synthetic": True}


# ---------------------------------------------------------------- share (supervisor)
def _by_token(s: Session, token: str) -> Unit:
    t = s.get(ShareToken, token)
    if t is None or not t.active:
        raise HTTPException(404, "this link is not valid; ask the owner for a new one")
    return s.get(Unit, t.unit_id)


def _latest_plan(s: Session, unit_id: int, date: str) -> Plan | None:
    return s.exec(select(Plan).where(Plan.unit_id == unit_id, Plan.date == date, Plan.kind == "live")
                  .order_by(Plan.id.desc())).first()


def share_view(token: str, s: S):
    """Supervisor: the unit, today's and tomorrow's plans (the latest of each)."""
    u = _by_token(s, token)
    d0 = today()
    p0, p1 = _latest_plan(s, u.id, d0.isoformat()), _latest_plan(s, u.id, (d0 + dt.timedelta(days=1)).isoformat())
    return {"unit": _summary(u, s), "today": _plan_out(p0) if p0 else None,
            "tomorrow": _plan_out(p1) if p1 else None, "tariff_bands": tariffs.bands_summary(tariff(u.tariff_id))}


def share_plan(token: str, body: PlanIn, s: S):
    """Supervisor: plan tomorrow (or a given date)."""
    t_call = time.perf_counter()
    return _make_plan(s, _by_token(s, token), body, t_call)


def _share_plan(s: Session, u: Unit, plan_id: int) -> Plan:
    p = _plan(s, plan_id)
    if p.unit_id != u.id:
        raise HTTPException(404, f"no plan {plan_id} for this link")
    return p


def share_replan(token: str, plan_id: int, body: ReplanIn, s: S):
    """Supervisor: something changed."""
    t_call = time.perf_counter()
    u = _by_token(s, token)
    return _replan(s, u, _share_plan(s, u, plan_id), body, t_call)


def share_tap(token: str, plan_id: int, body: TapIn, s: S):
    """Supervisor: tapped."""
    u = _by_token(s, token)
    return _tap(s, _share_plan(s, u, plan_id), body)


# ---------------------------------------------------------------- fleet, cluster
@lru_cache(maxsize=1)
def _fleet() -> dict:
    if not FLEET_JSON.exists():
        raise HTTPException(404, "data/fleet.json not generated (uv run galai fleet)")
    return json.loads(FLEET_JSON.read_text())


def fleet_summary():
    """data/fleet.json without the year of bills and meter rows (synthetic)."""
    f = _fleet()
    units = {k: {kk: vv for kk, vv in u.items() if kk != "year"} for k, u in f["units"].items()}
    return {**{k: v for k, v in f.items() if k != "units"}, "units": units}


def fleet_unit(key: str):
    f = _fleet()
    if key not in f["units"]:
        raise HTTPException(404, f"no fleet unit {key}")
    return {"synthetic": True, **f["units"][key]}


VIEWS_JSON = REPO / "data" / "views.json"


def cluster():
    """Cluster and grid view (P5) from row 9's views: data/views.json["cluster"] (precomputed: each unit's
    shift is two solves), else views.cluster(fleet.json); a placeholder before row 9 merges."""
    if VIEWS_JSON.exists():
        return {"synthetic": True, **json.loads(VIEWS_JSON.read_text())["cluster"]}
    v = _views()
    if v is None or not hasattr(v, "cluster"):
        return {"synthetic": True, "status": "pending: views.cluster() arrives with row 9",
                "units": list(_fleet()["units"])}
    return {"synthetic": True, **v.cluster(_fleet())}


# ---------------------------------------------------------------- rig proxy
RIG_URL = os.environ.get("RIG_URL", "http://127.0.0.1:8765")


# A fault makes the rig re-plan live (up to its ~3 s budget plus the model build), so POST /fault gets
# room for that; the state and register reads answer at once.
RIG_READ_TIMEOUT_S = float(os.environ.get("GALAI_RIG_READ_TIMEOUT_S", "2"))
RIG_FAULT_TIMEOUT_S = float(os.environ.get("GALAI_RIG_FAULT_TIMEOUT_S", "10"))


def _rig(path: str, body: dict | None = None, timeout: float | None = None):
    """Proxy one call to the rig. 503: nothing answers at RIG_URL; 504: the rig took the connection but
    did not answer in time (busy, e.g. a re-plan still running); the rig's own errors pass through."""
    timeout = timeout if timeout is not None else (RIG_FAULT_TIMEOUT_S if body is not None else RIG_READ_TIMEOUT_S)
    req = urllib.request.Request(RIG_URL + path, method="POST" if body is not None else "GET",
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        raise HTTPException(e.code, json.loads(e.read() or b"{}").get("error", "rig error")) from None
    except (TimeoutError, socket.timeout):
        raise HTTPException(504, f"rig busy: no answer in {timeout:g} s (a re-plan may still be running; "
                                 f"read GET /rig/state)") from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, (TimeoutError, socket.timeout)):
            raise HTTPException(504, f"rig busy: no answer in {timeout:g} s (a re-plan may still be running; "
                                     f"read GET /rig/state)") from None
        raise HTTPException(503, "no rig running (start one with: uv run galai rig)") from None
    except ConnectionError:
        raise HTTPException(503, "no rig running (start one with: uv run galai rig)") from None


def rig_state(s: S):
    """Proxy to a running `galai rig` (RIG_URL, default http://127.0.0.1:8765): GET /state. 503 if none runs.
    Adds md_alert from the meter's kVA when this API holds the rig unit's plan for the rig's date."""
    st = _rig("/state")
    if "md_alert" not in st:
        st["md_alert"] = None
        u = s.exec(select(Unit).where(Unit.fleet_key == st.get("unit"))).first() if st.get("unit") else None
        p = _latest_plan(s, u.id, st.get("date")) if u and st.get("date") else None
        if p is not None and st.get("date") == today().isoformat():
            st["md_alert"] = _md_alert(p, st.get("clock"), (st.get("meter") or {}).get("kva"))
    return st


def rig_registers():
    return _rig("/registers")


def rig_fault(body: RigFaultIn):
    """Inject a fault into the running rig; it re-plans live, so this waits up to RIG_FAULT_TIMEOUT_S.
    503: no rig running; 504: the rig is busy (the re-plan may still finish: read GET /rig/state)."""
    return _rig("/fault", body.model_dump(exclude_none=True))


__all__ = ["replace", "from_profile", "window_of", "threading"]

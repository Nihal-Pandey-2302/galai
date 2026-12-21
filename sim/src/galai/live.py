"""The hosted live solver (row X1): plan and re-plan the static demo's five units in the request.

The static demo (demo_data.py) shows plans solved beforehand. This module answers the same questions
live, for the same units and days, with no database and no login: the unit's profile, tariff and
today's plan come from the demo's own files (web/public/demo/units/<key>.json), so a live re-plan
starts from exactly the plan on screen. deploy/modal_app.py serves it on Modal; tests call it directly.

- plan(key, day): planning.plan_day for the demo's today or tomorrow;
- replan(key, now, changes): planning.replan from the demo's today plan.

Both run inside one wall-clock budget for the whole call (api.routes._live, the local API's rule)
and come back as the API's PlanOut, every number from the planner's evaluator, with a `live` block:
the call's wall time, the solver's own time, proven_optimal and mip_gap. Nothing here prices a plan.

make_app() is the HTTP face (deploy/modal_app.py serves it): POST /plan, POST /replan, GET /health.
Requests are checked before any solve (known unit, at most MAX_CHANGES changes of the kinds the
supervisor's screen offers, times as HH:MM) and limited per caller and per process (RateLimit), since
the endpoint is public.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import deque
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from . import planning
from . import tariff as tariffs
from .api.routes import _live, plan_body, tod_block     # the local API's budget rule and PlanOut shape

ROOT = Path(__file__).resolve().parents[3]
DEMO_DIR = Path(os.environ.get("GALAI_DEMO_DIR", ROOT / "web" / "public" / "demo"))
KINDS = {"furnace_down", "power_cut", "mould_line_stop", "extra_heats"}
MAX_CHANGES = 3
MAX_EXTRA_HEATS = 6
HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


class BadRequest(ValueError):
    """The request cannot be planned as asked (HTTP 400)."""


@lru_cache(maxsize=1)
def index() -> dict:
    return json.loads((DEMO_DIR / "index.json").read_text())


def units() -> list[str]:
    return list(index()["units"])


@lru_cache(maxsize=8)
def _unit_file(key: str) -> dict:
    if key not in index()["units"]:
        raise BadRequest(f"unknown unit {key!r}")
    return json.loads((DEMO_DIR / index()["units"][key]["file"]).read_text())


def _stored(plan_out: dict) -> dict:
    """A served plan (PlanOut.plan) back as the planner's own dict: load_kva is added on the way out."""
    body = dict(plan_out["plan"])
    body["numbers"] = {k: v for k, v in body["numbers"].items() if k != "load_kva"}
    return body


def _out(key: str, body: dict, kind: str, t_call: float, t: dict) -> dict:
    wall = time.perf_counter() - t_call
    s = body.get("solver") or {}
    return {"id": f"{key}-live-{kind}", "unit_id": key, "date": body.get("date"), "parent_id": None, "kind": "live",
            "synthetic": True, "wall_s": round(wall, 3), "tod": tod_block(t, body["month"]), "md_alert": None,
            "plan": plan_body(body),
            "live": {"solved_live": True, "wall_ms": round(1000 * wall), "solve_s": s.get("seconds"),
                     "proven_optimal": bool(s.get("proven_optimal")), "mip_gap": s.get("mip_gap"),
                     "time_limit_s": s.get("time_limit_s")}}


def _budgeted(key: str, t_call: float, call):
    return _live(f"live:{key}", t_call, call)


def plan(key: str, day: str = "tomorrow") -> dict:
    """The unit's plan for the demo's today or tomorrow, solved now."""
    t_call = time.perf_counter()
    if day not in ("today", "tomorrow"):
        raise BadRequest("day is today or tomorrow")
    u = _unit_file(key)
    t = tariffs.load(u["unit"]["tariff_id"])
    date = index()["date_today" if day == "today" else "date_tomorrow"]
    body = _budgeted(key, t_call, lambda lim: planning.plan_day(u["unit"]["profile"], t, date, {}, time_limit=lim))
    return _out(key, body, day, t_call, t)


def check_changes(key: str, now: str, changes) -> list[dict]:
    """The re-plan request as the planner takes it, or BadRequest."""
    if not isinstance(now, str) or not HHMM.match(now):
        raise BadRequest("now is HH:MM")
    if not isinstance(changes, list) or not 1 <= len(changes) <= MAX_CHANGES:
        raise BadRequest(f"one to {MAX_CHANGES} changes")
    u = _unit_file(key)
    furnaces = {f["id"] for f in u["unit"]["profile"]["furnaces"]}
    window = u["today"]["plan"]["window"]
    lo, hi = window[0][0], window[-1][1]

    def inside(t: str, what: str) -> None:
        if not lo <= planning.to_slot(t, window) <= hi:
            raise BadRequest(f"{what} {t} is outside the day ({planning.clock(lo)} to {planning.clock(hi)})")

    inside(now, "now")
    out = []
    for c in changes:
        if not isinstance(c, dict) or c.get("kind") not in KINDS:
            raise BadRequest(f"change kinds: {', '.join(sorted(KINDS))}")
        k = c["kind"]
        for f in ("from", "until"):
            if c.get(f) is not None:
                if not (isinstance(c[f], str) and HHMM.match(c[f])):
                    raise BadRequest(f"{f} is HH:MM")
                inside(c[f], f)
        if c.get("from") and c.get("until") and \
                planning.to_slot(c["until"], window, up=True) <= planning.to_slot(c["from"], window):
            raise BadRequest("until is after from")
        if k == "furnace_down":
            if c.get("furnace") not in furnaces:
                raise BadRequest(f"furnace is one of {', '.join(sorted(furnaces))}")
            out.append({"kind": k, "furnace": c["furnace"], **{f: c[f] for f in ("from", "until") if c.get(f)}})
        elif k in ("power_cut", "mould_line_stop"):
            if not (c.get("from") and c.get("until")):
                raise BadRequest(f"{k} needs from and until")
            out.append({"kind": k, "from": c["from"], "until": c["until"]})
        else:
            n = c.get("n", 1)
            if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= MAX_EXTRA_HEATS:
                raise BadRequest(f"n is 1 to {MAX_EXTRA_HEATS}")
            out.append({"kind": k, "n": n})
    return out


def replan(key: str, now: str, changes) -> dict:
    """The rest of the demo's today from `now`, after `changes`, solved now from the plan the demo shows."""
    t_call = time.perf_counter()
    changes = check_changes(key, now, changes)
    u = _unit_file(key)
    t = tariffs.load(u["unit"]["tariff_id"])
    today = _stored(u["today"])
    body = _budgeted(key, t_call, lambda lim: planning.replan(today, now, changes, tariff=t, time_limit=lim))
    out = _out(key, body, "replan", t_call, t)
    out["parent_id"] = u["today"]["id"]
    return out


class RateLimit:
    """Sliding-window limits per caller and for the whole process: [(requests, seconds), ...].
    check(caller) -> None when allowed (and counted), else the seconds to wait."""

    def __init__(self, per_caller: list[tuple[int, float]], total: list[tuple[int, float]],
                 clock=time.monotonic):
        self.per_caller, self.total, self.clock = per_caller, total, clock
        self._seen: dict[str, deque] = {}
        self._all: deque = deque()
        self._lock = threading.Lock()

    @staticmethod
    def _wait(q: deque, rules, now: float) -> float | None:
        longest = max(s for _n, s in rules)
        while q and q[0] <= now - longest:
            q.popleft()
        waits = []
        for n, s in rules:
            inside = [x for x in q if x > now - s]
            if len(inside) >= n:
                waits.append(inside[-n] + s - now)
        return max(waits) if waits else None

    def check(self, caller: str) -> float | None:
        now = self.clock()
        with self._lock:
            q = self._seen.setdefault(caller, deque())
            wait = max((w for w in (self._wait(q, self.per_caller, now), self._wait(self._all, self.total, now))
                        if w is not None), default=None)
            if wait is not None:
                return max(1.0, wait)
            q.append(now)
            self._all.append(now)
            if len(self._seen) > 10_000:                 # forget callers with nothing in the window
                self._seen = {k: v for k, v in self._seen.items() if v}
            return None



# ---------------------------------------------------------------- HTTP (deploy/modal_app.py serves this)
ORIGINS = ("https://nihal-pandey-2302.github.io",
           "http://localhost:4331", "http://127.0.0.1:4331", "http://localhost:4332", "http://127.0.0.1:4332",
           "http://localhost:5173", "http://127.0.0.1:5173")
PER_CALLER = ((10, 60.0), (60, 3600.0))           # requests per window, per caller address
PER_PROCESS = ((120, 60.0), (1500, 3600.0))
MAX_BODY = 2048                                   # bytes; a re-plan request is about 150


class PlanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit: str = Field(max_length=40)
    day: str = Field("tomorrow", max_length=10)


class ReplanIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    unit: str = Field(max_length=40)
    now: str = Field(max_length=5)
    changes: list[dict[str, str | int | None]] = Field(min_length=1, max_length=MAX_CHANGES)


def caller(headers, peer: str | None) -> str:
    """The caller's address: the last X-Forwarded-For hop (the one the hosting proxy adds; earlier hops are
    the caller's own word), else the socket peer."""
    hops = [h.strip() for h in headers.get("x-forwarded-for", "").split(",") if h.strip()]
    return hops[-1] if hops else (peer or "unknown")


def make_app(limit: RateLimit | None = None, origins=ORIGINS) -> FastAPI:
    """POST /plan, POST /replan, GET /health. Anything the planner should not be asked (an unknown unit,
    a time outside the day, a furnace the unit lacks, an unknown field, a body over MAX_BODY) is a 400
    before any solve; too many requests are a 429; a change the rules cannot plan is a 409."""
    limit = limit or RateLimit(list(PER_CALLER), list(PER_PROCESS))
    api = FastAPI(title="Galai live solver", docs_url=None, redoc_url=None, openapi_url=None)
    api.add_middleware(CORSMiddleware, allow_origins=list(origins), allow_methods=["GET", "POST"],
                       allow_headers=["Content-Type"], max_age=3600)

    @api.middleware("http")
    async def small_bodies(request: Request, call_next):
        if request.method == "POST":
            n = request.headers.get("content-length")
            if n is None or not n.isdigit() or int(n) > MAX_BODY:
                return JSONResponse({"detail": f"a JSON body of at most {MAX_BODY} bytes"}, status_code=400)
        return await call_next(request)

    @api.exception_handler(RequestValidationError)
    async def bad_shape(_request: Request, e: RequestValidationError):
        first = e.errors()[0] if e.errors() else {}
        where = ".".join(str(x) for x in first.get("loc", ()) if x != "body")
        return JSONResponse({"detail": f"{where}: {first.get('msg', 'invalid')}"}, status_code=400)

    def guard(request: Request) -> None:
        wait = limit.check(caller(request.headers, request.client.host if request.client else None))
        if wait is not None:
            raise HTTPException(429, "too many requests: try again shortly",
                                headers={"Retry-After": str(round(wait))})

    def run(call):
        try:
            return call()
        except BadRequest as e:
            raise HTTPException(400, str(e)) from None
        except RuntimeError as e:          # no plan within the rules: the shop keeps its plan (the API's 409)
            raise HTTPException(409, f"no plan: {e}") from None

    @api.get("/health")
    def health():
        return {"ok": True, "code": os.environ.get("GALAI_CODE", "unknown"), "units": units(),
                "budget_s": float(os.environ.get("GALAI_LIVE_BUDGET_S", "2.8")),
                "limits": {"per_caller": limit.per_caller, "per_process": limit.total, "max_body": MAX_BODY}}

    @api.post("/plan")
    def plan_route(body: PlanIn, request: Request):
        guard(request)
        return run(lambda: plan(body.unit, body.day))

    @api.post("/replan")
    def replan_route(body: ReplanIn, request: Request):
        guard(request)
        return run(lambda: replan(body.unit, body.now, body.changes))

    return api

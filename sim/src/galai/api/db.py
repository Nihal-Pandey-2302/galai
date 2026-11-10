"""Storage: SQLModel tables over SQLite (local) or Postgres (DATABASE_URL).

Model outputs (profiles, bill records, plans, calibrations) are stored as
JSON exactly as the model returns them; the API reads them back unchanged.
Tables are created on start (create_all); no migrations yet.
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from sqlalchemy import JSON, Column
from sqlalchemy.pool import StaticPool
from sqlmodel import Field, Session, SQLModel, create_engine


def now() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc)


def J(default=None):
    """A JSON column."""
    return Field(default=default, sa_column=Column(JSON))


class User(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    username: str = Field(index=True, unique=True)
    name: str
    role: str                                   # owner | auditor
    password_hash: str
    synthetic: bool = False


class AuthToken(SQLModel, table=True):
    token: str = Field(primary_key=True)
    user_id: int = Field(foreign_key="user.id", index=True)
    created: dt.datetime = Field(default_factory=now)


class Unit(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    name: str
    cluster: str
    tariff_id: str
    planning_mode: str = "daily"
    owner_id: int | None = Field(default=None, foreign_key="user.id")
    auditor_id: int | None = Field(default=None, foreign_key="user.id")
    profile: dict[str, Any] = J({})
    provenance: dict[str, Any] = J({})
    form: dict[str, Any] = J({})
    fleet_key: str | None = None
    synthetic: bool = False
    summary: dict[str, Any] = J({})             # usual-day numbers for the portfolio (evaluator)
    created: dt.datetime = Field(default_factory=now)


class ShareToken(SQLModel, table=True):
    token: str = Field(primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    active: bool = True
    created: dt.datetime = Field(default_factory=now)


class Bill(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    month: str
    source: str                                 # pdf | manual | synthetic
    record: dict[str, Any] = J({})
    reconcile: dict[str, Any] | None = J(None)
    filename: str | None = None
    synthetic: bool = False
    created: dt.datetime = Field(default_factory=now)


class Calibration(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    bill_ids: list[int] = J([])
    result: dict[str, Any] = J({})
    created: dt.datetime = Field(default_factory=now)


class Plan(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    date: str | None = Field(default=None, index=True)
    kind: str = "live"                          # live | standing
    parent_id: int | None = Field(default=None, foreign_key="plan.id")
    body: dict[str, Any] = J({})
    wall_s: float = 0.0
    synthetic: bool = False
    created: dt.datetime = Field(default_factory=now)


class Tap(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    plan_id: int = Field(foreign_key="plan.id", index=True)
    heat_id: str | None = None
    furnace: str
    start: str
    grade: str | None = None
    hold_min: int = 0
    planned_start: str | None = None
    created: dt.datetime = Field(default_factory=now)


class MonthState(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    month: str = Field(index=True)
    md_so_far_kva: float = 0.0
    source: str = "manual"
    updated: dt.datetime = Field(default_factory=now)


class MeterSeries(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    series: dict[str, Any] = J({})              # meter.read_csv output
    filename: str | None = None
    created: dt.datetime = Field(default_factory=now)


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    kind: str = "standing"
    status: str = "queued"                      # queued | running | done | failed
    request: dict[str, Any] = J({})
    result: dict[str, Any] | None = J(None)
    error: str | None = None
    created: dt.datetime = Field(default_factory=now)
    finished: dt.datetime | None = None


def engine_for(url: str | None):
    url = url or "sqlite:///galai.db"
    if url.startswith("postgres://"):            # Heroku-style URLs (Neon/Supabase give postgresql://)
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("sqlite"):
        kw: dict[str, Any] = {"connect_args": {"check_same_thread": False}}
        if url in ("sqlite://", "sqlite:///:memory:"):
            kw["poolclass"] = StaticPool       # one shared in-memory database (tests)
        eng = create_engine(url, **kw)
    else:
        eng = create_engine(url, pool_pre_ping=True)
    SQLModel.metadata.create_all(eng)
    return eng


__all__ = ["AuthToken", "Bill", "Calibration", "Job", "MeterSeries", "MonthState", "Plan", "Session", "ShareToken", "Tap", "Unit",
           "User", "engine_for", "now"]

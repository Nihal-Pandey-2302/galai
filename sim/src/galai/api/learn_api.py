"""Learning from the floor over HTTP (P9): measured heats in, learned estimates and proposed changes out.

    POST /units/{id}/learn          {records: heats.analyse()["heats"]} or {meter, log}: learn from them
    GET  /units/{id}/learn          the estimates, the margins and the profile changes they propose
    POST /units/{id}/learn/apply    apply the proposed changes to the unit's profile

The state is kept per unit with the profile it was started from, so applying never compounds: the
proposed profile is always learn.apply(that profile, state).
"""

from __future__ import annotations

import datetime as dt
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict
from pydantic import Field as PField
from sqlalchemy import JSON, Column
from sqlmodel import Field, Session, SQLModel, select

from .. import learn
from ..profile import ShopProfile
from . import routes
from .db import now


class LearnState(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    unit_id: int = Field(foreign_key="unit.id", index=True)
    base_profile: dict[str, Any] = Field(default={}, sa_column=Column(JSON))
    state: dict[str, Any] = Field(default={}, sa_column=Column(JSON))
    updated: dt.datetime = Field(default_factory=now)


class LearnIn(BaseModel):
    records: list[dict[str, Any]] | None = PField(
        None, description="Per-heat records from heats.analyse (the analytics of a meter and the heat log)")
    meter: dict[str, Any] | None = PField(None, description="Or a meter series {start, interval_min, furnace_kw | site_kw}")
    log: list[dict[str, Any]] | None = PField(None, description="The heat log, with `meter`")


class LearnOut(BaseModel):
    model_config = ConfigDict(extra="allow")
    unit_id: int
    heats_added: int = PField(description="Heats learned from in this call (repeats are skipped)")
    heats_total: int
    summary: dict[str, Any] = PField(
        description="Per 'furnace|grade': time_factor, melt_kwh_factor, hold_extra_min, cold_factor, each "
                    "{mean, low, high (90% interval of the mean), p05, p95 (one heat), n_eff, days, informed}")
    margins: dict[str, Any] = PField(description="heat_time_p90 (planning's slack), heat_time_range, hold_extra_p90_min")
    proposed: list[dict[str, Any]] = PField(description="Profile changes apply() would make: {field, before, after, "
                                                        "factor, heats}")


def _get(s: Session, unit) -> LearnState:
    row = s.exec(select(LearnState).where(LearnState.unit_id == unit.id)).first()
    if row is None:
        row = LearnState(unit_id=unit.id, base_profile=unit.profile, state=learn.init(unit.profile))
        s.add(row)
        s.commit()
        s.refresh(row)
    return row


def _out(row: LearnState, added: int) -> dict:
    _p, changes = learn.apply(row.base_profile, row.state)
    total = sum(k["heats"] for k in row.state["keys"].values())
    return {"unit_id": row.unit_id, "heats_added": added, "heats_total": total, "summary": learn.summary(row.state),
            "margins": learn.margins(row.state), "proposed": changes}


def post_learn(unit_id: int, body: LearnIn, user: routes.CurrentUser, s: routes.S):
    """Learn from measured heats: analysed records, or a meter series and the heat log (analysed here)."""
    u = routes._unit(s, unit_id, user)
    row = _get(s, u)
    records = body.records
    if records is None:
        if body.meter is None or body.log is None:
            raise HTTPException(422, "give records, or meter and log")
        from .. import heats
        try:
            records = heats.analyse(ShopProfile.from_dict(row.base_profile), body.meter, body.log)["heats"]
        except (KeyError, ValueError) as e:
            raise HTTPException(422, f"analytics: {e}") from None
    before = sum(k["heats"] for k in row.state["keys"].values())
    row.state = learn.update(row.state, records)
    row.updated = now()
    s.add(row)
    s.commit()
    return _out(row, sum(k["heats"] for k in row.state["keys"].values()) - before)


def get_learn(unit_id: int, user: routes.CurrentUser, s: routes.S):
    """The learned estimates, the margins for planning and the disturbance runs, and the proposed changes."""
    return _out(_get(s, routes._unit(s, unit_id, user)), 0)


def apply_learn(unit_id: int, user: routes.CurrentUser, s: routes.S):
    """Apply the proposed changes to the unit's profile (calibration and every plan then use them)."""
    u = routes._unit(s, unit_id, user)
    row = _get(s, u)
    p, changes = learn.apply(row.base_profile, row.state)
    if not changes:
        raise HTTPException(409, f"nothing learned yet: a factor needs {learn.MIN_HEATS:.0f} effective measured heats")
    u.profile, u.summary = p.to_dict(), {}
    s.add(u)
    s.commit()
    return {**_out(row, 0), "applied": changes}


def register(app: FastAPI) -> None:
    app.post("/units/{unit_id}/learn", response_model=LearnOut, tags=["plans"])(post_learn)
    app.get("/units/{unit_id}/learn", response_model=LearnOut, tags=["plans"])(get_learn)
    app.post("/units/{unit_id}/learn/apply", response_model=LearnOut, tags=["plans"])(apply_learn)

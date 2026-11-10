"""Route handlers. Contract stubs: every handler has its final signature; bodies land next."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .schemas import (BillIn, BillPatch, CalibrateIn, LoginIn, MonthStateIn, OnboardIn, PlanIn, ProfileIn, ReplanIn,
                      RigFaultIn, StandingIn, TapIn, WhatIfIn)


def _todo():
    raise HTTPException(501, "contract stub: implementation lands in the next commit")


def setup(app: FastAPI, database_url: str | None, seed: bool | None) -> None:
    pass


bearer = HTTPBearer(auto_error=False, description="Token from POST /auth/login")


def current_user(cred: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)] = None):
    return None


User = Annotated[object, Depends(current_user)]


# ---- auth
def login(body: LoginIn):
    """Owner or auditor login. Demo accounts: auditor@demo, owner@demo (password in the handoff)."""
    _todo()


def me(user: User):
    _todo()


def health():
    _todo()


# ---- units
def list_units(user: User):
    """The caller's units: an auditor's portfolio, or an owner's own units."""
    _todo()


def create_unit(body: OnboardIn, user: User):
    """Onboard a unit from the wizard's answers (fleet.onboard). Returns the profile and where each value came from."""
    _todo()


def get_unit(unit_id: int, user: User):
    _todo()


def put_profile(unit_id: int, body: ProfileIn, user: User):
    """Replace the unit's ShopProfile (auditor's advanced settings)."""
    _todo()


def new_share(unit_id: int, user: User):
    """A new supervisor share token (the old one stops working)."""
    _todo()


def get_month(unit_id: int, month: str, user: User):
    """This month's highest demand so far (passed to every plan as md_so_far_kva)."""
    _todo()


def put_month(unit_id: int, month: str, body: MonthStateIn, user: User):
    _todo()


# ---- tariffs
def list_tariffs():
    _todo()


def get_tariff(tariff_id: str):
    _todo()


# ---- bills
def read_only(file: Annotated[UploadFile, File(description="MSEDCL HT bill PDF")]):
    """Read a bill PDF without storing it: the Bill record with warnings and missing fields (wizard preview)."""
    _todo()


def list_bills(unit_id: int, user: User):
    _todo()


def add_bill(unit_id: int, body: BillIn, user: User):
    """Manual entry; the same record as the PDF reader."""
    _todo()


def upload_bill(unit_id: int, user: User, file: Annotated[UploadFile, File(description="MSEDCL HT bill PDF")],
                tonnage: Annotated[float | None, Form(description="Good castings in the bill's month, t")] = None,
                operating_days: Annotated[float | None, Form()] = None):
    """Upload the bill PDF: read, store, reconcile every printed line against the tariff engine."""
    _todo()


def patch_bill(unit_id: int, bill_id: int, body: BillPatch, user: User):
    """Fill what the reader could not read (tonnage, operating days, zone MD)."""
    _todo()


# ---- calibration
def calibrate_unit(unit_id: int, body: CalibrateIn, user: User):
    """Fit the unit from its bills and update its profile (calibrate.calibrate)."""
    _todo()


def get_calibration(unit_id: int, user: User):
    _todo()


# ---- plans
def make_plan(unit_id: int, body: PlanIn, user: User):
    """The day's plan, live: the whole call stays inside the 3 s budget; proven_optimal and mip_gap say how good."""
    _todo()


def list_plans(unit_id: int, user: User, date: Annotated[str | None, Query(description="YYYY-MM-DD")] = None):
    _todo()


def get_plan(plan_id: int, user: User):
    _todo()


def replan_plan(plan_id: int, body: ReplanIn, user: User):
    """Something changed: plan the rest of the day from `now`. Heats already started stay as they ran."""
    _todo()


def add_tap(plan_id: int, body: TapIn, user: User):
    """Log a heat's actual start (the tap log)."""
    _todo()


def list_taps(plan_id: int, user: User):
    _todo()


def start_standing(unit_id: int, body: StandingIn, user: User):
    """Queue a standing (weekly) plan, proven offline by the background worker."""
    _todo()


def get_standing(unit_id: int, user: User):
    """The unit's latest standing-plan job and, when done, the proven plan."""
    _todo()


def get_job(job_id: int, user: User):
    _todo()


# ---- savings, audit, what-if
def get_savings(unit_id: int, user: User, month: Annotated[str, Query(description="YYYY-MM")]):
    """Monthly check: this month's bill against the calibrated baseline (IPMVP Option C idea)."""
    _todo()


def get_audit(unit_id: int, user: User):
    """Benchmark, free-money flags and the retrofit ranking for this unit."""
    _todo()


def get_dpr(unit_id: int, user: User):
    """Everything the printable pre-DPR for the auditor needs, from the unit's own profile and bills."""
    _todo()


def whatif(body: WhatIfIn, user: User):
    """Change the profile and compare Galai's plan with the usual day."""
    _todo()


# ---- share
def share_view(token: str):
    """Supervisor: the unit, today's and tomorrow's plans."""
    _todo()


def share_plan(token: str, body: PlanIn):
    """Supervisor: plan tomorrow (or a given date)."""
    _todo()


def share_replan(token: str, plan_id: int, body: ReplanIn):
    """Supervisor: something changed."""
    _todo()


def share_tap(token: str, plan_id: int, body: TapIn):
    """Supervisor: tapped."""
    _todo()


# ---- fleet, rig
def fleet_summary():
    """data/fleet.json without the bulky per-day arrays (synthetic)."""
    _todo()


def fleet_unit(key: str):
    _todo()


def rig_state():
    """Proxy to a running `galai rig` (RIG_URL, default http://127.0.0.1:8765): GET /state."""
    _todo()


def rig_registers():
    _todo()


def rig_fault(body: RigFaultIn):
    _todo()

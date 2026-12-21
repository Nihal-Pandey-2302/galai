"""Galai's HTTP API (docs/PRODUCT.md 8): FastAPI over the model's plain-dict functions.

Run:  cd sim && uv run galai-api            (SQLite file galai.db, demo data seeded)
      DATABASE_URL=postgresql+psycopg://... uv run galai-api
OpenAPI JSON for the web: uv run python -m galai.api.openapi  (writes web/src/api/openapi.json)

Auth: POST /auth/login gives a bearer token. Owners see their units; the
auditor sees every unit they audit. The supervisor needs no login: a share
token in the URL (/share/{token}) opens one unit's plans and its "something
changed" and "tapped" actions.
"""

from __future__ import annotations

from fastapi import Depends, FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware

from . import routes
from .schemas import (AuditOut, BillIn, ClusterOut, MeterOut, MVReportOut, BillOut, BillPatch, CalibrateIn, CalibrationOut, Health, JobOut, LoginIn,
                      LoginOut, MonthStateIn, MonthStateOut, OnboardIn, PlanIn, PlanOut, ProfileIn, ReplanIn,
                      RigFaultIn, SavingsOut, ShareOut, StandingIn, TapIn, TapOut, TariffOut, TariffSummary,
                      UnitOut, UnitSummary, UserOut, WhatIfIn, WhatIfOut)

VERSION = "0.6.0"

TAGS = [
    {"name": "auth", "description": "Owner and auditor login; bearer tokens"},
    {"name": "units", "description": "Portfolio, onboarding (the wizard's form), profile"},
    {"name": "tariffs", "description": "The tariff library with sources"},
    {"name": "bills", "description": "Bill PDF upload, manual entry, reconcile to the paisa"},
    {"name": "calibration", "description": "Fit the unit from its bills; the baseline pattern"},
    {"name": "plans", "description": "Daily plan, re-plan, why-this-time, tap log, standing plans"},
    {"name": "savings", "description": "Monthly check from the bill; audit; pre-DPR; what-if"},
    {"name": "heats", "description": "Measured heats: where each heat's kWh went, from the meter and the heat log"},
    {"name": "share", "description": "Supervisor view by share token, no login"},
    {"name": "fleet", "description": "The synthetic fleet run (data/fleet.json)"},
    {"name": "rig", "description": "Software-in-the-loop meter rig (simulated meter, EM6400NG register map, Modbus TCP)"},
]


def create_app(database_url: str | None = None, seed: bool | None = None, reset: bool = False) -> FastAPI:
    app = FastAPI(title="Galai API", version=VERSION, openapi_tags=TAGS,
                  description=__doc__.split("\n\n")[0] + " Every number comes from the evaluator or the bill engine.")
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
    from . import heats_api, learn_api, pilot_api, scan_api  # their tables must be known before the tables are created
    routes.setup(app, database_url, seed, reset)
    learn_api.register(app)
    heats_api.register(app)
    pilot_api.register(app)
    scan_api.register(app)
    limit = [Depends(routes.rate_limit)]          # solver endpoints: per-IP rate limit

    # ---- auth
    app.post("/auth/login", response_model=LoginOut, tags=["auth"])(routes.login)
    app.get("/auth/me", response_model=UserOut, tags=["auth"])(routes.me)
    app.get("/health", response_model=Health, tags=["auth"])(routes.health)

    # ---- units
    app.get("/units", response_model=list[UnitSummary], tags=["units"])(routes.list_units)
    app.post("/units", response_model=UnitOut, status_code=201, tags=["units"])(routes.create_unit)
    app.get("/units/{unit_id}", response_model=UnitOut, tags=["units"])(routes.get_unit)
    app.put("/units/{unit_id}/profile", response_model=UnitOut, tags=["units"])(routes.put_profile)
    app.post("/units/{unit_id}/share", response_model=UnitOut, tags=["units"])(routes.new_share)
    app.get("/units/{unit_id}/month/{month}", response_model=MonthStateOut, tags=["units"])(routes.get_month)
    app.put("/units/{unit_id}/month/{month}", response_model=MonthStateOut, tags=["units"])(routes.put_month)

    # ---- tariffs
    app.get("/tariffs", response_model=list[TariffSummary], tags=["tariffs"])(routes.list_tariffs)
    app.get("/tariffs/{tariff_id:path}", response_model=TariffOut, tags=["tariffs"])(routes.get_tariff)

    # ---- bills
    app.post("/bills/read", response_model=dict, tags=["bills"])(routes.read_only)
    app.get("/units/{unit_id}/bills", response_model=list[BillOut], tags=["bills"])(routes.list_bills)
    app.post("/units/{unit_id}/bills", response_model=BillOut, status_code=201, tags=["bills"])(routes.add_bill)
    app.post("/units/{unit_id}/bills/pdf", response_model=BillOut, status_code=201, tags=["bills"])(routes.upload_bill)
    app.patch("/units/{unit_id}/bills/{bill_id}", response_model=BillOut, tags=["bills"])(routes.patch_bill)

    # ---- meter
    app.post("/units/{unit_id}/meter", response_model=MeterOut, status_code=201, tags=["bills"])(routes.upload_meter)

    # ---- calibration
    app.post("/units/{unit_id}/calibrate", response_model=CalibrationOut, tags=["calibration"], dependencies=limit)(routes.calibrate_unit)
    app.get("/units/{unit_id}/calibration", response_model=CalibrationOut, tags=["calibration"])(routes.get_calibration)

    # ---- plans
    app.post("/units/{unit_id}/plans", response_model=PlanOut, status_code=201, tags=["plans"], dependencies=limit)(routes.make_plan)
    app.get("/units/{unit_id}/plans", response_model=list[PlanOut], tags=["plans"])(routes.list_plans)
    app.get("/plans/{plan_id}", response_model=PlanOut, tags=["plans"])(routes.get_plan)
    app.post("/plans/{plan_id}/replan", response_model=PlanOut, status_code=201, tags=["plans"], dependencies=limit)(routes.replan_plan)
    app.post("/plans/{plan_id}/taps", response_model=TapOut, status_code=201, tags=["plans"])(routes.add_tap)
    app.get("/plans/{plan_id}/taps", response_model=list[TapOut], tags=["plans"])(routes.list_taps)
    app.post("/units/{unit_id}/standing", response_model=JobOut, status_code=202, tags=["plans"], dependencies=limit)(routes.start_standing)
    app.get("/units/{unit_id}/standing", response_model=JobOut, tags=["plans"])(routes.get_standing)
    app.get("/jobs/{job_id}", response_model=JobOut, tags=["plans"])(routes.get_job)

    # ---- savings, audit, what-if
    app.get("/units/{unit_id}/savings", response_model=SavingsOut, tags=["savings"])(routes.get_savings)
    app.get("/units/{unit_id}/mv", response_model=MVReportOut, tags=["savings"])(routes.get_mv)
    app.get("/units/{unit_id}/audit", response_model=AuditOut, tags=["savings"])(routes.get_audit)
    app.get("/units/{unit_id}/dpr", response_model=dict, tags=["savings"])(routes.get_dpr)
    app.post("/whatif", response_model=WhatIfOut, tags=["savings"], dependencies=limit)(routes.whatif)

    # ---- share (supervisor, no login)
    app.get("/share/{token}", response_model=ShareOut, tags=["share"])(routes.share_view)
    app.post("/share/{token}/plans", response_model=PlanOut, status_code=201, tags=["share"], dependencies=limit)(routes.share_plan)
    app.post("/share/{token}/plans/{plan_id}/replan", response_model=PlanOut, status_code=201,
             tags=["share"], dependencies=limit)(routes.share_replan)
    app.post("/share/{token}/plans/{plan_id}/taps", response_model=TapOut, status_code=201,
             tags=["share"])(routes.share_tap)

    # ---- fleet, rig
    app.get("/cluster", response_model=ClusterOut, tags=["fleet"])(routes.cluster)
    app.get("/fleet", response_model=dict, tags=["fleet"])(routes.fleet_summary)
    app.get("/fleet/{key}", response_model=dict, tags=["fleet"])(routes.fleet_unit)
    app.get("/rig/state", response_model=dict, tags=["rig"])(routes.rig_state)
    app.get("/rig/registers", response_model=dict, tags=["rig"])(routes.rig_registers)
    app.post("/rig/fault", response_model=dict, tags=["rig"])(routes.rig_fault)
    return app


def main(argv: list[str] | None = None) -> None:
    """galai-api [--reset-demo [--exit]]: serve the API (seeding an empty database). --reset-demo (or
    GALAI_RESET_DEMO=1) drops every table and seeds the demo first; with --exit it only resets (for a cron)."""
    import argparse
    import os

    import uvicorn
    ap = argparse.ArgumentParser(prog="galai-api")
    ap.add_argument("--reset-demo", action="store_true", help="drop every table and seed the demo again")
    ap.add_argument("--exit", action="store_true", help="with --reset-demo: reset and exit without serving")
    a = ap.parse_args(argv)
    reset = a.reset_demo or os.environ.get("GALAI_RESET_DEMO", "") == "1"
    app = create_app(os.environ.get("DATABASE_URL"), seed=True, reset=reset)
    if a.exit:
        print("demo database reset" if reset else "nothing to do (pass --reset-demo)")
        return
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", "8000")))


__all__ = ["create_app", "main", "AuditOut", "BillIn", "BillOut", "BillPatch", "CalibrateIn", "File", "Form",
           "JobOut", "LoginIn", "MonthStateIn", "OnboardIn", "PlanIn", "ProfileIn", "ReplanIn", "RigFaultIn",
           "SavingsOut", "ShareOut", "StandingIn", "TapIn", "UploadFile", "WhatIfIn", "WhatIfOut", "CalibrationOut",
           "MonthStateOut", "TapOut", "TariffOut", "TariffSummary"]

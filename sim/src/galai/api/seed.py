"""Demo data, every record flagged synthetic (docs/PRODUCT.md 10, row 6 brief 4).

- auditor@demo audits all five fleet units; owner@demo owns Kolhapur medium.
  Password: GALAI_DEMO_PASSWORD (default "galai-demo"); demo accounts only.
- The five fleet units (fleet.unit), each with its synthetic year of bills
  from data/fleet.json (simulator.year), calibrated from them at seed time.
- A supervisor share link per unit: /share/demo-<fleet key>.
- The proven standing plans from data/fleet.json, as finished standing jobs.
Runs only on an empty database.
"""

from __future__ import annotations

import os

from sqlmodel import Session, select

from ..calibrate import calibrate
from ..fleet import FORMS, unit
from . import routes
from .db import Bill, Calibration, Job, ShareToken, Unit, User

PASSWORD = os.environ.get("GALAI_DEMO_PASSWORD", "galai-demo")
OWNER_UNIT = "kolhapur_medium"


def seed_demo(s: Session, calibrate_units: bool = True) -> bool:
    if s.exec(select(User)).first() is not None:
        return False
    auditor = User(username="auditor@demo", name="Demo auditor", role="auditor",
                   password_hash=routes.hash_password(PASSWORD), synthetic=True)
    owner = User(username="owner@demo", name="Demo owner (Kolhapur medium)", role="owner",
                 password_hash=routes.hash_password(PASSWORD), synthetic=True)
    s.add(auditor)
    s.add(owner)
    s.commit()
    s.refresh(auditor)
    s.refresh(owner)
    fleet = routes._fleet()["units"] if routes.FLEET_JSON.exists() else {}   # noqa: SLF001
    for key in FORMS:
        u = unit(key)
        row = Unit(name=u["profile"].name, cluster=u["cluster"], tariff_id=u["tariff_id"], planning_mode="daily",
                   owner_id=owner.id if key == OWNER_UNIT else None, auditor_id=auditor.id,
                   profile=u["profile"].to_dict(), provenance=u["provenance"], form=u["form"], fleet_key=key,
                   synthetic=True)
        s.add(row)
        s.commit()
        s.refresh(row)
        s.add(ShareToken(token=f"demo-{key}", unit_id=row.id))
        f = fleet.get(key, {})
        bills = []
        for r in (f.get("year") or {}).get("bills", []):
            b = Bill(unit_id=row.id, month=r["month"], source="synthetic", record=r,
                     reconcile=routes._reconcile(r), synthetic=True)          # noqa: SLF001
            s.add(b)
            bills.append(b)
        s.commit()
        if calibrate_units and bills:
            for b in bills:
                s.refresh(b)
            res = calibrate(row.profile, [b.record for b in bills])
            s.add(Calibration(unit_id=row.id, bill_ids=[b.id for b in bills], result=res))
            row.profile = res["profile"]
            s.add(row)
        for month, plan in (f.get("standing_plans") or {}).items():
            s.add(Job(unit_id=row.id, kind="standing", status="done",
                      request={"month": int(month), "source": "data/fleet.json (proven offline)"},
                      result={"month": int(month), "synthetic": True, **plan}))
        s.commit()
    return True

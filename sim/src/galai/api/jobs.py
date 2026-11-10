"""Standing plans proven offline: a one-worker process pool.

A standing plan is reused all month, so it is solved to proof with a long
limit (STANDING_LIMIT_S, default 120 s). It runs in a separate process: a long
HiGHS solve would otherwise hold this API process, and the worker has its
own HiGHS thread pool (one thread, as everywhere).
"""

from __future__ import annotations

import multiprocessing as mp
import os
import threading
from concurrent.futures import Future, ProcessPoolExecutor

from sqlmodel import Session

from . import db

STANDING_LIMIT_S = float(os.environ.get("GALAI_STANDING_LIMIT_S", "120"))
_pool: ProcessPoolExecutor | None = None
_lock = threading.Lock()


def _prove(profile: dict, tariff_id: str, patterns: dict, days: dict, month: int | None, limit: float) -> dict:
    from ..planning import plan_week
    return plan_week(profile, tariff_id, patterns, days, month=month, time_limit=limit)


def _audit(profile: dict, tariff_id: str, bills: list[dict], calibration: dict | None) -> dict:
    from ..views import audit       # row 9: five plan_day solves, seconds to tens of seconds
    return audit(profile, tariff_id, bills, calibration)


TARGETS = {"standing": _prove, "audit": _audit}


def _executor() -> ProcessPoolExecutor:
    global _pool
    with _lock:
        if _pool is None:
            _pool = ProcessPoolExecutor(max_workers=1, mp_context=mp.get_context("spawn"))
        return _pool


def submit(engine, job_id: int, profile: dict, tariff_id: str, patterns: dict, days: dict, month: int | None,
           limit: float | None = None) -> Future:
    return run(engine, job_id, "standing", profile, tariff_id, patterns, days, month, limit or STANDING_LIMIT_S)


def run(engine, job_id: int, kind: str, *args) -> Future:
    """Run TARGETS[kind](*args) in the worker process; the job row records the result or the error."""
    with Session(engine) as s:
        j = s.get(db.Job, job_id)
        j.status = "running"
        s.add(j)
        s.commit()
    fut = _executor().submit(TARGETS[kind], *args)

    def done(f: Future):
        with Session(engine) as s:
            j = s.get(db.Job, job_id)
            try:
                j.result, j.status = f.result(), "done"
            except Exception as e:         # noqa: BLE001 (the job records any failure)
                j.status, j.error = "failed", f"{type(e).__name__}: {e}"
            j.finished = db.now()
            s.add(j)
            s.commit()

    fut.add_done_callback(done)
    return fut


def shutdown() -> None:
    global _pool
    with _lock:
        if _pool is not None:
            _pool.shutdown(wait=False, cancel_futures=True)
            _pool = None

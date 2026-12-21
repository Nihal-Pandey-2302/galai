"""Bill scan (row X2): a bill PDF or photos of its pages, read by galai.bill_reader, with per-page progress.

    POST /bills/scan                      files (one PDF, or 1-6 page photos) -> {id, status, page, pages}
    GET  /bills/scan/{id}                 progress ("reading page 2 of 3") and, when done, the result:
                                          record, missing, warnings, reconcile, verdict, read
    POST /units/{unit_id}/bills/scan/{id} store the read bill on the unit (accepted or flagged; a flagged
                                          bill is kept for the owner to fill, and stays out of the
                                          calibration and the M&V baseline until it reconciles)

A PDF whose text layer the pdftotext reader parses never calls SIE. Everything else needs SIE:
SIE_API_KEY in the environment (live, metered), or GALAI_SIE_REPLAY=1 to answer from the recorded
fixture (tests and e2e; an input that was not recorded is refused). Scans run in a small thread pool
in this process; a scan is kept in memory for SCAN_TTL_S.
"""

from __future__ import annotations

import os
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile

from .. import bill_reader as br
from .. import sie
from .routes import CurrentUser, S, _bill_out, _store_bill, _unit
from .routes import _missing as _routes_missing

MAX_FILES = 6
MAX_BYTES = 15 * 1024 * 1024
SCAN_TTL_S = 3600
FIXTURE = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "sie" / "bill_reader.json"
_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="bill-scan")
_scans: dict[str, dict] = {}
_lock = threading.Lock()


def client():
    """The SIE client the API uses: replay (GALAI_SIE_REPLAY=1), live (a key), or None."""
    if os.environ.get("GALAI_SIE_REPLAY") == "1":
        return br.Replay(Path(os.environ.get("GALAI_SIE_FIXTURE", FIXTURE)))
    return br.default_client()


def _gc() -> None:
    now = time.time()
    with _lock:
        for k in [k for k, v in _scans.items() if now - v["created"] > SCAN_TTL_S]:
            del _scans[k]


def _missing(r: dict) -> list[str]:
    return _routes_missing(r)


def result_out(out: dict) -> dict:
    r = out["record"]
    return {"record": r, "missing": _missing(r) if r else [], "warnings": (r or {}).get("warnings", []),
            "reconcile": out["reconcile"], "verdict": out["verdict"],
            "read": {k: v for k, v in out["read"].items() if k != "fields"}}


def _run(sid: str, data: list[bytes], cl) -> None:
    def progress(done: int, total: int) -> None:
        with _lock:
            _scans[sid].update(page=done, pages=total, step="reading" if done < total else "extracting")
    try:
        out = br.read(data, cl, on_page=progress)
        with _lock:
            _scans[sid].update(status="done", step="done", result=result_out(out), raw=out)
    except KeyError as e:          # replay: this input was not recorded
        with _lock:
            _scans[sid].update(status="error", error=f"no recorded SIE answer for this input ({e})")
    except Exception as e:  # noqa: BLE001 - every failure is reported on the scan, never lost
        with _lock:
            _scans[sid].update(status="error", error=f"{type(e).__name__}: {e}"[:300])


def scan_view(sid: str) -> dict:
    s = _scans.get(sid)
    if s is None:
        raise HTTPException(404, f"no scan {sid} (scans are kept {SCAN_TTL_S // 60} min)")
    return {k: v for k, v in s.items() if k not in ("raw", "created", "user")}


def start_scan(files: list[UploadFile], user_id: int | None) -> dict:
    """Check the files and start the read; a text-layer PDF finishes before this returns."""
    _gc()
    if not files or len(files) > MAX_FILES:
        raise HTTPException(422, f"send one PDF, or 1 to {MAX_FILES} photos of the bill's pages")
    data = [f.file.read() for f in files]
    if any(len(d) > MAX_BYTES for d in data):
        raise HTTPException(413, f"a file is over {MAX_BYTES // 2**20} MB")
    try:
        kinds = [br.sniff(d) for d in data]
    except ValueError as e:
        raise HTTPException(422, str(e)) from None
    if "pdf" in kinds and len(data) > 1:
        raise HTTPException(422, "send one PDF, or one or more photos")
    sid = uuid.uuid4().hex[:12]
    pages = len(data) if kinds[0] != "pdf" else 0
    rec = {"id": sid, "status": "reading", "step": "reading", "page": 0, "pages": pages, "user": user_id,
           "created": time.time(), "result": None, "error": None,
           "files": [f.filename for f in files]}
    with _lock:
        _scans[sid] = rec
    cl = client()
    if kinds == ["pdf"]:                   # the text layer first: no SIE call when it parses
        b = br._text_layer(data[0])
        if b is not None and b.get("charges", {}).get("total") is not None:
            _run(sid, data, None)
            return scan_view(sid)
        pages = min(br.MAX_PAGES, _pdf_page_count(data[0]))
        with _lock:
            rec["pages"] = pages
    if cl is None:
        with _lock:
            del _scans[sid]
        raise HTTPException(503, "this bill needs the photo reader (Superlinked SIE), which is not configured "
                                 "on this server: upload the PDF from the DISCOM portal, or type the bill in")
    _pool.submit(_run, sid, data, cl)
    return scan_view(sid)


def _pdf_page_count(data: bytes) -> int:
    import re
    n = len(re.findall(rb"/Type\s*/Page[^s]", data))
    return n or br.MAX_PAGES


def register(app: FastAPI) -> None:
    def post_scan(user: CurrentUser,
                  files: Annotated[list[UploadFile], File(description="One bill PDF, or 1-6 photos of its pages "
                                                                      "(JPEG, PNG, WebP)")]):
        """Read a bill: a PDF's text layer if it parses, else Superlinked SIE (OCR, then field extraction).
        Accepted only when every printed line is rebuilt to the paisa."""
        return start_scan(files, user.id)

    def get_scan(scan_id: str, user: CurrentUser):
        """Progress ('page 2 of 3') and, when done, the read bill with its verdict."""
        s = _scans.get(scan_id)
        if s is not None and s["user"] not in (None, user.id):
            raise HTTPException(404, f"no scan {scan_id}")
        return scan_view(scan_id)

    def store_scan(unit_id: int, scan_id: str, user: CurrentUser, s: S,
                   tonnage: Annotated[float | None, Form()] = None,
                   operating_days: Annotated[float | None, Form()] = None):
        """Store a finished scan as a bill on the unit (source 'pdf' or 'sie')."""
        u = _unit(s, unit_id, user)
        sc = _scans.get(scan_id)
        if sc is None or sc["user"] not in (None, user.id):
            raise HTTPException(404, f"no scan {scan_id}")
        if sc["status"] != "done" or not sc["result"]["record"]:
            raise HTTPException(409, "the scan has not produced a bill (still reading, or it failed)")
        r = dict(sc["result"]["record"])
        if tonnage is not None:
            r["tonnage"] = tonnage
        if operating_days is not None:
            r["operating_days"] = operating_days
        source = "sie" if (r.get("read") or {}).get("reader") == "sie" else "pdf"
        return _bill_out(_store_bill(s, u, r, source, ", ".join(x for x in sc["files"] if x) or None))

    app.post("/bills/scan", response_model=dict, status_code=202, tags=["bills"])(post_scan)
    app.get("/bills/scan/{scan_id}", response_model=dict, tags=["bills"])(get_scan)
    app.post("/units/{unit_id}/bills/scan/{scan_id}", response_model=dict, status_code=201,
             tags=["bills"])(store_scan)


__all__ = ["register", "start_scan", "client", "sie"]

"""POST /bills/scan, GET /bills/scan/{id}, POST /units/{id}/bills/scan/{id} and PATCH zone units (row X2),
answered from the recorded SIE fixture (GALAI_SIE_REPLAY=1): no key, no network."""

import os
import shutil
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from galai.api import scan_api
from galai.api.app import create_app
from galai.api.routes import verified

FIX = Path(__file__).parent / "fixtures" / "bills"
PHOTOS = sorted((FIX / "photo" / "2025-12").glob("p*.jpg"))
PW = "galai-demo"


@pytest.fixture(scope="module")
def c():
    os.environ["GALAI_SIE_REPLAY"] = "1"
    yield TestClient(create_app("sqlite://", seed=True))
    os.environ.pop("GALAI_SIE_REPLAY", None)


@pytest.fixture(scope="module")
def O(c):
    r = c.post("/auth/login", json={"username": "owner@demo", "password": PW})
    return {"Authorization": f"Bearer {r.json()['token']}"}


def wait(c, O, sid: str) -> dict:
    for _ in range(200):
        s = c.get(f"/bills/scan/{sid}", headers=O).json()
        if s["status"] != "reading":
            return s
        time.sleep(0.02)
    raise AssertionError("scan did not finish")


def photo_files():
    return [("files", (p.name, p.read_bytes(), "image/jpeg")) for p in PHOTOS]


def test_scan_needs_a_login(c):
    assert c.post("/bills/scan", files=photo_files()).status_code == 401


def test_photo_scan_reports_pages_and_is_accepted(c, O):
    r = c.post("/bills/scan", files=photo_files(), headers=O)
    assert r.status_code == 202, r.text
    assert r.json()["pages"] == 3
    s = wait(c, O, r.json()["id"])
    assert s["status"] == "done" and s["page"] == 3 and s["pages"] == 3
    res = s["result"]
    assert res["verdict"]["accepted"] and res["reconcile"]["ok"]
    assert res["read"]["reader"] == "sie" and res["record"]["read"]["verified"]
    assert [x["kind"] for x in res["read"]["calls"]] == ["ocr", "ocr", "ocr", "extract", "look"]


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="needs poppler-utils")
def test_text_layer_pdf_needs_no_sie_call(c, O):
    pdf = (FIX / "msedcl_ht-ia_2025-12.pdf").read_bytes()
    r = c.post("/bills/scan", files=[("files", ("b.pdf", pdf, "application/pdf"))], headers=O)
    s = r.json()
    assert s["status"] == "done" and s["result"]["read"]["reader"] == "pdftotext"
    assert s["result"]["read"]["calls"] == [] and s["result"]["verdict"]["accepted"]


def test_unrecorded_photo_is_an_error_not_a_guess(c, O):
    r = c.post("/bills/scan", files=[("files", ("x.jpg", b"\xff\xd8\xff\xe0 other photo", "image/jpeg"))], headers=O)
    s = wait(c, O, r.json()["id"])
    assert s["status"] == "error" and "no recorded SIE answer" in s["error"]


def test_bad_files_are_refused(c, O):
    assert c.post("/bills/scan", files=[("files", ("a.txt", b"hello", "text/plain"))], headers=O).status_code == 422
    seven = [("files", (f"{i}.jpg", b"\xff\xd8\xff\xe0", "image/jpeg")) for i in range(7)]
    assert c.post("/bills/scan", files=seven, headers=O).status_code == 422


def test_no_sie_configured_says_so(c, O, monkeypatch):
    monkeypatch.setattr(scan_api, "client", lambda: None)
    r = c.post("/bills/scan", files=photo_files(), headers=O)
    assert r.status_code == 503 and "not configured" in r.json()["detail"]


def test_store_then_owner_typed_zone_units_reconcile_again(c, O):
    uid = c.get("/units", headers=O).json()[0]["id"]
    sid = c.post("/bills/scan", files=photo_files(), headers=O).json()["id"]
    wait(c, O, sid)
    b = c.post(f"/units/{uid}/bills/scan/{sid}", data={"tonnage": "410", "operating_days": "26"}, headers=O)
    assert b.status_code == 201, b.text
    b = b.json()
    assert b["source"] == "sie" and b["record"]["read"]["verified"] and verified(b["record"])
    # a wrongly typed zone figure: the bill is rebuilt again and no longer verified
    p = c.patch(f"/units/{uid}/bills/{b['id']}", json={"zone_units": {"C": 7852}}, headers=O).json()
    assert not p["record"]["read"]["verified"] and not p["reconcile"]["ok"] and not verified(p["record"])
    assert p["record"]["source"]["zone_units.C"] == "typed by the owner"
    p = c.patch(f"/units/{uid}/bills/{b['id']}", json={"zone_units": {"C": 7825}}, headers=O).json()
    assert p["record"]["read"]["verified"] and p["reconcile"]["ok"]


def test_scan_of_another_user_is_hidden(c, O):
    sid = c.post("/bills/scan", files=photo_files(), headers=O).json()["id"]
    r = c.post("/auth/login", json={"username": "auditor@demo", "password": PW})
    A = {"Authorization": f"Bearer {r.json()['token']}"}
    assert c.get(f"/bills/scan/{sid}", headers=A).status_code == 404

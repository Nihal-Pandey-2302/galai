"""The hosted demo in one process tree (row 10a): the web app at /, the API under /api, and the scripted
demo rig (`galai rig --scenario demo`) beside it for the live meter panel.

    galai-site            # what the container runs (deploy/README.md)

Environment (all optional):
    PORT                  7860 (Hugging Face Spaces' default app_port)
    WEB_DIST              the built web app (default: <repo>/web/dist)
    DATABASE_URL          default sqlite:////tmp/galai.db (the disk is not kept on a free host)
    GALAI_RESET_DEMO      1 (default here): drop and re-seed the demo on every boot
    GALAI_RIG             1 (default): run the scripted demo rig; 0: no rig (/api/rig/* answers 503)
    GALAI_RIG_UNIT        kolhapur_medium; GALAI_RIG_SPEED 60 (simulated seconds per second)
    GALAI_TRUST_PROXY, GALAI_TRUSTED_HOPS, GALAI_TOKEN_DAYS, GALAI_RATE_PER_MIN: as in routes.py
The rig is restarted for a new simulated day once a day ends (24 min at 60x).
"""

from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from . import routes
from .app import create_app

REPO = Path(__file__).resolve().parents[4]
IST = ZoneInfo("Asia/Kolkata")


def create_site(database_url: str | None = None, reset: bool | None = None, web_dist: str | None = None) -> FastAPI:
    reset = os.environ.get("GALAI_RESET_DEMO", "1") == "1" if reset is None else reset
    url = database_url or os.environ.get("DATABASE_URL") or "sqlite:////tmp/galai.db"
    api = create_app(url, seed=True, reset=reset)
    api.get("/health/client", tags=["auth"])(client_info)
    site = FastAPI(title="Galai demo", docs_url=None, redoc_url=None, openapi_url=None)
    site.mount("/api", api)
    dist = Path(web_dist or os.environ.get("WEB_DIST") or REPO / "web" / "dist")
    if (dist / "index.html").exists():
        site.get("/", include_in_schema=False)(lambda: FileResponse(dist / "index.html"))
        site.mount("/", StaticFiles(directory=dist, html=True), name="web")
    else:
        site.get("/", include_in_schema=False)(lambda: RedirectResponse("/api/docs"))
    return site


def client_info(request: Request) -> dict:
    """What the API sees of the caller: the socket peer, the X-Forwarded-For chain and the address the rate
    limit keys on. Read it once after deploying to set GALAI_TRUSTED_HOPS (deploy/README.md)."""
    xff = request.headers.get("x-forwarded-for")
    hops = [x.strip() for x in xff.split(",")] if xff else []
    keyed = request.client.host if request.client else None
    if routes.TRUST_PROXY and len(hops) >= routes.TRUSTED_HOPS:
        keyed = hops[-routes.TRUSTED_HOPS]
    return {"peer": request.client.host if request.client else None, "x_forwarded_for": hops,
            "trust_proxy": routes.TRUST_PROXY, "trusted_hops": routes.TRUSTED_HOPS, "rate_limit_key": keyed,
            "forwarded": request.headers.get("forwarded"), "x_real_ip": request.headers.get("x-real-ip")}


# ---------------------------------------------------------------- the demo rig beside the API
def _rig_cmd(port: int) -> list[str]:
    today = dt.datetime.now(IST).date().isoformat()
    return [sys.executable, "-m", "galai", "rig", "--scenario", "demo", "--unit",
            os.environ.get("GALAI_RIG_UNIT", "kolhapur_medium"), "--date", today,
            "--speed", os.environ.get("GALAI_RIG_SPEED", "60"), "--http", str(port),
            "--port", os.environ.get("GALAI_RIG_MODBUS_PORT", "5020"), "--out", "/tmp/galai-rig"]


def _rig_done(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "/state", timeout=2) as r:
            return bool(json.loads(r.read()).get("done"))
    except Exception:          # noqa: BLE001 (starting up, or gone: the loop restarts it)
        return False


def run_rig(stop: threading.Event, port: int = 8765) -> None:
    """Keep one demo rig running: start it, and start a new day when the day ends or the process exits."""
    url = f"http://127.0.0.1:{port}"
    while not stop.is_set():
        p = subprocess.Popen(_rig_cmd(port), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.STDOUT, cwd=str(REPO / "sim"))
        done_since = None
        while not stop.is_set() and p.poll() is None:
            time.sleep(5)
            if _rig_done(url):
                done_since = done_since or time.monotonic()
                if time.monotonic() - done_since > 60:     # show the finished day a minute, then a new one
                    break
            else:
                done_since = None
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
        stop.wait(2)


def main() -> None:
    import uvicorn
    os.environ.setdefault("GALAI_TRUST_PROXY", "1")
    os.environ.setdefault("RIG_URL", "http://127.0.0.1:8765")
    routes.TRUST_PROXY = os.environ["GALAI_TRUST_PROXY"] == "1"
    routes.RIG_URL = os.environ["RIG_URL"]
    stop = threading.Event()
    if os.environ.get("GALAI_RIG", "1") == "1":
        threading.Thread(target=run_rig, args=(stop,), daemon=True).start()
    try:
        uvicorn.run(create_site(), host="0.0.0.0", port=int(os.environ.get("PORT", "7860")),
                    proxy_headers=False)
    finally:
        stop.set()


if __name__ == "__main__":
    main()

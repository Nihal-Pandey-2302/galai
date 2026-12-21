"""The live solver on Modal (row X1): the static demo's "Plan it live" and "Something changed".

    modal serve deploy/modal_app.py        # a temporary URL while it runs (development)
    modal deploy deploy/modal_app.py       # https://<workspace>--galai-live-web.modal.run

POST /plan    {"unit": "<fleet key>", "day": "today" | "tomorrow"}
POST /replan  {"unit": "<fleet key>", "now": "HH:MM", "changes": [{kind, ...}]}
GET  /health  the units, the code it runs, the limits

The app is galai.live.make_app (input checks, rate limits, CORS for the Pages origin; tested in
sim/tests/test_live.py). Stateless: no database, no login. Units, profiles, tariffs and today's plan
come from the demo's own files, so the answer is the model the local system runs, priced by its evaluator.

Cost guard (deploy/README.md section 3): no container is kept warm (min_containers 0), an idle one
stops after SCALEDOWN_S, at most MAX_CONTAINERS run at once, each takes one request at a time on one
CPU, every request is limited per caller and per container (galai.live), and a request stops at TIMEOUT_S.
PuLP and HiGHS are in the image (nothing installs at start-up) and the imports are in a memory
snapshot, so a cold start restores the imported process instead of importing again.
"""

import os
import subprocess
from pathlib import Path

import modal

REPO = Path(__file__).resolve().parents[1]
APP = "galai-live"
CPU = 1.0                 # one HiGHS thread per process (milp.py); a fraction of a core slows the solve
MEMORY_MB = 1024
SCALEDOWN_S = 60          # an idle container stops after a minute: a demo visit's clicks find it warm
MAX_CONTAINERS = 2
TIMEOUT_S = 30
UNITS = ["kolhapur_medium", "kolhapur_small", "rajkot_shared3", "belagavi_changeover", "agra_night"]


def _code() -> str:
    if not modal.is_local():
        return os.environ.get("GALAI_CODE", "unknown")
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True,
                             check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "sim/src", "web/public/demo"], cwd=REPO,
                               capture_output=True, text=True, check=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


image = (
    modal.Image.debian_slim(python_version="3.12")
    .uv_pip_install(requirements=[str(REPO / "deploy" / "modal_requirements.txt")])
    .env({"PYTHONPATH": "/app/sim/src", "GALAI_CODE": _code(), "GALAI_LIVE_BUDGET_S": "2.8"})
    # the repository's layout under /app, so paths the package derives from its own place hold
    .add_local_dir(REPO / "sim" / "src" / "galai", "/app/sim/src/galai", ignore=["**/__pycache__", "rig/**"])
    .add_local_file(REPO / "web" / "public" / "demo" / "index.json", "/app/web/public/demo/index.json")
)
for _k in UNITS:
    image = image.add_local_file(REPO / "web" / "public" / "demo" / "units" / f"{_k}.json",
                                 f"/app/web/public/demo/units/{_k}.json")

app = modal.App(APP, image=image)

with image.imports():
    from galai import live


@app.function(cpu=CPU, memory=MEMORY_MB, min_containers=0, scaledown_window=SCALEDOWN_S,
              max_containers=MAX_CONTAINERS, timeout=TIMEOUT_S, enable_memory_snapshot=True)
@modal.asgi_app(label="galai-live")
def web():
    return live.make_app()

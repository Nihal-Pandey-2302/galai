# Running and publishing Galai

Three ways to see Galai:

1. **The hosted demo** (free): the web app with no server, on GitHub Pages or Cloudflare Pages. Every plan, re-plan, MD alert and the live meter day it shows were computed by our model beforehand (`galai demo-data`) and are marked "precomputed".
2. **The hosted live solver** behind that demo: "Plan it live" on Tomorrow and "Something changed" are solved in the request on Modal, for the demo's five units (section 3).
3. **The full live system** on your own machine: one container with the web app, the API and the scripted meter rig. Plans and re-plans are solved in the request.

The full live system is not hosted because no free host runs it well (checked 2026-11-11, see the end).

## 1. The static demo

### Build the demo data

```bash
cd sim
uv run galai demo-data            # writes web/public/demo/ in about 30 s
```

It writes, for the five synthetic fleet units, on the demo date 2026-11-12 (`--date` to change):

```
web/public/demo/
  index.json            dates, units, file names, the scripted faults
  units/<key>.json      unit row and profile; today's and tomorrow's plans (with "why this time");
                        re-plans for the scripted furnace trip, power cut and moulding line stop;
                        the MD alerts of the scripted day
  rig/<key>.json        the scripted demo day on the software-in-the-loop rig: one /state and one
                        /registers frame every simulated 15 minutes
```

Each plan has the API's `PlanOut` shape (`web/src/api/openapi.json`), whose `numbers` (`PlanNumbers`) carry `load_kva`, the planned kVA in each 15-minute slot that the supervisor's load chart draws; each rig frame is `GET /rig/state`, with the two plan views moved into `plans[]` and the register words into a table, so the files stay near 600 KB per unit. Every record carries `"precomputed": true` and `"synthetic": true`. Wall-clock fields (`seconds`, `wall_s`, `replan_wall_s`) are null, so a rerun writes byte-identical files: commit them.

### Publish

Vite copies `web/public/` into the build, so the demo data ships with the web app:

```bash
cd web
npm ci
npm run build                     # no VITE_API_URL: the app runs in demo mode on web/public/demo
```

`web/dist/` is the whole site. The app uses hash routes and relative asset paths, so it works under any sub-path (`/galai/` on GitHub Pages).

#### GitHub Pages (the workflow does it)

`.github/workflows/pages.yml` lints, tests, builds `web/` in demo mode and publishes `web/dist` on every push to `main` that touches `web/` or `data/` (or by hand: Actions > "Static demo on GitHub Pages" > Run workflow). Once, before the first run:

1. On github.com, open the repository's **Settings > Pages**.
2. Under **Build and deployment**, set **Source** to **GitHub Actions**. Nothing else to fill in.
3. Push to `main` (or run the workflow). When the `deploy` job finishes, the site is at **https://nihal-pandey-2302.github.io/galai/** (also shown on the workflow run and under Settings > Pages).

What to check on the live page: the one-line note at the top of every screen, whose "About this demo" opens the full note ("Precomputed demo: the live system runs locally", with the link to section 2 below); `#/` opens the front door, and `#/units?as=auditor` still opens the auditor's view without a password.

#### Cloudflare Pages (by hand)

Create a Pages project, connect the GitHub repo, set the build command to `cd web && npm ci && npm run build` and the output directory to `web/dist`.

#### End-to-end check before publishing

```bash
cd web
npm run e2e        # the demo story on the live system and on the static build served under /galai/,
                   # English and Hindi, 360 and 1280 px; fails on console errors or sideways scroll
```

It uses the system's Chrome (`E2E_CHANNEL=chromium` for Playwright's own, after `npx playwright install chromium`), starts `galai-api` on a fresh demo database, builds the web app twice (against the API, and plain for the static demo) and starts the demo rig for the meter step. About 6 minutes.

Redeploy: rerun `galai demo-data` when the model changes, commit, push.

## 2. The full live system, locally

### With Docker (one line)

```bash
docker compose -f deploy/compose.yaml up --build
```

Open http://localhost:7860 and sign in as `auditor@demo` (all five units) or `owner@demo` (Kolhapur medium), password `galai-demo`. The supervisor link for a unit is `http://localhost:7860/#/s/demo-<unit key>`. The demo database is reset on every start. Without compose:

```bash
docker build -f deploy/Dockerfile -t galai-demo .
docker run -p 7860:7860 -e GALAI_TRUST_PROXY=0 galai-demo
```

The container serves the web app at `/`, the API at `/api` (Swagger at `/api/docs`) and runs the scripted demo rig (`galai rig --scenario demo`, labelled "Simulated meter · EM6400NG register map · Modbus TCP"), starting a new simulated day once each day ends (24 minutes at 60x). It boots in about 5 s (seeding and calibrating the five units included).

### Without Docker

```bash
cd web && npm ci && VITE_API_URL=/api npm run build && cd ..
cd sim && uv sync && uv run galai-site      # http://localhost:7860, the same as the container
```

For development, run the API and the web app apart: `cd sim && uv run galai-api` (port 8000, Swagger at /docs) and `cd web && VITE_API_URL=http://127.0.0.1:8000 npm run dev`. The bill reader needs `pdftotext` (`sudo apt install poppler-utils`).

### Settings (environment)

| Variable | Default in the container | What it does |
|---|---|---|
| `PORT` | 7860 | HTTP port |
| `DATABASE_URL` | `sqlite:////tmp/galai.db` | SQLite, or `postgresql+psycopg://...` to keep data |
| `GALAI_RESET_DEMO` | 1 | drop and re-seed the demo on every start (`galai-api --reset-demo --exit` resets on demand) |
| `GALAI_DEMO_PASSWORD` | galai-demo | demo accounts' password |
| `GALAI_RIG` | 1 | run the scripted rig (0: none; `/api/rig/*` answers 503) |
| `GALAI_RIG_UNIT`, `GALAI_RIG_SPEED` | kolhapur_medium, 60 | the rig's unit and time compression |
| `GALAI_TRUST_PROXY` | 1 | behind a proxy: key the rate limit on `X-Forwarded-For` |
| `GALAI_TRUSTED_HOPS` | 1 | how many proxies append to `X-Forwarded-For` (see below) |
| `GALAI_RATE_PER_MIN` | 30 | solver calls per client IP per minute (429 beyond) |
| `GALAI_TOKEN_DAYS` | 7 | login lifetime |
| `GALAI_LIVE_BUDGET_S` | 2.8 | wall-clock budget of a live plan or re-plan, the whole call |

### Behind a proxy: set the hop count from what the server sees

After deploying behind any proxy, open `/api/health/client` from a browser. It shows the socket peer, the `X-Forwarded-For` chain and the address the rate limit keys on. Your own public IP should be the entry `GALAI_TRUSTED_HOPS` from the right; if it sits further left, raise the setting by the number of proxies after it. Never key on the leftmost entry: the client writes it.

## 3. The hosted live solver (Modal)

`deploy/modal_app.py` serves `galai.live` on Modal: the planner the local system runs, for the static demo's five units. It reads each unit's profile, tariff and today's plan from the demo's own files (`web/public/demo/index.json` and `units/<key>.json`, baked into the image), so a live re-plan starts from the plan on screen. No database, no login.

| Request | What it does |
|---|---|
| `POST /plan {"unit", "day"}` | `planning.plan_day` for the demo's today or tomorrow |
| `POST /replan {"unit", "now", "changes"}` | `planning.replan` from the demo's today plan; changes as on the supervisor's screen (furnace down, power cut, moulding line stop, extra heats) |
| `GET /health` | the units, the commit it runs, the budget and the limits |

Both answer the API's `PlanOut` with a `live` block: `wall_ms` (the call inside the server), `solve_s`, `proven_optimal`, `mip_gap`. The call runs under the local API's whole-call budget (`GALAI_LIVE_BUDGET_S`, 2.8 s). Anything else is refused before a solve with a 400: a unit outside the five, a time outside the unit's day, a furnace it does not have, an unknown change kind or field, more than three changes, a body over 2 KB.

### Deploy

```bash
uv tool install modal            # the CLI; once
modal token new                  # once per machine: writes ~/.modal.toml
modal deploy deploy/modal_app.py # from the repository root, on a committed tree
```

The image installs `deploy/modal_requirements.txt` (exported from `sim/uv.lock`; `sim/tests/test_live.py` checks they match) and adds `sim/src/galai` and the five unit files. The address is `https://<workspace>--galai-live.us-east.modal.run`; the web app's default is in `web/src/views/supervisor/live.ts` (`VITE_LIVE_URL` overrides it, `VITE_LIVE_URL=` turns the live solver off). A deploy does not stop a container that is already warm: `modal container list` and `modal container stop <id>`, or wait a minute. `GET /health` shows the commit the container runs (`-dirty` when deployed from uncommitted files).

### Cost guard

- `min_containers=0`: nothing runs when nobody asks; an idle container stops after 60 s (`scaledown_window`).
- `max_containers=2`, one request at a time each, 1 CPU and 1 GiB, no GPU, `timeout=30` s.
- Rate limits in `galai.live`: per caller 10 a minute and 60 an hour (keyed on the last `X-Forwarded-For` hop, the one Modal's proxy adds), per container 120 a minute and 1,500 an hour; a 429 says when to retry.
- The imports sit in a memory snapshot (`enable_memory_snapshot`), so a cold start restores them; PuLP and HiGHS are in the image, nothing installs at start-up.
- A spending limit on the Modal workspace caps the rest; the workspace owner sets it in Modal's settings.

### On the static demo

"Plan it live" (Tomorrow) and "Plan the rest of the day" (Something changed) call the solver. The answer's label is "Solved live · <wall_ms> ms · <proven, or the gap>", read from the answer. A re-plan runs from the screen's clock, as the local system does: only heats begun by then are fixed, and a change that starts later (a furnace down from 13:00, said at 09:45) is a window the plan keeps clear of. After 3.5 s with no answer the screen says "Waking the solver"; after 20 s, or at once when the solver cannot be reached or is busy, it shows the precomputed plan with its label. A change the rules cannot plan (409) says why.

### Latency

`deploy/live_latency.py` (run from `sim/` with `uv run python ../deploy/live_latency.py`) stops every container and times a first request (cold), then times the plan and the three scripted re-plans for each unit (warm), paced under the per-caller limit. It writes `data/live_latency.json`: n, median, p90 and max of the round trip from the client and of the call inside the server, the share proven, and how many answers have the precomputed demo's cost.

### Backup route: the planner in the browser (spike, not wired in)

If Modal's free credits run out, the same plans can be solved in the visitor's browser. `deploy/browser_spike/` proves the two halves in Node 24 (the engine a browser tab runs), measured on 22 Dec 2026:

- `export_lp.py` writes the ten MILPs the live demo solves (each unit's plan for tomorrow and its scripted furnace-trip re-plan) as LP files; `solve_lp.mjs` solves them with highs-js 1.16.1 (HiGHS in WebAssembly). All ten are proven optimal; nine have native HiGHS's objective, and Rajkot's plan is Rs 1.09 apart, inside HiGHS's default MIP gap. WebAssembly took 0.4 to 1.9 times native's time.
- `planner_in_pyodide.mjs` runs `sim/src/galai` unchanged in Pyodide 314.0.8 (PuLP from PyPI), with `milp._HiGHS` swapped for a solver that hands the LP text to highs-js. Plans for tomorrow on Kolhapur small, Kolhapur medium and Agra come out proven, at the demo file's exact cost, in 0.7 to 2.5 s each; loading Pyodide and PuLP took about 6 s.

What wiring it in would still need: Pyodide, PuLP and highs-js in a web worker (a download of several MB on the first visit, not yet measured in a browser), the MIP start and node limit the native solver takes (`milp._HiGHS`), and the gap from HiGHS's info, which highs-js's result does not carry. Run: `cd sim && uv run python ../deploy/browser_spike/export_lp.py`, then `cd ../deploy/browser_spike && npm install && npm run solve && npm run planner`.

## Latency (container, measured 2026-11-11)

Over HTTP against the container, the scripted rig running beside the API, 30 plans and 30 re-plans (5 fleet units x 6 dates, a furnace down from mid-day) and 5 calibrations (12 bills each). `--cpus` caps the CPU share; it does not slow a core, and this laptop's cores (i5-1235U) are likely faster than a cloud host's vCPU, so a real host will be somewhat slower.

| Limit | Boot | Plan p50 / p95 / max | Re-plan p50 / p95 | Calibrate p50 / p95 | Plans proven |
|---|---|---|---|---|---|
| `--cpus 2 --memory 16g` | 5 s | 1.0 / 2.2 / 2.2 s | 0.20 / 0.34 s | 0.16 / 0.23 s | 15 of 30 |
| `--cpus 0.1 --memory 512m` | 45 s | 2.45 / 2.8 / 2.8 s | 1.9 / 3.5 s | 1.5 / 1.9 s | 2 of 10 |

At 2 vCPU the live budget holds with room to spare. At 0.1 CPU the calls still answer inside the budget (memory peaks near 160 MB), but most plans stop unproven. Measured before the planner's floor (row 3d), some of those were worse than the usual day (Agra: Rs 3,804 a day dearer, gap 85%). Since the floor, a live plan that cannot beat the usual day returns the usual day itself (`solver.status` says so), so a slow host loses the saving rather than money. A 0.1 CPU host is still not fit for live planning: serve proven standing plans from cache there and keep live re-plans only.

## Hosts checked (2026-11-11)

- **Hugging Face Spaces, Docker SDK.** The hardware fits (CPU Basic: 2 vCPU, 16 GB, port 7860, the container runs as UID 1000, no persistent disk, sleeps when unused), and `deploy/Dockerfile` follows its conventions. But creating a Docker or Gradio Space now needs a paid plan ("Gradio and Docker Spaces run on compute and require a paid plan to create: PRO for personal accounts", huggingface.co/docs/hub/spaces-overview; PRO is $9 a month, huggingface.co/pricing). Only Static Spaces are free. If a PRO account is used later: create a Docker Space, put `deploy/Dockerfile` at the Space repo root as `Dockerfile`, with a README whose front matter is

  ```yaml
  ---
  title: Galai
  sdk: docker
  app_port: 7860
  ---
  ```

  push, then read `/api/health/client` to set `GALAI_TRUSTED_HOPS` (the hop count could not be checked without a Space).
- **Render free web service** and **Koyeb free instance**: 512 MB and 0.1 CPU, spin down when idle (Render after 15 minutes, about a minute to wake). See the 0.1 CPU row above.
- **Google Cloud Run**: a free monthly allowance of vCPU-seconds and up to 4 vCPU, but it needs a billing account, and with CPU allocated only during requests the in-container rig cannot run between requests.

So the hosted link is the static demo with the live solver of section 3 behind it, and the full system (API, accounts, meter rig) runs locally.

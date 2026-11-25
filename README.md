# Galai

Galai plans an Indian induction foundry's daily heats around its time-of-day electricity tariff and its own rooftop solar, without breaking the moulding line or the contract demand. It starts from what the unit already has (the electricity bill, furnace nameplates, monthly tonnage), checks the saving against later bills, shows where each heat's extra kWh go when a meter is fitted, and ranks retrofits into a pre-DPR for the unit's energy auditor.

Schneider Electric Yuva Yodha 2026, Challenge 4 (Smart Manufacturing).

In April 2025 Maharashtra moved the cheap electricity hours from night to day. Induction foundries that built their shifts around night melting now pay an evening surcharge and miss the daytime rebate.

**Demo:** https://nihal-pandey-2302.github.io/galai/ opens on the front door (`#/`): what Galai finds, and three seats (supervisor, owner, auditor) that each open the demo unit. It runs with no server: every plan, re-plan, demand alert and meter reading on it was worked out by our model beforehand, and each screen says so. The live system, which solves in the request, runs locally (below).

## Words used here

- **Heat**: one furnace load melted and poured (tapped). Each furnace runs several heats a day.
- **ToD tariff** (time of day): the price of a kWh depends on the hour.
- **MSEDCL, HT**: Maharashtra's state electricity distribution company; HT (high tension) is the supply and tariff category these foundries are billed on.
- **Contract demand**: the kVA the unit has agreed with the utility. **Billed demand**: the kVA the month's demand charge is paid on, set by the month's highest demand with floors tied to the contract demand ([docs/METHODOLOGY.md](docs/METHODOLOGY.md) 2).
- **Energy lines, whole bill**: the energy lines are every per-kWh line on the bill plus duty; the whole bill adds the demand charge.
- **Usual day**: how the shop melts today, as moulds come in, under the same shop-floor rules the plan obeys. Every saving is against it.
- **Disturbed days**: simulated days with slow heats, power cuts, furnace trips and moulding-line stops.
- **Supervisor readings** (`headline_guard`): whether a supervisor lets a late heat start beside the other crucible, lifting the month's billed demand, or waits. Both are run; the headline is the guard reading (the late heat waits, as Galai's demand alert advises), and the other is reported beside it ([docs/METHODOLOGY.md](docs/METHODOLOGY.md) 7).
- **Model foundry**: the synthetic archetype unit in `data/results.json` (Kolhapur medium).
- **ADEETIE, pre-DPR**: ADEETIE is the Ministry of Power's 2025 scheme for energy-efficient technology in small and medium units, run by BEE; a project needs at least 10% energy saving. The unit applies with a detailed project report (DPR); the pre-DPR is Galai's draft of it for the unit's energy auditor.
- **IPMVP Option C**: the international measurement protocol's method for measuring a saving from the whole site's utility bills.
- **APFC**: automatic power-factor correction, a switched capacitor bank.
- **Level 0, Level 1** (the pilot): Level 0 is the bill only, with Galai's plans and live re-plans and no prompts; Level 1 adds a site meter and a heat log, from which Galai prompts the supervisor.

## What it does

| Who | Screen | What Galai gives them |
|---|---|---|
| Supervisor (phone link, no login) | Today, Tomorrow, Meter, Something changed, Heat log | When to switch on each furnace, with the day's solar behind the plan and the planned load against the demand limits; a re-plan in seconds after a trip, power cut or line stop; a warning before a heat lifts the month's billed demand, and the month's warnings so far |
| Owner | Monthly card, savings check | What the plan saved this month, measured from the bill, and one action; kWh per tonne from the measured heats; what rooftop solar would add; the saving checked against the unit's own bills from before Galai (IPMVP Option C) |
| Energy auditor | Units, workbench ("What we found" first), what if, pre-DPR, cluster, pilot | What the unit could save, measure by measure; benchmark against cluster norms, free money on the bill, the contract demand that would have cost least, more APFC capacitance, retrofits and rooftop solar ranked by payback, measured heats split by cause, a printable pre-DPR, the cluster's shiftable evening-peak load and its value to the grid, the simulated pilot with 95% intervals |
| Anyone onboarding a unit | Add a unit, Add a bill | Five questions with a default and "I don't know" for each; the bill PDF, typed in, or a meter CSV; calibration with its confidence |

The demo opens on Home: one sentence, what the model finds, a seat for each of the three people and the ways to check the working (Bill check, Pilot, Savings check, Cluster). Inside a unit the screens are grouped by who they are for: Shop floor, Owner, Auditor and Setup. A guided tour walks eight steps across the screens, one at a time.

English, Hindi and Marathi throughout.

Read next, in this order: how the model works, step by step, [docs/METHODOLOGY.md](docs/METHODOLOGY.md); how each claim is checked, with the command to run, [docs/VALIDATION.md](docs/VALIDATION.md); the design notes and build log, [docs/PRODUCT.md](docs/PRODUCT.md); how the pieces fit, [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Results

<!-- numbers:start (docs/readme_numbers.py writes this block; do not edit by hand) -->

- Scheduling alone, no capital: the model foundry's energy cost per tonne falls 3.6% with today's shifts; across the five synthetic units the whole bill falls 0.9 to 3.1% a month.
- The retrofit package (IGBT furnace, lid, VFD compressed air) cuts kWh per tonne 10.4 to 11.1%.
- In the simulated pilot, Rs per tonne falls on all 5 units, every 95% interval clear of zero.

In every table below a change is Galai against the usual day (in the pilot, against the month before Galai): a minus sign means a lower bill or less energy.

**The model foundry** (`data/results.json`): Kolhapur medium unit, 2 x 1 t on a shared supply (synthetic archetype), MSEDCL HT-I(A) FY2026-27. The usual day melts as moulds come in two shifts and obeys every shop-floor rule the scheduler obeys, so each saving is against a day the shop can run: Rs 12,824 per tonne on the energy lines, 15 heats a day.

| Scenario | Energy cost / t | kWh / t | CO₂ / t (CEA flat) | CO₂ / t (hourly, upside only) | Net saving / yr |
|---|---|---|---|---|---|
| Naive rule: melt when the cheap band opens, no optimiser; ignores the moulding line, so not a day the shop can run | −9.3% | 0% | 0% | −7.1% | Rs 2.2 L (billed demand 1,619 kVA) |
| Galai, existing shifts | −3.6% | +0.6% | +0.6% | −1.7% | Rs 13.1 L |
| Galai, shift moved one hour earlier | −5.2% | +1.0% | +1.0% | −0.7% | Rs 18.1 L |
| Galai + retrofit package (Rs 116.75 L capex) | −16.1% | −10.4% | −10.4% | −11.8% | Rs 58.4 L, payback 2.9 yr |
| Same unit, shift moved: Tamil Nadu / Gujarat / UP / Karnataka | −5.0% / −4.9% / −3.1% / −2.5% | | | | |

How much a plan can save depends on spare melt capacity (melt-capacity utilisation = daily melt kWh / (melt kW x shift hours)). The same unit with other furnace sizes:

| Furnace kW per t | Contract demand | Utilisation | Energy cost / t, existing shifts | Energy cost / t, shift moved |
|---|---|---|---|---|
| 400 | 1,000 kVA | 70% | −2.1% | −3.7% |
| 500 | 1,200 kVA | 56% | −0.2% | −1.6% |
| 600 | 1,450 kVA | 47% | −0.2% | −1.7% |
| 700 (this unit) | 1,650 kVA | 40% | −3.6% | −5.2% |
| 850 | 1,950 kVA | 33% | −4.1% | −5.7% |
| 1,000 | 2,300 kVA | 28% | −4.5% | −6.1% |
| 1,200 | 2,700 kVA | 23% | −4.9% | −6.4% |

At 500 kW per tonne the contract demand, less its headroom, leaves no room to run both crucibles at full power together (`docs/PRODUCT.md` 7.3).

Every plan in `data/results.json` is proven optimal (`proven_optimal`, `mip_gap`). The hourly CO₂ column is upside only and not unique: plans that tie on cost and kWh can differ in it.

**Simulated, on five synthetic units** built from published cluster studies; no real foundry's data. Savings are Galai's plan, re-planned on each upset, against the usual day over the same 1,000 disturbed days per unit (slow heats, power cuts, furnace trips, moulding-line stops).

| Unit (synthetic) | Tariff | Benefit | Whole bill, per month | Energy lines, per day | Retrofit package: kWh/t | Package payback |
|---|---|---|---|---|---|---|
| Kolhapur medium unit, 2 x 1 t on a shared supply | `msedcl/ht-ia/2026-04-01` | good | −3.1% | −3.0% | −11.1% | 2.9 yr |
| Kolhapur small unit, one 500 kg furnace | `msedcl/ht-ia/2026-04-01` | good | −2.3% | −3.0% | −10.4% | 3.9 yr |
| Rajkot unit, 3 x 500 kg on one shared supply | `gerc/htp-i/2026-04-01` | good | −2.9% | −3.4% | −10.4% | 7.7 yr |
| Belagavi unit, 2 x 500 kg on a changeover supply | `kerc/ht-2a/2026-04-01` | moderate | −0.9% | −1.1% | −10.8% | 3.8 yr |
| Agra unit, 2 x 1 t on a shared supply, night and morning shifts | `uppcl/hv-2/2026-07-02` | moderate | −1.1% | −1.2% | −10.7% | 3.8 yr |

kWh per tonne under the plan stays within 0.63% of the usual day on every unit: scheduling moves rupees, not kWh. The retrofit package clears ADEETIE's 10% energy test on 5 of 5 units.

Kolhapur-Sangli cluster, scaled bottom-up (250 to 400 units, both ends of the published induction share): Rs 5.9 to 23.2 crore a year on the energy lines, and 8.6 to 33.3 MW out of the evening peak.

Rooftop solar on the model foundry (MSEDCL, 288 kWp, the best size that fits the roof, no export): the panels save Rs 30.8 lakh a year, planning heats around them Rs 13.3 lakh more; payback 4.0 years.

Simulated pilot, 30 days as usual then 30 with Galai on each unit, 10 runs each (headline fixed before the run: Rs per tonne, whole bill, prompts followed on 60% of days):

| Unit (synthetic) | Rs per tonne | 95% interval | Clear of zero |
|---|---|---|---|
| Agra unit | −0.9% | −1.4% to −0.6% | yes |
| Belagavi unit | −6.1% | −6.4% to −5.4% | yes |
| Kolhapur medium unit | −2.5% | −2.9% to −2.1% | yes |
| Kolhapur small unit | −6.2% | −6.8% to −5.5% | yes |
| Rajkot unit | −4.9% | −5.2% to −4.3% | yes |

The pilot measures something different from the fleet table. It compares a month with Galai against the month before it, and its headline includes the prompts drawn from the site meter and heat log (Level 1). With plans and re-plans alone (Level 0, no meter) Rs per tonne changes −0.4% (Agra unit) to −4.3% (Rajkot unit). The fleet table compares the plan with the usual day on the same disturbed days. Why the figures differ: `docs/PRODUCT.md` 7.10.

Where each number comes from:

- Benefit: `data/fleet.json` `units.<unit>.benefit.level`; the rule is `benefit_rule` there: good = whole bill >= 2% a month and energy lines >= 2% a day; moderate = whole bill >= 0.5% a month, or energy lines >= 1.5% a day with the whole bill not worse; low = otherwise (thresholds ASSUMPTION).
- Whole bill and energy lines: `units.<unit>.benefit.bill_saving_pct` and `.energy_saving_pct` (the guard reading, `headline_guard`; the no-guard reading is in `disturbed_days.no_guard`).
- kWh per tonne: `data/fleet.json` `units.<unit>.disturbed_days.<headline_guard>.policies.replan.kwh_t_saving_pct.mean`.
- Retrofit package (IGBT furnace, lid, VFD compressed air): `data/views.json` `units.<unit>.audit.package.kwh_t_cut_pct`, `.payback_yr` and `.passes_adeetie_energy_test`.
- Cluster: `data/views.json` `cluster.rs_cr_yr` and `cluster.evening_peak_mw` (low and high), `cluster.scale` for the unit count and its sources.
- Rooftop solar: `data/results.json` `solar.msedcl.rows[]` at `recommended_kwp.btm_zero_export` (`attribution_lakh`, `invest.payback_yr`); the model foundry on MSEDCL, PVGIS yield.
- Pilot: `data/pilot.json` through `galai.api.pilot_api.summary` (`units.<unit>.headline`); Level 0 is `units.<unit>.by_guard_wait.<guard>.level0_plan_and_replan.rs_t.pct`.

<!-- numbers:end -->

The scheduler shifts melting out of the dearest hours and keeps billed demand down; the cut in energy per tonne comes from the retrofit package. No live unit has been measured: every figure comes from the model, built on published sources, with every assumption named and the ones that matter swept (`sim/src/galai/params.py`, `docs/PRODUCT.md` 7).

What is checked against real documents: the bill engine reproduces every MSEDCL supply line of three public HT bills to the paisa (the Dec 2025 sample totals Rs 3,54,798.96), and the bill reader reads those PDFs into the same lines (`sim/tests/test_tariff.py`, `sim/tests/test_bill.py`, `sim/tests/test_bills_public.py`). Open-access charges on such a bill are reproduced only in part: wheeling and operating charges match; the transmission rate is taken as printed (its source was not found); duty on open-access energy is not reproduced. The bill screen says which, line by line (`test_open_access_part_says_what_it_reproduces`).

## Run the live system locally

With Docker:

```bash
docker compose -f deploy/compose.yaml up --build
```

Open http://localhost:7860 and sign in as `auditor@demo` (all five units) or `owner@demo` (Kolhapur medium), password `galai-demo`. The container runs the web app, the API (Swagger at `/api/docs`) and the scripted meter rig ("Simulated meter · EM6400NG register map · Modbus TCP").

Without Docker (Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 24; the bill reader needs `pdftotext`, `sudo apt install poppler-utils`):

```bash
cd web && npm ci && VITE_API_URL=/api npm run build && cd ..
cd sim && uv sync && uv run galai-site      # http://localhost:7860, the same as the container
```

More (development servers, settings, latency on a small machine): [deploy/README.md](deploy/README.md).

## Regenerate the numbers

```bash
cd sim
uv run galai simulate     # data/results.json: the archetype's scenarios, sweeps and sensitivity; every plan proven optimal
uv run galai fleet        # data/fleet.json: five synthetic units, a year of bills each, calibration, 1,000 disturbed days per unit
uv run galai views        # data/views.json: owner cards, audits, the cluster view
uv run galai heats-validate   # data/heats_validation.json: per-heat analytics against the simulator's hidden causes
uv run galai pilot        # data/pilot.json: the simulated pilot, 30 days as usual and 30 with Galai per unit, 10 runs each (about 1 h 15 min; run it last)
uv run galai demo-data    # web/public/demo: the static demo's precomputed files
uv run python ../docs/readme_numbers.py --write    # the results block above, from the data files
```

`results.json`, `fleet.json`, `views.json`, `pilot.json` and the demo files come out the same to the byte on every run (wall-clock times go to separate files), so a diff shows exactly what a change moved. The heavy steps use at most min(6, half the cores) worker processes; `GALAI_WORKERS=N` changes that, never the results.

## Tests

```bash
cd sim && uv run pytest     # 520 tests
cd web && npm test          # 139 tests, and 5 more against the live API
cd web && npm run e2e       # 105 checks: the demo story on the live system and on the static build
cd sim && uv run galai rig --check   # the meter rig headless: gateway reads against the meter, faults re-planned
```

The Python tests cover the bill reconciling to the paisa and its PDF read back into the same lines, every shop-floor rule on every plan and baseline, every planning mode, calibration recovering known settings from synthetic bills, the shop simulator matching the evaluator on a calm day, meter CSVs round-tripping to the same bills, the API end to end on the public bill PDF, and the gateway reading the simulated meter over Modbus to the watt-hour. The end-to-end run drives the demo story in English and Hindi, at 360 and 1280 px, checks that a small phone (360 x 640) shows the answer first in English, Hindi and Marathi and that the printed pages drop the menus and open every folded box, and fails on any console error or a page wider than the screen.

## Repository

| Path | What it is |
|---|---|
| `sim/` | The model (Python, uv): tariff library, foundry profiles, the scheduler (PuLP + HiGHS), the evaluator every number comes from, calibration, the shop simulator, the API (FastAPI) and the meter rig |
| `web/` | The web app (React, Vite, TypeScript): supervisor, owner, auditor and onboarding screens, the static demo |
| `data/` | Generated model outputs (`results.json`, `fleet.json`, `views.json`, `pilot.json`); never edited by hand. `results_v1_reference.json` keeps the first-draft numbers, and `sim/tests/test_v1_fixture.py` reproduces them |
| `deploy/` | The container and the hosting notes |
| `docs/` | The spec, the architecture diagram, sample heat plans and a sample pre-DPR |
| `galai_designer_pack/` | Deck brief, source notes and the parameter sheet |

## Sources

Every parameter carries its source (document and page) or an ASSUMPTION label, and the assumptions that matter are swept. The main ones: MERC Case 75 of 2025 and MSEDCL's public HT bill (tariff and bill lines), the GERC, UPERC, TNERC and KERC tariff orders (`sim/src/galai/tariffs/`, with page references in each file), BEE/PwC Foundry Sector Energy Mapping (2021), SAMEEEKSHA/TERI cluster profiles and unit case studies for Kolhapur, Rajkot, Belgaum (Belagavi) and Agra, the UNIDO/BEE Coimbatore technology compendium, MSEDCL D5 reliability reports and the CEA CO₂ Baseline Database (v22). Full list: `sim/src/galai/params.py` (`SOURCES`), `sim/src/galai/fleet.py` (`SOURCES`) and `docs/PRODUCT.md`.

# Methodology

How Galai's model turns an induction foundry's electricity bill into a heat plan, and how every number Galai shows is computed. It is written for a reviewer who wants to check the model step by step: each step names the code that does it. The tests behind each claim, with commands and results, are in [VALIDATION.md](VALIDATION.md); the full design notes are in [PRODUCT.md](PRODUCT.md).

## In two minutes

1. **A bill in, checked.** A bill PDF is read from its text layer; a photo or a scan is read by Superlinked SIE. Either way the bill engine rebuilds every printed line from the tariff order, and the bill is used only if it matches to the paisa (sections 2 and 3).
2. **A model of the shop.** Calibration fits the unit's melt energy, base load and usual heat pattern to its bills, each with a range (sections 3 and 4).
3. **A plan for tomorrow.** A mixed-integer program places each heat in a 15-minute slot under the shop floor's rules, keeps slack for heats that run long, spends no more energy holding metal and re-heating cold furnaces than the usual day, and is never returned worse than the shop's usual day or a simple rule-keeping plan (section 5).
4. **The day as it happens.** After a trip, a power cut, a moulding stop or a change the supervisor says or types, the rest of the day is re-planned from now. The public demo solves these live on a hosted server (section 5).
5. **One source for every number.** One evaluator prices every plan with the tariff's own bill rules; no figure shown comes from the solver's objective (section 6).
6. **Tested on bad days and on later bills.** 1,000 disturbed days per unit, a simulated pilot judged by a rule fixed before it ran, and savings measured from later bills with an interval (sections 7 and 12).
7. **What it is not.** Synthetic units and a simulated meter; the limits are in [section 14](#14-what-the-model-cannot-show).

## Read this first

- Every unit is synthetic and every result is a simulation. The limits are stated once, in [section 14](#14-what-the-model-cannot-show); the other documents link there.
- Figures inside a `numbers` block are written from the data files by `docs/readme_numbers.py`, and `--check` fails if any is out of date. Every other figure names the data file and key it was read from, and comes from the data files at the current commit unless the text names an earlier run. Commit hashes quoted from before the repository went public are mapped to public ones in [COMMIT_MAP.md](COMMIT_MAP.md). Where each data file last changed, and the full run on the final code that regenerated every data and demo file identical to the committed one, are in [VALIDATION.md](VALIDATION.md).

## Contents

[1. A bill goes in, a priced plan comes out](#1-a-bill-goes-in-a-priced-plan-comes-out) · [2. Every kWh is priced the way the bill prices it](#2-every-kwh-is-priced-the-way-the-bill-prices-it) · [3. Bills are checked to the paisa, then fit the shop model](#3-bills-are-checked-to-the-paisa-then-fit-the-shop-model) · [4. Every shop setting has a source or an ASSUMPTION label](#4-every-shop-setting-has-a-source-or-an-assumption-label) · [5. The planner keeps every shop-floor rule and never does worse than the usual day](#5-the-planner-keeps-every-shop-floor-rule-and-never-does-worse-than-the-usual-day) · [6. One evaluator prices every number shown](#6-one-evaluator-prices-every-number-shown) · [7. The saving holds on bad days and in a simulated pilot](#7-the-saving-holds-on-bad-days-and-in-a-simulated-pilot) · [8. Contract demand and power factor are priced by re-billing the same months](#8-contract-demand-and-power-factor-are-priced-by-re-billing-the-same-months) · [9. Cluster figures are ranges, scaled from two units](#9-cluster-figures-are-ranges-scaled-from-two-units) · [10. Value to the grid uses MERC's published prices and claims no peak cut](#10-value-to-the-grid-uses-mercs-published-prices-and-claims-no-peak-cut) · [11. Solar is credited to the roof, not to Galai](#11-solar-is-credited-to-the-roof-not-to-galai) · [12. Savings are measured from later bills, with an interval](#12-savings-are-measured-from-later-bills-with-an-interval) · [13. Measured heats correct the model](#13-measured-heats-correct-the-model) · [14. What the model cannot show](#14-what-the-model-cannot-show) · [15. Source documents](#15-source-documents)

## 1. A bill goes in, a priced plan comes out

<!-- numbers:pipeline (docs/readme_numbers.py writes this block; do not edit by hand) -->

<picture>
<source media="(max-width: 700px)" srcset="img/pipeline.phone.png">
<img alt="The model's pipeline, in two rows. 1. Bill to model: The shop's settings, each with a range. Bill (PDF, photo or manual entry), then Bill reader (one bill record), then Calibration (the shop model (ShopProfile)). The bill engine rebuilds each bill from the tariff library (orders, page cited) and checks the reader's record. 2. Plan and price: Heats placed, then priced. MILP planner (15-minute slots), then Evaluator (the single source), then Every number shown (rupees, kWh, CO₂). The shop simulator's disturbed days feed both the planner and the evaluator, to judge how plans and re-plans hold up." src="img/pipeline.png" width="100%">
</picture>

<!-- /numbers:pipeline -->

1. **Tariff library and bill engine** (`sim/src/galai/tariff.py`, `sim/src/galai/tariffs/`): the tariff orders as data, with a source and page on every value.
2. **Bill reader** (`bill.py`; photos and scans in `bill_reader.py` and `sie.py`): the MSEDCL HT bill PDF, a photo or scan, or manual entry, into one bill record.
3. **Calibration** (`calibrate.py`): from one or more bills and the monthly tonnage, the unit's melt energy, base load and usual heat pattern, each with a range.
4. **Shop model** (`profile.py`, `shop.py`): furnaces, supplies, grades, shifts, moulding line, contract demand.
5. **Planner** (`milp.py`, `planning.py`): a mixed-integer program that places each heat in 15-minute slots.
6. **Evaluator** (`evaluate.py`): the single source of every rupee, kWh and tonne of CO2 the product shows.
7. **Shop simulator** (`simulator.py`): disturbed days, to judge how plans and re-plans hold up.

## 2. Every kWh is priced the way the bill prices it

Each tariff is a JSON file per DISCOM, category and effective date: energy charge and its unit (kVAh or kWh), wheeling, demand charge (flat or telescopic), time-of-day bands per season, billing-demand rule (floor % of contract demand, ratchet, zones excluded), FAC, duty, tax on sale and the load-factor incentive. Every value carries its source document and page in `provenance`; values not read from a primary source are labelled ASSUMPTION there.

<details><summary>The seven tariff files and their sources</summary>

| Tariff file | Used for | Main source |
|---|---|---|
| `msedcl/ht-ia/2026-04-01` | Kolhapur units (in force now) | MERC Case 75 of 2025, 25 Mar 2026, p.100; MYT order Case 217 of 2024 (ToD, billing demand, LF incentive) |
| `msedcl/ht-ia/2025-07-01` | the public bill test | the same orders, and MSEDCL's public Dec 2025 HT-IA bill |
| `msedcl/ht-ia/2024-04-01` | the pre-April-2025 ToD check | MTR order Case 226 of 2022 |
| `gerc/htp-i/2026-04-01` | Rajkot | GERC tariff schedule from 1 Apr 2026 |
| `kerc/ht-2a/2026-04-01` | Belagavi (HESCOM) | KERC order annexure |
| `uppcl/hv-2/2026-07-02` | Agra | UPERC order (Agra city's Torrent franchise rate: ASSUMPTION) |
| `tnerc/ht-ia/2025-07-01` | Coimbatore | TNERC revision of 1 Jul 2025 |

</details>

Two functions price the same energy two ways, and a test checks they agree to the paisa:

- `tariff.bill(...)`: a month's bill line by line, as the DISCOM prints it.
- `tariff.kwh_price(...)`: rupees per kWh drawn in each 15-minute slot, every per-unit line and its duty included, for the planner and the day evaluator.

Billing demand is computed by the order's rule: for MSEDCL, the highest maximum demand outside zone A, 75% of the highest billing demand of the previous 11 months (capped at the contract demand), and 75% of the contract demand. Duty for Tamil Nadu (5%), Gujarat (15%) and Uttar Pradesh (7.5%) is ASSUMPTION; FPPAS surcharges for GERC and UPPCL change monthly and are not modelled.

## 3. Bills are checked to the paisa, then fit the shop model

**Bill reader.** `pdftotext -layout` plus word positions for the zone maximum-demand bar chart. The public Dec 2025 sample is a scan with an OCR text layer, so some figures print cut short; each is recovered from a second printed figure (zone C and D units from their ToD charges, zones A and B from their printed shares). The parsed record is then rebuilt by the bill engine and compared line by line with the printed bill. Manual entry produces the same record.

**Bill photos and scans (Superlinked SIE)** (`bill_reader.py`, `sie.py`, `api/scan_api.py`; PRODUCT.md 7.14). The one paid service in the build, optional: the demo and the tests replay recorded calls with no key.

<details><summary>How a photo or a scan is read, and what it gave on the sample bills</summary>

- **Path.** A PDF with a text layer goes to the reader above and costs nothing. A photo or an image-only PDF is rendered at 150 dpi (first 3 pages); each page goes to SIE's OCR model (LightOnOCR-3-4B), and the pages' text to one extraction call (Gemma 4 31B) with a fixed schema and the instruction to copy each figure as printed, never compute. The answer becomes the same bill record.
- **Verdict.** `bill.reconcile` rebuilds the bill from the figures read. It is accepted only if every printed line matches to the paisa; otherwise it is flagged with the lines that differ and the fields behind them, or the fields it could not read. A flagged bill is kept but never used by calibration or the savings check.
- **One repair, shown.** OCR can print "4,692" as "4.692". A zone's units are multiplied by 1,000 only when the bill's own total then adds up; the screen says so, and the bill must still reconcile.
- **Second look.** The ToD units print as a pie chart that OCR leaves as a picture. When zone units are unread, that page goes once to the extraction model's image input, which fills only the unread zones; if it cannot, the owner types the four figures from the chart and the bill is reconciled again.
- **Cost guard.** Every call is logged with its time and credits, and spending stops at a set limit (`SIE_STOP_USD`).
- **Inputs.** Only MSEDCL's public sample bills: three PDFs, the same bills as page images, a phone photo simulated from the public PDF by a script (tilt, shadow, blur, JPEG; consumer number and name blanked), and a deliberate mistake: pages from two different bills.

<!-- numbers:bill-reader (docs/readme_numbers.py writes this block; do not edit by hand) -->

On 4 bills read through SIE (12 pages, 17 calls, replayed from the recording in `sim/tests/fixtures/sie/`; `data/bill_reader.json`):

- **Good bills**: 3 of 3 accepted to the paisa (1 after the one repair, a thousands comma read as a point; 1 after the second look at the ToD chart).
- **The deliberate mistake** (pages from two different bills): 1 of 1 flagged, with the lines that differ named; its energy charge prints Rs 40,717.88 and rebuilds to Rs 1,83,330.28.
- **PDFs with a text layer**: 3 of 3 accepted with no SIE call.
- **Time and cost**: a median 41 s a bill (OCR 18.8 s a page, extraction 11.2 s) and USD 0.014 a bill (USD 0.0037 a page), as the gateway recorded them.

<!-- /numbers:bill-reader -->

</details>

**Calibration.** Known from the bill: kVAh and kWh per ToD zone, power factor, zone maximum demand. Known from the owner: tonnage, operating days, furnaces, shift times. Unknown: melt energy per tonne, base load, standby load outside the shifts, and how heats are spread over the day today. Each zone's energy is linear in these unknowns (base load in that zone's shift hours, standby in its other hours, furnace energy per tonne in each clock block), so the fit is linear algebra and small LPs (HiGHS):

1. The bills fix how well any setting can fit them. Settings within 1.5% of every bill's kWh and 3% of every zone's kWh, allowing each month's reported tonnage to be off by up to 5%, are "consistent" (thresholds: ASSUMPTION).
2. The point estimate is least squares on the zones with the cluster archetype as a prior (ASSUMPTION), kept inside the consistent set.
3. Every reported value has a range: its minimum and maximum over the consistent settings. Confidence is high if melt energy per good tonne is known to ±5%, medium to ±15%, low otherwise (bands ASSUMPTION).

Bounds come from the published ranges: melt 550 to 700 kWh per liquid tonne, casting yield 0.55 to 0.75. Monthly bills identify only melt kWh per good tonne (melt per liquid tonne divided by yield); the split uses the owner's yield. Our synthetic units all come out "low" confidence, because a 5% tonnage tolerance leaves a wide range: we report that rather than hide it.

## 4. Every shop setting has a source or an ASSUMPTION label

A unit is a `ShopProfile`: furnaces (capacity, rated kW, thyristor or IGBT, lid), supplies (a changeover feeds one crucible at a time; a shared supply caps total kW), metal grades (kWh per tonne, extra superheat time, whether metal may wait), shifts (they may wrap past midnight or be split), the moulding line (pace, mould wait, floor space), base load, power factor and contract demand. Onboarding fills it from the owner's answers; any answer left out takes the archetype's value, and the profile records where every value came from.

The archetype is a medium Kolhapur grey-iron unit. Its sheet is `params.ARCHETYPE`, with the source of every value inline:

<details><summary>The archetype's parameter sheet, value by value</summary>

| Parameter | Value | Source or label |
|---|---|---|
| Good castings | 2,880 t/yr (240 t/month), 300 days | SAMEEEKSHA Kolhapur cluster profile p.5, p.7 (medium band); days ASSUMPTION |
| Casting yield | 0.65 (swept 0.55 to 0.75) | SAMEEEKSHA Kolhapur case K5 p.2: ~3,040 t liquid for 1,976 t castings |
| Melt energy | 600 kWh per liquid tonne (swept 550 to 700) | BEE/PwC Foundry Sector Energy Mapping 2021 p.36, p.92; UNIDO/BEE/DESL Coimbatore compendium p.19-20 |
| Base load | 230 kWh per good tonne | DERIVED: keeps total SEC near 1,150, inside 1,000 to 1,200 (SAMEEEKSHA p.19) |
| Furnaces | 2 x 1 t at 700 kW (0.7 MW/t; swept 0.4 to 1.0) | BEE/PwC p.92; SAMEEEKSHA cases K1, K3 |
| Supply | one shared 1,400 kW supply | SAMEEEKSHA K5 (one supply feeding three crucibles at once) |
| Contract demand | 1,650 kVA | DERIVED: (supply kW + base kW) / PF, rounded up |
| Contract-demand headroom | plans keep the load below the contract demand less 2.6% | ASSUMPTION, swept 0 to 4%: the billed PF two standard deviations below the planned 0.95 (2.1%) plus a class 0.5S meter (0.5%, IEC 62053-22) (`params.CD_HEADROOM_PCT`) |
| Power factor | 0.95 (swept 0.85) | ASSUMPTION; 12-pulse case 0.955, BEE/PwC p.107 |
| Moulding shifts | 07:00 to 23:00 | ASSUMPTION (not found) |
| Mould wait | at most 1 h (swept 0.25 to 3 h) | ASSUMPTION; green sand dries within 30 min (Pandit et al. 2025, p.5-6) |
| Moulding pace | up to 1.2 x its uniform rate | ASSUMPTION (not found); hand moulding in every Kolhapur case study |
| Cold start | +20% energy and draw time after 2 h idle | TERI 2014 (cold cycle at most 120% of normal); 2 h ASSUMPTION (not found), swept 2 to 3 h (section 7) |
| Holding | with a lid, 4.5% of rated kW (31.5 kW); without one, plus the open bath's radiation, 56.5 kW at 1 t, so 88.0 kW; at most 30 min | lidded share ASSUMPTION, scaled from ~14 kW/t at 17.5 t (Inductotherm, IFC 2013 p.8); open bath DERIVED (Stefan-Boltzmann at 1,450 C over a bath 0.6 m across, emissivity 0.4 swept 0.3 to 0.5: all ASSUMPTION), cross-checked against a 15 t furnace's lid-open loss (OTTO JUNKER, Foundry-Planet, 2024); no fleet furnace has a lid (`params.open_bath_kw`; `results.json` `shop.hold_kw` 88.0) |
| Grid CO2 | 0.675 tCO2/MWh | CEA CO2 Baseline Database v22.0 (Aug 2026), FY2025-26 weighted average, User Guide Table S p.6. Figures made with v21 (FY2024-25, 0.710) are about 5% higher |

</details>

Four more synthetic units (Kolhapur small, Rajkot, Belagavi, Agra) are sized from TERI/SAMEEEKSHA cluster profiles; their shifts, supply layouts and standby loads are ASSUMPTION. Citations are in `fleet.SOURCES`.

**Melt-capacity utilisation** = daily melt kWh / (melt kW x shift hours): the share of what the furnaces could melt in the shift that the day's tonnage needs. The rest is the room a plan has to move heats. The archetype runs at 40% (`results.json` `msedcl[B2].melt_utilisation_pct`).

## 5. The planner keeps every shop-floor rule and never does worse than the usual day

**Decision.** Which furnace starts a heat of which grade in which 15-minute slot, and how long its metal waits before the tap.

**Constraints**, the shop floor's, not the optimiser's:

- each grade's tonnes are melted (throughput is kept);
- a changeover supply feeds one crucible at a time; a shared supply caps total kW; the load stays below the contract demand less its headroom (kVA in the headroom band costs half a lost heat across the band, a weight that is an ASSUMPTION, so a heat always comes first; the contract demand itself is a hard limit);
- a furnace holds one heat at a time (lining re-heat, draw, wait, tap and recharge);
- every heat melts and taps inside a shift;
- every tap needs moulds finished by then; the moulding line runs at most its maximum pace; a finished mould waits at most the mould wait; the floor holds a limited number of moulds;
- metal may wait only as long as its grade allows (SG iron pours at once);
- a heat on a furnace idle 2 h or more is cold: its lining is re-heated first;
- metal held in a furnace draws its holding power (88.0 kW on the archetype's open baths), priced by the planner, the evaluator and the simulator alike.

<details><summary>Rules for plans that must survive the day, and the floor that keeps the slack</summary>

**Rules for plans that must survive the day** (`planning.py`, PRODUCT.md 7.3, rows 3c and 3d):

- **Slack.** A planned heat keeps its furnace for the extra slots a heat at the 90th percentile of the heat-time spread takes, and in the last hour of the shift the demand charge counts each heat as if it started that much later, so the day's last heats keep apart. Not applied where one crucible draws at a time.
- **The usual day's pace.** A plan made ahead (standing or day plan, never a re-plan) must have started, by each hour of the shift, at least as many heats as the usual day had (k = 0; each heat behind costs a tenth of a lost heat, an ASSUMPTION). Chosen on 400 paired development days per unit against a rule fixed before: no more heats lost than the usual day on any unit, then the highest whole-bill saving; k = 0 passed, and so did k = 0 with one slot of end-of-day slack, within 0.1 point (1.80% against 1.81% whole bill), so the simpler k = 0 was kept; k = 1, slack alone and k = 1 with slack failed on Agra. These development-run figures are recorded in PRODUCT.md 7.3, not in a data file.
- **Never worse than what the shop already does.** Every plan is compared on the day's own objective with the usual day (for a re-plan, the current plan's remainder) and a greedy rule-keeping plan; if the solver's plan is worse, the better of the two is returned, labelled. The greedy plan keeps the same slack as the solver, so it wins only where it is truly better; a greedy plan without slack is kept only when it melts more heats (`kept_rule_plan_more_heats`), so slack never costs a heat.
- **Moulds made before now.** A re-plan counts the moulds already waiting (the supervisor's figure, or the last plan's moulding pace less what was poured) and credits only the moulds that keep a heat still melting able to tap; the rest count as finished at `now` (ASSUMPTION: their real age is unknown). Before this, a re-plan with nothing changed could price the day below the plan it replaced; now none does (tested every 15 minutes across the demo day).
- **Overtime.** A re-plan that would drop a heat or lift the month's billed demand is solved again with its last heats allowed to tap up to 1 h after the shift (ASSUMPTION; crew overtime pay not priced), and the one losing fewer heats is kept.

**The floor keeps the slack** (`milp.greedy`, `planning._floor_margin`; PRODUCT.md 7.3, row X6). Before this rule, the greedy plan could beat the solver's proven plan on rupees only by packing heats closer than the slack allows. The floor counts across the fleet, the pilot and the static demo were measured when the data was regenerated and are recorded in PRODUCT.md 7.3, not in a data file.

<!-- numbers:floor-slack (docs/readme_numbers.py writes this block; do not edit by hand) -->

On Kolhapur medium's demo re-plan (now 09:45, furnace B down 13:00 to 14:00), recorded from the hosted solver and replayed by the static demo (`web/src/fixtures/live/kolhapur_medium.replan.json`): the solver's plan stands, proven optimal (gap 0), Rs 1,51,680.00 for the day, 15 heats, none short.

<!-- /numbers:floor-slack -->

</details>

**The energy guard** (`evaluate.energy_cap_kwh`, `milp.solve`, `planning._solve_core`; PRODUCT.md row X13). On by default. Moving heats to cheaper hours can leave metal waiting in the furnace for its tap, and waiting metal draws holding power. The energy guard caps what a plan spends on holding and on cold starts (a cold lining's re-heat plus the flat top-up), counted as the evaluator counts them, at what the usual day spends for the same heats in the same window. In the MILP it is one linear row.

- **Why this cap.** For the same heats, melt and base kWh do not depend on when the heats run: a schedule moves only holding and cold-start kWh. The usual day melts as moulds come, so its metal never waits, and each furnace starts cold once, at its first heat after the night (a furnace idle 2 h or more is cold). No plan on the same furnaces can spend less, so scheduling cannot bring kWh per tonne below the usual day; with the energy guard it does not rise above it either.
- **When a day cannot keep it.** A re-plan after a furnace has been down long enough to cool must start it cold again. The cap is then raised one cold start at a time, at most two, and then dropped. The energy guard never costs a heat: a capped plan that melts fewer heats gives way to the tightest cap that melts as many as a plan without it. The greedy floor must keep the cap too. Every plan carries `solver.energy_guard`: the cap, the plan's own kWh, whether it held, and the cold starts over it.
- **Cost only.** `inputs.energy_guard: false` plans on rupees alone, as before the energy guard, and `solver.energy_guard` is then null. Scenario `I1p` keeps that plan for comparison.

<!-- numbers:energy-guard (docs/readme_numbers.py writes this block; do not edit by hand) -->

On the model foundry (`results.json` `msedcl`), the cap is the usual day's 240 kWh: two cold starts, one per furnace, and no holding (`B2.kwh_cold_start`, `.kwh_holding`). With the energy guard, the plan on existing shifts (`I1`) cuts energy charges per tonne by 3.2%, 0.4 points less than the same plan on cost alone (`I1p`), which spends 66 kWh a day holding metal for cheaper hours; with the shift moved an hour earlier (`I2`), by 4.9%. What this does to kWh per tonne is in section 14.

On the fleet (`fleet.json`): 9 of 9 standing plans keep the cap (`units.<unit>.standing_plans.<month>.solver.energy_guard.held`). On the re-planned disturbed days (headline reading), the share of re-plans over the cap, with the cold starts over it a day in brackets: Kolhapur medium 16.4% (0.10), Kolhapur small 4.0% (0.02), Rajkot shared 8.8% (0.07), Belagavi changeover 17.4% (0.09), Agra night 15.1% (0.08) (`disturbed_days.<headline_guard>.policies.replan.energy_guard_over_share_pct`, `.energy_guard_cold_over_per_day`).

<!-- /numbers:energy-guard -->

**Objective.** The day's bill lines in rupees (energy, ToD, wheeling, FAC, tax, duty), plus the demand charge whenever the plan can move the billed demand. In planning modes that know the month, only the rise in the month's billed demand above what it already is counts. An alternative objective minimises CO2.

**Solver.** PuLP builds the model; HiGHS solves it on one thread. Optimality is read from the solver's own status: PuLP labels a time-limit stop "Optimal", so we never trust that label. Every plan carries `proven_optimal` and the MIP gap. The data files hold only proven plans (scenarios) or plans solved to a fixed node limit (disturbed days), so they do not depend on machine load. The live API answers within 2.8 s for the whole call, under a 3-second target (`api/routes.py` `LIVE_BUDGET_S`); the solver gets what is left after the call's own work, and the plan shows whether it is proven, with its gap.

**The hosted solver** (`sim/src/galai/live.py`, `deploy/modal_app.py`). The public demo is a static site, so its "Plan it live" and "Something changed" buttons call the same `planning.plan_day` and `replan` on Modal, for the demo's five units, from the demo's own files, under the same 2.8 s budget. There is no database or login; every request is checked before any solve (a known unit, times inside its day, a furnace it has, at most three changes, a small body) and rate limited. The screen shows the solver's own time and whether the plan is proven. While a stopped container starts it says the solver is waking, and with no answer in 20 s it shows the precomputed plan, labelled. A backup route runs the same planner in the browser (Pyodide with highs-js); it is a tested spike, not wired into the app.

<details><summary>The hosted solver's measured times</summary>

<!-- numbers:live-solver (docs/readme_numbers.py writes this block; do not edit by hand) -->

Measured on 22 Dec 2026 by `deploy/live_latency.py` from a laptop in India on a home connection, against the hosted solver (Modal, us-east, running code aead9ff): 5 cold starts, 10 warm plans and 30 warm re-plans (the demo's scripted faults at their scripted times), 0 errors (`data/live_latency.json`).

- **Wait seen by the client**, median (p90): cold start and plan 4.6 s (5.3 s), warm plan 1.9 s (2.6 s), warm re-plan 1.2 s (2.7 s).
- **Time inside the server** (the 2.8 s budget for the whole call), median: cold 1.0 s, warm plan 0.9 s, warm re-plan 0.2 s. The rest of the wait is the network and, on a cold start, the container starting.
- **Proven optimal**: 4 of 5 cold plans, 8 of 10 warm plans and 27 of 30 warm re-plans; the rest are the best plan found inside the budget, labelled so on screen. At the precomputed demo's cost: 8 of 10 warm plans and 30 of 30 warm re-plans.

<!-- /numbers:live-solver -->

</details>

**Planning modes** (`planning.py`, plain dicts in and out): a day plan; a weekly standing plan per weekday pattern; a re-plan from "now" after a furnace trip, power cut, moulding-line stop or extra heats (heats already started are kept as they ran); "why this time" (moving each heat one slot earlier or later, priced by the evaluator or blocked by a named rule); and a maximum-demand alert before a late heat would lift the month's billed demand or the load would pass the headroom cap. Galai re-plans on events (a trip, a power cut, a moulding stop, a furnace down, the supervisor's "something changed"), not on drift: a heat running late starts when its furnace is free and its moulds will be ready by its tap, as on the floor.

**A change said or typed** (`web/src/views/supervisor/voice/parse.ts`). On "Something changed" the supervisor can say the change (Chrome's speech recognition in the screen's language) or type it. A fixed parser in the page, with no language model and no network of its own, reads Hindi, Marathi, English and Hinglish into one of the four changes and fills the form; it asks for any field it could not fill and refuses a sentence that is not one clear change. Nothing is sent until the supervisor presses the plan button, and only the parsed change reaches the solver.

<details><summary>The parser's result on its phrase table</summary>

<!-- numbers:voice (docs/readme_numbers.py writes this block; do not edit by hand) -->

On the phrase table written alongside the parser (`web/src/fixtures/voice/phrases.json`; `data/voice_parser.json`): 59 of 59 sentences read into the change meant, 10 of them by asking for the field the sentence leaves out, and 9 of 9 sentences that are not one clear change refused. By language, refusals included: English 24 of 24, Hinglish 16 of 16, Hindi 15 of 15, Marathi 13 of 13.

<!-- /numbers:voice -->

</details>

**Independent rule check.** `rules.violations` re-reads the shop-floor rules from scratch, apart from the MILP's rows. Every plan is checked before it is returned.

## 6. One evaluator prices every number shown

Every number shown to a user comes from `evaluate.py`, never from the solver's objective or a hard-coded value. Given a schedule, it builds the 15-minute load (base, draw, holding, cold re-heat), prices it with the tariff, computes billed demand by the order's rule, and reports:

- **Rs per tonne** in two labelled forms: energy lines (every per-unit bill line and duty, no demand charge) and whole bill (demand charge included).
- **kWh per good tonne**, whole site, split by cause (melt, base, cold start, holding).
- **tCO2 per good tonne** with the CEA flat factor (CEA v22, FY2025-26; the figure we claim; the factor, its version and source are recorded in `results.json` under `grid_co2`) and with an hourly grid profile (`results.json` uses one secondary shape, Ember via Down To Earth; section 10 re-prices the plans under three public hourly shapes as a sensitivity; never claimed: no official hourly or marginal factor is published).

Savings are always against the same unit's usual day, at the same tonnage.

**Baselines and the fairness rule.** B2 is the usual day (two shifts, heats spaced evenly as moulds come). B1 is the night-heavy pattern that suited the old tariff. Both obey every shop-floor rule the planner obeys, checked by `rules.violations`. R1, "melt back to back when the cheap hours open", ignores the moulding line by design and is labelled as such.

## 7. The saving holds on bad days and in a simulated pilot

A plan that works only on a calm day is not worth much on a foundry floor. The simulator runs each synthetic unit for 1,000 operating days. Each day's disturbances are drawn once, and three policies meet the same ones: `usual` (the usual day, run as a supervisor runs it today), `plan` (Galai's standing plan) and `replan` (the plan, re-planned at each event).

<details><summary>The disturbances and their sources</summary>

| Disturbance | Value | Source or label |
|---|---|---|
| Heat time | x U(0.85, 1.3), energy moving 0.27 x the time change | DERIVED from BEE/PwC p.137 (50 to 70 min with 652 to 723 kWh/t) |
| Feeder outages | 0.5 to 2.1 a month, 10 to 60 min | MSEDCL D5 reliability reports; borrowed for other states (ASSUMPTION) |
| Forced reline | every 100 to 350 heats, rest of the day | vendor ranges; downtime not found (ASSUMPTION) |
| Furnace trips | 0.1 per furnace-day, 15 to 60 min | ASSUMPTION (not found) |
| Moulding-line stops | 0.2 a day, 15 to 60 min | ASSUMPTION (not found) |
| After a moulding stop, with no re-plan | one of two rules, stated below this table; the other is run beside it | ASSUMPTION (not found) |
| Late heats | may tap up to 1 h after the shift | ASSUMPTION, every policy |
| Moulding line and supply on the floor | every policy keeps the planner's line (pace, up to 1.2 x to catch up, mould wait, floor space; stopped in a moulding stop or a power cut) and the supply (a changeover feeds one crucible at a time): a heat starts when its moulds will be ready by its tap and holds its metal if they are not | values: section 4 (ASSUMPTION); the floor knows each heat's tap time as it will run (ASSUMPTION) |

</details>

<!-- numbers:mould-stop (docs/readme_numbers.py writes this block; do not edit by hand) -->

**After a moulding stop, with no re-plan** (ASSUMPTION, not found; `simulator.Disturbances.usual_on_mould_stop`). The usual day and the plan run as written follow one rule here: no heat is moved by a rule; each goes when the floor's moulding line will have its moulds, so the floor pours from the moulds already waiting and then catches up no faster than the line makes them (`catch_up`). The other rule: every heat due to pour at or after the stop's start pours later by the stop's length (`push_all`). Re-plans use neither: Galai re-plans the rest of the day at the stop. Under `push_all`, re-planned against the usual day on the fleet's disturbed days (headline reading, `fleet.json` `units.<unit>.mould_stop_sweep`), energy charges per tonne fall 1.0 to 3.0% and the whole bill 0.0 to 2.4% a month, against 0.9 to 2.8% and 0.4 to 2.3% under `catch_up` (energy lines, then whole bill: Kolhapur medium 2.2% and 2.1% against 2.0% and 1.8%; Kolhapur small 2.8% and 2.1% against 2.5% and 1.9%; Rajkot shared 3.0% and 2.4% against 2.8% and 2.3%; Belagavi changeover 1.0% and 0.8% against 1.0% and 0.8%; Agra night 1.0% and 0.0% against 0.9% and 0.4%). Re-planning still loses fewer heats than the usual day on every unit.

<!-- /numbers:mould-stop -->

<!-- numbers:cold-gap (docs/readme_numbers.py writes this block; do not edit by hand) -->

**Cold-start gap** (ASSUMPTION, not found): a furnace idle 2 h or more restarts cold, with the cold-start energy and draw time of section 4. Swept at 2, 2.5 and 3 h. On the model foundry Galai's saving on existing shifts is 3.2%, 3.2% and 3.2% of energy charges per tonne at 2, 2.5 and 3 h (`results.json` `sensitivity`), and the night pattern shops built for the old tariff costs 4.2%, 3.0% and 3.0% more than the two-shift day. On the fleet's re-planned disturbed days (headline reading, `fleet.json` `units.<unit>.cold_gap_sweep`), at 2, 2.5 and 3 h, energy charges per tonne fall: Kolhapur medium 2.0%, 2.0% and 2.1%; Kolhapur small 2.5%, 2.5% and 2.5%; Rajkot shared 2.8%, 2.7% and 2.7%; Belagavi changeover 1.0%, 0.9% and 0.8%; Agra night 0.9%, 0.9% and 1.0%. The whole bill: Kolhapur medium 1.8%, 2.0% and 2.0%; Kolhapur small 1.9%, 1.9% and 1.9%; Rajkot shared 2.3%, 2.2% and 2.1%; Belagavi changeover 0.8%, 0.7% and 0.7%; Agra night 0.4%, 0.3% and 0.2%. The mean kWh per tonne moves by less than 0.4% at every gap.

<!-- /numbers:cold-gap -->

Whether a supervisor lets a late heat start beside the other crucible (lifting the month's billed demand) or waits is not sourced, and it moves the bill. Both readings are run. The headline is `guard` (the late heat waits, which Galai's demand alert makes possible); `no_guard` is reported beside it. Months are billed through `tariff.bill()`.

**Simulated pilot** (`pilot.py`, `pilot_day.py`, `data/pilot.json`, PRODUCT.md 7.10). A pilot as a foundry would run it, on the synthetic fleet: 30 operating days observed, then 30 with Galai, per unit, on a minute-level shop with hidden operating habits and the same disturbances in every arm.

<details><summary>The pilot's design, its results and the defect it found</summary>

Level 0 is the plan with re-plans on events, no meter; Level 1 adds the site meter and the heat log, whose per-heat analytics raise prompts that the floor follows with a set probability (ASSUMPTION, swept 40, 60 and 80%).

Each figure is a ratio of sums over (seed, day) rows with a 95% bootstrap interval (2,000 resamples); prompts and planning are split by a switchback, as a real pilot could split them. The headline was fixed before the run: Level 1, mid effects, 60% follow-through, guard 60 min, Rs/t.

A first run (seeds 201-204) found two faults in the pilot's own floor; after the fixes it runs again on fresh seeds 211-220 under the same rule.

<!-- numbers:pilot-results (docs/readme_numbers.py writes this block; do not edit by hand) -->

Results of the re-run (`data/pilot.json`, `design.code` fb01cc3; seeds 211-220, 300 observed and as many Galai days per unit). Change of the Galai period against the observed period, 95% interval in brackets; Level 1 at the headline setting; Level 0 and the plan run as written with a 60-min demand guard. The registered column is the same seeds on the code as registered (5a9adff, kept under `registered_run`, recorded there under its earlier private hash, see [COMMIT_MAP.md](COMMIT_MAP.md)): the difference between the two Rs/t columns is what the later code changes moved, among them the fast-heat fix below and the floor's slack (section 5).

| Unit | Rs/t, Level 1 (headline) | Rs/t, registered run | Heats tapped, Level 1 (observed) |
| --- | --- | --- | --- |
| Kolhapur medium | -2.08% [-2.53, -1.58] | -2.51% [-2.94, -2.10] | 4,479 (4,456) |
| Kolhapur small | -5.80% [-6.52, -5.04] | -6.18% [-6.81, -5.55] | 2,394 (2,369) |
| Rajkot shared | -3.56% [-4.06, -3.12] | -4.91% [-5.19, -4.31] | 4,793 (4,760) |
| Belagavi changeover | -3.12% [-3.48, -2.81] | -6.09% [-6.37, -5.40] | 4,794 (4,786) |
| Agra night | -0.68% [-1.07, -0.31] | -0.95% [-1.35, -0.62] | 4,730 (4,744) |

| Unit | kWh/t, Level 1 | tCO2/t, Level 1 |
| --- | --- | --- |
| Kolhapur medium | -0.62% [-1.01, -0.24] | -0.62% [-1.00, -0.23] |
| Kolhapur small | -2.18% [-2.67, -1.72] | -2.18% [-2.68, -1.72] |
| Rajkot shared | -2.46% [-2.88, -2.07] | -2.46% [-2.87, -2.07] |
| Belagavi changeover | -2.12% [-2.47, -1.75] | -2.12% [-2.48, -1.79] |
| Agra night | -0.17% [-0.60, +0.24] | -0.17% [-0.58, +0.25] |

| Unit | Rs/t, Level 0 | Rs/t, plan as written |
| --- | --- | --- |
| Kolhapur medium | -1.14% [-1.60, -0.62] | -1.32% [-1.78, -0.86] |
| Kolhapur small | -2.33% [-3.03, -1.70] | -2.39% [-3.06, -1.73] |
| Rajkot shared | -3.12% [-3.50, -2.70] | -2.66% [-3.07, -2.18] |
| Belagavi changeover | -0.76% [-1.12, -0.35] | -0.69% [-1.05, -0.31] |
| Agra night | -0.27% [-0.70, +0.14] | -0.45% [-0.85, -0.03] |

- At the headline setting Rs/t falls on every unit and every interval excludes zero. kWh/t and tCO2/t fall 0.6 to 2.5% on Kolhapur medium, Kolhapur small, Rajkot shared and Belagavi changeover; on Agra night the change is inside the noise.
- Level 0 (plans and live re-plans, no meter) lowers Rs/t on every unit, Agra night's interval reaching zero. Its kWh/t falls only on Rajkot shared (-2.02%): moving heats in time cuts the bill, and the energy saving comes from the prompts.
- Against the plan as written, live re-planning (Level 0) bills less on Rajkot shared, more on Kolhapur medium and Agra night, and the same within 0.1 point on Kolhapur small and Belagavi changeover. Both keep the same moulding line and supply on the floor. Where re-planning bills more, it is mainly because a re-plan places the rest of the day in 15-minute slots with a slot's margin between heats on a furnace ([section 5](METHODOLOGY.md#5-the-planner-keeps-every-shop-floor-rule-and-never-does-worse-than-the-usual-day)), while the plan as written starts each late heat as soon as its furnace and its moulds allow.
- Heats tapped: Level 1 taps more heats than the observed period on Kolhapur medium, Kolhapur small, Rajkot shared and Belagavi changeover and no more on Agra night (4,730 against 4,744). Level 0 taps more heats than the observed period on Kolhapur medium, Kolhapur small and Rajkot shared and no more on Belagavi changeover (4,782 against 4,786) and Agra night (4,722 against 4,744). The plan run as written taps no fewer on any unit.
- Re-plans: 0.35 (Kolhapur small) to 0.51 (Rajkot shared) a day; every one gave a plan (none refused by the rules check, none failed), and 92.1% (Rajkot shared) to 100.0% (Kolhapur small) were proven within the node limit.
- Switchback against the simulator's own split, prompts' part of the kWh/t change at the headline: Kolhapur medium -11.4 [-18.7, -4.1] against -8.7; Kolhapur small -24.9 [-34.5, -15.3] against -27.2; Rajkot shared -7.4 [-14.3, -0.8] against -6.0; Belagavi changeover -28.9 [-35.1, -23.0] against -30.0; on Agra night the interval reaches zero.
- In the registered run some re-plans gave no plan and the old plan was kept: Kolhapur small 17.1% at Level 0 and 14.3% at Level 1; Belagavi changeover 2.1% at Level 0 and 1.4% at Level 1. The defect behind them is described below; on this run none is refused.

<!-- /numbers:pilot-results -->

**Defect found by the re-run, and its fix.** The tap log gives each started heat's start, and the re-plan rebuilt every logged heat at its kind's nominal length, so a heat a few minutes under its nominal time, followed at once by the next heat on the same furnace, overlapped it, and the rules check refused the scheduler's own plan as `furnace_busy`.

`planning.replan` now takes such a heat to have finished by the next logged start on its furnace (`planning._finished_by_next`): its draw keeps its first slots and the tail's kWh are dropped. No rule is relaxed: two logged starts in one slot on one furnace are a logging error and still fail `furnace_busy`.

Tests: `test_pilot.py::test_a_fast_heat_on_one_furnace_does_not_reject_the_next_re_plan`; in `test_planning.py`, `test_a_tap_log_after_a_fast_heat_on_one_furnace_still_re_plans`, `test_a_started_heat_is_clipped_to_the_next_logged_start_and_two_starts_in_a_slot_still_clash` and `test_an_unclipped_heat_serializes_as_before_and_a_clipped_one_round_trips`.

With the fix no re-plan is refused on any unit; the table's registered column shows what the later code moved. The same fix applies to a tap log typed into the live API.

</details>

## 8. Contract demand and power factor are priced by re-billing the same months

Both rows re-bill the unit's own months with `tariff.bill`, so the difference between the options comes from the bill engine alone. Neither cuts a kWh, so neither counts toward the retrofit package or ADEETIE's 10% energy test.

**Contract demand** (`contract.recommend`, PRODUCT.md 7.11). Every candidate contract demand, in 10 kVA steps (ASSUMPTION), re-bills each month: billing demand with the floor on contract demand and the ratchet, demand charge, excess-demand charge, load-factor incentive and duty. A candidate is allowed only if every month's recorded maximum demand stays below it less the 2.6% headroom, because a demand above contract demand is penal on all five tariffs.

The cheapest allowed year is recommended; on a tie, the current one.

Each tariff file carries the terms for a change (fee, lock-in, when it takes effect, the lowest HT contract demand, the revision rule after overruns), each with its source; section 15 lists them.

<details><summary>The fleet's contract-demand rows</summary>

On the fleet's year before Galai (`views.json` `units.<unit>.audit.contract_demand`): Kolhapur medium 1,650 to 1,710 kVA (highest MD 1,663 kVA; the year's bills Rs 15,930 less, the overrun charge gone; 2 overruns in FY2025-26, one short of the 3 that force a revision); Agra 1,650 to 1,730 kVA (highest MD 1,676 kVA; Rs 10,188 less); Belagavi 700 to 710 kVA (highest MD 682 kVA, above its 681.8 kVA cap; no cost on these bills); Rajkot 1,050 to 1,000 kVA (highest MD 967 kVA; Rs 1,21,550 less, from the lower 85% floor); Kolhapur small keeps its 450 kVA. Not modelled: how plans would use the extra room; refundable security deposits.

</details>

**Power factor** (`apfc.row`, PRODUCT.md 7.13). The fleet already runs APFC at about 0.95, so the row is the capacitor kVAr added to raise each month's own PF to 0.99 (ASSUMPTION, swept 0.97 to 0.99; SIDBI foundry guide 2009, UNIDO Faridabad compendium 2022). Added kVAr = peak kW x (tan(acos PF) - tan(acos 0.99)) (BEE Guide Book 3 ch. 1), priced at Rs 1,691 to 1,948 per kVAr (LT APFC panels, Delhi Jal Board SoR (E&M) 2022 ch. 14; an HT panel's price was not found).

<details><summary>How the row is billed, and the fleet's rows</summary>

On kVAh-billed tariffs (MSEDCL HT, UPPCL HV-2) billed units fall by PF / 0.99; on kWh-billed tariffs the units stay and the tariff's PF clause applies; on all five the month's kVA falls by the same ratio, down to the contract-demand floor. Flagged when it pays back within 3 years (ASSUMPTION).

On the fleet (its power factors are synthetic, section 14): Kolhapur medium Rs 22.0 lakh a year for Rs 5.6 lakh (307 kVAr), Agra 13.8 for 5.3, Kolhapur small 5.8 for 1.5, Rajkot 1.6 for 3.1, Belagavi 1.2 for 2.2 (`views.json` `units.<unit>.audit.apfc.saving_lakh_yr`, `.capex_lakh`, `.added_kvar`).

</details>

## 9. Cluster figures are ranges, scaled from two units

The Kolhapur-Sangli figures in `data/views.json` scale per-tonne savings from the two Kolhapur units by bottom-up ranges: 250 to 400 units, 0.6 to 0.8 million tonnes of castings a year, and an induction share of 25% to 70% (two sources disagree: BEE/PwC p.27 and SAMEEEKSHA p.8; both ends are carried). The low end takes the fewest tonnes, the least induction and the less favourable unit; the high end the opposite. Older cluster totals (1,185 GWh, Rs 870 crore, c.2012) are not used: they are internally inconsistent.

<!-- numbers:cluster (docs/readme_numbers.py writes this block; do not edit by hand) -->

Result: Rs 4.0 to 19.6 crore a year off energy charges (disturbed days, re-planned) and 5.8 to 33.3 MW out of the evening peak (`views.json` `cluster.rs_cr_yr`, `cluster.evening_peak_mw`). At the flat CO2 factor the range runs from 118 t a year less to 450 t a year less (`cluster.tco2_yr_flat`).

<!-- /numbers:cluster -->

## 10. Value to the grid uses MERC's published prices and claims no peak cut

For MSEDCL units, `grid.unit_value` prices the energy a plan moves between hours at what that energy is worth to the distribution company, and `grid.cluster_value` scales it to Kolhapur-Sangli as in section 9 (`cluster.grid` in `data/views.json`). Other tariffs have no sourced price set and return nothing. Full notes: [PRODUCT.md 7.12](PRODUCT.md#712-value-to-the-grid-p13).

<details><summary>Method, prices and assumptions</summary>

- **Method.** For each price band: the usual day's kWh minus the plan's kWh, times the band's price; summed, per good tonne, then times induction tonnage.
- **Basis: a typical working day.** `fleet.json` keeps no per-hour load for the disturbed days, so the per-band kWh come from each unit's standing plan against its usual day, the same basis as the cluster's evening-peak MW. The data carries a check, `cluster.grid.basis_check`: per unit, the disturbed days' re-planned energy-line saving per tonne as a share of the typical day's. The typical day overstates the move by about that share; the figure is not scaled down by it.
- **Prices: two published sets, shown as two labelled ranges, never merged.** The headline uses the exchange rates MERC allowed in MSEDCL's power purchase cost: Rs 5.50/kWh in the evening peak, 4.50 in other hours (MERC Case 217 of 2024 p.398 para 5.9.44). Beside it, as a sensitivity, the exchange clearing price by time of day from MERC's own analysis: Rs 3.71/kWh 00:00-06:00, 2.84 09:00-17:00, 6.36 17:00-24:00 (Case 217 p.563 para 7.13.56; Case 75 of 2025 p.75 para 18.9).
- **ASSUMPTION:** the exchange price stands in for MSEDCL's marginal purchase cost. MSEDCL publishes none by hour, and exchange buying is 0.97% of its approved FY2026-27 purchase (Case 217 p.405 Table 259).
- **ASSUMPTION:** the exchange set has no price for 06:00-09:00; that band is swept between the set's lowest and highest price.
- **ASSUMPTION:** the allowed evening rate covers 17:00-24:00, MERC's peak hours (Case 217 p.561 para 7.13.50).
- **At the meter.** No gross-up for network losses.
- **Reserve window.** Load moved out of 18:30-20:15, the blocks where MSLDC reports upward reserve margins low or negligible (MSLDC annual report 2025, PDF p.105-106, p.113), is reported as average MW. No sourced figure for the cluster's connected or evening load exists (the 2012 cluster energy figure, SAMEEEKSHA Kolhapur p.19, is internally inconsistent), so the MW is scaled per tonne and not capped by a capacity source; the data gives its share of the usual day's own load in that window instead.

</details>

<!-- numbers:grid-value (docs/readme_numbers.py writes this block; do not edit by hand) -->

**Result** (`views.json` `cluster.grid`): at MERC's allowed rates, the headline, Rs 1.2 to 7.0 crore a year (`rs_cr_yr_by_price_set.allowed`); at exchange prices, the sensitivity, Rs 4.3 to 31.8 crore (`.mcp`); 12,109 to 70,000 MWh a year moved out of 17:00-24:00 (`evening_mwh_yr`); in 18:30-20:15, from 7.4 MW more to 116.7 MW less than the usual day draws then (21% more to 71% less) (`reserve_window_mw`). Basis check (`basis_check`): the disturbed days keep 70% (Kolhapur medium) and 58% (Kolhapur small) of the typical day's saving per tonne.

<!-- /numbers:grid-value -->

- **Not claimed.** A cut in Maharashtra's peak demand: the 2025 state peak, 30,307 MW, came at 15:45, in solar hours, where plans add load (MSLDC annual report PDF p.151). Credit toward MSEDCL's demand flexibility obligation, which is measured at the state peak (MERC DF and DSM Regulations 2024, p.45 Reg. 4(c)). A net gain to MSEDCL: its time-of-day rates pay the foundry for the same move. CO2 by time of day: shown only as the sensitivity below; CEA publishes annual factors only. The cluster view's hourly-mix CO2 tile is upside only and says it rests on a secondary hourly shape (Ember, via Down To Earth).

<!-- numbers:co2-hourly (docs/readme_numbers.py writes this block; do not edit by hand) -->

**CO2 by time of day: a sensitivity, not a claim** (`data/co2_hourly.json`, written by `galai co2-hourly`). The claim is CEA's flat factor; under it Galai's plan on existing shifts moves CO2 per tonne by 0%, since it adds no kWh. To see what timing alone does, the archetype's plans are re-priced by the evaluator, with no new solve, under three public hourly shapes. Each is an ASSUMPTION and each is rescaled so its demand-weighted mean is CEA's 0.675 t/MWh, so only when the load is drawn moves the figure (`sim/src/galai/co2_shapes.json`, built from the daily reports by `scripts/build_co2_shapes.py`; the raw files stay out of the repository, and the shape file names each one by URL and SHA-256):

- **A.** All-India, Grid-India, November 2026 weekdays (21 days): midday (12:00) at 0.73 of the mean, evening (19:00) at 1.06.
- **B.** Maharashtra, MSEDCL supply area, MSLDC, November 2026 weekdays (21 days): midday (12:00) at 0.77 of the mean, evening (19:00) at 1.07.
- **C.** Maharashtra, MSEDCL supply area, MSLDC, May 2026 weekdays (19 days): midday (12:00) at 0.81 of the mean, evening (19:00) at 1.09.

| Against the usual day | CEA flat (claimed) | A | B | C | Ember shape (results.json) |
|---|---|---|---|---|---|
| Naive rule (ignores the moulding line) | 0% | −8.4% | −6.9% | −5.8% | −7.1% |
| Galai, existing shifts | 0% | −2.7% | −2.2% | −1.9% | −1.9% |
| Galai, existing shifts, cost only | +0.6% | −2.6% | −1.9% | −1.4% | −1.7% |
| Galai, shift moved one hour earlier | 0% | −2.6% | −2.1% | −1.4% | −1.0% |
| Galai + retrofit package | −10.8% | −13.1% | −12.6% | −12.0% | −11.7% |

Timing alone, Galai on existing shifts: −1.9% to −2.7% across the three shapes (`change_pct.I1`); the Ember-based shape in `results.json`, −1.9%.

- **Average, not marginal.** These are average intensities by hour. No official hourly or marginal factor is published for India; a marginal factor could be flatter or steeper.
- **Not a peak benefit.** Maharashtra's 2025 demand peak, 30,307 MW, came at 15:45 on 24 Apr 2025, in solar hours (MSLDC annual report PDF p.151). Load moved into midday lowers average-mix CO2 but adds load near the state's peak.
- **Solar seen by the load despatch centre.** MSLDC's solar column counts solar reporting to it; rooftop solar shows only as lower demand, which likely makes B and C shallower than the true mix.
- **One month's weekdays each.** Each shape is one month; the year is not swept month by month.

Hourly data: Grid-India (NLDC) Daily PSP Reports and MSLDC (Maharashtra SLDC, MSETCL) Daily System Reports; fuel factors: CEA CO2 Baseline Database v22.0.

<!-- /numbers:co2-hourly -->

## 11. Solar is credited to the roof, not to Galai

`solar.py`, `ShopProfile.solar`, `results.json` `solar`; PRODUCT.md 7.8.

<details><summary>PV profiles, settlement, sizing and attribution</summary>

- **PV profiles.** PVGIS 5.3 (PVGIS-ERA5, hourly, 2005-2023), c-Si, 1 kWp, 14% system loss, 10 degree tilt facing south (our settings, ASSUMPTION); the request URL is stored in each `data/pv/<site>.json`. Each PVGIS hour is a UTC hour's average, so it fills four IST quarter hours exactly. Per month, a mean day (what every number is priced on) and a p10 day, the mean day's shape scaled to the 10th percentile of daily energy (what plans are made on, so no heat waits for sun that may not come; ASSUMPTION: a cloudy day keeps the clear day's shape).
- **Physics and settlement**, per 15-minute slot: import = max(load - PV, 0), self-consumed = min(load, PV), the surplus curtailed under zero export or exported under net metering. MSEDCL net metering settles each month's export against import by ToD zone (MERC Grid-Interactive Rooftop RE Regulations 2019, Reg 11.4(d), p.13; Case 75 of 2025 para 18.21-18.22, p.79), credit left at the year end is paid at the Generic Tariff, Rs 2.82/kWh (Reg 11.4(c), p.12; MERC Case 1/SM/2026, Generic RE Tariff FY2026-27, p.7), and the model values a month's leftover credit at that rate (ASSUMPTION: carry-forward to later months not modelled), and the grid support charge of Rs 1.42/kWh applies on all generation now that the state's rooftop capacity has passed 5,000 MW (Case 75 para 21.7-21.14, p.83-84). Zero-export systems pay neither. Demand is set by grid import; CO2 is grid import times the CEA factor (solar used on site counts as zero-emission, BEE CCTS para 17(i)). kWh per tonne is reported two ways: grid kWh/t (the bill, CO2) and total kWh/t (Challenge 4's SEC, which PV does not change).
- **Sizing.** The roof caps the size: 10 m2 per kWp (MNRE rooftop solar Phase-II guidelines, 20 Aug 2019, para 1.2, p.1; swept 12) over a usable roof of 1.0 m2 per tonne a year of good castings (ASSUMPTION, swept 0.5 to 1.75: no source gives foundry roof area per tonne). Capex Rs 40,000/kWp (ASSUMPTION, swept 32,000 to 48,000), O&M Rs 600/kWp a year (MERC RE Tariff Regulations 2019 Reg 67), 25 years, degradation 0.8% a year (ASSUMPTION, swept 0.5 to 2.0), discount rate 10% (ASSUMPTION, swept 8 to 12%).
- **Attribution.** So that nobody credits Galai with the sun, five cases run on the same plant for a year of twelve proven monthly plans, over a 25-year panel life (MERC RE Tariff Regulations 2019, Reg 6.1(d)): the usual day without and with PV, Galai's plan without PV, Galai's no-PV plan with PV, and Galai's plan made with PV. Rooftop PV alone is its own retrofit row; Galai's increment on top is reported apart and split into its usual scheduling and melting into its own solar.

</details>

<!-- numbers:solar-split (docs/readme_numbers.py writes this block; do not edit by hand) -->

**Result** (Kolhapur archetype, MSEDCL; `results.json` `solar.msedcl.rows[]`). The roof holds 288 kWp. Rooftop PV alone, zero export: Rs 30.8 lakh a year, payback 3.96 years, NPV Rs 132.6 lakh; grid kWh/t 1,076 and tCO2/t 0.726 against the usual day's 1,192.5 and 0.805. Net metering: Rs 31.5 lakh a year after Rs 5.9 lakh of grid support charge, payback 3.87 years. Galai on top: Rs 11.9 lakh of scheduling and Rs 0.0 lakh of melting into the sun (`attribution_lakh.galai_melts_into_sun`). Every plan behind these figures is proven (`plans_proven`).

At 500 kWp the same split is Rs 12.5 lakh and Rs 0.0 lakh. The reason: up to 500 kWp the plan made with PV is the plan made without it (the same import and the same curtailed energy: `pv_aware` equals `pv_blind`). Under MSEDCL the solar hours (zone C) are already the cheapest, so the plan made without PV already melts there, and no heat can be moved to use more of the sun at a gain. Melting into the sun starts to count only past that size: Rs 0.25 lakh at 750 kWp, Rs 0.54 lakh at 1,000 kWp, Rs 1.26 lakh at 1,500 kWp (zero export).

<!-- /numbers:solar-split -->

## 12. Savings are measured from later bills, with an interval

`mv.py`, `GET /units/{id}/mv`; checked in `tests/test_mv.py`. Whole-facility measurement from the utility bills, in the manner of IPMVP Option C (EVO, IPMVP Core Concepts 2016), with the savings uncertainty of ASHRAE Guideline 14-2014 as restated in public by LBNL.

<details><summary>The method: baseline model, uncertainty and acceptance criteria</summary>

- **Baseline period:** the unit's pre-Galai bills. Each is repriced at the reporting month's tariff and printed rates with `tariff.bill`, so a tariff change is a routine adjustment, not a saving.
- **Baseline model:** least squares with no intercept, y = a x operating days + b x good tonnes + c x calendar days (standby runs on days off too), fitted for kWh, for billed units (kVAh on a kVAh tariff), for the repriced energy lines in rupees, and per ToD zone for the zone shares. The demand side is the baseline months' median counted maximum demand put through the reporting month's billing-demand rule, so one month's spike is not spread over the year. Fit statistics: R2, CV(RMSE) and NMBE (n - p degrees of freedom) and lag-1 autocorrelation.
- **Reporting months:** the model at the month's tonnage and days is what the unit would have used and paid without Galai; the bill is what it did. Avoided = baseline - actual, per month and in total, split into the ToD shift, the demand charge and the rest.
- **Uncertainty:** dS = 1.26 t(1 - alpha/2, n - p) (E_post / (m E_pre_mean)) sqrt(MSE (n/n') (1 + 2/n') m), with n' corrected for autocorrelation (Touzani, Granderson, Jump and Rebello, LBNL, eq. 9 and 13; the 1.26 factor from Reddy and Claridge 2000), at 90% confidence (LBNL M&V 2.0 guidance: 80 to 90%).
- **Acceptance criteria, stated on the report** (not enforced): at least 12 baseline and 9 reporting months, and savings above about 10 to 15% of monthly use for Option C (US DOE FEMP M&V Guidelines 5.0, 2024, section 4.4, p.24-26); CV(RMSE) under 25%, NMBE within 0.5%, fractional savings uncertainty up to 25% good and 25 to 50% possibly acceptable (LBNL M&V 2.0 acceptance criteria, 2019); uncertainty below 50% of the savings at 68% confidence (Guideline 14).

</details>

- **Invoice on the lower bound.** The shared-savings invoice (20% of avoided cost, the Phase 1 business model; ASSUMPTION for any real contract) is billed on the lower bound of the interval by default, not on the point estimate. The lower bound can still sit above the true saving; how often, over simulated years, is in the report below.
- **Why it differs from the owner card.** The card's headline is the plan alone (re-planned on events) against the usual day run with the demand guard, the mean over the fleet's 1,000 disturbed days (`data/views.json`, `units.<unit>.owner.benefit.bill_saving_pct`). The M&V baseline is the pre-Galai bills, the usual day with no guard, so it also credits the demand alert; and it is one 12-month measurement with its own interval, not the plan's expected value. Both say which comparison they make.

<details><summary>The report on the five units</summary>

<!-- numbers:mv-results (docs/readme_numbers.py writes this block; do not edit by hand) -->

Report against the owner card, % of the bill: Kolhapur medium 7.93% against 1.75%, Kolhapur small 2.48% against 1.85%, Rajkot 3.78% against 2.29%, Agra 3.42% against 0.36%, Belagavi 0.63% against 0.77%. The report reads above the card on four units and below it on one.

Twelve reporting months, Apr 2026 to Mar 2027, against the baseline Apr 2025 to Mar 2026, re-planned with each unit's headline demand guard (`web/public/demo/units/<unit>.mv.json`, written by `demo_data.mv_file`). The true saving is known here because the bills are simulated: it is the same months, days and disturbances run the usual way and billed alike (`truth`). L = lakh.

| Unit | Avoided, % of baseline bill (point estimate) | Avoided Rs (90% interval) | True saving |
| --- | --- | --- | --- |
| Kolhapur medium | 7.93% | 40.8 L (37.2 to 44.5) | 35.2 L |
| Kolhapur small | 2.48% | 3.3 L (2.2 to 4.4) | 3.8 L |
| Rajkot shared | 3.78% | 4.5 L (3.7 to 5.3) | 4.6 L |
| Belagavi changeover | 0.63% | 1.0 L (0.6 to 1.4) | 1.2 L |
| Agra night | 3.42% | 11.7 L (-13.4 to 36.8) | 11.6 L |

| Unit | Invoice, 20% of the lower bound | Uncertainty at 90% (FSU) |
| --- | --- | --- |
| Kolhapur medium | Rs 7,43,375 | 8.9% |
| Kolhapur small | Rs 43,679 | 33.4% |
| Rajkot shared | Rs 74,898 | 17.3% |
| Belagavi changeover | Rs 11,402 | 40.9% |
| Agra night | Rs 0 | 214.8% |

- The true saving lies inside the 90% interval on four of five units and outside it on Kolhapur medium (true Rs 35.2 L, interval 37.2 to 44.5 L); the point estimates are 1.2 to 22.8% from it (Kolhapur medium 15.9% above, Belagavi changeover 22.8% below).
- Avoided rupees in parts, from timing heats, from a lower monthly peak (the baseline bills had no demand guard) and from volume and the rest, rounded so they add up to the total (`docs/readme_numbers.py` `split_parts`): Kolhapur medium 7.8, 31.7 and 1.3 L; Kolhapur small 3.6, -0.1 and -0.2 L; Rajkot shared 2.4, 0.0 and 2.1 L; Belagavi changeover 1.1, 0.0 and -0.1 L; Agra night 2.8, 9.0 and -0.1 L.
- Over simulated years (`data/mv_coverage.json`, written by `galai mv-coverage`: 100 years a unit, each the year before Galai and its reporting months run the usual way, so the true saving is zero): the 90% interval holds the true saving in 89.8% of 500 years, within two standard errors (1.3 points) of 90%; by unit Kolhapur medium 78%, Kolhapur small 95%, Rajkot shared 91%, Belagavi changeover 87%, Agra night 98%. The lower bound, which the invoice rests on, sits above the true saving in 5 of 100 years over the fleet and in 19 of 100 on Kolhapur medium.
- Kolhapur medium is the weak unit. Its demand charge turns on whether a month has a day when two furnaces overlap: 8.3% of its reporting months have none (peak below 90% of the baseline median). The demand part's spread comes from 12 baseline months that often hold no such month, so its interval is too narrow, and on a year with no saving its report reads Rs 1.52 lakh high at the median (the baseline takes the median month's peak). A shop's own bills would show the same.
- Agra's interval spans zero (its baseline CV(RMSE) is 3.35%, the fleet's highest, on a saving of 3.4%), so its invoice on the lower bound is Rs 0; on the point estimate it would be Rs 2,34,062.
- Every unit fails FEMP's savings-fraction check (savings below about 10 to 15% of use), and the report says so. CV(RMSE) is 0.32 to 3.35% and NMBE within 0.02% on every unit. Uncertainty at 90% is within LBNL's 25% "good" on Kolhapur medium and Rajkot shared, 25 to 50% "possibly acceptable" on Kolhapur small and Belagavi changeover, and above 50% on Agra night.

<!-- /numbers:mv-results -->

</details>

## 13. Measured heats correct the model

`heats.py` (per-heat analytics, PRODUCT.md 7.9) and `learn.py` (P9).

- **Per-heat analytics.** From a furnace or site meter (1 to 15-minute kW) and the heat log when there is one, each heat is cut into lining re-heat, melt and holding, compared with its nominal heat from the profile, and its excess kWh split by cause: cold start, holding beyond the plan, part power while charging, a loose charge, an open top, overshoot. The analytics reads the meter, the log and the profile only; a test fails if it imports the simulator's loss generator. Thresholds were set on development seeds and frozen before the holdout (VALIDATION 17).
- **Learning.** Per furnace and grade, a running estimate with its uncertainty of four quantities against the nominal heat: heat-time factor, melt-energy factor, holding minutes beyond the plan, and the cold re-heat factor. Each starts from a weak prior at the nominal value (ASSUMPTION: 2 pseudo-heats), each heat weighted by the analytics' quality grade, with exponential forgetting (half-life 300 heats, about 3 to 4 weeks; ASSUMPTION) so a reline or a new scrap supplier shows within weeks. Intervals are Student's t on the effective number of heats, or of days when that is wider. Melt time, melt energy and holding are learned only from meters of 5 minutes or finer (ASSUMPTION; 1 minute validated): a 15-minute series cannot place the phases, so they stay at the nominal value and the summary says so.
- **Feedback.** Once a key has 20 effective heats (`learn.MIN_HEATS`, ASSUMPTION), `learn.apply` scales the grade's kWh per tonne and the cold-start fraction in the profile (from the nominal profile each time, so it never compounds), and `learn.margins` gives the 90th-percentile heat time that sets the planner's slack (section 5).

## 14. What the model cannot show

- **No field data.** Every unit is synthetic. Calibration is tested by generating bills from known settings and recovering them, not on a real foundry's bills.
- **Simulated meter.** The demo meter is simulated: it serves Schneider's published EM6400NG register map over Modbus TCP. A real EM6400NG speaks Modbus RTU over RS485 only, so it would connect through an RS485 link: an EGX300-class gateway to Ethernet, or the gateway's own RTU path, which is tested over a virtual serial cable only. No physical meter has been read.
- **The moulding line is the main uncertainty.** How far a hand-moulding line can speed up or slow down, and how long a mould can wait, decide how much room a plan has. Both are ASSUMPTION and swept; at a 15-minute mould wait no plan keeps every rule.

<!-- numbers:scheduling-energy (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **Scheduling saves money and adds no energy.** On the archetype a plan uses no more kWh per tonne than the usual day: 0% with existing shifts and 0% with the shift moved (`results.json` `msedcl[I1|I2].kwh_t_vs_B2_pct`). The energy guard lets a plan hold metal or add a cold start only as far as the usual day does, so scheduling cannot raise energy per tonne; if keeping to it would cost a heat, the plan keeps the heat and reports how far over it went. Without the energy guard, on cost alone, the plan would cut energy charges per tonne by 3.6% with kWh per tonne +0.6% (`msedcl[I1p]`). Over the fleet's re-planned disturbed days the mean moves by less than 0.4% (`fleet.json` `units.<unit>.disturbed_days.guard.policies.replan.kwh_t_saving_pct.mean`). The energy cut comes from the retrofit package. Hourly CO2 is a sensitivity, never the claim: timing alone −1.9% to −2.7% across three public hourly shapes (section 10).

<!-- /numbers:scheduling-energy -->

- **Savings depend on spare melt capacity and the moulding line.** A unit with one crucible at a time, little slack or a near-rigid moulding line gains little; Galai says so up front (`benefit` in `data/fleet.json`). The rule, with its thresholds from the sweeps and what moves the saving most, is in [RESULTS: who Galai pays for](RESULTS.md#who-galai-pays-for).
- **Supervisor behaviour is modelled, not observed.** Late heats, the demand guard reading and re-plan timing are assumptions; both guard readings are reported.
- **The simulated floor's moulding line is the planner's.** Every arm keeps the same line as the plans (section 5): its pace, at most 1.2 x to catch up, the mould wait and the floor space, all ASSUMPTION. A heat starts once its moulds will be ready by its tap, the floor knowing the tap time as the heat will run. A real line that catches up faster than 1.2 x favours the usual day and the plan as written, which recover sooner after an upset; a slower one favours re-planning.
- **The demand alert prices starting at once without asking the moulding line.** At the assumed line pace (at most 1.2 x to catch up, ASSUMPTION) the line would itself hold the demo day's alerted heat until its moulds are ready; with the line swept at 1.6 x it could start at once, and the charge the alert says waiting avoids applies. The alert's figures are its own reading, not a start the floor would have made.
- **The savings interval's demand part rests on 12 baseline months.** Its spread comes from those months alone, so a unit whose monthly peak turns on a rare day (two furnaces overlapping) gets too narrow an interval when the baseline year happens to hold no such month; section 12 gives how often the interval holds the truth over simulated years, by unit. A longer history, for example a bootstrap over more years of bills, is the next step.
- **Tariff gaps.** Duty rates for three states, FPPAS for two, and Agra's franchise tariff are assumptions or not modelled, as listed in each tariff file.
- **The contract-demand headroom has a cost we count and a benefit we do not.** Plans keep 2.6% below the contract demand. That can cost money only where the contract demand sits within 2.6% of the full draw (in `results.json`'s furnace-size sweep, the 400 and 500 kW/t cases; at 500 kW/t it stops both crucibles running at full power together); staying under the contract demand when the power factor wanders is not priced. See [PRODUCT.md 7.3](PRODUCT.md#73-planning-and-disturbed-days-rows-3-and-5).
- **The pilot is simulated.** It runs on the synthetic fleet; its floor habits and how often a prompt is followed are assumptions, swept (section 7).
- **The power factors are synthetic.** They are drawn around an assumed 0.95, so the power-factor row shows the method, not a measured gain (section 8).
- **Cluster figures are ranges.** They scale two synthetic units by published cluster sizes whose sources disagree.
- **The bill reader is tested on few bills.** Four bills through SIE, all MSEDCL HT samples from public sources, plus one simulated photo; other DISCOMs' layouts and real phone photos are untested. SIE is a paid service (the build used free credits); a bill that does not rebuild to the paisa is flagged, never used.
- **The hosted solver's times are one measurement.** One client, one connection and one region, on one day; a cold start adds several seconds. A plan not proven inside the budget is labelled, and with no answer in 20 s the demo shows the precomputed plan.
- **Voice goes through the browser's speech service.** Chrome sends the audio to Google; only the parsed change reaches Galai. The parser is checked on a table written alongside it, not on recordings of supervisors.

## 15. Source documents

Links checked on 12 Nov 2026. Where the publisher's copy is gone or its domain has changed hands, the link is an Internet Archive copy of the same file. Where the publisher's site serves a broken or expiring certificate, an archive copy saved on 14 Nov 2026 follows the link; each is byte-identical to the copy the parameters were read from (same SHA-1).

<details><summary>The documents</summary>

- [MERC Case 75 of 2025 (tariff order, 25 Mar 2026)](https://www.mahadiscom.in/wp-content/uploads/2026/07/Tariff-Order_Case-No.-75-of-2025-dated-25th-March-2026.pdf)
- [MERC MYT order, Case 217 of 2024](https://www.mahadiscom.in/consumer/wp-content/uploads/2025/08/MSEDCL-MYT-Order_Case_no_217-of-2024.pdf)
- [MERC MTR order, Case 226 of 2022](https://merc.gov.in/wp-content/uploads/2023/04/Order-226-of2022.pdf)
- [MSEDCL public HT-IA bill, Dec 2025](https://www.mahadiscom.in/wp-content/uploads/2026/01/510_202512_normal.pdf)
- [MERC Demand Flexibility and DSM Regulations 2024 (Gazette, 19 Nov 2024)](https://merc.gov.in/wp-content/uploads/2024/11/DSM-Regulations-English-and-Marathi.pdf)
- [MSLDC Annual Operations and Performance Report 2025 (PDF page = printed page + 1)](https://mahasldc.in/assets/public-ui/files/Annual_Operations_and_Performance_Report_%E2%80%93_2025.pdf)
- [GERC tariff schedule from 1 Apr 2026](https://gercin.org/viewdocument/dGFyaWZmc2NoZWR1bGVfcGRmXzE3ODYwOTcyMjFfNzk2NA==) ([archive copy](https://web.archive.org/web/20261114051638/https://gercin.org/viewdocument/dGFyaWZmc2NoZWR1bGVfcGRmXzE3ODYwOTcyMjFfNzk2NA==))
- [KERC tariff order 2025, Annexure-2 (republished by HRECS)](https://hrecs.co.in/app/documents/TariffRates2026-27-28.pdf)
- [UPERC tariff order FY2026-27, Annexure-I (hosted by PVVNL)](https://pvvnl.org/uploads/pdf_file/1783407079.pdf)
- [TNERC Tariff Order No. 6 of 2025](https://tnerc.tn.gov.in/Orders/files/TO-Order%20No6300620252131.pdf)
- [SAMEEEKSHA, Kolhapur (Foundry) cluster profile](https://sameeeksha.org/brouchres/Cluster-Profile-Report-Kolhapur-(Foundry)-Cluster.pdf)
- [TERI 2012, Cluster Profile Report: Kolhapur Foundry Industry (SIDBI)](https://development.sidbi.in/files/posts/Cluster-Profile-Report---Kolhapur-(Foundry)-Cluster.pdf) ([archive copy](https://web.archive.org/web/20261114051542/https://development.sidbi.in/files/posts/Cluster-Profile-Report---Kolhapur-(Foundry)-Cluster.pdf))
- [SAMEEEKSHA, Kolhapur case study K5 (K1, K3, K8, K10 at the same path)](https://sameeeksha.org/pdf/CS_Foundry_Kolhapur-K5.pdf)
- [BEE/PwC, Foundry Sector Energy Mapping, 2021 (archive copy, 26 May 2025)](https://web.archive.org/web/20250526215017/http://beeindia.gov.in/sites/default/files/Foundry_Sector_Energy_Mapping_Report.pdf)
- [UNIDO/BEE/DESL, Coimbatore foundry technology compendium, 2020 (archive copy, 14 Oct 2024)](https://web.archive.org/web/20241014091600/https://www.industrialenergyaccelerator.org/wp-content/uploads/Technology-Compedium-Coimbatore-Foundry-Cluster_resized.pdf)
- [CEA CO2 Baseline Database v22.0, User Guide, Aug 2026 (FY2025-26; Table S, PDF p.6)](https://cea.nic.in/api/cdm-report-version/view-pdf/en/82)
- [US DOE FEMP, M&V Guidelines 5.0 (2024), section 4.4](https://www.energy.gov/sites/default/files/2024-10/mv_guide_5_0.pdf)
- [Touzani, Granderson, Jump, Rebello (LBNL), Evaluation of Methods to Assess the Uncertainty in Estimated Energy Savings](https://eta-publications.lbl.gov/sites/default/files/evaluation_of_methods_-_granderson.pdf)
- [LBNL, M&V 2.0 acceptance criteria and documentation guidance (2019)](https://bies.lbl.gov/sites/default/files/AcceptanceCriteriaAndDocumentation%202019%2006%2030.pdf)
- [MERC Grid-Interactive Rooftop RE Regulations 2019](https://merc.gov.in/wp-content/uploads/2022/07/Grid-Interactive-RRE-Regulations2019-English.pdf)
- [PVGIS 5.3 hourly series API (EU JRC); each site's request is stored in `data/pv/<site>.json`](https://re.jrc.ec.europa.eu/api/v5_3/seriescalc)
- [Inductotherm, Indian Foundry Congress 2013](https://foundryinfo-india.org/images/pdf/3B1.pdf)
- [Schneider EM6400 / PM2xxx register list v1040 (archive copy, 16 Apr 2021)](https://web.archive.org/web/20210416082256/https://download.schneider-electric.com/files?p_enDocType=Firmware&p_File_Name=Public_EM6400_PM2xxx+PMC+Register+List_v1040.xls&p_Doc_Ref=PM2100_PM2200_Register_List)

</details>

Contract-demand change terms (`contract_demand_change` in each tariff file; the key is the one the tariff file cites):

<details><summary>The documents</summary>

- [SC21: MERC Supply Code and Standards of Performance Regulations 2021 (MSEDCL copy)](https://www.mahadiscom.in/consumer/wp-content/uploads/2025/08/MERC-SOP-including-PQ-Reg-2021.pdf)
- [SC24: MERC Supply Code and SoP (First Amendment) Regulations 2024](https://merc.gov.in/wp-content/uploads/2024/07/SOP-1st-amendment-Regulation-2024.pdf)
- [PD21: MERC Practice Direction, Revision of Contract Demand in a Billing Cycle, 26 May 2021 (lapsed 31 Mar 2022; cited for when a change takes effect)](https://merc.gov.in/wp-content/uploads/2022/07/Practice_Direction-26.05.2021.pdf)
- [GSC: GERC Supply Code 2015, consolidated to Sep 2024](https://gercin.org/viewdocument/cmVndWxhdGlvbl9lbmdfMTc2NzY4OTgwMF8xNTc1)
- [GERC_SD: GERC (Security Deposit) Regulations 2005](https://gercin.org/viewdocument/cmVndWxhdGlvbl9lbmdfMTc2NzY5MjM5Nl85ODIz)
- [GERC_REC: GERC (Licensee's Power to Recover Expenditure) Regulations 2005](https://gercin.org/viewdocument/cmVndWxhdGlvbl9lbmdfMTc2NzY5MjgzMF85MzYw)
- [KERC_COS: KERC Conditions of Supply of Electricity, 2006, compiled 2013](https://kerc.karnataka.gov.in/storage/pdf-files/Regulations/ConditionsofSupplyofElectricitywithIandIIAmendments.pdf)
- [KERC_REC: KERC (Recovery of Expenditure for Supply of Electricity) Regulations 2004](https://kerc.karnataka.gov.in/uploads/media_to_upload1658992215.pdf)
- [TN_C15: TNERC Supply Code and Distribution Code, consolidated to 31 Mar 2015](https://tnerc.tn.gov.in/Regulation/files/Reg-160620220646Eng.pdf)
- [TN_MC22: TNERC Order No. 10 of 2022, non-tariff miscellaneous charges](https://tnerc.tn.gov.in/Circular/files/09092022-120920221137.pdf)
- [ESC: UP Electricity Supply Code 2005, PVVNL compilation to the 12th amendment](https://pvvnl.org/uploads/1757480085.pdf)
- [UPERC_CDB: UPERC Cost Data Book, 31 Dec 2025 (scanned)](https://www.uperc.org/App_File/CostDataBook-2025-PDF1231202551020PM.pdf)

</details>

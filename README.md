# Galai

**Galai turns an Indian induction foundry's electricity bill into tomorrow's heat plan, timed to the time-of-day tariff, so the same castings cost less to melt.**

**[Watch the demo video](https://youtu.be/N5JG1GZEt2I)** (3 min 41 s) · **[Open the live demo](https://nihal-pandey-2302.github.io/galai/)** (runs in the browser, no sign-in)

[![Tomorrow's plan on the supervisor's phone, and the live demand alert](docs/screenshots/readme_hero.png)](https://youtu.be/N5JG1GZEt2I)

<!-- numbers:top (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **3.6% lower energy charges per tonne** from the plan alone, on the shop's own shifts and with no new equipment: Rs 13.1 lakh a year on our model foundry.
- **10.4% less energy and CO₂ per tonne** once the plan runs with the retrofit package Galai ranks for the unit's auditor, clearing ADEETIE's 10% energy test.
- **Rs 3,54,798.96**: a real public MSEDCL HT bill rebuilt by our bill engine, line by line, to the paisa.
- **5 of 5 units** cut their cost per tonne in a simulated pilot, every 95% interval clear of zero.

The five foundry units Galai runs on are synthetic, built from published cluster audits, and the meter is simulated: it speaks real Modbus on Schneider's published EM6400NG register map, so a real meter connects by changing its address. The tariffs and the bill engine are real, and every result on this page is generated from the data files.

<!-- /numbers:top -->

## For the judges

<!-- numbers:rubric (docs/readme_numbers.py writes this block; do not edit by hand) -->

How each judging criterion is met, with the strongest evidence first. The full map, with every claim, deck slide, code path and test: [docs/RUBRIC.md](docs/RUBRIC.md).

| Criterion | The evidence | Read | Watch | Check |
|---|---|---|---|---|
| **Impact and measurability** (25) | The plan alone cuts energy charges per tonne by 3.6% on the model foundry, Rs 13.1 lakh a year, with no new equipment, against a usual day held to the same shop-floor rules. | [Results in detail](#results-in-detail) | [0:00](https://youtu.be/N5JG1GZEt2I?t=0) | `sim/tests/test_results.py::test_every_plan_in_results_obeys_the_shop_floor` |
| **Problem** (20) | The tariff flipped: the night pattern shops built for the old MSEDCL tariff cost Rs 12,281 a tonne against Rs 13,402 for a two-shift day; under FY2026-27 it costs Rs 13,361 against Rs 12,824, 4.2% dearer. | [The tariff moved](#the-tariff-moved) | [0:00](https://youtu.be/N5JG1GZEt2I?t=0) | `sim/tests/test_tariff.py::test_slot_prices_agree_with_the_bill` |
| **Architecture and design** (20) | Three layers, as Schneider's EcoStruxure names them: an energy meter on Schneider's published EM6400NG register list (78 registers, each checked against the list), a Modbus gateway on the shop floor, and Galai in the apps and analytics layer. The meter is simulated. | [How it works](#how-it-works) | [1:17](https://youtu.be/N5JG1GZEt2I?t=77) | `sim/tests/test_rig.py::test_map_follows_the_list` |
| **Feasibility and affordability** (20) | Galai starts from what a unit already has (its bills, nameplates, shifts and tonnage) and no new sensors: given only a year of bills, calibration recovers the settings inside its stated range on 5 of 5 units. | [How it works](#how-it-works) | [2:05](https://youtu.be/N5JG1GZEt2I?t=125) | `sim/tests/test_calibrate.py::test_recovers_known_settings` |
| **Sustainability** (15) | With the retrofit package Galai ranks, energy and CO₂ per tonne fall 10.4% on the model foundry, and the package clears ADEETIE's 10% energy test on 5 of 5 units. | [Results in detail](#results-in-detail) | [2:57](https://youtu.be/N5JG1GZEt2I?t=177) | `sim/tests/test_views.py::test_audit_package_and_adeetie` |

<!-- /numbers:rubric -->

**Try it in a minute.** Open the live demo and pick a seat: supervisor, owner or auditor. As the supervisor, open Tomorrow and tap a heat to see why it sits at that time, then open Meter to watch the demand alert and the furnace trip.

Built by Nihal Pandey and Anshika Srivastava for Schneider Electric Yuva Yodha 2026, Challenge 4 (Smart Manufacturing). English, Hindi and Marathi throughout.

## How it works

```mermaid
flowchart LR
    subgraph S1["Step 1: Bill to model"]
        PDF["MSEDCL HT bill PDF"] --> BR["Bill reader"]
        BR --> CAL["Calibration"]
        CAL --> SHOP["Shop model"]
        BE["Bill engine"] -.->|checks every bill| BR
    end
    subgraph S2["Step 2: Plan"]
        TL["Tariff library"] --> PLAN["MILP planner (PuLP + HiGHS)"]
        PLAN --> EVAL["Evaluator"]
    end
    subgraph S3["Step 3: Live meter and re-plan"]
        SIM["Shop simulator and demo rig"] -.->|drives the simulated meter| EM["Energy meter, EM6400NG register map<br/>(simulated in the demo, pymodbus)"]
        EM -->|Modbus| GW["Gateway"]
    end
    subgraph S4["Step 4: Proof and audit"]
        VIEWS["Views"] --> API["FastAPI + SQLModel"]
        API --> SUP["Supervisor"]
        API --> OWN["Owner"]
        API --> AUD["Auditor"]
    end
    TL --> BE
    SHOP --> PLAN
    SIM -.->|a fault, then re-plan| PLAN
    SIM -->|executes the plan| EVAL
    GW -.->|live meter state| API
    EVAL --> VIEWS
```

1. **Bill to model.** The unit gives what it already has: its electricity bill (the PDF, or typed in), furnace nameplates, shifts and monthly tonnage. Galai reads the bill, checks every line against its own bill engine, and calibrates a model of the shop with a range on every value.
2. **Plan.** A mixed-integer planner places tomorrow's heats against the tariff hours, the contract demand and the moulding line. A separate evaluator prices every plan; every number on screen comes from it, never from the solver.
3. **Live meter and re-plan.** On the shop floor the plan follows the meter. Before a heat would lift the month's billed demand, the supervisor is told to wait; when a furnace trips or the power goes, the rest of the day is re-planned on the spot.
4. **Proof and audit.** The saving is measured from later bills, and the auditor gets the retrofits, the bill fixes and a pre-DPR for the unit.

In the three layers of Schneider Electric's EcoStruxure architecture (connected products, edge control, and apps, analytics and services), Galai sits in the apps and analytics layer: it reads an EM6400NG-class meter through a Modbus gateway on the shop floor, and it switches nothing; the supervisor starts every heat. Galai is not an EcoStruxure product and connects to no Schneider software. Full diagram in those layers, with sources: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). How each judging criterion is met: [docs/RUBRIC.md](docs/RUBRIC.md). Read next: [docs/METHODOLOGY.md](docs/METHODOLOGY.md) (the model step by step), [docs/VALIDATION.md](docs/VALIDATION.md) (how each claim is checked, with the command to run), [docs/PRODUCT.md](docs/PRODUCT.md) (design notes and build log).

## The tariff moved

<!-- numbers:tariff (docs/readme_numbers.py writes this block; do not edit by hand) -->

From April 2025 Maharashtra's industrial tariff made the solar hours cheap and the evening dear (MERC Case 75 of 2025). On our model foundry, the night pattern that shops built for the old tariff cost Rs 12,281 a tonne against Rs 13,402 for a plain two-shift day. Under the FY2026-27 tariff it costs Rs 13,361 against Rs 12,824: 4.2% dearer. The cheapest way to melt has flipped, and most shops still run the old schedule.

<!-- /numbers:tariff -->

## Tomorrow's plan on the supervisor's phone

The supervisor opens a link on a phone, with no login: tomorrow's heats, furnace by furnace, laid over the tariff hours and the contract-demand limit, with the day's solar behind them. Tap a heat and Galai says why it sits there and why it cannot move earlier or later. The same screens run in English, Hindi and Marathi.

![The same plan in English, Hindi and Marathi on a 360 px phone](docs/screenshots/readme_languages.png)

## Why the obvious rule falls short

<!-- numbers:rule (docs/readme_numbers.py writes this block; do not edit by hand) -->

The obvious fix is to melt everything the moment the cheap band opens. It cuts the energy charge per tonne by 9.3%, but both furnaces then run together, billed demand climbs from 1,238 to 1,619 kVA, and the demand charge eats the saving: the year nets Rs 2.2 lakh. It also ignores the moulding line, so a shop could not run it. Galai's plan keeps billed demand at 1,238 kVA, keeps every shop-floor rule and nets Rs 13.1 lakh a year.

<!-- /numbers:rule -->

## A live day: warn first, re-plan when something breaks

<!-- numbers:live (docs/readme_numbers.py writes this block; do not edit by hand) -->

At 11:30 the supervisor is about to start furnace B. The meter shows 882 kVA; starting now would lift the month's billed demand to 1,619 kVA and add Rs 2,66,536 to this month's bill. Galai says wait 15 minutes and start at 11:45, at no extra cost today. Later furnace A trips with a heat in it: Galai re-plans the rest of the day in under a second on the live system, proves the new plan is the best one, and 15 of 15 heats still tap.

```mermaid
sequenceDiagram
    participant M as Meter (simulated, Modbus)
    participant G as Galai
    participant S as Supervisor
    M->>G: Live kW and kVA
    Note over G: 11:30 starting furnace B now would lift billed demand to 1,619 kVA
    G->>S: Wait 15 min, start 11:45, no extra cost. Start now, Rs 2,66,536 more this month
    S->>G: Waits
    M->>G: Furnace A trips with a heat in it
    G->>G: Re-plans the rest of the day and proves it best
    G->>S: New plan, 15 of 15 heats still tap, the day costs Rs 5,539 more
```

<!-- /numbers:live -->

## The evidence

<!-- numbers:evidence (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **A real bill, to the paisa.** The bill engine rebuilds MSEDCL's public HT bill and lands on its printed total, Rs 3,54,798.96. Across three public bills, 30 of 31 printed lines match to the paisa; the bill reader reads the PDFs into the same lines.
- **Five units** (Kolhapur medium, Kolhapur small, Rajkot, Belagavi and Agra) on the tariffs of four states (Gujarat, Karnataka, Maharashtra and Uttar Pradesh), each built from a published cluster audit, with its own furnaces, shifts and moulding line.
- **Calibration from bills.** Given only a year of a unit's bills, the model recovers the settings that made them inside its stated range on 5 of 5 units.
- **1,000 disturbed days per unit** (slow heats, power cuts, furnace trips, moulding-line stops), re-planned as they happen: energy charges per tonne fall 1.1% to 3.4%, the whole bill 0.9% to 3.1% a month, kWh per tonne moves 0.63% at most, and no unit melts fewer heats than its usual day.
- **A savings report the way an M&V auditor writes it** (IPMVP Option C, from bills only): Rs 42.2 lakh avoided in a year on Kolhapur medium, 90% interval Rs 35.8 to 48.6 lakh; the simulated truth, Rs 39.2 lakh, sits inside it.
- **A simulated pilot with its rules fixed before it ran**: a month as usual, then a month with Galai. Cost per tonne falls on 5 of 5 units, every interval clear of zero.

<!-- /numbers:evidence -->

## For the owner, the auditor and the cluster

<!-- numbers:beyond (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **The owner** gets a monthly card measured from the bill: what the plan saved, kWh per tonne, and one action.
- **The auditor** gets a workbench that finds money on the bill itself. On Kolhapur medium, demand went over the contract 3 times in a year; raising the contract demand to 1,720 kVA ends the overrun charge. A power factor of 0.99 costs Rs 5.6 lakh once and saves Rs 21.8 lakh a year under kVAh billing. Retrofits are ranked by payback (a furnace lid 0.3 yr, a VFD compressor 1.9 yr, an IGBT furnace supply 4.1 yr), the package clears ADEETIE's energy test on 5 of 5 units, and a printable pre-DPR goes to the auditor.
- **The cluster.** Kolhapur-Sangli, scaled bottom-up: Rs 5.9 to 23.2 crore a year on the energy lines, and 8.6 to 33.3 MW moved out of the evening peak, worth Rs 1.3 to 7.0 crore a year to the grid at the rates MERC allowed. It is not a cut in the state peak, which falls in the solar hours.
- **Rooftop solar.** On the model foundry, 288 kWp (the best size that fits the roof) saves Rs 30.8 lakh a year, and Galai credits itself nothing for melting into it.

<!-- /numbers:beyond -->

## Results in detail

<!-- numbers:results (docs/readme_numbers.py writes this block; do not edit by hand) -->

A change is Galai against the usual day (in the pilot, against the month before Galai): a minus sign means a lower bill or less energy.

**The model foundry** (`data/results.json`): Kolhapur medium unit, 2 x 1 t on a shared supply (synthetic archetype), MSEDCL HT-I(A) FY2026-27. The usual day melts as moulds come in two shifts and keeps every shop-floor rule the plan keeps: Rs 12,824 per tonne on the energy lines, 15 heats a day. Every plan is proven optimal.

| Scenario | Energy cost / t | kWh / t | CO₂ / t (CEA flat) | CO₂ / t (hourly, upside only) | Net saving / yr |
|---|---|---|---|---|---|
| Naive rule: melt when the cheap band opens; ignores the moulding line | −9.3% | 0% | 0% | −7.1% | Rs 2.2 L (billed demand 1,619 kVA) |
| Galai, existing shifts | −3.6% | +0.6% | +0.6% | −1.7% | Rs 13.1 L |
| Galai, shift moved one hour earlier | −5.2% | +1.0% | +1.0% | −0.7% | Rs 18.1 L |
| Galai + retrofit package (Rs 116.75 L capex) | −16.1% | −10.4% | −10.4% | −11.8% | Rs 58.4 L, payback 2.9 yr |
| Same unit, shift moved: Tamil Nadu / Gujarat / UP / Karnataka | −5.0% / −4.9% / −3.1% / −2.5% | | | | |

<details><summary>The same unit with other furnace sizes: the saving follows spare melt capacity</summary>

Melt-capacity utilisation = daily melt kWh / (melt kW x shift hours).

| Furnace kW per t | Contract demand | Utilisation | Energy cost / t, existing shifts | Energy cost / t, shift moved |
|---|---|---|---|---|
| 400 | 1,000 kVA | 70% | −2.1% | −3.7% |
| 500 | 1,200 kVA | 56% | −0.2% | −1.6% |
| 600 | 1,450 kVA | 47% | −0.2% | −1.7% |
| 700 (this unit) | 1,650 kVA | 40% | −3.6% | −5.2% |
| 850 | 1,950 kVA | 33% | −4.1% | −5.7% |
| 1,000 | 2,300 kVA | 28% | −4.5% | −6.1% |
| 1,200 | 2,700 kVA | 23% | −4.9% | −6.4% |

At 500 kW per tonne the contract demand, less its headroom, leaves no room to run both crucibles at full power together (`docs/PRODUCT.md` 7.3). The hourly CO₂ column is upside only and not unique: plans that tie on cost and kWh can differ in it.

</details>

**The five units**, Galai re-planning on each upset against the usual day over the same 1,000 disturbed days per unit:

| Unit (synthetic) | Tariff | Benefit | Whole bill, per month | Energy lines, per day | Retrofit package: kWh/t | Package payback |
|---|---|---|---|---|---|---|
| Kolhapur medium unit, 2 x 1 t on a shared supply | `msedcl/ht-ia/2026-04-01` | good | −3.1% | −3.0% | −11.1% | 2.9 yr |
| Kolhapur small unit, one 500 kg furnace | `msedcl/ht-ia/2026-04-01` | good | −2.3% | −3.0% | −10.4% | 3.9 yr |
| Rajkot unit, 3 x 500 kg on one shared supply | `gerc/htp-i/2026-04-01` | good | −2.9% | −3.4% | −10.4% | 7.7 yr |
| Belagavi unit, 2 x 500 kg on a changeover supply | `kerc/ht-2a/2026-04-01` | moderate | −0.9% | −1.1% | −10.8% | 3.8 yr |
| Agra unit, 2 x 1 t on a shared supply, night and morning shifts | `uppcl/hv-2/2026-07-02` | moderate | −1.1% | −1.2% | −10.7% | 3.8 yr |

**Simulated pilot**, 30 days as usual then 30 with Galai on each unit, 10 runs each; headline fixed before the run: Rs per tonne, whole bill, prompts followed on 60% of days.

| Unit (synthetic) | Rs per tonne | 95% interval | Clear of zero |
|---|---|---|---|
| Agra unit | −0.9% | −1.4% to −0.6% | yes |
| Belagavi unit | −6.1% | −6.4% to −5.4% | yes |
| Kolhapur medium unit | −2.5% | −2.9% to −2.1% | yes |
| Kolhapur small unit | −6.2% | −6.8% to −5.5% | yes |
| Rajkot unit | −4.9% | −5.2% to −4.3% | yes |

The pilot compares a month with Galai against the month before it, and its headline includes the prompts drawn from the site meter and heat log. With plans and re-plans alone Rs per tonne changes −0.4% (Agra unit) to −4.3% (Rajkot unit). Why it differs from the table above: `docs/PRODUCT.md` 7.10.

<details><summary>Where each number comes from</summary>

- Model foundry: `data/results.json` `msedcl[code=...]` (B2 the usual day, R1 the naive rule, I1 to I3 Galai); `legacy_check` for the old tariff; `utilisation_power` for furnace sizes; `ecm_ranking` for retrofit paybacks; `solar.msedcl` for rooftop solar.
- Benefit: `data/fleet.json` `units.<unit>.benefit.level`; the rule is `benefit_rule` there: good = whole bill >= 2% a month and energy lines >= 2% a day; moderate = whole bill >= 0.5% a month, or energy lines >= 1.5% a day with the whole bill not worse; low = otherwise (thresholds ASSUMPTION).
- Whole bill and energy lines: `units.<unit>.benefit.bill_saving_pct` and `.energy_saving_pct` (the guard reading, `headline_guard`; the no-guard reading is in `disturbed_days.no_guard`). kWh per tonne: `units.<unit>.disturbed_days.<headline_guard>.policies.replan.kwh_t_saving_pct.mean`. Calibration: `units.<unit>.calibration.error.melt_kwh_per_good_t.inside_range`.
- Retrofit package, contract demand, power factor: `data/views.json` `units.<unit>.audit.package`, `.contract_demand`, `.apfc`. Cluster: `cluster.rs_cr_yr`, `cluster.evening_peak_mw`, `cluster.grid.rs_cr_yr_by_price_set.allowed`.
- Bill check, the meter rig's scripted day and the savings report: the static demo's generated files `web/public/demo/bill_check.json`, `rig/kolhapur_medium.json` (`md_alerts`, the last frame's `faults` and `replans`) and `units/kolhapur_medium.mv.json`.
- Pilot: `data/pilot.json` through `galai.api.pilot_api.summary` (`units.<unit>.headline`); Level 0 is `units.<unit>.by_guard_wait.<guard>.level0_plan_and_replan.rs_t.pct`.

</details>

<!-- /numbers:results -->

Every figure comes from the model, built on published sources, with every assumption named and the ones that matter swept (`sim/src/galai/params.py`, `docs/PRODUCT.md` 7). Open-access charges on a bill are reproduced only in part, and the bill screen says which, line by line ([docs/VALIDATION.md](docs/VALIDATION.md)).

## Run it locally

The live demo above is the static build: every plan, re-plan and meter reading on it was worked out by the model beforehand, and each screen says so. The live system solves in the request. With Docker:

```bash
docker compose -f deploy/compose.yaml up --build
```

Open http://localhost:7860 and sign in as `auditor@demo` (all five units) or `owner@demo` (Kolhapur medium), password `galai-demo`. The container runs the web app, the API (Swagger at `/api/docs`) and the scripted meter rig. Without Docker (Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 24, `pdftotext` from poppler-utils):

```bash
cd web && npm ci && VITE_API_URL=/api npm run build && cd ..
cd sim && uv sync && uv run galai-site      # http://localhost:7860, the same as the container
```

Development servers, settings and hosting: [deploy/README.md](deploy/README.md).

## Regenerate the numbers and run the tests

```bash
cd sim
uv run galai simulate        # data/results.json: the model foundry's scenarios, sweeps and sensitivity
uv run galai fleet           # data/fleet.json: five synthetic units, a year of bills each, 1,000 disturbed days per unit
uv run galai views           # data/views.json: owner cards, audits, the cluster
uv run galai heats-validate  # data/heats_validation.json: per-heat analytics against the simulator's hidden causes
uv run galai pilot           # data/pilot.json: the simulated pilot (about 1 h 15 min; run it last)
uv run galai demo-data       # web/public/demo: the static demo's files
uv run python ../docs/readme_numbers.py --write   # every figure in this README, from the data files

uv run pytest                # 520 tests
cd ../web && npm test        # 139 tests, and 5 more against the live API
npm run e2e                  # 105 checks: the demo story on the live system and on the static build
```

The data files come out the same to the byte on every run, so a diff shows exactly what a change moved. The tests cover the bill to the paisa and its PDF read back into the same lines, every shop-floor rule on every plan and baseline, every planning mode, calibration recovering known settings, the simulator matching the evaluator on a calm day, the API end to end, and the gateway reading the simulated meter over Modbus to the watt-hour. Details: [docs/VALIDATION.md](docs/VALIDATION.md).

## Repository

| Path | What it is |
|---|---|
| `sim/` | The model (Python, uv): tariff library, foundry profiles, the planner (PuLP + HiGHS), the evaluator every number comes from, calibration, the shop simulator, the API (FastAPI) and the meter rig |
| `web/` | The web app (React, Vite, TypeScript): supervisor, owner, auditor and onboarding screens, and the static demo |
| `data/` | Generated model outputs, never edited by hand; `results_v1_reference.json` keeps the first-draft numbers, reproduced by `sim/tests/test_v1_fixture.py` |
| `deploy/` | The container and the hosting notes |
| `docs/` | The spec, methodology, validation, the architecture diagram, sample heat plans and a sample pre-DPR |
| `galai_designer_pack/` | Deck brief, source notes and the parameter sheet |

## Words used here

- **Heat**: one furnace load melted and poured (tapped). **Usual day**: how the shop melts today, as moulds come in, under the same shop-floor rules the plan keeps; every saving is against it.
- **ToD tariff**: the price of a kWh depends on the hour. **MSEDCL, HT**: Maharashtra's distribution company and the high-tension category these foundries are billed on.
- **Contract demand**: the kVA agreed with the utility. **Billed demand**: the kVA the month's demand charge is paid on ([docs/METHODOLOGY.md](docs/METHODOLOGY.md) 2).
- **Energy lines, whole bill**: every per-kWh line on the bill plus duty; the whole bill adds the demand charge.
- **Model foundry**: the synthetic archetype unit in `data/results.json` (Kolhapur medium).
- **ADEETIE, pre-DPR**: the Ministry of Power's 2025 scheme for energy-efficient technology in small units, run by BEE, which needs at least a 10% energy saving; the pre-DPR is Galai's draft of the unit's detailed project report for its energy auditor.
- **IPMVP Option C**: measuring a saving from the whole site's utility bills. **APFC**: automatic power-factor correction, a switched capacitor bank.

## Sources

Every parameter carries its source (document and page) or an ASSUMPTION label, and the assumptions that matter are swept. The main ones: MERC Case 75 of 2025 and MSEDCL's public HT bills (tariff and bill lines), the GERC, UPERC, TNERC and KERC tariff orders (`sim/src/galai/tariffs/`, with page references in each file), BEE/PwC Foundry Sector Energy Mapping (2021), SAMEEEKSHA/TERI cluster profiles and unit case studies for Kolhapur, Rajkot, Belgaum (Belagavi) and Agra, the UNIDO/BEE Coimbatore technology compendium, MSEDCL D5 reliability reports and the CEA CO₂ Baseline Database (v22). Full list: `sim/src/galai/params.py` (`SOURCES`), `sim/src/galai/fleet.py` (`SOURCES`) and `docs/PRODUCT.md`.

## License

MIT. See [LICENSE](LICENSE).

# Galai: results in detail

The full results behind the [README](../README.md), for a judge or energy auditor who wants every figure and where it comes from.
It covers the model foundry, the five synthetic units and the simulated pilot, then what the owner, the auditor and the cluster get.
It ends with how to regenerate every number, the repository layout, the words used and the sources.
Every figure here is written from the data files by `docs/readme_numbers.py`; none is typed by hand.

<!-- numbers:results-brief (docs/readme_numbers.py writes this block; do not edit by hand) -->

## In two minutes

- **The model foundry** (Kolhapur medium, synthetic): Galai's plan cuts energy cost per tonne by 3.6% on the shop's own shifts, Rs 13.1 lakh a year, with no new equipment (kWh per tonne +0.6%, from holding metal). With the retrofit package Galai ranks, energy per tonne falls 10.4%.
- **Five units, 1,000 disturbed days each:** re-planned on every upset, the whole bill falls 0.9% to 3.1% a month against each unit's usual day.
- **Simulated pilot:** judged by a rule fixed before the run, Rs per tonne falls 0.9% to 6.2%, clear of zero on 5 of 5 units.
- **Measured from later bills:** on Kolhapur medium the report finds Rs 42.2 lakh avoided over 12 months (90% interval 35.8 to 48.6), against a true Rs 39.2 lakh; Rs 12.9 lakh of it is energy moved between time-of-day zones.
- **Beyond the plan:** the auditor's findings on the bill itself, the cluster's range, and rooftop solar credited to the roof.
- **Limits:** synthetic units and a simulated meter; the limits are stated once, in [METHODOLOGY 14](METHODOLOGY.md#14-what-the-model-cannot-show).

<!-- /numbers:results-brief -->

## Contents

- [The plan lowers the bill on every unit, and the pilot agrees](#the-plan-lowers-the-bill-on-every-unit-and-the-pilot-agrees): the model foundry, the five units, the simulated pilot
- [What the owner, the auditor and the cluster get](#what-the-owner-the-auditor-and-the-cluster-get)
- [Regenerate the numbers and run the tests](#regenerate-the-numbers-and-run-the-tests)
- [Repository](#repository)
- [Words used here](#words-used-here)
- [Sources](#sources)

## The plan lowers the bill on every unit, and the pilot agrees

<!-- numbers:results (docs/readme_numbers.py writes this block; do not edit by hand) -->

A change is Galai against the usual day (in the pilot, against the month before Galai): a minus sign means a lower bill or less energy.

**The model foundry** (`data/results.json`): Kolhapur medium unit, 2 x 1 t on a shared supply (synthetic archetype), MSEDCL HT-I(A) FY2026-27. The usual day melts as moulds come in two shifts and keeps every shop-floor rule the plan keeps: Rs 12,824 per tonne on the energy lines, 15 heats a day. Every plan is proven optimal.

| Scenario | Energy cost / t | kWh / t | Net saving / yr |
|---|---|---|---|
| Naive rule: melt when the cheap band opens; ignores the moulding line | −9.3% | 0% | Rs 2.2 L (billed demand 1,619 kVA) |
| Galai, existing shifts | −3.2% | 0% | Rs 11.7 L |
| Galai, existing shifts, cost only (no energy guard) | −3.6% | +0.6% | Rs 13.1 L |
| Galai, shift moved one hour earlier | −4.9% | 0% | Rs 17.1 L |
| Galai + retrofit package (Rs 116.75 L capex) | −15.2% | −10.8% | Rs 55.1 L, payback 3.1 yr |
| Same unit, shift moved: Tamil Nadu / Gujarat / UP / Karnataka | −4.9% / −4.8% / −3.1% / −2.5% | | |

CO₂ per tonne for the same scenarios:

| Scenario | CO₂ / t (CEA flat) | CO₂ / t (hourly, upside only) |
|---|---|---|
| Naive rule: melt when the cheap band opens; ignores the moulding line | 0% | −7.1% |
| Galai, existing shifts | 0% | −1.9% |
| Galai, existing shifts, cost only (no energy guard) | +0.6% | −1.7% |
| Galai, shift moved one hour earlier | 0% | −1.0% |
| Galai + retrofit package (Rs 116.75 L capex) | −10.8% | −11.7% |

The hourly CO₂ column is upside only and not unique: plans that tie on cost and kWh can differ in it.

<details><summary>The same unit with other furnace sizes: the saving follows spare melt capacity</summary>

Melt-capacity utilisation = daily melt kWh / (melt kW x shift hours).

| Furnace kW per t | Contract demand | Utilisation | Energy cost / t: existing shifts, shift moved |
|---|---|---|---|
| 400 | 1,000 kVA | 70% | −2.1%, −3.7% |
| 500 | 1,200 kVA | 56% | −0.2%, −1.6% |
| 600 | 1,450 kVA | 47% | −0.2%, −1.7% |
| 700 (this unit) | 1,650 kVA | 40% | −3.2%, −4.9% |
| 850 | 1,950 kVA | 33% | −3.9%, −5.3% |
| 1,000 | 2,300 kVA | 28% | −3.7%, −5.1% |
| 1,200 | 2,700 kVA | 23% | −4.8%, −6.2% |

At 500 kW per tonne the contract demand, less its headroom, leaves no room to run both crucibles at full power together (`docs/PRODUCT.md` 7.3).

</details>

**The five units**, Galai re-planning on each upset against the usual day over the same 1,000 disturbed days per unit:

| Unit (synthetic) | Benefit | Whole bill, per month | Energy lines, per day |
|---|---|---|---|
| Kolhapur medium unit, 2 x 1 t on a shared supply | good | −3.0% | −2.9% |
| Kolhapur small unit, one 500 kg furnace | good | −2.2% | −2.9% |
| Rajkot unit, 3 x 500 kg on one shared supply | good | −2.9% | −3.5% |
| Belagavi unit, 2 x 500 kg on a changeover supply | moderate | −0.9% | −1.1% |
| Agra unit, 2 x 1 t on a shared supply, night and morning shifts | moderate | −0.7% | −1.2% |

Each unit's tariff and its retrofit package:

| Unit | Tariff | Retrofit package: kWh/t | Package payback |
|---|---|---|---|
| Kolhapur medium unit | `msedcl/ht-ia/2026-04-01` | −10.8% | 2.9 yr |
| Kolhapur small unit | `msedcl/ht-ia/2026-04-01` | −10.4% | 3.9 yr |
| Rajkot unit | `gerc/htp-i/2026-04-01` | −10.6% | 8.0 yr |
| Belagavi unit | `kerc/ht-2a/2026-04-01` | −10.8% | 3.8 yr |
| Agra unit | `uppcl/hv-2/2026-07-02` | −10.8% | 3.8 yr |

**Simulated pilot**, 30 days as usual then 30 with Galai on each unit, 10 runs each; headline fixed before the run: Rs per tonne, whole bill, prompts followed on 60% of days.

| Unit (synthetic) | Rs per tonne | 95% interval | Clear of zero |
|---|---|---|---|
| Agra unit | −0.9% | −1.3% to −0.6% | yes |
| Belagavi unit | −6.1% | −6.3% to −5.4% | yes |
| Kolhapur medium unit | −2.3% | −2.8% to −1.9% | yes |
| Kolhapur small unit | −6.2% | −6.8% to −5.5% | yes |
| Rajkot unit | −5.0% | −5.3% to −4.4% | yes |

The pilot compares a month with Galai against the month before it, and its headline includes the prompts drawn from the site meter and heat log. With plans and re-plans alone Rs per tonne changes −0.4% (Agra unit) to −4.4% (Rajkot unit). Why it differs from the table above: `docs/PRODUCT.md` 7.10.

Why Belagavi's pilot saving (−6.1%) is much larger than on its disturbed days (−0.9% a month): the pilot is observed from December 2026 and run with Galai from January 2027, inside KERC's time-of-day season (December to June), while the disturbed days average a year of which half has no time-of-day price; and the prompts add 2.4 points to the −3.7% of plans and re-plans alone.

<details><summary>Where each number comes from</summary>

- Model foundry: `data/results.json` `msedcl[code=...]` (B2 the usual day, R1 the naive rule, I1 to I3 Galai); `legacy_check` for the old tariff; `utilisation_power` for furnace sizes; `ecm_ranking` for retrofit paybacks; `solar.msedcl` for rooftop solar.
- Benefit: `data/fleet.json` `units.<unit>.benefit.level`; the rule is `benefit_rule` there: good = whole bill >= 2% a month and energy lines >= 2% a day; moderate = whole bill >= 0.5% a month, or energy lines >= 1.5% a day with the whole bill not worse; low = otherwise (thresholds ASSUMPTION).
- Whole bill and energy lines: `units.<unit>.benefit.bill_saving_pct` and `.energy_saving_pct` (the guard reading, `headline_guard`; the no-guard reading is in `disturbed_days.no_guard`). kWh per tonne: `units.<unit>.disturbed_days.<headline_guard>.policies.replan.kwh_t_saving_pct.mean`. Calibration: `units.<unit>.calibration.error.melt_kwh_per_good_t.inside_range`.
- Retrofit package, contract demand, power factor: `data/views.json` `units.<unit>.audit.package`, `.contract_demand`, `.apfc`. Cluster: `cluster.rs_cr_yr`, `cluster.evening_peak_mw`, `cluster.grid.rs_cr_yr_by_price_set.allowed`.
- Bill check, the meter rig's scripted day and the savings report: the static demo's generated files `web/public/demo/bill_check.json`, `rig/kolhapur_medium.json` (`md_alerts`, the last frame's `faults` and `replans`) and `units/kolhapur_medium.mv.json`.
- Pilot: `data/pilot.json` through `galai.api.pilot_api.summary` (`units.<unit>.headline`); Level 0 is `units.<unit>.by_guard_wait.<guard>.level0_plan_and_replan.rs_t.pct`.

</details>

<!-- /numbers:results -->

Every figure comes from the model, built on published sources, with every assumption named and the ones that matter swept (`sim/src/galai/params.py`, `docs/PRODUCT.md` 7). Open-access charges on a bill are reproduced only in part, and the bill screen says which, line by line ([VALIDATION.md](VALIDATION.md)).

## What the owner, the auditor and the cluster get

<!-- numbers:beyond (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **The owner** gets a monthly card measured from the bill: what the plan saved, kWh per tonne, and one action.
- **The auditor** gets a workbench that finds money on the bill itself. On Kolhapur medium, demand went over the contract 3 times in a year; raising the contract demand to 1,720 kVA ends the overrun charge. A power factor of 0.99 costs Rs 5.6 lakh once and saves Rs 21.8 lakh a year under kVAh billing. Retrofits are ranked by payback (a furnace lid 0.4 yr, a VFD compressor 1.9 yr, an IGBT furnace supply 4.1 yr), the package clears ADEETIE's energy test on 5 of 5 units, and a printable pre-DPR goes to the auditor.
- **The cluster.** Kolhapur-Sangli, scaled bottom-up: Rs 5.7 to 22.9 crore a year on the energy lines, and 5.8 to 33.3 MW moved out of the evening peak, worth Rs 1.2 to 7.0 crore a year to the grid at the rates MERC allowed. It is not a cut in the state peak, which falls in the solar hours.
- **Bill photos.** A photo or a scanned PDF is read by Superlinked SIE into the same bill as a PDF, and is accepted only when it rebuilds to the paisa: 3 of 3 public sample bills accepted, the bill with a wrong page flagged at the line that differs (1 of 1), in a median 41 s and USD 0.014 a bill. A PDF with a text layer needs no call.
- **Rooftop solar.** On the model foundry, 288 kWp (the best size that fits the roof) saves Rs 30.8 lakh a year, and Galai credits itself nothing for melting into it.

<!-- /numbers:beyond -->

## Regenerate the numbers and run the tests

```bash
cd sim
uv run galai simulate        # data/results.json
uv run galai fleet           # data/fleet.json
uv run galai views           # data/views.json
uv run galai heats-validate  # data/heats_validation.json
uv run galai pilot           # data/pilot.json (about 1 h 15 min; run it last)
uv run galai demo-data       # web/public/demo
uv run python ../docs/readme_numbers.py --write   # every block in the README and docs/ (RESULTS, RUBRIC, METHODOLOGY, VALIDATION, PRODUCT), docs/img/pictures.json
cd .. && uv run docs/readme_images.py && cd sim  # docs/img/*.png, the README's pictures (needs google-chrome)
cd .. && uv run docs/arch_layers.py && cd sim   # docs/architecture.png and .pdf (needs google-chrome)

uv run pytest                # 597 tests
cd ../web && npm test        # 245 tests, and 5 more against the live API
npm run e2e                  # 124 checks
```

<details><summary>What each step writes</summary>

What each step writes:

- `galai simulate`: the model foundry's scenarios, sweeps and sensitivity.
- `galai fleet`: five synthetic units, a year of bills each, 1,000 disturbed days per unit.
- `galai views`: owner cards, audits, the cluster.
- `galai heats-validate`: per-heat analytics against the simulator's hidden causes.
- `galai pilot`: the simulated pilot.
- `galai demo-data`: the static demo's files.
- `readme_numbers.py --write`: every generated figure in the README and docs/, from the data files.
- `arch_layers.py`: the architecture image, redrawn from `docs/architecture.mmd`.
- `npm run e2e`: the demo story on the live system and on the static build.

</details>

The data files come out the same to the byte on every run, so a diff shows exactly what a change moved. The tests cover the bill to the paisa and its PDF read back into the same lines, every shop-floor rule on every plan and baseline, every planning mode, calibration recovering known settings, the simulator matching the evaluator on a calm day, the API end to end, and the gateway reading the simulated meter over Modbus to the watt-hour. Details: [VALIDATION.md](VALIDATION.md).

### Run it without Docker

Without Docker (Python 3.12 with [uv](https://docs.astral.sh/uv/), Node 24, `pdftotext` from poppler-utils):

```bash
cd web && npm ci && VITE_API_URL=/api npm run build && cd ..
cd sim && uv sync && uv run galai-site      # http://localhost:7860, the same as the container
```

Development servers, settings and hosting: [deploy/README.md](../deploy/README.md).

## Repository

| Path | What it is |
|---|---|
| `sim/` | The model (Python, uv): tariff library, foundry profiles, the planner (PuLP + HiGHS), the evaluator every number comes from, calibration, the shop simulator, the API (FastAPI) and the meter rig |
| `web/` | The web app (React, Vite, TypeScript): supervisor, owner, auditor and onboarding screens, and the static demo |
| `data/` | Generated model outputs, never edited by hand; `results_v1_reference.json` keeps the first-draft numbers, reproduced by `sim/tests/test_v1_fixture.py` |
| `deploy/` | The container and the hosting notes |
| `docs/` | The spec, methodology, validation, the architecture diagram, sample heat plans and a sample pre-DPR |

## Words used here

- **Heat**: one furnace load melted and poured (tapped). **Usual day**: how the shop melts today, as moulds come in, under the same shop-floor rules the plan keeps; every saving is against it.
- **ToD tariff**: the price of a kWh depends on the hour. **MSEDCL, HT**: Maharashtra's distribution company and the high-tension category these foundries are billed on.
- **Contract demand**: the kVA agreed with the utility. **Billed demand**: the kVA the month's demand charge is paid on ([METHODOLOGY.md](METHODOLOGY.md) 2).
- **Energy lines, whole bill**: every per-kWh line on the bill plus duty; the whole bill adds the demand charge.
- **Model foundry**: the synthetic archetype unit in `data/results.json` (Kolhapur medium).
- **ADEETIE, pre-DPR**: the Ministry of Power's 2025 scheme for energy-efficient technology in small units, run by BEE, which needs at least a 10% energy saving; the pre-DPR is Galai's draft of the unit's detailed project report for its energy auditor.
- **IPMVP Option C**: measuring a saving from the whole site's utility bills. **APFC**: automatic power-factor correction, a switched capacitor bank.

## Sources

Every parameter carries its source (document and page) or an ASSUMPTION label, and the assumptions that matter are swept. The main ones: MERC Case 75 of 2025 and MSEDCL's public HT bills (tariff and bill lines), the GERC, UPERC, TNERC and KERC tariff orders (`sim/src/galai/tariffs/`, with page references in each file), BEE/PwC Foundry Sector Energy Mapping (2021), SAMEEEKSHA/TERI cluster profiles and unit case studies for Kolhapur, Rajkot, Belgaum (Belagavi) and Agra, the UNIDO/BEE Coimbatore technology compendium, MSEDCL D5 reliability reports and the CEA CO₂ Baseline Database (v22). Full list: `sim/src/galai/params.py` (`SOURCES`), `sim/src/galai/fleet.py` (`SOURCES`) and `docs/PRODUCT.md`.

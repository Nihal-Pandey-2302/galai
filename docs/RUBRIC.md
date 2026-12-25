# How Galai meets the judging criteria

This page is for the judges. The round is judged on five criteria, and for each one it lists the claims Galai makes and where each can be read, watched and checked.
Each table gives the claim, where to see it (a README, RESULTS or METHODOLOGY section, a chapter of the [demo video](https://youtu.be/N5JG1GZEt2I)) and the section of [VALIDATION.md](VALIDATION.md) with the command that checks it. The code and the test behind each row are listed under its table.
Every figure is read from the generated data files by `docs/readme_numbers.py`, the same script that writes the README's figures; none is typed by hand. The five units are synthetic, built from published cluster audits, and the meter is simulated.

## Contents

- [Impact and measurability](#impact-and-measurability)
- [Problem](#problem)
- [Architecture and design](#architecture-and-design)
- [Feasibility and affordability](#feasibility-and-affordability)
- [Sustainability](#sustainability)
- [Schneider Electric in Galai](#schneider-electric-in-galai)

<!-- numbers:rubric-map (docs/readme_numbers.py writes this block; do not edit by hand) -->

## Impact and measurability

| # | Evidence | See it | Checked in |
|---|---|---|---|
| 1 | The plan alone cuts energy charges per tonne by 3.2% on the model foundry, Rs 11.7 lakh a year, with no new equipment, against a usual day held to the same shop-floor rules. | [Results in detail](RESULTS.md) · video [0:00](https://youtu.be/N5JG1GZEt2I?t=0) | [VALIDATION](VALIDATION.md) 4, 6 |
| 2 | It holds on bad days: over 1,000 disturbed days per unit, re-planned as they happen, energy charges per tonne fall 0.9% to 2.8% and the whole bill 0.4% to 2.3% a month on all five units. | [The evidence](../README.md#the-evidence) · video [2:05](https://youtu.be/N5JG1GZEt2I?t=125) | [VALIDATION](VALIDATION.md) 7 |
| 3 | Measured the way an M&V auditor measures (IPMVP Option C, bills only): Rs 40.8 lakh avoided in a year on Kolhapur medium (of which Rs 7.8 lakh from timing heats and Rs 31.7 lakh from a lower monthly peak, plus Rs 1.3 lakh from volume, against bills with no demand guard), 90% interval Rs 37.2 to 44.5 lakh, with the simulated truth, Rs 35.2 lakh, outside it; over 500 simulated years (100 a unit) the 90% interval holds the true saving in 89.8% (nominal 90%). The peak is lower because the plan keeps the furnaces apart and the alert warns before a costly start. It reads above the planned day's Rs 11.7 lakh because the year before Galai had overlaps and overruns (highest demand 1,663 kVA on a 1,650 kVA contract), while the planned day's usual day already keeps the furnaces apart. | [The evidence](../README.md#the-evidence) · video [2:35](https://youtu.be/N5JG1GZEt2I?t=155) | [VALIDATION](VALIDATION.md) 20 |
| 4 | A simulated pilot judged by a rule fixed before it ran: cost per tonne falls on 5 of 5 units, every 95% interval clear of zero. | [Results in detail](RESULTS.md) | [VALIDATION](VALIDATION.md) 18 |

Code and tests, by row:

1. Code: `sim/src/galai/evaluate.py`, `sim/src/galai/baselines.py`. Tests: `sim/tests/test_results.py::test_every_plan_in_results_obeys_the_shop_floor`.
2. Code: `sim/src/galai/simulator.py`, `sim/src/galai/fleet.py`. Tests: `sim/tests/test_simulator.py::test_disturbed_days_keep_the_floor`.
3. Code: `sim/src/galai/mv.py`. Tests: `sim/tests/test_mv.py::test_recovers_a_known_saving`.
4. Code: `sim/src/galai/pilot.py`. Tests: `sim/tests/test_pilot.py::test_pilot_output_repeats_byte_for_byte_and_has_the_split`.

## Problem

| # | Evidence | See it | Checked in |
|---|---|---|---|
| 1 | The tariff flipped: the night pattern shops built for the old MSEDCL tariff cost Rs 12,281 a tonne against Rs 13,402 for a two-shift day; under FY2026-27 it costs Rs 13,361 against Rs 12,824, 4.2% dearer. | [The problem](../README.md#the-problem) · video [0:00](https://youtu.be/N5JG1GZEt2I?t=0) | [VALIDATION](VALIDATION.md) 2, 12 |
| 2 | The tariff model is checked on a real public MSEDCL HT bill: Rs 3,54,798.96 rebuilt to the paisa, and 30 of 31 printed lines across three public bills. | [The evidence](../README.md#the-evidence) · video [2:05](https://youtu.be/N5JG1GZEt2I?t=125) | [VALIDATION](VALIDATION.md) 1 |
| 3 | The obvious fix fails on the shop floor: melting everything when the cheap band opens lifts billed demand from 1,238 to 1,619 kVA, nets Rs 2.2 lakh a year against Galai's Rs 11.7 lakh, and breaks the moulding line. | [The problem](../README.md#the-problem) · video [0:51](https://youtu.be/N5JG1GZEt2I?t=51) | [VALIDATION](VALIDATION.md) 6 |

Code and tests, by row:

1. Code: `sim/src/galai/tariffs/`, `sim/src/galai/tariff.py`. Tests: `sim/tests/test_tariff.py::test_slot_prices_agree_with_the_bill`.
2. Code: `sim/src/galai/bill.py`, `sim/src/galai/tariff.py`. Tests: `sim/tests/test_tariff.py::test_msedcl_rebuilds_dec_2025_bill`, `sim/tests/test_bill.py::test_parsed_bill_reconciles_to_the_paisa`.
3. Code: `sim/src/galai/baselines.py`, `sim/src/galai/rules.py`. Tests: `sim/tests/test_results.py::test_baseline_obeys_the_shop_floor_in_every_sweep`.

## Architecture and design

| # | Evidence | See it | Checked in |
|---|---|---|---|
| 1 | Three layers, as Schneider's EcoStruxure names them: an energy meter on Schneider's published EM6400NG register list (78 registers, each checked against the list), a Modbus gateway on the shop floor, and Galai in the apps and analytics layer. The meter is simulated. | [How it works](../README.md#how-it-works) · video [1:17](https://youtu.be/N5JG1GZEt2I?t=77) | [VALIDATION](VALIDATION.md) 11 |
| 2 | The hosted demo plans live: the same planner on Modal answers Plan it live and Something changed for the five demo units. Measured from India, a cold start took 4.6 s (p90 5.3 s, n=5) and a warm re-plan 1.2 s (p90 2.7 s, n=30, the three scripted faults re-planned at their scripted times), 30 of 30 at the precomputed demo's cost. | [See it](../README.md#see-it) · [Methodology 5](METHODOLOGY.md#5-the-planner-keeps-every-shop-floor-rule-and-never-does-worse-than-the-usual-day) | [VALIDATION](VALIDATION.md) 25 |
| 3 | A MILP planner (PuLP and HiGHS) whose plans are priced by a separate evaluator and checked by separate shop-floor rules: 25 of 25 scenario plans proven optimal, with and without the energy guard, and the solver's objective equals the evaluator's price. | [How it works](../README.md#how-it-works) · video [0:25](https://youtu.be/N5JG1GZEt2I?t=25) | [VALIDATION](VALIDATION.md) 2, 4, 5, 10 |
| 4 | On a live day: at 10:00 the demand alert prices a start at Rs 2,66,536 this month and says wait 15 minutes; a furnace trip is re-planned, proven, and 15 of 15 heats still tap. | [A live day](../README.md#a-live-day) · video [1:17](https://youtu.be/N5JG1GZEt2I?t=77) | [VALIDATION](VALIDATION.md) 11, 13 |
| 5 | One command rebuilds every data file, and the same inputs give the same files to the byte. | [Regenerate the numbers](RESULTS.md#regenerate-the-numbers-and-run-the-tests) | [VALIDATION](VALIDATION.md) 8 |
| 6 | The gateway also publishes Galai's outputs as a read-only Modbus TCP device (14 registers: the next heat to switch on, the demand alert, the rupees at risk this month and the planned kVA), so monitoring software that reads a generic Modbus device, such as EcoStruxure Power Monitoring Expert, can show them beside the meter. Untested with Power Monitoring Expert. |  |  |

Code and tests, by row:

1. Code: `sim/src/galai/rig/registers.py`, `sim/src/galai/rig/gateway.py`. Tests: `sim/tests/test_rig.py::test_map_follows_the_list`, `sim/tests/test_rig.py::test_gateway_reads_equal_simulator_truth`.
2. Code: `deploy/modal_app.py`, `sim/src/galai/live.py`, `web/src/views/supervisor/live.ts`. Tests: `sim/tests/test_live.py::test_live_replan_of_a_scripted_fault_is_the_demos_replan_when_proven`, `web/e2e/static.spec.ts` (Plan it live, late solver).
3. Code: `sim/src/galai/milp.py`, `sim/src/galai/evaluate.py`, `sim/src/galai/rules.py`. Tests: `sim/tests/test_planning.py::test_solver_plans_pass_the_independent_rules`, `sim/tests/test_planning.py::test_solver_objective_matches_the_evaluator`.
4. Code: `sim/src/galai/planning.py` (`replan`, `md_alert`), `sim/src/galai/rig/driver.py`. Tests: `sim/tests/test_rig.py::test_fault_replans_within_3s`, `sim/tests/test_rig.py::test_demo_scenario_alert_on_cue`.
5. Code: `scripts/reproduce.sh`. Tests: `sim/tests/test_fleet.py::test_fleet_build_is_reproducible`.
6. Code: `sim/src/galai/rig/outputs.py`, [galai_registers.md](galai_registers.md). Tests: `sim/tests/test_rig_outputs.py::test_a_modbus_client_reads_the_planned_values_and_cannot_write`, `sim/tests/test_rig_outputs.py::test_the_document_lists_every_register`.

## Feasibility and affordability

| # | Evidence | See it | Checked in |
|---|---|---|---|
| 1 | Galai starts from what a unit already has (its bills, nameplates, shifts and tonnage) and no new sensors. One bill is enough to start (tested: melt energy per tonne within 4% of the known setting), and given a year of bills calibration recovers the settings inside its stated range on 5 of 5 units. | [How it works](../README.md#how-it-works) · video [2:05](https://youtu.be/N5JG1GZEt2I?t=125) | [VALIDATION](VALIDATION.md) 3 |
| 2 | Starting costs Rs 0: Galai works from a unit's bills, nameplates, shifts and tonnage, with no new sensors. A live meter for the demand alert costs Rs 8,019 to 26,424 at Indian online list prices, each line with its source ([install_costs.json](install_costs.json)). Counting only the daily plan's saving, after a 20% share of it, at the high cost it pays back within 2 weeks on Kolhapur medium, within 4 weeks on Kolhapur small, within 2 months on Rajkot shared, within 4 months on Belagavi changeover; Agra night's measured saving interval does not clear zero, so no payback is claimed there. The fee example (Impact 7) has a different base, 20% of the low end the bills show (Rs 37.2 lakh), larger than the daily plan's saving (Rs 11.0 lakh a year on Kolhapur medium) because the year before Galai had no demand guard. |  | `sim/tests/test_readme_numbers.py` |
| 3 | Bill photos and scanned PDFs are read by Superlinked SIE, and a bill is accepted only when it rebuilds to the paisa: 3 of 3 public sample bills accepted, a bill with a wrong page flagged, at USD 0.014 a bill. | [What the owner, the auditor and the cluster get](RESULTS.md#what-the-owner-the-auditor-and-the-cluster-get) | [VALIDATION](VALIDATION.md) 26 |
| 4 | A supervisor can say the change (Chrome's speech service, in Hindi, Marathi or English) or type it; a fixed parser, no language model, fills the form and asks for any field it cannot fill: 59 of 59 phrases read right and 9 of 9 unclear ones refused, on a table written alongside the parser. | [Methodology 5](METHODOLOGY.md#5-the-planner-keeps-every-shop-floor-rule-and-never-does-worse-than-the-usual-day) | [VALIDATION](VALIDATION.md) 27 |
| 5 | The supervisor's screens run on a phone, from a share link with no login, in English, Hindi and Marathi, and print as a sheet for the shop floor. | [See it](../README.md#see-it) · video [0:25](https://youtu.be/N5JG1GZEt2I?t=25) | [VALIDATION](VALIDATION.md) 23, 24 |
| 6 | Open source end to end and free to run: the public demo is a static site with a hosted solver on free credits, and the live system runs from one Docker Compose file. The one paid service, Superlinked SIE for bill photos, is optional, and the demo replays its recorded answers offline. | [Run it locally](../README.md#run-it-locally) | [VALIDATION](VALIDATION.md) 26 · `test_deploy.py` (the Compose site serves the web app and the API) |
| 7 | The foundry pays only from the saving measured on its bills: 20% of the lower bound of the 90% interval, not of the point estimate, so Rs 7,43,375 for the year on Kolhapur medium (20% of Rs 37.17 lakh); the lower bound sits above the true saving in 5 of 100 simulated years over the fleet and in 19 of 100 on Kolhapur medium. | [Methodology 12](METHODOLOGY.md#12-savings-are-measured-from-later-bills-with-an-interval) | [VALIDATION](VALIDATION.md) 20 |
| 8 | Checks the auditor runs, each by re-billing the unit's own year before Galai: raising the contract demand from 1,650 to 1,710 kVA ends Rs 15,930 of overrun charges and saves Rs 15,930 a year net, after 2 overruns in FY2025-26, one short of the 3 that let the utility revise it to the year's highest; a power factor of 0.99 prices at Rs 22.0 lakh a year for Rs 5.6 lakh, on synthetic power factors, so it shows the method, not a measured gain. | [What the owner, the auditor and the cluster get](RESULTS.md#what-the-owner-the-auditor-and-the-cluster-get) · [Methodology 8](METHODOLOGY.md#8-contract-demand-and-power-factor-are-priced-by-re-billing-the-same-months) · video [2:57](https://youtu.be/N5JG1GZEt2I?t=177) | [VALIDATION](VALIDATION.md) 14, 15 |
| 9 | Who it pays for: shops with spare melt capacity and a moulding line that can change its pace. Above 40% melt-capacity utilisation, with one crucible at a time or a near-rigid moulding line, the plan's saving can fall under 1.5% (5 of 8 such cases in the sweeps). The app shows each unit's level and its reason on the unit's benefit card; for such a shop the docs suggest starting with the auditor's checks, which do not depend on moving heats. | [Who Galai pays for](RESULTS.md#who-galai-pays-for) | `docs/readme_numbers.py --check` |

Code and tests, by row:

1. Code: `sim/src/galai/calibrate.py`, `sim/src/galai/bill.py`. Tests: `sim/tests/test_calibrate.py::test_recovers_known_settings`, `sim/tests/test_fleet.py::test_year_and_calibration`.
2. Code: `docs/install_costs.json`, `docs/readme_numbers.py` (`live_meter`). Tests: `sim/tests/test_readme_numbers.py::test_install_costs_add_up_and_pay_back`.
3. Code: `sim/src/galai/bill_reader.py`, `sim/src/galai/sie.py`. Tests: `sim/tests/test_bill_reader.py::test_sie_input_verdict`, `sim/tests/test_bill_reader.py::test_data_file_is_what_the_fixture_gives`.
4. Code: `web/src/views/supervisor/voice/parse.ts`. Tests: `web/src/test/voice-parse.test.ts`, `web/e2e/static.spec.ts` (typed sentence).
5. Code: `web/src/views/supervisor/`, `web/src/locales/`. Tests: `web/e2e/static.spec.ts`.
6. Code: `deploy/compose.yaml`. Tests: `sim/tests/test_deploy.py::test_site_serves_web_and_api`.
7. Code: `sim/src/galai/mv.py`. Tests: `sim/tests/test_mv.py::test_invoice_at_any_share`.
8. Code: `sim/src/galai/contract.py`, `sim/src/galai/apfc.py`. Tests: `sim/tests/test_contract.py::test_year_is_the_bill_engine`, `sim/tests/test_apfc.py::test_kvah_row_is_the_bill_engine_at_both_pfs`.
9. Code: `sim/src/galai/fleet.py` (`benefit`, `BENEFIT_RULE`), `docs/readme_numbers.py` (`who_pays`). Tests: `sim/tests/test_readme_numbers.py` (`test_who_pays_is_a_feasibility_limit`).

## Sustainability

| # | Evidence | See it | Checked in |
|---|---|---|---|
| 1 | Galai finds each unit's retrofits, ranks them by payback and drafts the pre-DPR for ADEETIE finance: the package clears ADEETIE's 10% energy test on 5 of 5 units. On the model foundry its three retrofits (a furnace lid, a compressor drive and an IGBT furnace supply) cut energy and CO₂ per tonne 10.8%; the cut is the equipment's, not the plan's. | [Results in detail](RESULTS.md) · video [2:57](https://youtu.be/N5JG1GZEt2I?t=177) | [VALIDATION](VALIDATION.md) 29 |
| 2 | Galai's plan moves flexible melting into the solar hours. As a sensitivity, under three public hourly grid shapes (Grid-India all-India; MSLDC's MSEDCL area, November and May), the plan on existing shifts moves CO₂ per tonne by −1.9% to −2.7%. The claim stays on CEA's flat factor, under which it is 0%. These are average, not marginal, factors, and Maharashtra's 2025 peak came in solar hours, so this is no peak benefit. | [Methodology 10](METHODOLOGY.md#10-value-to-the-grid-uses-mercs-published-prices-and-claims-no-peak-cut) |  |
| 3 | Galai's per-heat prompts (holding, tap overshoot, part power, slow charge) cut kWh per tonne 0.4 to 2.4% in the simulated pilot at the middle setting, if followed as assumed, and 0.2 to 3.1% across the swept settings (ASSUMPTION: prompt effects 25% to 75% of holding and part-power minutes and 50% to 100% of tap overshoot, follow-through 40% to 80%). A real pilot measures it by switchback; on Agra night the interval reaches zero. The plan alone adds no energy per tonne. | [Methodology 7](METHODOLOGY.md#7-the-saving-holds-on-bad-days-and-in-a-simulated-pilot) | [VALIDATION](VALIDATION.md) 18 |
| 4 | Stated plainly: the plan alone adds no energy per tonne (kWh per tonne 0%), and the energy and CO₂ cut is claimed for the retrofits only. | [Results in detail](RESULTS.md) | [VALIDATION](VALIDATION.md) 6 |
| 5 | Kolhapur-Sangli, scaled bottom-up: 5.8 to 33.3 MW moved out of the evening peak, worth Rs 1.2 to 7.0 crore a year to the grid at the rates MERC allowed; not a cut in the state peak. | [What the owner, the auditor and the cluster get](RESULTS.md#what-the-owner-the-auditor-and-the-cluster-get) · [Methodology 9, 10](METHODOLOGY.md#9-cluster-figures-are-ranges-scaled-from-two-units) · video [3:18](https://youtu.be/N5JG1GZEt2I?t=198) | [VALIDATION](VALIDATION.md) 16 |
| 6 | Rooftop solar is credited to the roof: 288 kWp saves Rs 30.8 lakh a year, and Galai credits itself nothing for melting into it. | [What the owner, the auditor and the cluster get](RESULTS.md#what-the-owner-the-auditor-and-the-cluster-get) | [VALIDATION](VALIDATION.md) 19 |

Code and tests, by row:

1. Code: `sim/src/galai/views.py`, `sim/src/galai/evaluate.py`. Tests: `sim/tests/test_views.py::test_audit_package_and_adeetie`.
2. Code: `sim/src/galai/co2_hourly.py`, `sim/src/galai/evaluate.py` (`hourly_ci`). Tests: `sim/tests/test_co2_hourly.py`, `sim/tests/test_readme_numbers.py` (`test_co2_timing_is_a_sensitivity_beside_the_flat_claim`).
3. Code: `sim/src/galai/pilot.py`, `sim/src/galai/losses.py`. Tests: `sim/tests/test_readme_numbers.py` (`test_prompts_kwh_share_per_unit`).
4. Code: `sim/src/galai/evaluate.py`. Tests: `sim/tests/test_results.py::test_every_plan_in_results_obeys_the_shop_floor`.
5. Code: `sim/src/galai/grid.py`, `sim/src/galai/views.py`. Tests: `sim/tests/test_grid.py::test_the_same_load_is_worth_nothing`.
6. Code: `sim/src/galai/solar.py`. Tests: `sim/tests/test_solar.py::test_attribution_adds_up_and_credits_the_sun`.

<!-- /numbers:rubric-map -->

## Schneider Electric in Galai

- **The meter.** Galai's meter path follows Schneider's published register list for the EasyLogic EM6400NG ([v1040, Internet Archive copy](http://web.archive.org/web/20210416082256/https://download.schneider-electric.com/files?p_enDocType=Firmware&p_File_Name=Public_EM6400_PM2xxx+PMC+Register+List_v1040.xls&p_Doc_Ref=PM2100_PM2200_Register_List)). In the demo a simulated meter serves that list over Modbus, and a gateway reads it and refuses any meter whose Product ID is not an EM6400NG's. A real EM6400NG speaks Modbus RTU over RS485 only, so it would connect through an EGX300-class gateway or the gateway's RTU path on a serial port. Code: `sim/src/galai/rig/registers.py`; test: `sim/tests/test_rig.py::test_map_follows_the_list`.
- **The layers.** [ARCHITECTURE.md](ARCHITECTURE.md) draws Galai in EcoStruxure's three layers, as Schneider names them: connected products, edge control, and apps, analytics and services ([Schneider Electric's EcoStruxure architecture overview](https://web.archive.org/web/20260420004015/https://www.productinfo.schneider-electric.com/nadigest/5c51d645347bdf0001f1f280/Master/17729_MAIN%20%28bookmap%29_0000085940.xml/$/IoT-enabledArchitectureAndPlatform-1F8237D3), Internet Archive copy of 20 Apr 2026). Galai sits in the apps and analytics layer.
- **Product classes.** Each audit finding Schneider has a product for is named by its class, with a public source: an EM6400NG-class meter, an EGX300-class gateway, a VarSet-class detuned capacitor bank for power factor, an Altivar-class drive for the compressor, and Power Monitoring Expert-class monitoring once every feeder is metered; the full table, with PowerTag-class feeder sensors, is in [schneider_classes.json](schneider_classes.json). The README carries the short map, under For the judges.
- **Galai's outputs as registers.** With `--publish-port`, the gateway also serves Galai's outputs as a read-only Modbus TCP device: the next heat to switch on, the demand alert, the rupees at risk this month and the planned kVA ([galai_registers.md](galai_registers.md)). Monitoring software that reads a generic Modbus device, such as EcoStruxure Power Monitoring Expert through its Device Type Editor, could show them beside the meter. Code: `sim/src/galai/rig/outputs.py`; test: `sim/tests/test_rig_outputs.py`.
- **What we do not claim.** Galai is not an EcoStruxure product and has not been tested with Power Monitoring Expert or any other Schneider software. No physical meter has been read yet.

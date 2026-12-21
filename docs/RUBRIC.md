# How Galai meets the judging criteria

The round is judged on five criteria. For each one, this page lists the claims Galai makes and where each can be read, watched and checked: the README section, the slide of the Phase 2 deck, the chapter of the [demo video](https://youtu.be/N5JG1GZEt2I), the code, the test, and the section of [VALIDATION.md](VALIDATION.md) that gives the command to run it.

Every figure below is read from the generated data files by `docs/readme_numbers.py`, the same script that writes the README's figures; none is typed by hand. The five units are synthetic, built from published cluster audits, and the meter is simulated. A row marked (coming) is being built and has no evidence yet.

<!-- numbers:rubric-map (docs/readme_numbers.py writes this block; do not edit by hand) -->

## Impact and measurability (25 points)

| Evidence | README | Deck | Video | Code | Test | VALIDATION |
|---|---|---|---|---|---|---|
| The plan alone cuts energy charges per tonne by 3.6% on the model foundry, Rs 13.1 lakh a year, with no new equipment, against a usual day held to the same shop-floor rules. | [Results in detail](../README.md#results-in-detail) | 5 | [0:00](https://youtu.be/N5JG1GZEt2I?t=0) | `sim/src/galai/evaluate.py`, `sim/src/galai/baselines.py` | `sim/tests/test_results.py::test_every_plan_in_results_obeys_the_shop_floor` | 4, 6 |
| It holds on bad days: over 1,000 disturbed days per unit, re-planned as they happen, energy charges per tonne fall 1.1% to 3.4% and the whole bill 0.9% to 3.1% a month on all five units. | [The evidence](../README.md#the-evidence) | 9 | [2:05](https://youtu.be/N5JG1GZEt2I?t=125) | `sim/src/galai/simulator.py`, `sim/src/galai/fleet.py` | `sim/tests/test_simulator.py::test_disturbed_days_keep_the_floor` | 7 |
| Measured the way an M&V auditor measures (IPMVP Option C, bills only): Rs 42.2 lakh avoided in a year on Kolhapur medium, 90% interval Rs 35.8 to 48.6 lakh, with the simulated truth, Rs 39.2 lakh, inside it. | [The evidence](../README.md#the-evidence) | 11 | [2:35](https://youtu.be/N5JG1GZEt2I?t=155) | `sim/src/galai/mv.py` | `sim/tests/test_mv.py::test_recovers_a_known_saving` | 20 |
| A simulated pilot judged by a rule fixed before it ran: cost per tonne falls on 5 of 5 units, every 95% interval clear of zero. | [Results in detail](../README.md#results-in-detail) | 11 |  | `sim/src/galai/pilot.py` | `sim/tests/test_pilot.py::test_pilot_output_repeats_byte_for_byte_and_has_the_split` | 18 |
| The auditor's workbench finds money on the bill itself: a contract demand of 1,720 kVA ends the overrun charge, and a power factor of 0.99 costs Rs 5.6 lakh once and saves Rs 21.8 lakh a year, each priced by re-billing the unit's own months. | [For the owner, the auditor and the cluster](../README.md#for-the-owner-the-auditor-and-the-cluster) | 12 | [2:57](https://youtu.be/N5JG1GZEt2I?t=177) | `sim/src/galai/contract.py`, `sim/src/galai/apfc.py` | `sim/tests/test_contract.py::test_year_is_the_bill_engine`, `sim/tests/test_apfc.py::test_kvah_row_is_the_bill_engine_at_both_pfs` | 14, 15 |

## Problem (20 points)

| Evidence | README | Deck | Video | Code | Test | VALIDATION |
|---|---|---|---|---|---|---|
| The tariff flipped: the night pattern shops built for the old MSEDCL tariff cost Rs 12,281 a tonne against Rs 13,402 for a two-shift day; under FY2026-27 it costs Rs 13,361 against Rs 12,824, 4.2% dearer. | [The tariff moved](../README.md#the-tariff-moved) | 2 | [0:00](https://youtu.be/N5JG1GZEt2I?t=0) | `sim/src/galai/tariffs/`, `sim/src/galai/tariff.py` | `sim/tests/test_tariff.py::test_slot_prices_agree_with_the_bill` | 2, 12 |
| The tariff model is checked on a real public MSEDCL HT bill: Rs 3,54,798.96 rebuilt to the paisa, and 30 of 31 printed lines across three public bills. | [The evidence](../README.md#the-evidence) | 7 | [2:05](https://youtu.be/N5JG1GZEt2I?t=125) | `sim/src/galai/bill.py`, `sim/src/galai/tariff.py` | `sim/tests/test_tariff.py::test_msedcl_rebuilds_dec_2025_bill`, `sim/tests/test_bill.py::test_parsed_bill_reconciles_to_the_paisa` | 1 |
| The obvious fix fails on the shop floor: melting everything when the cheap band opens lifts billed demand from 1,238 to 1,619 kVA, nets Rs 2.2 lakh a year against Galai's Rs 13.1 lakh, and breaks the moulding line. | [Why the obvious rule falls short](../README.md#why-the-obvious-rule-falls-short) | 3 | [0:51](https://youtu.be/N5JG1GZEt2I?t=51) | `sim/src/galai/baselines.py`, `sim/src/galai/rules.py` | `sim/tests/test_results.py::test_baseline_obeys_the_shop_floor_in_every_sweep` | 6 |

## Architecture and design (20 points)

| Evidence | README | Deck | Video | Code | Test | VALIDATION |
|---|---|---|---|---|---|---|
| Three layers, as Schneider's EcoStruxure names them: an energy meter on Schneider's published EM6400NG register list (78 registers, each checked against the list), a Modbus gateway on the shop floor, and Galai in the apps and analytics layer. The meter is simulated. | [How it works](../README.md#how-it-works) | 6 | [1:17](https://youtu.be/N5JG1GZEt2I?t=77) | `sim/src/galai/rig/registers.py`, `sim/src/galai/rig/gateway.py` | `sim/tests/test_rig.py::test_map_follows_the_list`, `sim/tests/test_rig.py::test_gateway_reads_equal_simulator_truth` | 11 |
| A MILP planner (PuLP and HiGHS) whose plans are priced by a separate evaluator and checked by separate shop-floor rules: 20 of 20 scenario plans proven optimal, and the solver's objective equals the evaluator's price. | [How it works](../README.md#how-it-works) | 6 | [0:25](https://youtu.be/N5JG1GZEt2I?t=25) | `sim/src/galai/milp.py`, `sim/src/galai/evaluate.py`, `sim/src/galai/rules.py` | `sim/tests/test_planning.py::test_solver_plans_pass_the_independent_rules`, `sim/tests/test_planning.py::test_solver_objective_matches_the_evaluator` | 2, 4, 5, 10 |
| On a live day: at 11:30 the demand alert prices a start at Rs 2,66,536 this month and says wait 15 minutes; a furnace trip is re-planned, proven, and 15 of 15 heats still tap. | [A live day](../README.md#a-live-day-warn-first-re-plan-when-something-breaks) | 8 | [1:17](https://youtu.be/N5JG1GZEt2I?t=77) | `sim/src/galai/planning.py` (`replan`, `md_alert`), `sim/src/galai/rig/driver.py` | `sim/tests/test_rig.py::test_fault_replans_within_3s`, `sim/tests/test_rig.py::test_demo_scenario_alert_on_cue` | 11, 13 |
| One command rebuilds every data file, and the same inputs give the same files to the byte. | [Regenerate the numbers and run the tests](../README.md#regenerate-the-numbers-and-run-the-tests) | 13 |  | `scripts/reproduce.sh` | `sim/tests/test_fleet.py::test_fleet_build_is_reproducible` | 8 |
| A live solver behind the public demo, so a visitor re-plans a day in the browser. (coming) | | | | | | |

## Feasibility and affordability (20 points)

| Evidence | README | Deck | Video | Code | Test | VALIDATION |
|---|---|---|---|---|---|---|
| Galai starts from what a unit already has (its bills, nameplates, shifts and tonnage) and no new sensors: given only a year of bills, calibration recovers the settings inside its stated range on 5 of 5 units. | [How it works](../README.md#how-it-works) | 7 | [2:05](https://youtu.be/N5JG1GZEt2I?t=125) | `sim/src/galai/calibrate.py`, `sim/src/galai/bill.py` | `sim/tests/test_calibrate.py::test_recovers_known_settings`, `sim/tests/test_fleet.py::test_year_and_calibration` | 3 |
| The supervisor's screens run on a phone, from a share link with no login, in English, Hindi and Marathi, and print as a sheet for the shop floor. | [Tomorrow's plan on the supervisor's phone](../README.md#tomorrows-plan-on-the-supervisors-phone) | 4 | [0:25](https://youtu.be/N5JG1GZEt2I?t=25) | `web/src/views/supervisor/`, `web/src/locales/` | `web/e2e/static.spec.ts` | 23, 24 |
| Open source end to end, nothing paid: the public demo is a static site, and the live system runs from one Docker Compose file. | [Run it locally](../README.md#run-it-locally) | 14 |  | `deploy/compose.yaml` | `sim/tests/test_deploy.py::test_site_serves_web_and_api` |  |
| The foundry pays only from the saving measured on its bills, invoiced on the lower bound of the interval: Rs 7,15,679 for the year on Kolhapur medium at a 20% share. |  | 14 |  | `sim/src/galai/mv.py` | `sim/tests/test_mv.py::test_invoice_at_any_share` | 20 |
| A bill reader for a photo or any PDF, accepted only when the bill engine reproduces it to the paisa. (coming) | | | | | | |

## Sustainability (15 points)

| Evidence | README | Deck | Video | Code | Test | VALIDATION |
|---|---|---|---|---|---|---|
| With the retrofit package Galai ranks, energy and CO₂ per tonne fall 10.4% on the model foundry, and the package clears ADEETIE's 10% energy test on 5 of 5 units. | [Results in detail](../README.md#results-in-detail) | 10 | [2:57](https://youtu.be/N5JG1GZEt2I?t=177) | `sim/src/galai/views.py`, `sim/src/galai/evaluate.py` | `sim/tests/test_views.py::test_audit_package_and_adeetie` |  |
| Stated plainly: the plan alone moves cost, not energy (kWh per tonne +0.6%), so the energy and CO₂ cut is claimed for the retrofits only. | [Results in detail](../README.md#results-in-detail) | 13 |  | `sim/src/galai/evaluate.py` | `sim/tests/test_results.py::test_every_plan_in_results_obeys_the_shop_floor` | 6 |
| Kolhapur-Sangli, scaled bottom-up: 8.6 to 33.3 MW moved out of the evening peak, worth Rs 1.3 to 7.0 crore a year to the grid at the rates MERC allowed; not a cut in the state peak. | [For the owner, the auditor and the cluster](../README.md#for-the-owner-the-auditor-and-the-cluster) | 12 | [3:18](https://youtu.be/N5JG1GZEt2I?t=198) | `sim/src/galai/grid.py`, `sim/src/galai/views.py` | `sim/tests/test_grid.py::test_the_same_load_is_worth_nothing` | 16 |
| Rooftop solar is credited to the roof: 288 kWp saves Rs 30.8 lakh a year, and Galai credits itself nothing for melting into it. | [For the owner, the auditor and the cluster](../README.md#for-the-owner-the-auditor-and-the-cluster) |  |  | `sim/src/galai/solar.py` | `sim/tests/test_solar.py::test_attribution_adds_up_and_credits_the_sun` | 19 |

<!-- /numbers:rubric-map -->

## Schneider Electric in Galai

- **The meter.** Galai's meter path follows Schneider's published register list for the EasyLogic EM6400NG ([v1040, Internet Archive copy](http://web.archive.org/web/20210416082256/https://download.schneider-electric.com/files?p_enDocType=Firmware&p_File_Name=Public_EM6400_PM2xxx+PMC+Register+List_v1040.xls&p_Doc_Ref=PM2100_PM2200_Register_List)). In the demo a simulated meter serves that list over Modbus, and a gateway reads it and refuses any meter whose Product ID is not an EM6400NG's. A real EM6400NG-class meter connects by changing the gateway's address. Code: `sim/src/galai/rig/registers.py`; test: `sim/tests/test_rig.py::test_map_follows_the_list`.
- **The layers.** [ARCHITECTURE.md](ARCHITECTURE.md) draws Galai in EcoStruxure's three layers, as Schneider names them: connected products, edge control, and apps, analytics and services ([Schneider Electric's EcoStruxure architecture overview](https://web.archive.org/web/20260420004015/https://www.productinfo.schneider-electric.com/nadigest/5c51d645347bdf0001f1f280/Master/17729_MAIN%20%28bookmap%29_0000085940.xml/$/IoT-enabledArchitectureAndPlatform-1F8237D3), Internet Archive copy of 20 Apr 2026). Galai sits in the apps and analytics layer.
- **What we do not claim.** Galai is not an EcoStruxure product and connects to no Schneider software. No physical meter has been read yet.

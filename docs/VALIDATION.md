# Validation

Each claim Galai makes, the test or file that backs it, the command to check it, and what it gives. How the model works is in [METHODOLOGY.md](METHODOLOGY.md).

Every result here is a simulation on synthetic units: no foundry has shared bills or load data with us, and the demo meter is simulated. Numbers in the "Result" column come from the data files the code generates (`data/results.json`, `data/fleet.json`, `data/views.json`) or from the test's own assertion; none is typed in by hand. Figures here were read from the data files at main @ 1a13b66 and are refreshed from the final files at dev freeze.

## Run everything

```bash
cd sim
uv run pytest                      # the whole suite
uv run galai simulate -o /tmp/results.json   # scenarios and sweeps
uv run galai fleet -o /tmp/fleet.json        # 5 synthetic units x 1,000 disturbed days
uv run galai views -o /tmp/views.json --fleet /tmp/fleet.json
sha256sum /tmp/results.json ../data/results.json   # and the same for fleet and views
```

Commands below run from `sim/`. `-k` picks one test by name.

**Full run at dev freeze:** TO FILL (commit, date, command, machine load, passed / skipped / failed).

Note from an earlier run (main @ 1a13b66, 2026-11-12, load average 21 on 12 threads): two wall-clock tests of the live API failed under that load and passed when run again alone; they are being made deterministic before the freeze. One test, the re-plan speed claim, runs only on an idle machine and is skipped otherwise.

## 1. The bill engine rebuilds a real bill to the paisa

| | |
|---|---|
| Claim | Our tariff model reproduces MSEDCL's public HT-IA bill for December 2025 line by line. |
| Tests | `tests/test_tariff.py::test_msedcl_rebuilds_dec_2025_bill`, `test_msedcl_dec_2025_billing_demand_as_billed`, `test_msedcl_dec_2025_billing_demand_per_order`; `tests/test_bill.py::test_parsed_bill_reconciles_to_the_paisa` |
| Command | `uv run pytest tests/test_tariff.py tests/test_bill.py -v` |
| Result | Energy, ToD, demand, wheeling, FAC, duty, tax on sale and total all equal the printed figures when rounded to the paisa (total Rs 3,54,798.96; the largest unrounded difference is 0.42 paise, on the total; the test allows 2 paise a line). Billing demand 210 kVA, as printed. The bill reader parses the same PDF (a scan with an OCR layer) into the same lines. |
| Source | `sim/tests/fixtures/bills/msedcl_ht-ia_2025-12.pdf`, from mahadiscom.in |

## 2. One set of prices everywhere

| | |
|---|---|
| Claim | The planner, the day evaluator, the monthly bill and the simulator price energy the same way. |
| Tests | `tests/test_tariff.py::test_slot_prices_agree_with_the_bill` (all five tariffs, two seasons); `tests/test_simulator.py::test_month_bill_reconciles_with_tariff_bill`, `test_calm_day_reproduces_the_evaluator`, `test_score_load_matches_score`; `tests/test_planning.py::test_solver_objective_matches_the_evaluator`; `tests/test_model.py::test_objective_equals_evaluated_energy_and_demand` |
| Command | `uv run pytest tests/test_tariff.py tests/test_simulator.py tests/test_planning.py tests/test_model.py -k "agree or reconciles or reproduces or matches or equals"` |
| Result | Slot prices and the bill agree to a relative 1e-12; an undisturbed simulated day equals the evaluator's planned day to the rupee; the solver's objective equals the evaluator's price of its plan. |

## 3. Calibration recovers known settings from bills

| | |
|---|---|
| Claim | From monthly bills and tonnage alone, calibration recovers a unit's melt energy and base load, and its reported ranges hold the truth. |
| Tests | `tests/test_calibrate.py::test_recovers_known_settings` (five shops: the archetype, a changeover supply, 70% melt use, late melting, split night shifts; 1 and 3 bills; 5 noise draws each); `tests/test_fleet.py::test_year_and_calibration` |
| Command | `uv run pytest tests/test_calibrate.py tests/test_fleet.py -v` |
| Declared tolerance (test) | One bill: melt kWh per good tonne within 4%, base load within 8%. Three bills at different tonnage: within 7% and 12%. Every case: ranges hold the truth in at least 4 of 5 draws. |
| Result on the synthetic fleet | Each unit's year before Galai (12 bills with disturbances, noise and tonnage spread) handed to calibration. Error in melt kWh per good tonne: Kolhapur medium -0.5%, Kolhapur small +1.1%, Rajkot -7.0%, Belagavi -2.1%, Agra +0.2%. Every fitted value lies inside its reported range on all five units. Confidence is "low" on all five: a 5% tolerance on reported tonnage leaves wide ranges, and we report them. |
| Data | `data/fleet.json`: `units.<unit>.calibration.error.*.pct`, `.inside_range`, `.confidence` |

## 4. Plans are proven optimal, and we say when they are not

| | |
|---|---|
| Claim | Every scenario plan in `results.json` is proven optimal by HiGHS. Live plans report whether they are proven and their gap. |
| Tests | `tests/test_planning.py::test_day_plan_is_valid_proven_and_priced_by_the_evaluator`, `test_hard_case_returns_best_plan_in_time_with_its_gap`, `test_no_plan_in_time_falls_back_to_greedy`, `test_live_budget_covers_the_whole_call`; `tests/test_milp.py::test_every_solve_runs_on_one_thread`, `test_a_multithread_solve_breaks_later_solves_until_reset` |
| Command | `uv run pytest tests/test_planning.py tests/test_milp.py` |
| Result | All 20 optimised scenario plans in `results.json` (I1, I2, I2c, I3 under five tariffs) are proven; the largest final gap is 0.008%. Optimality is read from HiGHS's status, because PuLP labels a time-limit stop "Optimal". |
| Data | `data/results.json`: `<tariff>[*].proven_optimal`, `.mip_gap` |

## 5. An independent check of every shop-floor rule

| | |
|---|---|
| Claim | Plans keep every shop-floor rule, checked by code written apart from the solver's rows. |
| Tests | `tests/test_planning.py::test_solver_plans_pass_the_independent_rules`, `test_rules_catch_a_broken_plan`, `test_greedy_plan_is_valid`, `test_supply_cap_plan_is_valid`; `tests/test_model.py` (one test per constraint: shifts past midnight, split shifts, shared and changeover supplies, contract demand, grades, SG iron, holding, cold start, moulds and floor space) |
| Command | `uv run pytest tests/test_planning.py tests/test_model.py` |
| Result | `rules.violations` is empty for every plan the tests make, and it flags a plan broken on purpose. |

## 6. The baseline is held to the same rules

| | |
|---|---|
| Claim | Savings are measured against a usual day that obeys every rule the optimiser obeys, so no saving comes from a broken baseline. |
| Tests | `tests/test_results.py::test_every_plan_in_results_obeys_the_shop_floor`, `test_baseline_obeys_the_shop_floor_in_every_sweep` |
| Command | `uv run pytest tests/test_results.py` |
| Result | In `results.json`, `breaks_rules` is empty for B1, B2 and every Galai plan. The naive rule R1 ("melt back to back when the cheap hours open") breaks the moulding line by design and is labelled `breaks_rules: ["moulds"]`. |

## 7. The saving holds up over 1,000 disturbed days

| | |
|---|---|
| Claim | Re-planned days keep most of the energy saving when heats run long, the feeder trips, furnaces trip and the moulding line stops. |
| Tests | `tests/test_simulator.py::test_disturbed_days_keep_the_floor`, `test_draws_are_common_and_deterministic`, `test_guard_holds_the_month_not_the_planned_peak`, `test_every_replan_is_told_the_month_so_far`, `test_disturbed_days_summary` |
| Command | `uv run pytest tests/test_simulator.py`; full run: `uv run galai fleet` |
| Result | 1,000 operating days per unit, every policy meeting the same disturbances, Galai's re-plans against the usual day (headline "guard" reading). Saving in energy charges per tonne, mean (5th to 95th percentile): Kolhapur medium 3.3% (0.0 to 6.5), Kolhapur small 2.8% (0.0 to 5.9), Rajkot 4.7% (2.0 to 7.9), Belagavi 1.1% (-1.2 to 3.4), Agra 2.1% (-0.1 to 4.5). kWh per tonne moves by less than 0.3% on every unit. Benefit as Galai states it up front: good, good, good, moderate, low. Whole-bill savings are reported beside these in the file; Agra's is negative (-0.7%), and the file says why. |
| Data | `data/fleet.json`: `units.<unit>.disturbed_days.guard.policies.replan.energy_rs_t_saving_pct`, `.kwh_t_saving_pct`, `.bill_rs_t_saving_pct`; `units.<unit>.benefit` |

## 8. The same inputs give the same files, to the byte

| | |
|---|---|
| Claim | The data files do not depend on machine load or timing. |
| Tests | `tests/test_fleet.py::test_fleet_build_is_reproducible` (two builds are identical to the byte, and no wall-clock time is in `fleet.json`); `tests/test_planning.py::test_node_limit_gives_the_same_plan_whatever_the_clock`; `tests/test_simulator.py::test_draws_are_common_and_deterministic` |
| How | Scenario plans are solved to proven optimality; disturbed-day re-plans stop after a fixed number of branch-and-bound nodes (100 per re-plan, 20,000 per standing plan), never at a time limit; random draws use a fixed seed (0). Wall-clock times go to `data/fleet_timing.json`, outside the compared files. |
| Result | TO FILL at dev freeze: regenerate all three files on the final tip and compare byte for byte. Pre-check on main @ 1a13b66 (2026-11-12, niced and pinned to 6 CPUs, a different machine load from the original run): `fleet.json` regenerated byte-identical (5 units x 1,000 days; sha256 3c37ee52...); `results.json` regenerated with every value equal, the one difference being `generated_s`, the run's own wall-clock time, which is being moved out of the file before the freeze. |

## 9. The old model still reproduces

| | |
|---|---|
| Claim | Every change to the model is explained against a fixed reference. |
| Test | `tests/test_v1_fixture.py::test_v1_numbers_reproduced` |
| Result | The first version of the archetype, run through today's code, reproduces every frozen MSEDCL number to the rupee (`data/results.json`: `v1_fixture`). The corrected archetype's numbers differ from it for reasons stated in the commit history and in PRODUCT.md 7.1. |

## 10. "Why this time" is honest

| | |
|---|---|
| Claim | For each heat, Galai says what moving it one slot earlier or later would cost, or which rule blocks it. |
| Test | `tests/test_planning.py::test_why_this_time`, `test_why_this_time_prices_the_month` |
| Result | On a proven plan, no allowed one-slot move is cheaper; every blocked move names its rule. |

## 11. The meter path reads what was drawn

| | |
|---|---|
| Claim | A gateway reading a Modbus meter gets the energy the shop drew, interval by interval. |
| Tests | `tests/test_rig.py::test_map_follows_the_list` (78 registers against Schneider's published EM6400NG list), `test_gateway_reads_equal_simulator_truth`, `test_gateway_keeps_every_quarter_hour_at_speed`, `test_rtu_over_a_virtual_serial_cable`, `test_fault_replans_within_3s`; `tests/test_meter.py::test_round_trip_and_bills` |
| Result | Every 15-minute interval read over Modbus matches what the simulated meter integrated, within 1 Wh (the INT64 registers count whole watt-hours). Meter CSVs round-trip to the same bills. The meter is simulated; no physical meter has been read. |

## 12. Every value has a source

| | |
|---|---|
| Claim | Every parameter carries a source or an ASSUMPTION label. |
| Tests | `tests/test_fleet.py::test_every_value_has_a_source`; `tests/test_tariff.py::test_library_files_load` (a tariff without provenance for its energy charge, demand charge, unit, ToD or billing-demand rule does not load) |
| Where | `sim/src/galai/params.py` (archetype sheet, sources inline), `sim/src/galai/tariffs/*/*.json` (`provenance`), `fleet.SOURCES` |

## What is not validated

- No test uses a real foundry's bills or load data: we have none.
- No physical meter has been read.
- The moulding line's flexibility and the supervisor's behaviour with late heats are modelled, not observed; both are swept or reported both ways.
- Every tCO2 figure uses the CEA CO2 Baseline Database v22.0 (Aug 2026) FY2025-26 weighted average, 0.675 tCO2/MWh (User Guide Table S, p.6); v21's 0.710 gave figures about 5% higher. The hourly CO2 figures rest on our own grid profile, not an official hourly factor, and are never claimed.

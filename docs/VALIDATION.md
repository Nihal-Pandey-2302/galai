# Validation

Each claim Galai makes, the test or file that backs it, the command to check it, and what it gives. How the model works is in [METHODOLOGY.md](METHODOLOGY.md).

Every result here is a simulation on synthetic units: no foundry has shared bills or load data with us, and the demo meter is simulated. Numbers in the "Result" column come from the data files the code generates (`data/results.json`, `data/fleet.json`, `data/views.json`) or from the test's own assertion; none is typed in by hand. Figures here were read from the data files at main @ 610e1c8 (13 Nov 2026), and the simulated pilot's from `data/pilot.json` at main @ 7d52b11 (13 Nov 2026; the other data files did not change between the two); every figure is checked again on the final files at dev freeze.

## Run everything

```bash
cd sim
uv run pytest                      # the whole suite
uv run galai simulate -o /tmp/results.json   # scenarios and sweeps
uv run galai fleet -o /tmp/fleet.json        # 5 synthetic units x 1,000 disturbed days
uv run galai views -o /tmp/views.json --fleet /tmp/fleet.json
uv run galai heats-validate -o /tmp/heats_validation.json   # per-heat analytics on a holdout
sha256sum /tmp/results.json ../data/results.json   # and the same for fleet and views
```

`scripts/reproduce.sh` runs all of it from a clean clone, then the data step a second time, and compares every file byte for byte (about 4 h on a 12-thread laptop with 6 workers; `--pilot` adds the pilot's 6 h re-run).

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
| Result | All 20 optimised scenario plans in `results.json` (I1, I2, I2c, I3 under five tariffs) are proven; the largest final gap is 0.010%. Optimality is read from HiGHS's status, because PuLP labels a time-limit stop "Optimal". |
| Data | `data/results.json`: `<tariff>[*].proven_optimal`, `.mip_gap` |

## 5. An independent check of every shop-floor rule

| | |
|---|---|
| Claim | Plans keep every shop-floor rule, checked by code written apart from the solver's rows. |
| Tests | `tests/test_planning.py::test_solver_plans_pass_the_independent_rules`, `test_rules_catch_a_broken_plan`, `test_greedy_plan_is_valid`, `test_supply_cap_plan_is_valid`; `tests/test_model.py` (one test per constraint: shifts past midnight, split shifts, shared and changeover supplies, contract demand, grades, SG iron, holding, cold start, moulds and floor space; `test_holding_kw_depends_on_the_lid`); `tests/test_cd_headroom.py` (the cap is the contract demand less its headroom; heats come before the headroom, never before the contract demand; the usual day keeps none) |
| Command | `uv run pytest tests/test_planning.py tests/test_model.py` |
| Result | `rules.violations` is empty for every plan the tests make, and it flags a plan broken on purpose. Holding is 88.0 kW on the archetype's open baths (`results.json` `shop.hold_kw`), the same in the planner, the evaluator and the simulator. |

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
| Tests | `tests/test_simulator.py::test_disturbed_days_keep_the_floor`, `test_draws_are_common_and_deterministic`, `test_guard_holds_the_month_not_the_planned_peak`, `test_every_replan_is_told_the_month_so_far`, `test_disturbed_days_summary`, `test_galai_guard_keeps_the_contract_demand_headroom` |
| Command | `uv run pytest tests/test_simulator.py`; full run: `uv run galai fleet` |
| Result | 1,000 operating days per unit, every policy meeting the same disturbances, Galai's re-plans against the usual day (headline "guard" reading). Saving in energy charges per tonne, mean (5th to 95th percentile): Kolhapur medium 3.0% (0.0 to 6.3), Kolhapur small 3.0% (0.2 to 6.4), Rajkot 3.4% (1.2 to 6.3), Belagavi 1.1% (-0.4 to 2.9), Agra 1.2% (0.0 to 3.0). Whole bill, mean over the 41 months: 3.1%, 2.3%, 2.9%, 0.9%, 1.1% (without the guard: 7.1%, 2.3%, 3.7%, 0.9%, 3.4%). The mean kWh per tonne moves by less than 0.7% on every unit. Heats not melted per day, re-planned against the usual day: 0.045 against 0.094, 0.165 against 0.192, 0.002 against 0.030, 0.004 against 0.023, 0.126 against 0.145: re-planning loses fewer heats on every unit. The plan followed as written, with no re-plan, loses more than the usual day on Belagavi (0.049) and Agra (0.153). Benefit as Galai states it up front: good, good, good, moderate, moderate. |
| Data | `data/fleet.json`: `units.<unit>.disturbed_days.<guard or no_guard>.policies.<usual, plan or replan>.energy_rs_t_saving_pct`, `.kwh_t_saving_pct`, `.bill_rs_t_saving_pct`, `.heats_short_per_day`; `units.<unit>.benefit` |

## 8. The same inputs give the same files, to the byte

| | |
|---|---|
| Claim | The data files do not depend on machine load or timing. |
| Tests | `tests/test_fleet.py::test_fleet_build_is_reproducible` (two builds are identical to the byte, and no wall-clock time is in `fleet.json`); `tests/test_planning.py::test_node_limit_gives_the_same_plan_whatever_the_clock`; `tests/test_simulator.py::test_draws_are_common_and_deterministic` |
| How | Scenario plans are solved to proven optimality; disturbed-day re-plans stop after a fixed number of branch-and-bound nodes (100 per re-plan, 20,000 per standing plan), never at a time limit; random draws use a fixed seed (0). Wall-clock times go to `data/fleet_timing.json` and `data/results_timing.json`, outside the compared files. |
| Result | TO FILL at dev freeze: regenerate all three files on the final tip and compare byte for byte. Pre-check on main @ 1a13b66 (2026-11-12, niced and pinned to 6 CPUs, a different machine load from the original run): `fleet.json` regenerated byte-identical (5 units x 1,000 days; sha256 3c37ee52...); `results.json` regenerated with every value equal, the one difference being `generated_s`, the run's own wall-clock time, since moved out of the file to `data/results_timing.json`. |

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

## 13. Plans never cost more than the shop's own day, and re-plans do not drift

| | |
|---|---|
| Claim | A plan is never worse, on the day's own objective, than the usual day or a greedy rule-keeping plan; a plan made ahead keeps the usual day's pace of started heats; a re-plan with nothing changed keeps the cost of the plan it replaces. |
| Tests | `tests/test_planning.py::test_a_plan_dearer_than_the_floor_is_replaced`, `test_no_plan_at_all_returns_the_better_floor`, `test_the_floor_ranks_on_the_days_own_objective`, `test_a_plan_made_ahead_keeps_the_usual_days_pace`, `test_plans_made_ahead_keep_slack_after_each_heat`, `test_replan_runs_a_heat_into_overtime_rather_than_drop_it`, `test_supervisor_counts_moulds_ready`; `tests/test_rig.py::test_a_replan_with_nothing_changed_keeps_the_mornings_cost` |
| Command | `uv run pytest tests/test_planning.py tests/test_rig.py -k "floor or pace or slack or overtime or moulds or nothing_changed"` |
| Result | On Kolhapur medium's demo day, a re-plan with nothing changed, pressed every 15 minutes from 07:07 to 22:07, keeps the morning's cost on all 61 presses (before the moulds-estimate fix, 28 of 61 priced the day up to Rs 1,314 below the plan they replaced). The pace rule (k = 0) was chosen on development days against a rule fixed before; section 7's 1,000 days are out of sample. |

## 14. The contract-demand recommendation is the bill engine

| | |
|---|---|
| Claim | Each candidate contract demand is priced by re-billing the unit's own months, and only candidates that keep every month's MD inside the headroom cap are allowed. |
| Tests | `tests/test_contract.py` (`test_year_is_the_bill_engine`, `test_lower_when_billed_at_the_floor`, `test_raise_when_the_peak_passes_contract_demand`, `test_keep_when_lowering_saves_nothing_or_the_margin_is_tight`, `test_change_terms_follow_the_direction`, `test_every_tariff_codes_its_change_terms`, `test_headroom_basis_adds_up`); `tests/test_excess.py` |
| Command | `uv run pytest tests/test_contract.py tests/test_excess.py` |
| Result | On the fleet's year before Galai: raise Kolhapur medium and Agra from 1,650 to 1,720 kVA (Rs 2,575 and Rs 1,872 a year more, for no overrun charge), Belagavi from 700 to 710 kVA (no cost); keep Kolhapur small and Rajkot. |
| Data | `data/views.json`: `units.<unit>.audit.contract_demand` (`recommended_kva`, `saving_rs_year`, `max_md_kva`, `rule`) |

## 15. The power-factor row is the bill engine at both power factors

| | |
|---|---|
| Claim | Raising each month's PF to 0.99 is priced by re-billing the same months at both PFs, with each tariff's own PF clause. |
| Tests | `tests/test_apfc.py` (`test_kvah_row_is_the_bill_engine_at_both_pfs`, `test_kwh_tariff_row_counts_the_clause_and_the_demand`, `test_tnerc_low_pf_compensation`, `test_gerc_pf_adjustment`, `test_kerc_surcharge_and_rounding`, `test_kvar_textbook`, `test_row_says_where_its_pf_comes_from`) |
| Command | `uv run pytest tests/test_apfc.py` |
| Result | Kolhapur medium Rs 21.8 lakh a year for Rs 5.6 lakh (307 kVAr), Agra 13.7 for 5.3, Kolhapur small 5.8 for 1.5, Rajkot 2.0 for 3.3, Belagavi 1.2 for 2.2. The fleet's PF is synthetic (drawn around an assumed 0.95), and each row says so. |
| Data | `data/views.json`: `units.<unit>.audit.apfc` (`saving_lakh_yr`, `capex_lakh`, `added_kvar`, `pf_source`) |

## 16. Value to the grid uses published prices only, and says what it is not

| | |
|---|---|
| Claim | The energy a plan moves out of the evening is priced only with MERC's published figures, the conservative set first, and the card lists what is not claimed. |
| Tests | `tests/test_grid.py` (`test_evening_to_solar_hours_is_priced_at_each_sets_spread`, `test_an_unpriced_hour_is_swept_between_the_sets_lowest_and_highest_price`, `test_the_same_load_is_worth_nothing`, `test_cluster_scales_the_less_favourable_end_by_low_tonnage`, `test_every_source_key_resolves_and_the_text_follows_the_writing_rules`, `test_each_price_set_has_a_code_and_the_figures_its_label_names`) |
| Command | `uv run pytest tests/test_grid.py` |
| Result | Kolhapur-Sangli: Rs 1.3 to 7.0 crore a year at MERC's allowed rates (headline), Rs 6.1 to 31.8 crore at exchange prices (sensitivity); 18,062 to 70,000 MWh a year out of 17:00-24:00. Basis check: the disturbed days keep 87% and 68% of the typical day's saving per tonne on the two Kolhapur units. |
| Data | `data/views.json`: `cluster.grid` (`rs_cr_yr_by_price_set`, `evening_mwh_yr`, `reserve_window_mw`, `basis_check`, `not_claimed`) |

## 17. Per-heat analytics recover causes they never see

| | |
|---|---|
| Claim | From a meter and the heat log, each heat's kWh per tonne and its excess by cause are recovered, without the analytics reading the simulator's hidden causes. |
| Tests | `tests/test_heats.py::test_analytics_never_reads_the_truth` (fails if the analytics imports the generator), `test_attribution_recovers_the_causes_at_one_minute`, `test_site_meter_split_with_the_log`, `test_heats_inferred_without_a_log` |
| Command | `uv run pytest tests/test_heats.py`; full holdout: `uv run galai heats-validate` |
| Result | Thresholds were frozen on development seeds; on a holdout of 5 fresh seeds x 5 units (7,810 heats), the mean error of each heat's kWh per tonne is 0.05% from a furnace meter at 1 minute with the log, 1.5% from the site meter at 1 minute with the log, 4.7% from the site meter at 15 minutes. |
| Data | `data/heats_validation.json`: `modes.<mode>.holdout_all.kwh_per_t_error_pct`, `.causes`, `.unexplained_kwh_t` |

## 18. A simulated pilot, judged by a rule fixed before it ran

| | |
|---|---|
| Claim | Over 30 observed and 30 Galai days per unit, on fresh seeds, Rs per tonne falls at the headline setting fixed before the run (Level 1, mid effects, 60% follow-through, guard 60 min), with a 95% interval. |
| Tests | `tests/test_pilot.py::test_pilot_output_repeats_byte_for_byte_and_has_the_split`, `test_pilot_source_hash_moves_with_the_pilots_code_only`; the defect the re-run found: `tests/test_pilot.py::test_a_fast_heat_on_one_furnace_does_not_reject_the_next_re_plan`, `tests/test_planning.py::test_a_tap_log_after_a_fast_heat_on_one_furnace_still_re_plans`, `test_a_started_heat_is_clipped_to_the_next_logged_start_and_two_starts_in_a_slot_still_clash`, `test_an_unclipped_heat_serializes_as_before_and_a_clipped_one_round_trips` |
| Command | `uv run galai pilot --rerun -o /tmp/pilot.json` (about 6 h; the re-run, seeds 211-220; the first run is kept under `first_run` and the registered re-run on 610e1c8 under `registered_run`) |
| Result | Holds on every unit. Rs/t at the headline, 95% interval (registered run on 610e1c8 in brackets after it): Kolhapur medium -2.51% [-2.94, -2.10] (same); Kolhapur small -6.17% [-6.79, -5.53] (-6.18% [-6.81, -5.55]); Rajkot -4.91% [-5.19, -4.31] (same); Belagavi -6.09% [-6.37, -5.41] (-6.09% [-6.37, -5.40]); Agra -0.95% [-1.35, -0.62] (same). kWh/t and tCO2/t at Level 1 fall 2.1 to 2.4% on Kolhapur small, Rajkot and Belagavi (intervals exclude zero) and are inside the noise on Kolhapur medium (-0.03%) and Agra (-0.27%). Level 0 lowers Rs/t on every unit (-0.36% Agra to -4.32% Rajkot); the plan run as written -0.36% (Agra) to -3.46% (Rajkot). On Agra, Level 0 and the plan as written give the same Rs/t though Level 0 uses 0.43 kWh/t less: the energy saved is offset by a smaller off-peak rebate. Heats tapped at Level 1 and Level 0 exceed the observed period's on every unit (Level 1: 4,496 against 4,465 on Kolhapur medium, 2,395 against 2,366, 4,796 against 4,773, 4,799 against 4,783, 4,776 against 4,761); the plan as written taps 6 fewer on Belagavi. Re-plans: 0.35 to 0.51 a day, all giving a plan, 0% refused, 92.8 to 100% proven. The re-run found one defect: a logged heat that ran fast overlapped the next logged heat on its furnace, and the re-plan was refused as `furnace_busy` (registered run: 18 of 105 re-plans on Kolhapur small at Level 0); `planning.replan` now takes such a heat to have finished by the next logged start. Per-unit table and the full reading: METHODOLOGY.md section 7. |
| Data | `data/pilot.json` (`design.code` and `design.source_sha256` name the code its numbers came from) |

## 19. Solar is credited to the roof, not to Galai

| | |
|---|---|
| Claim | Rooftop PV's saving is reported as its own retrofit; Galai's increment on top is measured apart, from five cases on the same plant, and is not inflated by the sun. |
| Tests | `tests/test_solar.py` (`test_attribution_adds_up_and_credits_the_sun`, `test_no_pv_is_exactly_as_before`, `test_pv_lowers_grid_kwh_and_co2_not_total_kwh`, `test_settlement_reads_the_tariffs_net_metering_block`, `test_zero_export_objective_is_the_evaluators`, `test_the_plan_melts_into_own_solar_where_the_tariff_does_not`, `test_utc_hours_land_on_ist_quarter_hours`, `test_roof_caps_rooftop_size`, `test_investment_arithmetic`) |
| Command | `uv run pytest tests/test_solar.py` |
| Result | Kolhapur archetype, 288 kWp (the roof), zero export: rooftop PV alone Rs 30.8 lakh a year (payback 3.96 years); Galai on top Rs 13.3 lakh, of which Rs 0.0 lakh is melting into the sun. At 500 kWp: Rs 14.0 lakh and Rs 0.0 lakh, because the plan made with PV equals the plan made without it. Every plan behind these figures is proven (`plans_proven`). |
| Data | `data/results.json`: `solar.msedcl.rows[].attribution_lakh`, `.invest`, `.pv_usual`, `.pv_blind`, `.pv_aware`; `solar.msedcl.plans_proven` |

## 20. Savings measured from the bills recover a known saving

| | |
|---|---|
| Claim | The bill-based M&V (IPMVP Option C style, Guideline 14 uncertainty) recovers a saving known in advance, treats a tariff change as routine, and invoices only on the lower bound. |
| Tests | `tests/test_mv.py` (`test_recovers_a_known_saving`: on synthetic bills the true saving lies inside the 90% interval, the baseline fit has CV(RMSE) under 25% and NMBE within 0.5%, and the ToD part is known at least three times more tightly than the total; `test_tariff_change_is_not_a_saving`; `test_invoice_at_any_share`; `test_an_overrun_month_does_not_overstate_the_saving`; `test_needs_tonnage_and_enough_baseline`; `test_fit_exact_data_and_uncertainty_shape`) |
| Command | `uv run pytest tests/test_mv.py` |
| Result | Tests: as above. On 40 independent draws of the same synthetic test, 39 intervals held the true saving and the mean error was 1.4% of it (the check recorded in `mv.py`). Twelve months from April 2026 on the synthetic fleet, avoided Rs, its 90% interval, the invoice on the lower bound and the true saving per unit: TO FILL at dev freeze. |
| Data | `web/public/demo/units/<unit>.mv.json` (`total`, `invoice`, `compliance`, `truth`), written by `demo_data.mv_file` |

## 21. Learning converges to the hidden truth, and says when it cannot

| | |
|---|---|
| Claim | Estimates learned from measured heats converge to the simulator's hidden values with 90% intervals that hold them, and a 15-minute meter leaves the heat's phases at their nominal values instead of guessing. |
| Tests | `tests/test_learn.py` (`test_learning_never_reads_the_truth`, `test_converges_to_the_hidden_truth_at_one_minute`: after 8 weeks the error is below 0.02 on the heat-time factor, 0.008 on the melt-energy factor and 1 minute on holding, smaller than after week 1 and than the prior's, with at least 80% of 90% intervals holding the truth and every interval narrower than week 1's; `test_a_15_minute_meter_leaves_the_phases_at_the_nominal`; `test_apply_feeds_the_profile_and_never_compounds`; `test_margins_set_planning_slack`; `test_tracks_a_drift`) |
| Command | `uv run pytest tests/test_learn.py` |
| Result | Tests: as above, on holdout seeds only. The per-heat records it learns from are validated in section 17 (7,810 holdout heats). |

## What is not validated

- No test uses a real foundry's bills or load data: we have none.
- No physical meter has been read.
- The pilot is simulated on the synthetic fleet; its floor habits and how often a prompt is followed are assumptions, swept.
- The fleet's power factors are drawn around an assumed 0.95, so the power-factor row shows the method, not a measured gain.
- The moulding line's flexibility and the supervisor's behaviour with late heats are modelled, not observed; both are swept or reported both ways.
- Every tCO2 figure uses the CEA CO2 Baseline Database v22.0 (Aug 2026) FY2025-26 weighted average, 0.675 tCO2/MWh (User Guide Table S, p.6); v21's 0.710 gave figures about 5% higher. The hourly CO2 figures rest on our own grid profile, not an official hourly factor, and are never claimed.

# Validation

Each claim Galai makes, the test or file that backs it, the command to check it, and what it gives. It is written for a reviewer who wants to check a claim rather than take it on trust; how the model works is in [METHODOLOGY.md](METHODOLOGY.md).

Every result here is a simulation on synthetic units; the limits are stated once, in [METHODOLOGY 14](METHODOLOGY.md#14-what-the-model-cannot-show). Numbers in the "Result" lines come from the data files the code generates (`data/results.json`, `data/fleet.json`, `data/views.json`) or from the test's own assertion; none is typed in by hand.

## In two minutes

- **Prices and bills.** The bill engine rebuilds a real public MSEDCL bill to the paisa, and the planner, the evaluator and the bill use one set of prices (sections 1, 2). Bill photos and scans are accepted only when they rebuild to the paisa (section 26).
- **Plans.** Scenario plans are proven optimal and checked by an independent rule check; no plan is returned worse than the shop's usual day (sections 4, 5, 13). The greedy floor keeps the solver's slack (section 28). No plan spends more holding and cold-start energy than the usual day (section 30).
- **Bad days and later bills.** Savings hold over 1,000 disturbed days per unit; a simulated pilot was judged by a rule fixed before it ran; savings measured from later bills hold the simulated truth inside their interval (sections 7, 18, 20).
- **The live demo.** The hosted solver's waiting times are measured, and a change said or typed is read by a parser checked on a fixed phrase table (sections 25, 27).
- **Not validated.** No real foundry's bills or meter: the last section lists what the tests cannot show.

## Contents

- [Run everything](#run-everything): the commands, the last full run and the freeze run
- **Bills and prices:** [1. a real bill to the paisa](#1-the-bill-engine-rebuilds-a-real-bill-to-the-paisa) · [2. one set of prices](#2-one-set-of-prices-everywhere) · [12. a source for every value](#12-every-value-has-a-source) · [14. contract demand](#14-the-contract-demand-recommendation-is-the-bill-engine) · [15. power factor](#15-the-power-factor-row-is-the-bill-engine-at-both-power-factors)
- **Plans:** [4. proven optimal](#4-plans-are-proven-optimal-and-we-say-when-they-are-not) · [5. shop-floor rules](#5-an-independent-check-of-every-shop-floor-rule) · [6. a fair baseline](#6-the-baseline-is-held-to-the-same-rules) · [10. why this time](#10-why-this-time-is-honest) · [13. never worse than the usual day](#13-plans-never-cost-more-than-the-shops-own-day-and-re-plans-do-not-drift) · [30. the energy guard](#30-the-energy-guard-holds-on-every-plan)
- **Holding up:** [3. calibration](#3-calibration-recovers-known-settings-from-bills) · [7. 1,000 disturbed days](#7-the-saving-holds-up-over-1000-disturbed-days) · [8. byte-identical files](#8-the-same-inputs-give-the-same-files-to-the-byte) · [9. the old model](#9-the-old-model-still-reproduces) · [17. per-heat analytics](#17-per-heat-analytics-recover-causes-they-never-see) · [21. learning](#21-learning-converges-to-the-hidden-truth-and-says-when-it-cannot)
- **Measured savings:** [18. the simulated pilot](#18-a-simulated-pilot-judged-by-a-rule-fixed-before-it-ran) · [19. solar](#19-solar-is-credited-to-the-roof-not-to-galai) · [29. the retrofit package clears ADEETIE's test](#29-the-retrofit-package-clears-adeeties-energy-test-on-every-unit-on-the-basis-the-test-uses) · [20. savings from bills](#20-savings-measured-from-the-bills-recover-a-known-saving) · [16. value to the grid](#16-value-to-the-grid-uses-published-prices-only-and-says-what-it-is-not)
- **Live demo:** [25. the hosted solver](#25-the-hosted-solver-answers-in-seconds-with-the-same-planner) · [26. bill photos](#26-a-bill-photo-is-used-only-if-it-rebuilds-to-the-paisa) · [27. a change said or typed](#27-a-change-said-or-typed-is-read-or-asked-for-never-guessed) · [28. the floor keeps the slack](#28-the-greedy-floor-keeps-the-solvers-slack)
- **Meter and screens:** [11. the meter path](#11-the-meter-path-reads-what-was-drawn) · [22. every figure kept](#22-the-screens-show-every-figure-they-showed-before-the-redesign) · [23. no accessibility violation](#23-axe-core-finds-no-violation-on-28-screens) · [24. printed pages](#24-a-printed-page-carries-the-content-and-none-of-the-controls)
- [What the tests cannot show](#what-the-tests-cannot-show)

## Run everything

**Where the figures come from.** Figures inside a `numbers` block are written from the data files by `docs/readme_numbers.py`, and `--check` fails if any is out of date; the same block is written into METHODOLOGY.md wherever both quote it. Every other figure names the data file and key it was read from, and comes from the data files at the current commit unless the text names an earlier run. Commit hashes quoted below from before the repository went public map to public ones in [COMMIT_MAP.md](COMMIT_MAP.md).

<details><summary>Where each data file last changed</summary>

Where each file last changed: `results.json` at 33ac58d (13 Nov) and `heats_validation.json` at 6bccbaa (12 Nov); `fleet.json`, `views.json`, `pilot.json` and the static demo (`web/public/demo/`) at e9d23af (22 Dec 2026), regenerated for the floor that keeps the slack (section 28). That change moved no figure quoted outside a block; the ones it moved (a whole-bill saving with no guard, an invoice on a point estimate, the pilot's code stamp) are now in blocks. `live_latency.json`, `bill_reader.json` and `voice_parser.json` belong to sections 25 to 27.

</details>

The last full run (below, "Run everything") regenerated every data and demo file identical to the files committed at the time; the files regenerated since are named above.

```bash
cd sim
uv run pytest                      # the whole suite
uv run galai simulate -o /tmp/results.json   # scenarios and sweeps
uv run galai fleet -o /tmp/fleet.json        # 5 synthetic units x 1,000 disturbed days
uv run galai views -o /tmp/views.json --fleet /tmp/fleet.json
uv run galai heats-validate -o /tmp/heats_validation.json   # per-heat analytics on a holdout
sha256sum /tmp/results.json ../data/results.json   # and the same for fleet and views
```

`scripts/reproduce.sh` runs all of it from a clean clone, then the data step a second time, and compares every file byte for byte (a little over 3 h with `--e2e` on a 12-thread laptop with 6 workers, measured below; `--pilot` adds the pilot's re-run, about 1 h 15 min; without it the committed `data/pilot.json` is kept and checked against the code by its source digest).

Commands below run from `sim/`. `-k` picks one test by name.

**Last full run:** `scripts/reproduce.sh --e2e` on commit 3f7172a (the last app commit before the hosted solver, bill photos, voice and the floor's slack), 2026-11-25 20:07:32 to 23:29:42 (12,130 s, 3 h 22 min), on the 12-thread laptop (Intel i5-1235U) with 6 workers, nice 10, pinned to 8 cores. pytest: 520 passed, 0 failed, 0 skipped (the two wall-clock tests of the live API included).

<details><summary>The last full run in detail</summary>

Web unit tests (vitest): 139 passed, 5 skipped: they need the live API and run only when its address is set. End-to-end (Playwright): 105 passed, 3 skipped: the small-phone test runs only in the `static-en-360` project, so it is skipped in the other three static projects.

Every data and demo file regenerated identical to the committed one, and identical again in a second run (section 8); the two timing files hold the run's wall-clock seconds, which vary with load, and are left out of both comparisons. `data/pilot.json` was not regenerated: it was kept, its source digest matching the code (bddf699e0829). Python 3.12.14, uv 0.12.5, Node 24.10.0, npm 11.6.1.

Step times: 653 s for pytest; 5,567 s for the data step (results 986 s, fleet 2,199 s, views 129 s, static demo 2,210 s); 406 s for `npm ci`, the web build, lint, unit tests and end-to-end tests (381 s of it end-to-end); 5,502 s for the second data run.

The commits after 3f7172a add the two timing files from this run and change docs, a comment in `scripts/reproduce.sh` and the figure-check scripts (`web/scripts/figures/`).

</details>

**The freeze run** on bbffaf9 (25 Dec 2026), the whole suite in one pass: pytest 684 passed and 1 expected failure (a strict xfail), vitest 258 passed and 5 skipped (they need the live API), end-to-end 121 passed and 3 skipped (a check that runs in one project only), lint at its baseline. It ran the tests, not the data step: the last byte-for-byte rebuild of every data file is the full run on 3f7172a above. The data files the later changes regenerated are named in sections 25 to 28.

<details><summary>Earlier runs</summary>

**Earlier full run, at dev freeze:** the same command on 16503ba (2026-11-13 21:05 to 2026-11-14 00:22, 3 h 17 min): pytest 513 passed, vitest 90 passed and 5 skipped, end-to-end 76 passed, every data file identical in a second run. Its summary block is in the message of commit 739b093.

Note from an earlier run (main @ 53beff0, 2026-11-12, load average 21 on 12 threads): two wall-clock tests of the live API failed under that load and passed when run again alone. One test, the re-plan speed claim, runs only on an idle machine and is skipped otherwise. In both full runs above neither failed nor was skipped.

</details>

## 1. The bill engine rebuilds a real bill to the paisa

**Claim.** Our tariff model reproduces MSEDCL's public HT-IA bill for December 2025 line by line.

**Tests.**

- `tests/test_tariff.py::test_msedcl_rebuilds_dec_2025_bill`, `test_msedcl_dec_2025_billing_demand_as_billed`, `test_msedcl_dec_2025_billing_demand_per_order`
- `tests/test_bill.py::test_parsed_bill_reconciles_to_the_paisa`

**Command.** `uv run pytest tests/test_tariff.py tests/test_bill.py -v`

**Result.** Energy, ToD, demand, wheeling, FAC, duty, tax on sale and total all equal the printed figures when rounded to the paisa (total Rs 3,54,798.96; the largest unrounded difference is 0.42 paise, on the total; the test allows 2 paise a line). Billing demand 210 kVA, as printed. The bill reader parses the same PDF (a scan with an OCR layer) into the same lines.

**Source.** `sim/tests/fixtures/bills/msedcl_ht-ia_2025-12.pdf`, from mahadiscom.in

## 2. One set of prices everywhere

**Claim.** The planner, the day evaluator, the monthly bill and the simulator price energy the same way.

**Tests.**

- `tests/test_tariff.py::test_slot_prices_agree_with_the_bill` (all five tariffs, two seasons)
- `tests/test_simulator.py::test_month_bill_reconciles_with_tariff_bill`, `test_calm_day_reproduces_the_evaluator`, `test_score_load_matches_score`
- `tests/test_planning.py::test_solver_objective_matches_the_evaluator`
- `tests/test_model.py::test_objective_equals_evaluated_energy_and_demand`

**Command.** `uv run pytest tests/test_tariff.py tests/test_simulator.py tests/test_planning.py tests/test_model.py -k "agree or reconciles or reproduces or matches or equals"`

**Result.** Slot prices and the bill agree to a relative 1e-12; an undisturbed simulated day equals the evaluator's planned day to the rupee; the solver's objective equals the evaluator's price of its plan.

## 3. Calibration recovers known settings from bills

**Claim.** From monthly bills and tonnage alone, calibration recovers a unit's melt energy and base load, and its reported ranges hold the truth.

**Tests.**

- `tests/test_calibrate.py::test_recovers_known_settings` (five shops: the archetype, a changeover supply, 70% melt use, late melting, split night shifts; 1 and 3 bills; 5 noise draws each)
- `tests/test_fleet.py::test_year_and_calibration`

**Command.** `uv run pytest tests/test_calibrate.py tests/test_fleet.py -v`

**Declared tolerance (test).** One bill: melt kWh per good tonne within 4%, base load within 8%. Three bills at different tonnage: within 7% and 12%. Every case: ranges hold the truth in at least 4 of 5 draws.

**Result on the synthetic fleet.** Each unit's year before Galai (12 bills with disturbances, noise and tonnage spread) handed to calibration. Error in melt kWh per good tonne: Kolhapur medium -0.3%, Kolhapur small +1.0%, Rajkot -7.1%, Belagavi -1.5%, Agra +0.1%. Every fitted value lies inside its reported range on all five units. Confidence is "low" on all five: a 5% tolerance on reported tonnage leaves wide ranges, and we report them.

**Data.** `data/fleet.json`: `units.<unit>.calibration.error.*.pct`, `.inside_range`, `.confidence`

## 4. Plans are proven optimal, and we say when they are not

**Claim.** Every scenario plan in `results.json` is proven optimal by HiGHS. Live plans report whether they are proven and their gap.

**Tests.**

- `tests/test_planning.py::test_day_plan_is_valid_proven_and_priced_by_the_evaluator`, `test_hard_case_returns_best_plan_in_time_with_its_gap`, `test_no_plan_in_time_falls_back_to_greedy`, `test_live_budget_covers_the_whole_call`
- `tests/test_milp.py::test_every_solve_runs_on_one_thread`, `test_a_multithread_solve_breaks_later_solves_until_reset`

**Command.** `uv run pytest tests/test_planning.py tests/test_milp.py`

**Result.**

<!-- numbers:proven-plans (docs/readme_numbers.py writes this block; do not edit by hand) -->

All 25 optimised scenario plans in `results.json` (I1, I1p, I2, I2c, I3 under five tariffs) are proven; the largest final gap is 0.010%. Optimality is read from HiGHS's status, because PuLP labels a time-limit stop "Optimal".

<!-- /numbers:proven-plans -->

**Data.** `data/results.json`: `<tariff>[*].proven_optimal`, `.mip_gap`

## 5. An independent check of every shop-floor rule

**Claim.** Plans keep every shop-floor rule, checked by code written apart from the solver's rows.

**Tests.**

- `tests/test_planning.py::test_solver_plans_pass_the_independent_rules`, `test_rules_catch_a_broken_plan`, `test_greedy_plan_is_valid`, `test_supply_cap_plan_is_valid`
- `tests/test_model.py` (one test per constraint: shifts past midnight, split shifts, shared and changeover supplies, contract demand, grades, SG iron, holding, cold start, moulds and floor space; `test_holding_kw_depends_on_the_lid`)
- `tests/test_cd_headroom.py` (the cap is the contract demand less its headroom; heats come before the headroom, never before the contract demand; the usual day keeps none)

**Command.** `uv run pytest tests/test_planning.py tests/test_model.py`

**Result.** `rules.violations` is empty for every plan the tests make, and it flags a plan broken on purpose. Holding is 88.0 kW on the archetype's open baths (`results.json` `shop.hold_kw`), the same in the planner, the evaluator and the simulator.

## 6. The baseline is held to the same rules

**Claim.** Savings are measured against a usual day that obeys every rule the optimiser obeys, so no saving comes from a broken baseline.

**Tests.** `tests/test_results.py::test_every_plan_in_results_obeys_the_shop_floor`, `test_baseline_obeys_the_shop_floor_in_every_sweep`

**Command.** `uv run pytest tests/test_results.py`

**Result.** In `results.json`, `breaks_rules` is empty for B1, B2 and every Galai plan. The naive rule R1 ("melt back to back when the cheap hours open") breaks the moulding line by design and is labelled `breaks_rules: ["moulds"]`.

## 7. The saving holds up over 1,000 disturbed days

**Claim.** Re-planned days keep most of the energy saving when heats run long, the feeder trips, furnaces trip and the moulding line stops.

**Tests.** `tests/test_simulator.py::test_disturbed_days_keep_the_floor`, `test_draws_are_common_and_deterministic`, `test_guard_holds_the_month_not_the_planned_peak`, `test_every_replan_is_told_the_month_so_far`, `test_disturbed_days_summary`, `test_galai_guard_keeps_the_contract_demand_headroom`

**Command.** `uv run pytest tests/test_simulator.py`; full run: `uv run galai fleet`

**Result.**

<!-- numbers:fleet-days (docs/readme_numbers.py writes this block; do not edit by hand) -->

1,000 operating days per unit, every policy meeting the same disturbances, Galai's re-plans against the usual day (headline "guard" reading). Saving in energy charges per tonne, mean (5th to 95th percentile): Kolhapur medium 2.0% (-1.6 to 4.6), Kolhapur small 2.5% (-1.1 to 5.4), Rajkot shared 2.8% (0.5 to 5.1), Belagavi changeover 1.0% (-0.7 to 2.5), Agra night 0.9% (-1.5 to 2.8).

Whole bill, mean over the 41 months: 1.8%, 1.9%, 2.3%, 0.8%, 0.4% (without the demand guard: 1.2%, 1.9%, 2.3%, 0.8%, 0.5%). The mean kWh per tonne moves by less than 0.4% on every unit. Heats not melted per day, re-planned against the usual day: 0.065 against 0.106, 0.179 against 0.183, 0.010 against 0.015, 0.012 against 0.014, 0.165 against 0.142: re-planning loses fewer heats on Kolhapur medium, Kolhapur small, Rajkot shared and Belagavi changeover and more on Agra night.

The plan followed as written, with no re-plan, loses more than the usual day on Agra night (0.185). Benefit as Galai states it up front: moderate, moderate, good, moderate, low.

<!-- /numbers:fleet-days -->

**Data.** `data/fleet.json`: `units.<unit>.disturbed_days.<guard or no_guard>.policies.<usual, plan or replan>.energy_rs_t_saving_pct`, `.kwh_t_saving_pct`, `.bill_rs_t_saving_pct`, `.heats_short_per_day`; `units.<unit>.benefit`

## 8. The same inputs give the same files, to the byte

**Claim.** The data files do not depend on machine load or timing.

**Tests.**

- `tests/test_fleet.py::test_fleet_build_is_reproducible` (two builds are identical to the byte, and no wall-clock time is in `fleet.json`)
- `tests/test_planning.py::test_node_limit_gives_the_same_plan_whatever_the_clock`
- `tests/test_simulator.py::test_draws_are_common_and_deterministic`

**How.** Scenario plans are solved to proven optimality; disturbed-day re-plans stop after a fixed number of branch-and-bound nodes (100 per re-plan, 20,000 per standing plan), never at a time limit; random draws use a fixed seed (0). Wall-clock times go to `data/fleet_timing.json` and `data/results_timing.json`, outside the compared files.

**Result.** Holds on 3f7172a, the last full run: in the full run ("Run everything") the second data pass was identical to the first, and the first changed no committed data or demo file but the two timing files.

<details><summary>The dev-freeze run, and the two files left out</summary>

At dev freeze, `scripts/reproduce.sh` on 16503ba ran the data step twice and compared every file byte for byte: `results.json`, `fleet.json`, `views.json`, `heats_validation.json`, the per-unit `data/fleet/*.csv` and every file of the static demo (`web/public/demo/`) were identical.

Two files are excluded by name because they hold the run's wall-clock seconds: `data/results_timing.json` and `data/fleet_timing.json`. Against the committed files, the first run changed only those two in `data/` (the static demo, last regenerated on 11 Nov, was brought up to date in 739b093), so `results.json`, `fleet.json`, `views.json`, `heats_validation.json` and `pilot.json` on main are the files the final code writes. `data/pilot.json` is not regenerated in this run (a 1 h 15 min re-run, `--pilot`); its source digest was checked against the code (re-stamped on c317398, digest bddf699e0829, after a comment-only change; every result identical), and its repeatability is `tests/test_pilot.py::test_pilot_output_repeats_byte_for_byte_and_has_the_split` (section 18).

</details>

## 9. The old model still reproduces

**Claim.** Every change to the model is explained against a fixed reference.

**Test.** `tests/test_v1_fixture.py::test_v1_numbers_reproduced`

**Result.** The first version of the archetype, run through today's code, reproduces every frozen MSEDCL number to the rupee (`data/results.json`: `v1_fixture`). The corrected archetype's numbers differ from it for reasons stated in the commit history and in PRODUCT.md 7.1.

## 10. "Why this time" is honest

**Claim.** For each heat, Galai says what moving it one slot earlier or later would cost, or which rule blocks it.

**Test.** `tests/test_planning.py::test_why_this_time`, `test_why_this_time_prices_the_month`

**Result.** On a proven plan, no allowed one-slot move is cheaper; every blocked move names its rule.

## 11. The meter path reads what was drawn

**Claim.** A gateway reading a Modbus meter gets the energy the shop drew, interval by interval.

**Tests.**

- `tests/test_rig.py::test_map_follows_the_list` (78 registers against Schneider's published EM6400NG list), `test_gateway_reads_equal_simulator_truth`, `test_gateway_keeps_every_quarter_hour_at_speed`, `test_rtu_over_a_virtual_serial_cable`, `test_fault_replans_within_3s`
- `tests/test_meter.py::test_round_trip_and_bills`

**Result.** Every 15-minute interval read over Modbus matches what the simulated meter integrated, within 1 Wh (the INT64 registers count whole watt-hours). Meter CSVs round-trip to the same bills.

## 12. Every value has a source

**Claim.** Every parameter carries a source or an ASSUMPTION label.

**Tests.**

- `tests/test_fleet.py::test_every_value_has_a_source`
- `tests/test_tariff.py::test_library_files_load` (a tariff without provenance for its energy charge, demand charge, unit, ToD or billing-demand rule does not load)

**Where.** `sim/src/galai/params.py` (archetype sheet, sources inline), `sim/src/galai/tariffs/*/*.json` (`provenance`), `fleet.SOURCES`

## 13. Plans never cost more than the shop's own day, and re-plans do not drift

**Claim.** A plan is never worse, on the day's own objective, than the usual day or a greedy rule-keeping plan; a plan made ahead keeps the usual day's pace of started heats; a re-plan with nothing changed keeps the cost of the plan it replaces.

**Tests.**

- `tests/test_planning.py::test_a_plan_dearer_than_the_floor_is_replaced`, `test_no_plan_at_all_returns_the_better_floor`, `test_the_floor_ranks_on_the_days_own_objective`, `test_a_plan_made_ahead_keeps_the_usual_days_pace`, `test_plans_made_ahead_keep_slack_after_each_heat`, `test_replan_runs_a_heat_into_overtime_rather_than_drop_it`, `test_supervisor_counts_moulds_ready`
- `tests/test_rig.py::test_a_replan_with_nothing_changed_keeps_the_mornings_cost`

**Command.** `uv run pytest tests/test_planning.py tests/test_rig.py -k "floor or pace or slack or overtime or moulds or nothing_changed"`

**Result.** On Kolhapur medium's demo day, a re-plan with nothing changed, pressed every 15 minutes from 07:07 to 22:07, keeps the morning's cost on all 61 presses, measured on 739b093 (change Rs 0.00 at every press, 15 heats, no shortfall; with only the moulds estimate reverted to before its fix, a run that cannot be regenerated from main (the `tests/test_rig.py` docstring records its 28 of 61 and up to Rs 1,314), 28 of 61, from 08:07 to 16:22, priced the day Rs 292 to Rs 1,314 below the plan they replaced).

The pace rule (k = 0) was chosen on development days against a rule fixed before; section 7's 1,000 days are out of sample.

## 14. The contract-demand recommendation is the bill engine

**Claim.** Each candidate contract demand is priced by re-billing the unit's own months, and only candidates that keep every month's MD inside the headroom cap are allowed.

**Tests.**

- `tests/test_contract.py` (`test_year_is_the_bill_engine`, `test_lower_when_billed_at_the_floor`, `test_raise_when_the_peak_passes_contract_demand`, `test_keep_when_lowering_saves_nothing_or_the_margin_is_tight`, `test_change_terms_follow_the_direction`, `test_every_tariff_codes_its_change_terms`, `test_headroom_basis_adds_up`)
- `tests/test_excess.py`

**Command.** `uv run pytest tests/test_contract.py tests/test_excess.py`

**Result.** On the fleet's year before Galai: raise Kolhapur medium from 1,650 to 1,710 kVA and Agra from 1,650 to 1,730 kVA (Rs 15,930 and Rs 10,188 a year less, the overrun charges gone), Belagavi from 700 to 710 kVA (no cost); lower Rajkot from 1,050 to 1,000 kVA (Rs 1,21,550 a year less); keep Kolhapur small.

**Data.** `data/views.json`: `units.<unit>.audit.contract_demand` (`recommended_kva`, `saving_rs_year`, `max_md_kva`, `rule`)

## 15. The power-factor row is the bill engine at both power factors

**Claim.** Raising each month's PF to 0.99 is priced by re-billing the same months at both PFs, with each tariff's own PF clause.

**Tests.** `tests/test_apfc.py` (`test_kvah_row_is_the_bill_engine_at_both_pfs`, `test_kwh_tariff_row_counts_the_clause_and_the_demand`, `test_tnerc_low_pf_compensation`, `test_gerc_pf_adjustment`, `test_kerc_surcharge_and_rounding`, `test_kvar_textbook`, `test_row_says_where_its_pf_comes_from`)

**Command.** `uv run pytest tests/test_apfc.py`

**Result.** Kolhapur medium Rs 22.0 lakh a year for Rs 5.6 lakh (307 kVAr), Agra 13.8 for 5.3, Kolhapur small 5.8 for 1.5, Rajkot 1.6 for 3.1, Belagavi 1.2 for 2.2. The fleet's power factors are synthetic ([METHODOLOGY 14](METHODOLOGY.md#14-what-the-model-cannot-show)), and each row says so.

**Data.** `data/views.json`: `units.<unit>.audit.apfc` (`saving_lakh_yr`, `capex_lakh`, `added_kvar`, `pf_source`)

## 16. Value to the grid uses published prices only, and says what it is not

**Claim.** The energy a plan moves out of the evening is priced only with MERC's published figures, the conservative set first, and the card lists what is not claimed.

**Tests.** `tests/test_grid.py` (`test_evening_to_solar_hours_is_priced_at_each_sets_spread`, `test_an_unpriced_hour_is_swept_between_the_sets_lowest_and_highest_price`, `test_the_same_load_is_worth_nothing`, `test_cluster_scales_the_less_favourable_end_by_low_tonnage`, `test_every_source_key_resolves_and_the_text_follows_the_writing_rules`, `test_each_price_set_has_a_code_and_the_figures_its_label_names`)

**Command.** `uv run pytest tests/test_grid.py`

<!-- numbers:grid-value (docs/readme_numbers.py writes this block; do not edit by hand) -->

**Result** (`views.json` `cluster.grid`): at MERC's allowed rates, the headline, Rs 1.2 to 7.0 crore a year (`rs_cr_yr_by_price_set.allowed`); at exchange prices, the sensitivity, Rs 4.3 to 31.8 crore (`.mcp`); 12,109 to 70,000 MWh a year moved out of 17:00-24:00 (`evening_mwh_yr`); in 18:30-20:15, from 7.4 MW more to 116.7 MW less than the usual day draws then (21% more to 71% less) (`reserve_window_mw`). Basis check (`basis_check`): the disturbed days keep 70% (Kolhapur medium) and 58% (Kolhapur small) of the typical day's saving per tonne.

<!-- /numbers:grid-value -->

**Data.** `data/views.json`: `cluster.grid` (`rs_cr_yr_by_price_set`, `evening_mwh_yr`, `reserve_window_mw`, `basis_check`, `not_claimed`)

## 17. Per-heat analytics recover causes they never see

**Claim.** From a meter and the heat log, each heat's kWh per tonne and its excess by cause are recovered, without the analytics reading the simulator's hidden causes.

**Tests.** `tests/test_heats.py::test_analytics_never_reads_the_truth` (fails if the analytics imports the generator), `test_attribution_recovers_the_causes_at_one_minute`, `test_site_meter_split_with_the_log`, `test_heats_inferred_without_a_log`

**Command.** `uv run pytest tests/test_heats.py`; full holdout: `uv run galai heats-validate`

**Result.** Thresholds were frozen on development seeds; on a holdout of 5 fresh seeds x 5 units (7,810 heats), the mean error of each heat's kWh per tonne is 0.05% from a furnace meter at 1 minute with the log, 1.5% from the site meter at 1 minute with the log, 4.7% from the site meter at 15 minutes.

**Data.** `data/heats_validation.json`: `modes.<mode>.holdout_all.kwh_per_t_error_pct`, `.causes`, `.unexplained_kwh_t`

## 18. A simulated pilot, judged by a rule fixed before it ran

**Claim.** Over 30 observed and 30 Galai days per unit, on fresh seeds, Rs per tonne falls at the headline setting fixed before the run (Level 1, mid effects, 60% follow-through, guard 60 min), with a 95% interval.

**Tests.**

- `tests/test_pilot.py::test_pilot_output_repeats_byte_for_byte_and_has_the_split`, `test_pilot_source_hash_moves_with_the_pilots_code_only`
- the defect the re-run found: `tests/test_pilot.py::test_a_fast_heat_on_one_furnace_does_not_reject_the_next_re_plan`, `tests/test_planning.py::test_a_tap_log_after_a_fast_heat_on_one_furnace_still_re_plans`, `test_a_started_heat_is_clipped_to_the_next_logged_start_and_two_starts_in_a_slot_still_clash`, `test_an_unclipped_heat_serializes_as_before_and_a_clipped_one_round_trips`

**Command.** `uv run galai pilot --rerun -o /tmp/pilot.json` (about 1 h 15 min with 6 workers; the re-run, seeds 211-220; the first run is kept under `first_run` and the registered re-run on 5a9adff under `registered_run`, recorded there under its earlier private hash, see [COMMIT_MAP.md](COMMIT_MAP.md))

**Result.** Holds on every unit.

<details><summary>The pilot's results, unit by unit</summary>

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

The re-run found one defect: a logged heat that ran fast overlapped the next logged heat on its furnace, and the re-plan was refused as `furnace_busy`; `planning.replan` now takes such a heat to have finished by the next logged start (METHODOLOGY.md section 7).

</details>

**Data.** `data/pilot.json` (`design.code` and `design.source_sha256` name the code its numbers came from)

## 19. Solar is credited to the roof, not to Galai

**Claim.** Rooftop PV's saving is reported as its own retrofit; Galai's increment on top is measured apart, from five cases on the same plant, and is not inflated by the sun.

**Tests.** `tests/test_solar.py` (`test_attribution_adds_up_and_credits_the_sun`, `test_no_pv_is_exactly_as_before`, `test_pv_lowers_grid_kwh_and_co2_not_total_kwh`, `test_settlement_reads_the_tariffs_net_metering_block`, `test_zero_export_objective_is_the_evaluators`, `test_the_plan_melts_into_own_solar_where_the_tariff_does_not`, `test_utc_hours_land_on_ist_quarter_hours`, `test_roof_caps_rooftop_size`, `test_investment_arithmetic`)

**Command.** `uv run pytest tests/test_solar.py`

<!-- numbers:solar-split (docs/readme_numbers.py writes this block; do not edit by hand) -->

**Result** (Kolhapur archetype, MSEDCL; `results.json` `solar.msedcl.rows[]`). The roof holds 288 kWp. Rooftop PV alone, zero export: Rs 30.8 lakh a year, payback 3.96 years, NPV Rs 132.6 lakh; grid kWh/t 1,076 and tCO2/t 0.726 against the usual day's 1,192.5 and 0.805. Net metering: Rs 31.5 lakh a year after Rs 5.9 lakh of grid support charge, payback 3.87 years. Galai on top: Rs 11.9 lakh of scheduling and Rs 0.0 lakh of melting into the sun (`attribution_lakh.galai_melts_into_sun`). Every plan behind these figures is proven (`plans_proven`).

At 500 kWp the same split is Rs 12.5 lakh and Rs 0.0 lakh. The reason: up to 500 kWp the plan made with PV is the plan made without it (the same import and the same curtailed energy: `pv_aware` equals `pv_blind`). Under MSEDCL the solar hours (zone C) are already the cheapest, so the plan made without PV already melts there, and no heat can be moved to use more of the sun at a gain. Melting into the sun starts to count only past that size: Rs 0.25 lakh at 750 kWp, Rs 0.54 lakh at 1,000 kWp, Rs 1.26 lakh at 1,500 kWp (zero export).

<!-- /numbers:solar-split -->

**Data.** `data/results.json`: `solar.msedcl.rows[].attribution_lakh`, `.invest`, `.pv_usual`, `.pv_blind`, `.pv_aware`; `solar.msedcl.plans_proven`

## 20. Savings measured from the bills recover a known saving

**Claim.** The bill-based M&V (IPMVP Option C style, Guideline 14 uncertainty) recovers a saving known in advance, treats a tariff change as routine, and invoices only on the lower bound.

**Tests.** `tests/test_mv.py` (`test_recovers_a_known_saving`: on synthetic bills the true saving lies inside the 90% interval, the baseline fit has CV(RMSE) under 25% and NMBE within 0.5%, and the ToD part is known at least three times more tightly than the total; `test_tariff_change_is_not_a_saving`; `test_invoice_at_any_share`; `test_an_overrun_month_does_not_overstate_the_saving`; `test_needs_tonnage_and_enough_baseline`; `test_fit_exact_data_and_uncertainty_shape`)

**Command.** `uv run pytest tests/test_mv.py`

**Result.** Tests: as above. On 40 independent draws of the same synthetic test, 39 intervals held the true saving and the mean error was 1.4% of it (the check recorded in `mv.py`).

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

**Data.** `web/public/demo/units/<unit>.mv.json` (`total`, `invoice`, `compliance`, `truth`), written by `demo_data.mv_file`

## 21. Learning converges to the hidden truth, and says when it cannot

**Claim.** Estimates learned from measured heats converge to the simulator's hidden values with 90% intervals that hold them, and a 15-minute meter leaves the heat's phases at their nominal values instead of guessing.

**Tests.** `tests/test_learn.py` (`test_learning_never_reads_the_truth`, `test_converges_to_the_hidden_truth_at_one_minute`: after 8 weeks the error is below 0.02 on the heat-time factor, 0.008 on the melt-energy factor and 1 minute on holding, smaller than after week 1 and than the prior's, with at least 80% of 90% intervals holding the truth and every interval narrower than week 1's; `test_a_15_minute_meter_leaves_the_phases_at_the_nominal`; `test_apply_feeds_the_profile_and_never_compounds`; `test_margins_set_planning_slack`; `test_tracks_a_drift`)

**Command.** `uv run pytest tests/test_learn.py`

**Result.** Tests: as above, on holdout seeds only. The per-heat records it learns from are validated in section 17 (7,810 holdout heats).

## 22. The screens show every figure they showed before the redesign

**Claim.** The web app's redesign removed no figure and changed none without a reason; every figure it added is read from the data files.

**What is compared.** Every number on every route of the static demo (186 routes: public, auditor and owner), in English, Hindi and Marathi, at 390 and 1440 px, with every folded box open: the build of 1c39829 (before the redesign) against the build of 3f7172a, the last app commit before the extension rows of December (the commits after it change the two timing files, docs, a comment in `scripts/reproduce.sh` and the figure scripts only).

**Command.** `web/scripts/figures/` (`crawl.cjs` on each build, then `diff.cjs`); `web/scripts/figures/README.md` gives the steps. Not part of the test suite.

**Result.** Per language and width, the same in all six: 0 figures gone from the app, 0 routes gone or new. **Changed, 4:** Rajkot's Overview, "Good castings per month" 500 to 125: both numbers are still on the page; the furnace size (500 kg) left the unit's heading, so the check paired the label with the other number (1).

<details><summary>The changed and new figures, one by one</summary>

The PVGIS source line on two workbench routes and the older auditor demo route, 1 to 10: the link (`peakpower=1`, `angle=10`) is unchanged; a unit line that now prints only on paper took away a "1" the check had paired with it (3).

**New to the app, 804:** the planned kVA per 15 minutes with the times of its table (786, `load_kva` in the plan files), the meter-time rows (12) and the usual kWh per tonne on the owner card (6), each read from the static demo's data files. **Moved within the app:** 66 moved to another route, and 270 to 276 gone from one route but still shown on another.

Of these, 11 are the calibration line on each unit's Overview, whose "+/-27%" (the check reads the sign as a minus) is now written "±27%", the same figure.

The rest are mostly the unit line's "2 x 1 t", "500 kg" and tariff date, which now print only on paper inside a unit, where the unit bar names the unit; they are still on the Overview, Cluster, What-if and the pre-DPR. The range bars whose scale starts at zero now label that end "0", a number already shown elsewhere.

</details>

**Not covered.** The live system (only the static build is crawled), chart ticks and labels, text with no number in it, and whether a number is right: that is the tests' and the data files' job.

## 23. axe-core finds no violation on 28 screens

**Claim.** On the 28 screens listed below, at 3f7172a, axe-core found no violation.

**Tests.** No accessibility test of its own is in the suite.

The end-to-end tests find controls by their accessible role and name (Playwright's `getByRole`), so each control a test uses must carry an accessible role and name, or that test fails (for example `something changed: a furnace trip gets its precomputed re-plan; extra heats run locally` in `web/e2e/static.spec.ts`), and every end-to-end page fails on a page wider than the window.

<details><summary>The screens and settings checked</summary>

**One-off check.** axe-core 4.10.2 (`axe.run`, violations only), run once on 3f7172a (before the December changes, which add the live answer, the photo tab and the voice field; those screens are not in this check), on its static build in Google Chrome through Playwright: 28 screens (Home, sign-in, Units, Add a unit, Cluster, Pilot, the bill demo; unit 1's Overview, owner card, Today, Tomorrow, Live, Something changed, Heat log, workbench, What-if, savings check, pre-DPR, Add a bill and both print sheets; the share link's five screens; Agra's Today and savings check), each at 390 and 1440 px, light and dark: 112 runs.

</details>

**Result.** 0 violations on all 112 runs. The check is a one-off and is not part of the test suite; it is not repeated by `scripts/reproduce.sh`.

## 24. A printed page carries the content and none of the controls

**Claim.** A printed page carries the content and none of the app's controls, with every folded box open.

**Tests.** `web/e2e/static.spec.ts`: `on paper: no demo strip, menus or tour bar, and every folded box opens`

**Command.** `cd web && npm run e2e`

**Result.** On the pre-DPR (`/u/1/dpr`), the printed day plan (`/u/1/today/print`) and the workbench (`/u/1/workbench`), under print media: the demo strip, the top bar, the unit bar and header, the tab bar and the tour bar are hidden; the page still names the unit; every folded box opens on `beforeprint` and closes again on `afterprint`. Passed in the full run ("Run everything").

## 25. The hosted solver answers in seconds with the same planner

**Claim.** The public demo's "Plan it live" and "Something changed" are solved on a hosted server by the same planner as the local system; a plan not proven inside the budget says so, and a solver that does not answer in time is replaced by the precomputed plan, labelled.

**Tests.** `tests/test_live.py` (`test_live_plan_is_the_demos_plan_when_proven`, `test_live_replan_of_a_scripted_fault_is_the_demos_replan_when_proven`, `test_a_trip_at_a_chosen_time_replans`, `test_a_change_that_starts_later_freezes_only_what_has_begun_by_now`, `test_bad_replans_are_400_before_any_solve`, `test_rate_limit_per_caller_and_in_total`, `test_cors_allows_the_pages_origin_only`, `test_modal_requirements_match_the_lock`); `web/e2e/static.spec.ts` (`tomorrow: Plan it live shows the live answer with its measured time; a late solver gives the precomputed plan, labelled`, `something changed: a late solver says it is waking, then gives the precomputed re-plan with its label`)

**Command.** `uv run pytest tests/test_live.py`; the latency run: `python deploy/live_latency.py` against the deployed URL (`deploy/README.md` section 3)

**Result.**

<!-- numbers:live-solver (docs/readme_numbers.py writes this block; do not edit by hand) -->

Measured on 22 Dec 2026 by `deploy/live_latency.py` from a laptop in India on a home connection, against the hosted solver (Modal, us-east, running code aead9ff): 5 cold starts, 10 warm plans and 30 warm re-plans (the demo's scripted faults at their scripted times), 0 errors (`data/live_latency.json`).

- **Wait seen by the client**, median (p90): cold start and plan 4.6 s (5.3 s), warm plan 1.9 s (2.6 s), warm re-plan 1.2 s (2.7 s).
- **Time inside the server** (the 2.8 s budget for the whole call), median: cold 1.0 s, warm plan 0.9 s, warm re-plan 0.2 s. The rest of the wait is the network and, on a cold start, the container starting.
- **Proven optimal**: 4 of 5 cold plans, 8 of 10 warm plans and 27 of 30 warm re-plans; the rest are the best plan found inside the budget, labelled so on screen. At the precomputed demo's cost: 8 of 10 warm plans and 30 of 30 warm re-plans.

<!-- /numbers:live-solver -->

**Data.** `data/live_latency.json` (`summary.<cold_plan, warm_plan, warm_replan>`, and one row per call)

## 26. A bill photo is used only if it rebuilds to the paisa

**Claim.** Photos and scans read by Superlinked SIE become the same bill record as a PDF, are accepted only on a paisa match on every line, and a wrong bill is flagged at the lines that differ, never used.

**Tests.** `tests/test_bill_reader.py` (`test_sie_input_verdict`, `test_sie_dec_2025_reads_the_same_bill_as_the_text_layer`, `test_bad_input_names_the_lines_and_fields`, `test_simulated_photo_second_look_and_owner_completion`, `test_completion_with_a_wrong_typed_figure_is_still_flagged`, `test_thousands_comma_read_as_point_is_repaired_only_when_zones_then_add_up`, `test_unread_fields_are_flagged_not_guessed`, `test_data_file_is_what_the_fixture_gives`); `tests/test_scan_api.py`; `web/e2e/static.spec.ts` (`the bill check: recorded SIE reads, one photo accepted to the paisa and one mixed-pages bill rejected`)

**Command.** `uv run pytest tests/test_bill_reader.py tests/test_scan_api.py` (replays the recorded calls, no key); `uv run galai bill-reader` writes the data file from the same recording

**Result.**

<!-- numbers:bill-reader (docs/readme_numbers.py writes this block; do not edit by hand) -->

On 4 bills read through SIE (12 pages, 17 calls, replayed from the recording in `sim/tests/fixtures/sie/`; `data/bill_reader.json`):

- **Good bills**: 3 of 3 accepted to the paisa (1 after the one repair, a thousands comma read as a point; 1 after the second look at the ToD chart).
- **The deliberate mistake** (pages from two different bills): 1 of 1 flagged, with the lines that differ named; its energy charge prints Rs 40,717.88 and rebuilds to Rs 1,83,330.28.
- **PDFs with a text layer**: 3 of 3 accepted with no SIE call.
- **Time and cost**: a median 41 s a bill (OCR 18.8 s a page, extraction 11.2 s) and USD 0.014 a bill (USD 0.0037 a page), as the gateway recorded them.

<!-- /numbers:bill-reader -->

**Data.** `data/bill_reader.json` (`summary.sie`, `summary.text_layer`, `inputs`); the recorded calls in `sim/tests/fixtures/sie/bill_reader.json`

## 27. A change said or typed is read or asked for, never guessed

**Claim.** The parser reads a supervisor's sentence in Hindi, Marathi, English or Hinglish into the change meant, asks for any field it cannot fill (a furnace the unit lacks, a time outside the day), and refuses a sentence that is not one clear change.

**Tests.** `web/src/test/voice-parse.test.ts` (every case of the phrase table; `its pass counts are the ones in data/voice_parser.json`; `never guesses`; `furnace letters as speech services write them`; `Chrome's n-best list`); `web/e2e/static.spec.ts` (`something changed: a typed sentence fills the form, asks for the furnace, then re-plans live`)

**Command.** `cd web && npx vitest run src/test/voice-parse.test.ts`

**Result.**

<!-- numbers:voice (docs/readme_numbers.py writes this block; do not edit by hand) -->

On the phrase table written alongside the parser (`web/src/fixtures/voice/phrases.json`; `data/voice_parser.json`): 59 of 59 sentences read into the change meant, 10 of them by asking for the field the sentence leaves out, and 9 of 9 sentences that are not one clear change refused. By language, refusals included: English 24 of 24, Hinglish 16 of 16, Hindi 15 of 15, Marathi 13 of 13.

<!-- /numbers:voice -->

The table was written by hand with the parser: the expectations are what a supervisor means, not what the parser returned. Recognition of speech itself is Chrome's and is not tested here.

**Data.** `data/voice_parser.json`, written by the test; the table in `web/src/fixtures/voice/phrases.json`

## 28. The greedy floor keeps the solver's slack

**Claim.** The greedy plan the floor compares against keeps the same slack as the solver, so it can no longer beat a proven plan by packing heats closer; and slack never costs a heat, because a greedy plan without slack is kept when it melts more heats.

**Tests.** `tests/test_floor_slack.py` (`test_the_greedy_floor_in_a_replan_keeps_the_solvers_slack`, `test_the_solvers_proven_replan_is_kept_when_the_floor_plays_by_the_same_slack`, `test_a_greedy_plan_made_ahead_keeps_the_end_slack_and_the_margin`, `test_slack_never_costs_a_heat_the_slack_free_greedy_plan_melts`, `test_a_cheaper_slack_plan_with_every_heat_is_not_replaced_by_the_slack_free_one`)

**Command.** `uv run pytest tests/test_floor_slack.py`

**Result.**

<!-- numbers:floor-slack (docs/readme_numbers.py writes this block; do not edit by hand) -->

On Kolhapur medium's demo re-plan (now 09:45, furnace B down 13:00 to 14:00), recorded from the hosted solver and replayed by the static demo (`web/src/fixtures/live/kolhapur_medium.replan.json`): the solver's plan stands, proven optimal (gap 0), Rs 1,51,680.00 for the day, 15 heats, none short.

<!-- /numbers:floor-slack -->

The counts of floor wins across the fleet, the pilot and the static demo, before and after this rule, were measured when the data was regenerated and are recorded in PRODUCT.md 7.3 (row X6), not in a data file. `data/fleet.json`, `data/views.json`, `data/pilot.json` and the static demo were regenerated on this code; `results.json` did not move (its scenarios call the solver only).

**Data.** `web/src/fixtures/live/kolhapur_medium.replan.json` (the recorded answer)

## 29. The retrofit package clears ADEETIE's energy test on every unit, on the basis the test uses

**Claim.** The retrofit package (a furnace lid, a compressor drive and an IGBT furnace supply, ranked by payback) cuts energy per tonne by at least ADEETIE's threshold on every unit. Two figures are quoted, on two bases, and each says which.

**Tests.** `tests/test_views.py::test_audit_package_and_adeetie` (the pass flag is the cut against the threshold, and the package's capital cost is the sum of its rows); the scenario row is checked with every plan in `tests/test_results.py::test_every_plan_in_results_obeys_the_shop_floor`

**Command.** `uv run pytest tests/test_views.py tests/test_results.py`

**Result.**

<!-- numbers:retrofit (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **The model foundry** (`results.json` `msedcl[I3].kwh_t_vs_B2_pct`): 10.8% less energy per tonne. Scenario I3 is Galai's plan with the shifts moved an hour earlier and the package fitted, against the usual day (B2) with neither: the plan, the shift move and the package together, on the archetype.
- **Each fleet unit's audit** (`views.json` `units.<unit>.audit.package.kwh_t_cut_pct`): 10.4% to 10.8% (Kolhapur medium 10.8%, Kolhapur small 10.4%, Rajkot 10.6%, Belagavi 10.8%, Agra 10.8%). Here the package's planned day is compared with the same unit's planned day without it, both on the profile's sourced (nominal) energy: the package alone, with Galai's plan on both sides.
- ADEETIE's energy test asks for a cut of at least 10%; the package clears it on 5 of 5 units on the second basis, which is the one the test is applied to.

<!-- /numbers:retrofit -->

The two figures answer different questions: the first is what a foundry like the archetype would see with Galai, its shifts moved and the package; the second isolates the package, which is what the ADEETIE test is about. Retrofit effects are sourced as cuts on nominal energy, so the second basis uses the profile's sourced values rather than a calibrated one.

**Data.** `data/results.json` (`msedcl[I3]`), `data/views.json` (`units.<unit>.audit.package`, `.ecm`, `.ecm_basis`)

## 30. The energy guard holds on every plan

**Claim.** A plan spends no more holding and cold-start kWh than the usual day does for the same heats, so it never uses more kWh per tonne. Where a change on the day forces an extra cold start, the plan says so. Cost only (`energy_guard: false`) is exactly the plan from before the energy guard.

**Tests.** `tests/test_energy_guard.py` (`test_cap_is_the_usual_days_holding_and_cold_start_kwh`, `test_price_only_reproduces_the_unguarded_plan`, `test_guard_holds_on_every_results_plan`, `test_results_keep_the_price_only_row`, `test_guard_holds_on_every_fleet_standing_plan`, `test_fleet_replans_report_the_guard`, `test_plan_day_and_replan_carry_the_guard`). Two tests in `tests/test_floor_slack.py` and `tests/test_planning.py` that pinned figures from before the energy guard now run cost only, and with the energy guard on they check that it holds and that the plan is never cheaper.

**Command.** `uv run pytest tests/test_energy_guard.py`

**Result.**

<!-- numbers:energy-guard-check (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **Every plan within its cap:** 20 guarded scenario plans in `results.json` (I1, I2, I2c, I3 on five tariffs) and 9 fleet standing plans in `fleet.json`.
- **Cost only is the plan before the energy guard:** `msedcl[I1p]` is 3.5555% lower energy cost per tonne and 0.5768% more kWh per tonne than the usual day; the test holds both to the unguarded I1 of `results.json` at 4a07315 within 1e-9.

<!-- /numbers:energy-guard-check -->

The figures on the model foundry and the fleet are in [METHODOLOGY 5](METHODOLOGY.md#5-the-planner-keeps-every-shop-floor-rule-and-never-does-worse-than-the-usual-day).

**Data.** `data/results.json` (`msedcl[B2|I1|I1p]`, every tariff's scheduler rows), `data/fleet.json` (`units.<unit>.standing_plans.<month>.solver.energy_guard`, `.disturbed_days.<reading>.policies.replan.energy_guard_over_share_pct`)

## What the tests cannot show

The limits are stated once, in [METHODOLOGY 14](METHODOLOGY.md#14-what-the-model-cannot-show): synthetic units, a simulated meter, four public sample bills through SIE, one latency measurement, a phrase table in place of recordings, a simulated pilot and synthetic power factors. Two checks here are one-offs outside the test suite: the screen figure comparison (section 22) and accessibility (section 23).

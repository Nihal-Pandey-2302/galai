# Galai product spec (Prototype Round)

Yuva Yodha 2026, Challenge 4. Prototype submission on YouNoodle by **7 Dec 2026, 23:59 IST**; we aim for 5 Dec.
This file is the source of truth for every build session. If code and this file disagree, fix one of them in the same commit.

## 1. What Galai is

A planning layer for an induction foundry's electricity bill. Since April 2025 the tariff pays for *when* a unit melts. Galai sets up a unit once from what it already has (the bill, furnace nameplates, shift times, monthly tonnage), then:

- **daily**: tells the supervisor when to run each heat;
- **monthly**: tells the owner what that saved, measured from the bill;
- **once per audit**: ranks retrofits and writes the ADEETIE pre-DPR for the auditor.

No new sensors. A meter import is optional and only sharpens the model.

### 1.1 Positioning (researched 2026-11-09)
- **Not new as an idea.** Price-aware melt scheduling is published research (Hait and Artigues 2011, induction foundries; Castro, Hadera, Harjunkoski for steel), ABB sells a price-aware MILP scheduler for large plants, and Tata Power has a case study of a Pune unit shifting 9 furnaces to off-peak hours. Schneider's own Challenge 4 brief lists "production scheduling and load-shifting to off-peak tariffs" as an example idea, and other public Challenge 4 entries build ToD melt schedulers.
- **Our claim:** no tool for Indian SME induction foundries that starts from the electricity bill, respects the moulding line and contract demand, uses the post-April-2025 ToD orders, and checks the saving against later bills.
- **Our edge is depth of evidence**, shown first in the demo: the bill engine reproduces a real MSEDCL HT bill to the paisa; current tariff orders with page citations; calibration from the bill; savings measured from bills; plans stress-tested against disturbed days.
- **Lead metric:** Challenge 4 asks for a quantified improvement in specific energy consumption (kWh/t) or emissions intensity with throughput kept. Every scenario reports kWh/t, Rs/t and tCO2/t side by side against a stated baseline.

### 1.2 Evidence rule
Every number and claim carries a source a reader can check (document and page) or an ASSUMPTION label, and is swept if it matters. Gaps stay visible as "not found"; nothing is filled with a guess. This is how we read the T&C clause on unauthorised AI-generated content.

## 2. Users and roles

| Role | Logs in | Owns | Sees |
|---|---|---|---|
| Owner | yes | one unit (self-serve) | monthly card, plans, bill history, retrofit list |
| Auditor | yes | many units (portfolio) | everything for their units, advanced settings, DPR export |
| Supervisor | no, per-unit share link | nothing | today's and tomorrow's plan, "something changed", tap log |

Both owner and auditor can onboard a unit. Nihal drives the demo and will switch between roles.

## 3. Flows

### 3.1 Onboarding (once, about 20 min)
A five-step wizard. Every field has a default from the cluster archetype and an "I don't know" option; the result shows how confident the calibration is.

1. **Unit**: name, cluster, DISCOM and tariff category (picks the tariff from the library).
2. **Bill**: the last 1 to 3 bills (zone kVAh, kWh, RKVAh, zone MD, billing demand, contract demand, PF). Three ways in: upload the MSEDCL bill PDF from the consumer portal (it has a text layer; `pdftotext` reads it), manual entry, or a bill photo through local Tesseract OCR (stretch goal; the deck roadmap promises "bill photo + nameplates -> daily heat plan").
3. **Furnaces**: count, capacity (t), rated kW, type (thyristor or IGBT), lid yes/no. Furnaces may differ.
4. **Shop floor**: shift times (night shifts allowed), moulding line rate and flexibility, mould buffer, metal grades and their share.
5. **Output**: tonnage per month (good castings), operating days.

Then **calibrate** (section 5) and show the unit's benchmark and baseline.

### 3.2 Planning
Each unit chooses its mode; both are supported.

- **Weekly standing plan**: one plan per weekday pattern, reused until changed. The supervisor only acts on exceptions.
- **Daily plan**: the evening before, enter heats needed (a range is allowed), furnaces available and any shift change.
- **Re-plan**: "furnace B down until 14:00", "two extra heats", "power cut 11:00 to 12:30". Plan the rest of the day from now; heats already tapped are fixed.
- **Tap log** (optional): one tap per heat records the actual time. Used to show adherence and to sharpen the model.
- **The month so far**: the demand charge is billed on the month's highest demand, so no day can be priced alone. A standing plan (weekly, or a daily plan with no month inputs) chooses the month's **demand cap** once, pricing demand as a year of identical days would, and every plan carries it. Every re-plan, and a daily plan given the month's MD so far, then prices demand for the month: kVA up to max(the month's MD so far, the cap, the billing-demand floor) is billed anyway and is free; each kVA above it costs the full monthly demand charge on the day that sets it. The MD so far comes from the meter (the counted zones only; MSEDCL leaves out zone A), today's load before now included.
- **Moulds ready**: the supervisor may say how many tonnes of finished moulds wait on the floor when something changes; otherwise the re-plan estimates it from the moulding pace and never counts fewer than the heats still melting need.

Outputs: phone view, A4 print, share via a `wa.me` link carrying the plan URL (no WhatsApp Business API).

### 3.3 Monthly check (savings from the bill)
The owner enters the new bill. Galai reprices the unit's **baseline pattern** (calibrated from pre-Galai bills) at this month's tonnage and tariff, and compares it with the actual bill. This is whole-facility measurement from the bill, the same idea as IPMVP Option C. The card shows Rs per tonne, saving this month, the zone shift (D share down, C share up), and one recommended action.

### 3.4 Audit and DPR
Benchmark against cluster norms, free-money flags (over-contracted demand, load factor, zone-A demand), ECM ranking with capex and payback, and a **pre-DPR for the auditor** as a printable page built from the unit's own profile. BEE-empanelled auditors write the actual DPR (BEE pays them for it). ADEETIE (Rs 1,000 crore, 60 clusters, PIB 15 Jul 2025) needs at least 10% *energy* savings, so the pre-DPR rests on the retrofit ranking plus bill-based M&V, not on the scheduler's rupee saving. ADEETIE's listed foundry clusters are Batala-Jalandhar-Ludhiana, Howrah, Rajkot, Belgaum and Coimbatore; Kolhapur and Sangli are not listed (a reported 200 km rule may cover them: unconfirmed).

## 4. Data model

- **Unit**: id, name, cluster, owner, auditor, tariff_id, planning_mode.
- **ShopProfile** (versioned; `sim/src/galai/profile.py`): good_t_month, operating_days, furnaces[], supplies[], grades[], shifts[] ("HH:MM" pairs; an end before the start runs past midnight), moulding {cap_factor, buffer_h, min_factor, rate_t_h, max_waiting_t}, base_load_kw, off_shift_kw (load outside the shifts on an operating day; fitted from the bill, default 0), metal_per_good_t (1 / casting yield), pf, contract_demand_kva, draw_shape, cold_start_frac (and the v1 flat cold_start_kwh), cold_gap_h, holding_frac (with a lid), open_bath_emissivity (optional; the sourced default otherwise), max_hold_min, tap_recharge_min, balance_furnaces, cd_headroom_pct (optional; `params.CD_HEADROOM_PCT` otherwise), solar (optional, P7), sources, calibration {fitted values with ranges, pattern, residual, confidence, bills used} (row 4).
- **Furnace**: id, capacity_t, rated_kw, type (thyristor or IGBT), has_lid, available, supply.
- **Supply**: id, kind ("changeover": one crucible at a time, melting or holding; "shared": every crucible may draw, total kW capped), kw.
- **Grade**: name, share, kwh_per_t (per tonne melted), superheat_min, can_hold (SG iron cannot).
- **Tariff** (versioned JSON, section 6).
- **Bill** (`sim/src/galai/bill.py`, a plain dict; the same record from the PDF reader, manual entry and synthetic bills): month "YYYY-MM", tariff_id, billing_unit, kwh, kvah, rkvah_lag, rkvah_lead, zone_units {A..D} (billed units per ToD zone: kVAh on MSEDCL and UPPCL, kWh on TNERC, GERC and KERC, so not "zone_kvah"), zone_md_kva {A..D} (None where unread), md_kva, billing_demand_kva, billing_demand_inputs {md_counted_kva, ratchet_kva, ratchet_month, cd_floor_kva}, contract_demand_kva, pf, rates {energy, demand, wheeling, fac, tax_on_sale}, charges (the keys of `tariff.bill()`: demand, energy, tod, wheeling, fac, tax_on_sale, duty, lf_incentive, total, plus any other printed line), tod_rs per zone, days, tonnage and operating_days (the owner adds them), synthetic, source {field: how it was read}, warnings, missing (what the form must ask for).
- **Plan**: unit, date or weekday, inputs, heats[] {furnace, start_slot, grade, hold_slots}, score, status.
- **PlanChange**: plan, time, kind, payload.
- **TapLog**: plan, heat, actual_slot.
- **MeterSeries** (optional): 15-minute kWh/kVAh rows from a CSV.

## 5. Calibration from the bill

Known from the bill: kVAh per zone, kWh, PF, zone MD. Known from the owner: tonnage, operating days, furnaces, shift times.
Unknown: kWh per tonne melted, base load kW, standby load outside the shifts, how heats are spread over the day today.

Method (`sim/src/galai/calibrate.py`): each zone's energy is base load in that zone's shift hours, plus standby load in its other hours (and all day on days off), plus non-melt load kept on in the overtime hour, plus furnace energy, and all of it is linear in the unknowns:

E[bill i, zone z] = days x (base kW x shift hours in z + standby kW x standby hours in z + overtime kWh x share of the overtime hour in z) + (tonnes + days x c) x m[i, block] summed over the clock blocks in z

m is warm melt kWh per good tonne per clock block (the slots heats may melt in, the shifts and the hour after each (ASSUMPTION: late heats run up to 1 h over), grouped by their ToD zone in every bill); its sum over the blocks is the same for every bill, but each bill has its own spread, since the usual day spaces 13 heats differently from 17. The overtime load is at most the base load for that hour. c is the usual day's cold-start energy in tonnes of melt: cold starts come once per furnace start, not per tonne, so a fit across months would otherwise book them as base load. Bounds: melt 550 to 700 kWh per liquid tonne over a casting yield of 0.55 to 0.75 (times the shop's own factor for grade mix, furnace type and lid, from the evaluator); base load at most the MD of any zone the shift touches. Only melt kWh / yield is identified; the split into the two uses the owner's yield (or the hint's, labelled).

1. The bills fix how well any setting can fit them: the smallest worst-case residual on each bill's kWh and on each zone's kWh (LPs, HiGHS). Settings within 1.5% of every bill's kWh and 3% of every zone's kWh (or 1.25 times the best fit, if larger), after allowing each month's reported tonnage to be off by up to 5% (`tonnage_tolerance`; rejections, stock, whole heats; 1-2% if the unit weighs every heat), are "consistent" (ASSUMPTION).
2. Point estimate: least squares on the zones (the tonnage tolerance counts as noise there too) with the cluster archetype as a prior (melt kWh per good t +/-10%, base load +/-25%, block shares +/-10 points; ASSUMPTION), kept inside the consistent set.
3. Every reported value has a range: its min and max over the consistent settings (zone shares through the Charnes-Cooper transform). Confidence: high if melt kWh per good t is known to +/-5%, medium to +/-15%, low otherwise, and one step lower if a zone MD contradicts the fit or the fit is poor. One bill, or bills at one tonnage, cannot tell base load from melt by themselves; nor can bills whose tonnage spread is not well above the tonnage tolerance. The reasons say which, and the point values then lean on the cluster prior. At the default 5% tolerance most units come out "low": the ranges are honest about what monthly bills can say.

The fitted melt share per zone **is** the baseline pattern. Zone MD checks it (a zone with melting should show at least one furnace's draw) and caps base and standby load.

Recovery on synthetic bills: section 7.6.

## 6. Tariff library

`tariffs/<discom>/<category>/<effective_date>.json`: energy charge, unit (kVAh or kWh), wheeling, demand charge, ToD bands per season, billing-demand rule (floor %, ratchet months, zones excluded), FAC, duty, tax, and the source document with page.

Prototype scope: MSEDCL HT-I, TNERC HT-I, GERC HT (Rajkot cluster), UPPCL HT (the deck's tech stack and roadmap name UPPCL and GERC), and KERC HT-2(a) for HESCOM (Belagavi is an ADEETIE foundry cluster; confirmed by Nihal at merge, 2026-11-09).

Only Maharashtra and Gujarat give a daytime solar rebate. Under TNERC, KERC and UPPCL the plan moves melting out of the peaks and toward night or early morning. The scheduler is tariff-agnostic, so replication means "works with any state's ToD order", not "daytime melting everywhere".

Library (`sim/src/galai/tariffs/`), each value with its source document and page in `provenance`:

| Id | Used for | Energy | Demand | ToD | Billing demand |
|---|---|---|---|---|---|
| `msedcl/ht-ia/2026-04-01` | archetype (Kolhapur), in force now | 8.44 Rs/kVAh + wheeling 0.81 | Rs 650/kVA | A 0%, B 0%, C -15% Apr-Sep / -25% Oct-Mar, D +25% | max(MD excl. zone A, 75% of 11-month high, 75% CD) |
| `msedcl/ht-ia/2025-07-01` | bill test fixture, sensitivity row | 8.68 + 0.74 | Rs 600 | same | same |
| `msedcl/ht-ia/2024-04-01` | legacy check (pre-April-2025 ToD) | 8.36 + 0.60 | Rs 549 | Rs/kVAh adders: 22-06 -1.50, 09-12 +0.80, 18-22 +1.10 | |
| `tnerc/ht-ia/2025-07-01` | Coimbatore | 7.50 Rs/kWh | Rs 608 | 06-10 and 18-22 +25%, 22-05 -5% | max(MD, 90% CD) |
| `gerc/htp-i/2026-04-01` | Rajkot (PGVCL) | 4.20 Rs/kWh (500-2,500 kVA) | telescopic 150 / 260 / 475 | 07-11 and 18-22 +0.85 Rs, 11-17 -0.60 Rs | max(MD, 85% CD, 100 kVA) |
| `uppcl/hv-2/2026-07-02` | Agra | 7.10 Rs/kVAh | Rs 300 | Apr-Sep 05-10 -15%, 19-03 +15%; Oct-Mar 23-05 -15%, 17-23 +15% | max(MD, 75% CD) |
| `kerc/ht-2a/2026-04-01` | Belagavi (HESCOM) | 6.60 Rs/kWh | Rs 350 | Dec-Jun only: 06-09 and 18-22 +1.00 Rs, 22-06 -1.00 Rs | max(MD, 90% CD) |

MSEDCL FAC (10 ps/kVAh), tax on sale (27.9 ps/kWh) and duty (7.5% of demand + energy + ToD + wheeling + FAC) are modelled as on the bill. Duty or electricity tax for TN (5%), Gujarat (15%) and UP (7.5%) is ASSUMPTION (rate not found in a primary source); Karnataka's is not modelled (no rate found). FPPAS for GERC and UPPCL changes monthly and is listed under `not_modelled`.

### MSEDCL facts verified from a public bill
Source: mahadiscom.in sample HT-IA bill, Dec 2025 (`wp-content/uploads/2026/01/510_202512_normal.pdf`). Every line reconciles to the paisa (`sim/tests/test_tariff.py`).

| Item | Bill (FY2025-26) | v1 `params.py` | FY2026-27 (MERC Case 75 of 2025, 25 Mar 2026, p.100) |
|---|---|---|---|
| Energy charge | Rs 8.68 / kVAh | 7.48 | 8.44 |
| Demand charge | Rs 600 / kVA / month | 555 | 650 |
| Wheeling | Rs 0.74 / kVAh | 0.74 | 0.81 |
| Zone A 00-06 | 0% | -10% | 0% |
| Zone B 06-09 | 0% | 0% | 0% |
| Zone C 09-17 (Oct-Mar) | -25% | -25% | -25% |
| Zone D 17-24 | +25% | +25% | +25% |
| Billing demand | max(MD excluding zone A, 75% of highest MD in previous 11 months, 75% of CD) | max(peak, 75% CD) | order: ratchet on billing demand, capped at CD |
| FAC, duty, tax on sale | 10 ps/kVAh, 7.5%, 27.9 ps/kWh | not modelled | same (FAC held) |

The archetype runs on the FY2026-27 tariff, the one in force during the prototype round.

Billing-demand ratchet: the order (MYT Annexure I p.787-788) says 75% of the highest *billing* demand of the last 11 months, capped at CD; the Dec 2025 bill applies 75% of the highest *recorded* MD (its 89 kVA cannot be 75% of a billing demand floored at 210). The library defaults to the order (`ratchet_basis: billing_demand`); `counted_md` reproduces the bill. In a steady year neither binds for the archetype, so no result depends on the choice.

Also modelled for MSEDCL: tax on sale by area (`area=non_city` 27.90 ps default, `city` 28.94 ps; CC354) and the load-factor incentive (0.75% of energy charges per LF point 75 to 85%, 1% above 85%, cap 15%; MYT p.784-785). There is no PF incentive or penalty for HT under kVAh billing. The archetype's LF is about 26%, so the incentive is zero.

Every headline number (cost per tonne, saving, payback) must be regenerated after this change, and the deck, README and form text updated from the new `results.json`.

## 7. Model changes (sim)

Row 1 (tariff library) is merged. The v1 archetype stays as a regression fixture; every number that moves is explained in the commit.

### 7.1 Archetype corrections (foundry research, 2026-11-09)
The v1 archetype was too optimistic. Sources: SAMEEEKSHA Kolhapur cluster profile (SAM_KOL) and unit case studies (SAM_K1..K10, https://sameeeksha.org/pdf/CS_Foundry_Kolhapur-K5.pdf), BEE/PwC Foundry Sector Energy Mapping 2021 (BEE_MAP), TERI 2014 induction furnace benchmarks, Pandit et al. 2025 green-sand study (Mgmt & Prod. Eng. Review 16(4)), MERC Case 217 of 2024, MSEDCL D5 reliability reports.

| Item | v1 | Corrected | Source |
|---|---|---|---|
| Casting yield | 1.0 | 0.65 (sweep 0.55-0.75) | SAM_K5 p.2: ~3,040 t liquid for 1,976 t castings |
| Melt energy | 650 kWh per good t | 600 kWh per liquid t (sweep 550-700), so ~920 per good t | BEE_MAP p.36; SAM_K5 |
| Heats/day (2,880 t/yr) | 10 | ~15 one-tonne heats | derived |
| Base load | 450 kWh per good t | ~230, so total SEC stays 1,100-1,200 | SAM_KOL p.18-19 |
| Furnace power | 1 MW per t | 0.7 MW per t (sweep 0.4-1.0); cycle 60-75 min | BEE_MAP; TERI |
| Supply topology | one furnace draws at a time | per unit: one supply with changeover, or a shared supply feeding 2-3 crucibles under a kW cap | SAM_K5 (1,250 kW to 3 crucibles) |
| Holding | none | optional, 3-6% of rated kW with a lid; without one, plus the open bath's radiation (DERIVED: 56.5 kW at 1 t, emissivity 0.4 swept 0.3-0.5); max 30-45 min; SG iron pours right after Mg treatment | ASSUMPTION |
| Mould wait | 6 h | 1 h (sweep 0.25-3 h) plus a cap on moulds waiting | Pandit et al. 2025 |
| Cold start | flat 50 kWh | +20% energy and time on that heat (~+120-130 kWh, +1 slot) | TERI |
| IGBT retrofit | Rs 16.5 lakh | ~Rs 7-8 lakh per 100 kW (Rs 70-100 lakh for 1 MW) | SAM_K cases |
| VFD compressor | 10% of base | 5-8% of base | SAM_K cases |
| Furnace lid | 3% melt saving | 3% (kept) | SAM_K cases |
| Utilisation | implicit | explicit, swept; report savings vs spare melt capacity | derived |

Expect headline savings and paybacks to fall. Report them as found; never tune toward a target.

**Result after row 3 (MSEDCL FY2026-27, archetype):** scheduling saves 4.0% of energy cost with existing shifts (Rs 14.6 lakh/yr) and 5.8% with the shift one hour earlier (Rs 20.3 lakh/yr), with kWh/t essentially unchanged; the retrofit package cuts kWh/t by 10.4% (clears ADEETIE's 10% energy test) at a 3.1-year payback. Savings scale with spare melt capacity: 4 to 5% below 50% utilisation, about 2.1% at 70%, nothing at 80% (changeover supply). Since row 3 the baselines (B1, B2) obey every rule the scheduler obeys (`rules.violations`, `sim/tests/test_results.py`): the even spacing starts once the first heat's lining re-heat fits inside the shift, and a heat that would break a rule moves to the next slot that keeps them all without lifting the peak. B2 got Rs 0.43 lakh/yr cheaper (12,839 -> 12,824 Rs/t), so every saving shrank slightly (row 2: 4.1% / Rs 15.1 L and 5.9% / Rs 20.8 L). R1 ignores the moulding line by design and is labelled so (`breaks_rules`). Since holding without a lid is costed with the open bath's radiation (88.0 kW, 7.3): 3.6% (Rs 13.1 lakh/yr) and 5.2% (Rs 18.1 lakh/yr), kWh/t 0.6% and 1.0% above the usual day (the plans still hold metal for 3 and 5 slots), the retrofit package's payback 2.9 years; B2 does not move (it holds none).

**How we tell it:** the scheduler cuts the bill by about 4 to 5% with no capital; the retrofit plan cuts energy per tonne by about 10%; Galai measures both from the bill. Show the naive rule next to Galai: "melt from 09:00" saves 9.3% on energy but runs both furnaces together and lifts billed demand to 1,619 kVA, netting Rs 2.2 lakh/yr against Galai's Rs 13.1 lakh, and it ignores the moulding line, so the shop could not run it. Hourly CO2 (about 2% lower for scheduling; 1.7% in `results.json`) is upside, never the claim; the claim uses the CEA flat factor. It is also not unique: several plans tie on cost and kWh, and their hourly CO2 differs by up to 0.5 points (row 3 measured 2.8% and 2.4% for two equal-cost I1 plans against the old baseline). The decisive uncertainty is moulding-line flexibility under a 1 h mould wait: ask the Challenge 4 expert at the webinar.

**Live solving (rows 3 and 6):** after row 3's cuts (7.3) the archetype day proves optimal in about 0.2 s and a re-plan in 0.1 to 0.5 s; the slowest rows are a 1,000 kW shared-supply cap (~50 s, was ~180 s), 30% SG iron (~20 s, was ~35 s) and GERC (~6 s, was ~20 s). The API solves with a 3 s limit and shows whether the plan is proven and its gap; for the hard units the standing plan should be proven offline (it is reused), and re-plans from it prove fast because the past is fixed. `results.json` holds only proven runs; a full `galai simulate` takes about 6 min (was ~30). PuLP reports a HiGHS time-limit stop as "Optimal", so optimality is read from the solver status, never from PuLP's label.

UNIDO/BEE/DESL Coimbatore compendium (UNIDO_CBE, Sept 2020) is verified from an archive copy (pages 1-50): p.17 retrofit ranges (lid Rs 2.5-4 lakh, VFD compressor 3-15, IGBT 8-25), p.19-20 "600-700 kWh per ton of molten metal", p.33 IGBT case (750 kg, 0.66 -> 0.60 kWh/kg, Rs 25 lakh). Citation in `params.SOURCES`.

### 7.2 Generalised model (row 2)
1. ShopProfile replaces `params.FOUNDRY` and `build_shop`; furnaces may differ (capacity, kW); supply topology per 7.1.
2. Shift windows that wrap past midnight; more than one window per day.
3. kW/kVA cap per supply and contract demand instead of the hard "one furnace draws at a time".
4. Metal grades: per-heat kWh and superheat time; SG iron cannot hold.
5. Holding loss and cold start as in 7.1, so scheduling's kWh effect (fewer cold starts, less holding) is explicit.
6. Every scenario reports kWh/t, Rs/t and tCO2/t (flat CEA factor for claims, hourly profile as upside).

Built in row 2 (`profile.py`, `shop.py`, `milp.py`, `evaluate.py`):
- `profile.archetype(sheet)` builds a ShopProfile from a sourced sheet in `params.py`: `ARCHETYPE` (7.1, the default) or `ARCHETYPE_V1` (the frozen regression fixture; with `ECM_V1` it reproduces row 1's numbers to the rupee, `sim/tests/test_v1_fixture.py`).
- Archetype supply: one shared 1,400 kW supply, both 1 t crucibles at full power (0.7 MW/t). The K5 ratio (1,250 kW per 1,976 t/yr) gives ~1,820 kW for 2,880 t/yr, so 1,400 is not oversized. Contract demand is derived: (melt supply kW + base kW) / PF, rounded up to 50 kVA = 1,650 kVA. Changeover (700 kW) and a 1,000 kW cap are sensitivity rows.
- **Melt-capacity utilisation** = daily melt kWh / (melt kW x shift hours). It is the share of what the furnaces could melt in the shift that the day's tonnage needs; the rest is the room a plan has to move heats. The archetype runs at 40%. Savings are reported against it (`results.json` "utilisation", a headline block).
- A heat draws its rated kW and the last 15-min slot carries the remainder (600 kWh at 700 kW: 700/700/700/300 kW). A cold heat (furnace idle 2 h since the previous heat's nominal end) takes 20% more energy and draw time. Metal may wait up to 30 min at 4.5% of rating; SG iron pours at once.
- The scheduler adds the tariff's demand charge to its objective whenever the plan can move the billed demand (shared supply, holding, zone-excluded slots in the shift); before, "one furnace draws" made it a constant.
- Every scenario row reports Rs/t, kWh/t and tCO2/t (`tco2_t` flat CEA factor for claims, `tco2_t_hourly` as upside), plus kWh from cold starts and holding, so scheduling's own kWh effect is explicit.
- ECM capex: IGBT at Rs 7.5 lakh per 100 kW of melt supply (Rs 105 lakh here; swept 7 and 8), lid Rs 3.25 lakh, VFD Rs 8.5 lakh at 6.5% of base load.

### 7.3 Planning and robustness (rows 3 and 5)
1. Heats as a range with a penalty for heats below target.
2. Re-plan: fix heats before `now`, apply availability changes, solve the rest; under 3 s.
3. **Stochastic shop simulator (P3)**: heat time x0.85-1.3; feeder outages 0.5-2 per month, 10-60 min (MSEDCL D5; 0 for dedicated 33 kV feeders); forced reline every 100-350 heats; furnace trips and mould-line stops are ASSUMPTION. Plans and re-plans are judged over 1,000 disturbed days; savings are reported as a distribution.
4. **"Why this time" (P6)**: for each heat, the cost of moving it one slot earlier or later, from re-evaluation.

Built in row 3 (`planning.py`, `rules.py`, `milp.py`; `sim/tests/test_planning.py`):
- `plan_day(profile, tariff, date, inputs)`, `plan_week(profile, tariff, patterns, days, month)` with `plan_for(week, date)`, and `replan(plan, now, change)` take and return plain dicts (the module docstring lists every input and change). A plan carries its profile, tariff id, inputs, changes so far, heats (id, furnace, grade, first busy / start / melt end / tap / free times, hold, cold, status planned/running/tapped, ToD zone), heats cut short, targets and shortfall, the evaluator's numbers (energy and demand Rs, kWh/t, Rs/t, tCO2/t, peak kVA, kWh by cause), the moulding pace, and the solver's proven flag, gap and seconds.
- `date` prices the day in its month's ToD season; without one, the year's typical day (as in `results.json`).
- Heats as a range: per grade (min, target). A heat below target costs `shortfall_rs_per_heat` if the owner sets one; by default more than the whole day could cost, so a heat is dropped only when it cannot fit, and the plan says how many were dropped. A day whose exact heats cannot fit (say one furnace for the day) is re-solved as a range.
- Re-plan: a heat whose first busy slot (lining re-heat included) is before `now` is kept as it ran; the tap log (`"actual"`) can replace that set. Changes: furnace down, power cut, moulding line stop, extra heats, a new heats range. A started heat whose furnace goes down or loses power before it taps is cut short: its kWh so far are billed ("lost") and its charge is melted again as a new heat, from cold, at full energy (ASSUMPTION, conservative). The moulding line stops during a power cut (ASSUMPTION: the sand plant is electric). Moulds made before `now` were not tracked in row 3, so a heat already melting had no moulds when a line stop began at `now` (row 5 found 16 of 18 failed re-plans on Kolhapur medium came from this); row 3b fixes it, see below. Identical-furnace balancing and symmetry rows are dropped when re-planning, since the furnaces are no longer interchangeable. Re-plans add up: each plan carries every change so far.
- `rules.violations` is a second reading of the shop-floor rules, independent of the MILP rows (furnace busy, shift, hold, supply, contract demand (and, for plans, the contract demand less its headroom), downtime, power cut, `now`, and the moulding line as an exact interval check). Every plan is checked before it is returned and every test plan passes it. It showed that the row 2 baselines broke rules (B2's first heat re-heated its lining before the shift opened; on fast furnaces and B1 it tapped before the line had made the moulds; on a changeover supply heats overlapped); the baselines now obey them (7.1). R1 ignores the moulding line, labelled.
- "Why this time": for each heat not yet started, moving it one slot earlier and later is either blocked (with the rule, as a code the UI translates) or priced by the evaluator (Rs split into energy and demand, kWh, peak kVA). On a proven plan no allowed move is cheaper (tested).
- Solver speed: three families of valid inequalities (mould windows rounded to whole heats; a pigeonhole floor on billed demand; cliques on a binding kW cap). Same optimum on every case benchmarked; root gap on the archetype 1.8% to 0.3%; archetype 5.6 s to 0.2 s, holding 45 min 14.5 to 0.6 s, TNERC 10.6 to 0.7 s, 400 kW/t 5.9 to 0.2 s, SG 30% 39 to 17 s, GERC 21 to 6 s, cap 1,000 kW 178 to 51 s. Tried and dropped: aggregating the per-slot "two crucibles at full power" choice into one binary (no gain), fix-and-optimise over 5 to 12 h spans for the live path (stalls 6 to 9% above the optimum), seeding HiGHS with a greedy plan (no better at 3 s).
- Live path (`milp.solve_live`): HiGHS gets the 3 s budget (less 0.25 s) and returns its best plan with the gap; if it has none, a greedy plan built heat by heat under `rules.violations` comes back instead, priced by the evaluator (row 3b; `milp.objective_value` gives what the solver's objective would say, checked equal to a proven solve's) with a moulding pace from `rules.mould_schedule`, never by a second solve. Measured on this laptop at 3 s: archetype proven in 0.5 s; GERC optimal but unproven (gap 0.2%); SG 30% 3.3% above the optimum (gap 4%); cap 1,000 kW 3% above (gap 5%). The warm start from the current plan is passed but made no measurable difference once the model got small.

Row 3b (planning correctness; `planning.py`, `milp.py`, `rules.py`, `evaluate.py`, `simulator.py`):
- **The month so far** (3.2). `plan_day(..., md_so_far_kva, demand_cap_kva, demand_floor_kva, demand_spread_days)`, `replan(..., md_so_far_kva)`, `plan_week(..., md_so_far_kva, days_left)`. In the MILP the demand term becomes the counted MD's rise above the threshold at the monthly charge (telescopic slabs included, duty included), divided by `demand_spread_days` (1 for a day plan or a re-plan; the days left for a standing plan made mid-month). The default floor is the tariff's floor % of contract demand and its minimum; `evaluate.demand_floor_kva(tariff, cd, history)` adds the ratchet. A plan reports `counted_md_kva`, `demand_cap_kva`, and on a month-priced day `month_demand` (MD, threshold, rise kVA, rise Rs) and `month_rs` (energy lines plus the rise); "why this time" and `vs_previous` use it. Plans without month inputs, and every scenario in `results.json`, price demand as before (`results.json` regenerated: unchanged).
- **Moulds made before now.** A re-plan no longer re-makes the past: at `now`, R tonnes of moulds wait (the supervisor's `moulds_ready`, or the last plan's moulding pace since its own start less what was poured, at most the floor's cap, and never less than the heats still melting). Moulds of heats still melting are kept for them until they tap; the rest count as finished at `now` (ASSUMPTION: their real age is unknown) and are poured within the wait or scrapped. The MILP rows and `rules._mould_pass` are the same rules, read twice.
- **Tap log cuts.** A tap log entry may carry `cut` (the slot an outage or trip stopped it); once any entry does, the log decides which heats were cut. Before, a heat cut by an outage could count as tapped from its nominal tap time, and the simulator then melted an extra heat. A re-plan whose heats already done exceed the target now treats the target as met (it was infeasible).
- **Thread rule.** Every HiGHS solve in a process runs on one thread: `milp.highs()` is the only way a solver is built (calibrate included), `solve()` refuses any other thread count, and a test reproduces the trap in a fresh process (one default-thread solve makes the next one-thread solve stop with no plan) and the recovery (`milp.reset_highs_threads()`).
- **MD alert** (`planning.md_alert(plan, now, meter_kva, md_so_far_kva)`, for the supervisor view): would starting the heat now due lift the month's billed demand? If so: the kVA, the month's extra demand charge (duty included), and how long to wait (with the evaluator's change in today's energy lines), or the rule a wait would break (then re-plan). The meter's excess over the plan is taken to last the current 15-minute interval only. The shop simulator's guard (7.7) is the same rule run by a supervisor who heeds the alert.
- **Holding power by lid.** Metal waiting in a furnace draws `holding_frac` of its rating with a lid (4.5%, 31.5 kW for the archetype's 700 kW crucible: ASSUMPTION scaled from IFC13 p.8). Without a lid the open bath also radiates: DERIVED, Stefan-Boltzmann at 1,450 C (ASSUMPTION) over a bath 0.6 m across at 1 t, scaled as capacity^(2/3) (ASSUMPTION; a 1 t crucible's bore NOT FOUND), emissivity 0.4 (ASSUMPTION, swept 0.3-0.5; molten iron 0.35 at 1,810-1,860 K, Ratanapupech and Bautista 1981, as tabulated by IFRF): 56.5 kW at 1 t, so 88.0 kW in all. Cross-check: OTTO JUNKER (Foundry-Planet, 10 Jul 2024) gives a 15 t furnace's loss rising from about 275 to about 600 kW with the lid open, +53 kW at 1 t on the same scaling. Planner, evaluator and shop simulator read the same `HeatKind.hold_kw` (`params.open_bath_kw`), so a held slot costs the plan what it costs the day. No fleet furnace has a lid; the lid ECM (I3) removes the radiation term as well as its 3% on the melt.
- **Contract demand as a cap with headroom.** Plans, re-plans and Galai's live guard keep the load below the contract demand less 2.6% (`params.CD_HEADROOM_PCT`, ASSUMPTION, swept 0-4%: the billed PF two standard deviations below the planned 0.95, 2.1%, plus a class 0.5S meter, 0.5%, IEC 62053-22), as an MD controller's set point sits below the contract demand. Holding it never costs a heat: in the MILP the kVA above the cap costs half a heat's shortfall penalty across the whole headroom band, and the contract demand itself is a hard limit. A plan that has to rise above the cap says so (`plan.cd`: cap, kVA over, reason `cd_headroom`); a re-plan takes heats already running as given. The MD alert also fires when a start would lift the load above the cap (reason `cd_headroom`). In the shop simulator Galai's guard keeps the cap in every slot unless waiting would stop a heat tapping in time; the usual day keeps no headroom and pays any excess-demand charge, as shops do. Why: on Agra (CD 1,650 kVA, both crucibles with the base load 1,625 kVA at PF 0.95) a guarded month billed at the drawn PF 0.941 with meter noise reached 1,655.9 kVA, above the contract demand, though no plan crossed it at the planning PF.
- **What the headroom costs, and what is not priced.** The cap costs money only where a unit's contract demand leaves less than 2.6% above its full draw (both crucibles at full power with the base load), so that running them together breaks the cap. In `results.json` that happens once: the utilisation sweep's 500 kW/t case, contract demand 1,200 kVA against a full draw of 1,198 kVA, where the plans stop running both crucibles at full power together and Galai's saving on energy cost falls from 4.0% to 0.2% (existing shifts) and from 5.4% to 1.6% (shift moved), every heat kept. Every other standing plan in `results.json` is unchanged by the cap (the 0% and 4% headroom rows of the sensitivity table equal the base case). What the cap buys, a month that stays below the contract demand when the billed power factor or the meter reads a little off, is not priced in `results.json`, which bills every day at the planning power factor; it shows only in the simulated monthly bills (7.7, where Agra's billed demand falls from 1,516 to 1,408 kVA). The right contract demand for such a unit is a recommendation in its own right (raise it by a few percent), not a planning setting.
- **Live budget covers the whole call.** `solve_live` and `plan_day`/`replan` count the budget from the request's start: HiGHS stops 0.25 s before it ends, and 0.3 s is kept for the evaluator's numbers and "why this time".
- **Per-tonne basis.** A plan's numbers carry `energy_rs_t` (every per-unit line and duty, the basis of `results.json` cost_t) and `demand_rs_t` beside `rs_t` (their sum).
- **Load-proof tests.** A test that asserts what the best plan is gives HiGHS 120 s and asserts `proven_optimal`; what the live budget does is tested with a stubbed solver (no clock); the 3 s re-plan speed claim is measured only when the machine is idle (load average under a quarter of the cores) and skipped otherwise.

Row 3c (plans with slack; `planning.py`, `milp.py`, `rules.py`, `evaluate.py`, `simulator.py`, `fleet.py`):
- **Why Agra billed more than its usual day.** Checked on replayed days: under the plan alone every month's MD came from the shift's last two heats at full power together. Heats running long (time x0.85 to 1.3) delayed the next heat on the same furnace, the delays piled up through a tightly packed night, and in the last hour a late heat cannot wait for the other crucible because it must still tap in time. Under re-planning, a re-plan made when a heat was 30 min late had to fit every heat inside the shift and planned two crucibles together.
- **Slack in plans and re-plans** (standing and day plans, and re-plans; `planning.busy_margin`): a planned heat keeps its furnace for the extra slots a heat at the 90th percentile of that spread takes (the unit's learned p90 from its measured heats where there are enough, P9; else the simulator's spread, x1.255) (1 slot on Kolhapur medium, Rajkot and Agra), and in the last hour of the shift (`milp.END_WINDOW_SLOTS`, ASSUMPTION: the overtime a late heat may use) the demand charge counts each heat as if it could start that much later (`milp._late_start_load`), so the last heats keep apart. Energy and every shop-floor rule stay on the nominal load. Where one crucible draws at a time (a single furnace, a changeover supply) there is no slack: it would only push heats into dearer hours (+4.9% energy on Kolhapur small when tried). A day too tight for the slack is planned without it (`solver.slack`). On a calm day the slack costs nothing on four of five units (equal-cost plans exist) and 0.1% on Agra in April. Re-plans keep the same slack (P17 diagnosis, 7.10): Galai re-plans on events, not on drift, and a re-plan on nominal heat times put the day's last heats later than the floor runs them; where the slack plan prices above the current plan's remainder, the remainder is kept (row 3d's floor).
- Tried and dropped: counting every heat as possibly late in the demand charge (Kolhapur medium's calm day +3.4%; Agra's plan then accepted the 1,625 kVA peak outright, and took 170 s to prove), and a supervisor who refuses any re-plan that lifts the month's MD (Agra +0.4% on the bill, but 0.26 heats a day not melted against 0.14 for the usual day: throughput comes first).
- **Overtime-aware re-plans** (`Day.overtime_slots`; `planning.OVERTIME_MIN`, ASSUMPTION: the crew stays up to 1 h to pour, as the simulator lets every policy do; crew overtime pay not priced): a re-plan that would drop a heat or lift the month's MD is solved again with its last heats allowed to tap up to 1 h after the shift's end, the base load billed until they do; the one dropping fewer heats, then costing the month less, is kept. The MILP, `rules.violations` and the evaluator read the same overtime. In such a re-plan the moulding line may run in the overtime hour too (`rules.mould_span`, read by the MILP and `rules` alike), so a moulding stop or a power cut delays the day's later pours rather than losing them, as the shop simulator assumes for every policy (row 5's ASSUMPTION); its floor cap still holds. On the archetype, a 90 min power cut and two extra heats: 15 heats with the line stopping at the shift's end, 16 with it.
- **Reproducible offline runs.** `plan_day`/`replan(node_limit=)`, `run_day`/`disturbed_days(replan_node_limit=)`, `fleet.build` and `galai fleet --replan-node-limit`: HiGHS stops after a number of branch-and-bound nodes, not at a time limit, so a run gives the same plans on any machine load (PuLP's HiGHS status table has no entry for that stop; `milp._HiGHS` reports it as an iteration-limit stop). `galai fleet` uses 100 nodes per re-plan (98 to 99% of Agra's and Rajkot's re-plans prove within it, median 0.1 to 0.3 s; 500 and 2,000 nodes prove no more) and 20,000 per standing plan. Wall-clock times leave `fleet.json` for `fleet_timing.json`; two full runs give byte-identical `fleet.json` (7.7). The live API keeps its 3 s wall-clock budget.
- **Benefit per unit** (`fleet.benefit`, in `fleet.json` as `units[k].benefit`): low, moderate or good from the headline reading's whole-bill and energy-line savings (thresholds in `benefit_rule`, ASSUMPTION), with reasons that quote the numbers (MD rise, heats not melted, one crucible at a time, melt use). The audit and owner views show it: Galai says up front which units benefit.

Row 3d (the floor; `planning.py`):
- **Never worse than what the shop already does.** Measured on the live API (row 6): at a tight budget the solver returned unproven plans dearer than the usual day (Agra Rs 3,804 a day at an 85% gap on 0.1 CPU; Kolhapur medium Rs 358); at a 0.05 s budget here the fallback plan was Rs 4,861 (Agra) and Rs 631 (Kolhapur medium) a day dearer. Every plan now has a floor: the better, on the day's own objective, of two plans that keep every rule under the day's conditions: the usual day (B2, if it melts the heats wanted; for a re-plan, the current plan's remainder: started heats as they ran, the planned heats not yet started, matched by id, as planned) and the greedy plan.
- On the live path (wall clock, at most 10 s) the floor is HiGHS's starting plan. On every path, a plan the evaluator scores worse than the floor is replaced by it, unproven, with the reason as `solver.status` (`kept_usual_day`, `kept_current_plan`, `kept_rule_plan`); so is an unproven plan that is the floor itself (rather than "Optimal" with a 100% gap), and the case of no plan at all. The score is `milp.objective_value`: the day's objective (Rs, or kg CO2 for a CO2 plan) with the demand term the solver uses (the month's rise or the yearly share, cost plans only); heats not melted come first, unless the owner put a price on a lost heat, which is then added as the solver adds it. When a plan keeps slack (row 3c) the usual day may not be a feasible start for HiGHS; the check still holds. Offline runs (proven, or a node limit) keep their search unchanged: `results.json`, `fleet.json`, `views.json` and the static demo files regenerated, identical.
- At 0.05 s a day plan is now the floor itself (Agra and Kolhapur medium: the usual day, saving Rs 0 instead of losing Rs 4,861 and 631; Rajkot: the greedy plan, Rs 378 below its usual day). At 3 s Agra and Kolhapur medium find their better plans as before; Rajkot keeps the greedy plan (Rs 378 below the usual day; before the floor's second candidate the seed hid it).
- An independent code review found four issues in the first version: it compared rupees for CO2 plans, seeded only the usual day (hiding a cheaper greedy plan), labelled a returned seed "Optimal", and matched the remainder by equality. All four are fixed, each with a test.

### 7.4 Upgrades accepted 2026-11-09

| Id | Upgrade | Row |
|---|---|---|
| P1 | Bill engine reproduces a real MSEDCL bill to the paisa | 1 (done, `sim/tests/test_tariff.py`) |
| P2 | Bill PDF to calibrated unit model in under a minute, with uncertainty | 4 (done, 7.6) |
| P3 | Stochastic robustness over 1,000 disturbed days | 3, 5 |
| P4 | Software-in-the-loop meter rig (section 7.5) | 5b |
| P5 | Cluster and grid view: shiftable MW, evening-peak relief, hourly CO2 | 9 |
| P6 | "Why this time" per heat | 3, 8 |

### 7.5 Software-in-the-loop rig (P4, no physical hardware)
- A virtual meter serves Modbus TCP (pymodbus, version pinned; optional RTU over a socat virtual serial pair) with the register layout of the Schneider EasyLogic EM6400NG, taken from Schneider's published register list ("PM2100/PM2200/EM6400NG register list", se.com; EM6400 register map via se.com/in FAQ FA349907).
- The stochastic shop simulator executes the plan and drives the meter's power, energy and PF registers.
- A gateway process polls the meter over Modbus as the field gateway would and writes MeterSeries.
- The dashboard shows plan vs metered actual, priced with the real tariff, at 60x time compression. Fault buttons (furnace trip, power cut, mould line stop) trigger a live re-plan.
- Claim, word for word: "simulated meter, real protocol and Schneider's published register map; a real EM6400NG connects by changing the address". Never present it as a physical meter.

Built in row 5b (`sim/src/galai/rig/`; `sim/tests/test_rig.py`; `galai rig`, `galai rig --check`):
- **Register map** (`rig/registers.py`): 78 registers, each cited by register number to Schneider's "Public_EM6400_PM2xxx PMC Register List_v1040.xls" as served by download.schneider-electric.com (Internet Archive capture of 2021-04-16, `rig/registers.LIST_URL`): every one matches it on number, description, units, size and data type, with "EM6400 NG = Y" (VERIFIED). The later v1050_6 (30 Aug 2024, the attachment of se.com FAQ FA349907), read from a GitHub copy because se.com refuses scripted downloads, agrees and is kept as SECONDARY. Serial Number is left out: v1050_6 puts it at register 130, v1040 at 403 with the EM6400 NG column blank. Served and read: identity (Product ID register 90 = 15511 for EM6400NG, model, maker), clock (1837-1843), setup (2014-2031), V (3020-3036), I (3000-3010), kW/kvar/kVA per phase and total (3054-3076), PF (3078-3092, the list's four-quadrant float), Hz (3110), energy as FLOAT32 kWh/kvarh/kVAh (2700-2722) and INT64 Wh/VARh/VAh (3204-3251). Two conventions neither Schneider document states are SECONDARY (AGG Software's map, a working ESPHome PM2230 config): request address = register - 1, and multi-register values most significant word first. A real meter read the wrong way fails the Product ID check at once.
- **The device** (Conzerv EM6400NG User Manual NHA2768503-01): Modbus RTU on RS-485 only (4800 to 38400 baud, default 19200, even parity). A field gateway reaches it through an RS-485 to Ethernet converter, which is what the rig's Modbus TCP server stands in for (unit id = RTU address). `--rtu auto` also serves RTU through two joined ptys (no socat needed; parity N there, because Linux ptys refuse the parity flag) and the gateway then reads over RTU.
- **Virtual meter** (`rig/meter.py`, pymodbus 3.16.2 pinned): integrates energy from the kW it is told each simulated minute; answers only listed addresses (exception 02 elsewhere, 01 on a write), as the device can. The model register says "EM6400NG-SIM" and the maker register "Galai simulation", never the vendor's name. Electrical side, ASSUMPTION and money-neutral: 11 kV HT metering, VT 11,000/110 V, CT primary sized to 1.2 x the contract demand's current, balanced phases, 50 Hz, the profile's PF lagging; in a power cut the meter stays on (UPS) and reads 0 V, PF and Hz N/A.
- **Driver** (`rig/driver.py`): the row 5 simulator's day (`simulator._Day`, not edited) stepped one 15-minute slot at a time against a clock, 60x by default (a slot every 15 s). Faults from the HTTP endpoint or the terminal (furnace trip, power cut, moulding line stop) apply at once and call `planning.replan` with the heats as they ran. Disturbances: `none`, `spread` (heat time x0.85-1.3, default) or `all` (row 5's random outages, trips, relines, line stops). Stepped with no faults, the live day equals `simulator.run_day`'s day kW for kW (tested).
- **Gateway** (`rig/gateway.py`, a separate process): reads the blocks above over Modbus, checks the Product ID, reads clock and INT64 energy with a clock re-read so they belong together, polls fast near each quarter hour so it reads the boundary itself, interpolates a missed boundary only between polls at most 5 min apart (flagged) and otherwise leaves a gap. Writes `meter.csv` in `meter.py`'s format (read back by `meter.read_csv` unchanged), `series.json` and `gateway.json` (live readings, raw words of the last read, plan vs metered Rs so far priced by `evaluate.score_load`, the day's highest 15-minute kVA).
- **Web hook** (rows 8-9): `galai rig` serves `GET /state` (driver + gateway JSON), `GET /registers` (address, raw words, decoded value, list row), `GET /meter.csv`, `POST /fault`.
- **Results** (this laptop, under load from other jobs): `galai rig --check` on all five fleet units: every 15-minute interval the gateway read over Modbus TCP (83 to 99 a day) within 1 Wh of what the meter integrated (the INT64 registers floor to whole Wh), all read at the boundary itself. Re-plans after a live fault: 0.05 to 0.92 s. In real time at 60x with the gateway as its own process, every boundary was read exactly, over TCP and over RTU. Where a fault lands mid-slot, the meter counts it from that minute and the simulator's 15-minute book from the slot start (up to 1% of the day's kWh with three faults); the meter is what gets priced.
- **Row 5c fixes** (after an end-to-end test): at 1800x the gateway used to poll on a real-time cadence and missed most quarter hours (one run metered 210 of 11,650 kWh). It now schedules its reads on the meter's own clock: when the next quarter hour is due within one poll period it sleeps until just before it, watches the clock and reads the boundary itself. At connect it times a snapshot on its link and refuses a `--speed` it cannot keep (`max_speed` = 60 s / (3 x snapshot), shown in `gateway.json`). Runs stop after 24 h, so no clock quarter hour is metered or priced twice; the summary is written whatever the run reached and compares every quarter hour with the meter. `--check` reads over RTU with `--rtu auto`; RTU on the pty pair runs at 38400 baud (the meter's top rate, manual p.73). `--faults script|random|none` injects faults live through the same path as `POST /fault` (script: a fixed day; random: drawn with `--seed` from row 5's rates); `--disturb all` remains the simulator's own random disturbances. `/state` names the transport the gateway reads over. Real-time runs, kolhapur_medium, whole day (96 quarter hours, past midnight): 1800x and 600x over TCP and over RTU read 96 of 96 at the boundary, 11,655.2 kWh metered against 11,655.2 on the meter, worst interval 1 Wh; 60x for 2 h over each read 12 of 12. Snapshot: TCP 0.2 to 1.1 ms (keeps up to about 18,000x), RTU 7 to 13 ms (about 1,600 to 2,800x, so under heavy load the gateway refuses 1800x over RTU rather than miss quarter hours).
- **Maximum-demand alert** (row 5c, on row 3b's `planning.md_alert`): `GET /state` carries `md_alert` (heat_id, furnace, planned_start, now_kva, md_so_far_kva, floor_kva, start_now_kva, rs_month, wait_min, start_at, wait_rs, wait_blocked). It is worked out at the start of each quarter hour, before the floor starts what is due, for the plan's heat that is due (or up to 2 h late) and has not started, with the meter's kVA at that instant and the day's metered MD so far (the highest finished quarter hour in the zones the billing demand counts; the plan's month MD if higher). The rig's floor still starts the heat (no guard), so the alert shows what the supervisor would have been told. A day run as planned raises none (the first version read the meter one minute late and alerted at every planned hand-over between crucibles); with furnace A's heats overrunning at full power it fires at 08:00 (1,387 kVA against the 1,238 kVA floor) and 09:45 (1,619 against 1,387), and not after the day's MD reached 1,619.
- **Demo scenario** (`--scenario demo`, labelled "scripted demo scenario" in `/state` and in the terminal): a scripted kolhapur_medium day for the video. No random spread; the heat running beside the one due at the cue takes 1.3x its time at full power (a slow charge; ASSUMPTION, scripted on purpose), so the next heat would start beside it and the alert fires on cue. The cue is placed by one rule, shared with the static demo (`rig.driver.demo_cue`): the first heat due beside another furnace's melting heat, 2 h or more into the shift, whose alert can wait within every shop-floor rule (labelled "placed where waiting is possible, to show the alert's advice"); if no overlap allows it, the first whose alert fires, labelled with the reason ("no overlap today allows waiting within the mould rule; the alert advises a re-plan"). No other unit or day is searched. A scripted trip within an hour of the cue would cut the overrunning or the waiting heat, so it moves to 65 min after the cue (`scenario.trip.moved_from`). `--overrun-at` places it by hand. `/state` carries the choice in `scenario.placement`; a furnace trip at `--trip-at` (13:05), re-planned. The same day for any seed. Each fault's record also carries the re-plan's proven flag, gap, and the plan's whole-day energy Rs before and after with the change, so the supervisor screen never subtracts.
- **Closed**: the late moulding line stop that made the re-plan infeasible (Kolhapur medium, 17:05) re-plans since row 3b credits moulds made before now. Open: the demand charge is monthly and is not split into days in the live view; it shows the day's highest kVA and the alert instead.

### 7.6 Bill reader, calibration and monthly savings (row 4)
Built in row 4 (`bill.py`, `calibrate.py`; `sim/tests/test_bill.py`, `test_calibrate.py`, `billsynth.py`):
- **Bill reader** (`read_bill(pdf | text)`): `pdftotext -layout` plus word positions (`-bbox`) for the zone MD bar chart. The public Dec 2025 sample is a scan with an OCR layer, so figures print cut short or misread; each is recovered from a second printed figure: zone C and D units from their ToD charges (7,825 and 6,788 to the unit), A and B from their printed shares rounded to sum to the total, billed demand from demand charge / rate, three table borders read as "10.00" fixed only because the lines then add up to the printed total to the paisa. Zone MD B 123 and C 95 come from the bars; A and D are not in the OCR layer and are listed in `missing` for the form. The tariff is picked from the tariff code and month (`msedcl/ht-ia/2025-07-01` for Dec 2025). `reconcile()` feeds the parsed units, demand and printed rates to `tariff.bill()`: every line matches to the paisa. Manual entry builds the same record (`bill_record`). The backend host needs poppler-utils.
- **Calibration** (section 5): 0.03 to 0.3 s for 1 to 6 bills. The calibrated ShopProfile carries the fitted base load, standby load, grade kWh/t (scaled from the hint), the bills' PF, contract demand and mean tonnage, and `calibration`.
- **Recovery test** (`test_calibrate.py`): bills made from known profiles by the evaluator (days of the shop's usual pattern, 1% noise on each zone's kWh, charges from `tariff.bill()`); the fit's hint is the archetype (600 kWh/t liquid, yield 0.65, base 230 kWh/t, no standby) while each true shop melts at 640 kWh/t with yield 0.62, base 260 kWh/t and 0 to 25 kW standby. Five shops: archetype, changeover supply, 70% utilisation, a shop that melts late in the shift (not the hint's pattern), split night shifts. Declared tolerance over 5 noise draws each, all met: one bill: warm melt kWh per good t within 4%, base load within 8%; three bills at different tonnage: within 7% and 12%; every case: standby within 1 kW, melt share per zone within 2 points, and the reported ranges hold the truth in at least 4 of 5 draws. A 10-draw sweep with 1, 3 and 6 bills: every range held the truth (150 of 150); worst points 5.9% on melt kWh/t and 9.8% on base load; on the split night shifts with 6 bills the standby point was 11 kW off (inside its range: standby, overtime load and overtime melt trade off there).
- **Row 5's fleet** (`simulator.year`, 12 bills each, disturbances on): the first version missed on two units. Rajkot (3 x 500 kg, GERC): melt 791 against 978 true, outside its range; Kolhapur small: standby range too tight. Causes: the simulator credits a month's good tonnes from its target while the furnace melts whole heats (tonnage off by up to ~8% for a 7.4-heat day, moving with the tonnage level, which flattens the fitted slope); standby running on days off; late heats running into overtime. The model now has the tonnage tolerance, standby on days off and the overtime hour, and row 5 credits tonnes from the metal tapped. With both, all five fleet units fall inside every range. Points on the other four units: melt kWh/t within 2.1%, base load within 4.5%; Rajkot 7% low on melt and 33% high on base (confidence low): GERC has no zone wholly outside the shift, so standby, base load and overtime share one zone, and its bills span only +/-6.5% in tonnage.
- **Monthly savings check** (`savings(calibration, bill)`, IPMVP Option C idea): reprices the calibrated baseline at the month's tonnage, operating days, tariff, printed rates and ToD season with `tariff.bill()`; the baseline's billed demand is the usual counted MD scaled by how the usual day's modelled peak moves with tonnage, with the bill's own ratchet and CD floor. Output: actual and baseline Rs, saving and its range (LP min and max of the baseline over the consistent settings), Rs/t, kWh/t, tCO2/t (flat CEA factor), zone shares (D down, C up), billed demand, one action (`peak`, `move_heats`, `contract_demand`, `keep`), what is normalised and what is not (grade mix, yield changes, new equipment, PF, the month's mix of heavy and light days). Tested on a synthetic month run on Galai's plan: within 1.5% of the bill of the true saving and inside its range at 0.9, 1.0 and 1.1 times the usual tonnage. At 1.1 the month has one 18-heat day whose plan runs both furnaces at full power and sets the month's billed demand (1,638 kVA against 1,406 the usual way), so the month costs more; the check reports it and names the peak. This is the open point from row 3 (a daily plan prices demand as if every day were like it).
- **Bill to first plan** (`bill_to_plan`), measured on this laptop: PDF read 0.14 s, calibration 0.02 s (0.03 s for three bills), first plan 2.85 s at its 3 s live budget; about 3 s in all, against the one-minute target (`test_bill_to_plan_under_a_minute`). That plan came back unproven with a 3.3% gap: a calibrated kWh/t (here 665 per liquid tonne at the hint's yield) gives a heat a part-power last slot that makes the day slower to prove than the archetype's (at 640 kWh/t a day takes over 8 s to prove; at 600 about 2 s). For a unit's standing plan, prove it offline (7.1). The public bill is not a foundry's (peak 123 kVA), so the calibration and plan in that test run on a synthetic archetype bill; the PDF read is the real one.
- HiGHS keeps one thread pool per process: an LP solved with the default thread count makes every later `threads=1` scheduler solve fail at once. The calibration LPs run on one thread for that reason.

### 7.7 Synthetic fleet, shop simulator and meter import (row 5)
Built in row 5 (`fleet.py`, `simulator.py`, `meter.py`, `evaluate.score_load` and `evaluate.month_bill`; `sim/tests/test_fleet.py`, `test_simulator.py`, `test_meter.py`; `galai fleet` writes `data/fleet.json` and a month of meter readings per unit in `data/fleet/`, all labelled synthetic).

**Fleet (section 10).** Each unit is written as the onboarding wizard's answers and goes through `fleet.onboard(form)`, the path a real unit takes: any answer left out or "unknown" takes the archetype's value, and the profile records where every value came from. Sizes come from TERI/SAMEEEKSHA cluster profiles (full citations in `fleet.SOURCES`; page = PDF page); shifts, supply layouts in Rajkot, Belagavi and Agra, and standby loads are ASSUMPTION (NOT FOUND).

| Unit | Tariff | Furnaces, supply | Good t/month | Shifts | Melt use | Anchors |
|---|---|---|---|---|---|---|
| Kolhapur medium | MSEDCL HT-I | 2 x 1 t, 700 kW each, shared 1,400 kW | 240 | 07-23 | 40% | the archetype (7.1) |
| Kolhapur small | MSEDCL HT-I | 1 x 500 kg, 350 kW | 60 | 08-20 | 57% | SAM_K K3 (500 kg / 350 kW); TERI12-KOL p.15, p.17 (small band, 50-200 t/month typical) |
| Rajkot | GERC HTP-I | 3 x 500 kg, 350 kW each, shared 900 kW | 125 | 07-23 | 33% | TERI15-RAJ p.9 (500 kg most common); TERI-RAJ-DD p.4 (49 of 110 units at 500-2,000 t/yr) |
| Belagavi | KERC HT-2(a) | 2 x 500 kg, 550 kW each, changeover | 125 | 07-23 | 55% | TERI15-BEL p.9 ("500 kg (550 kW)" most common), p.7 (60 units at 100-150 t/month) |
| Agra | UPPCL HV-2 | 2 x 1 t, 700 kW each, shared 1,400 kW | 250 | 22-14 | 43% | TERI18-AGRA p.11, p.13 (300 kg to 1 t), p.10 (Medium band 250 t/month), p.15 (Medium and Large melt by induction) |

Agra's tariff is ASSUMPTION: the city is supplied by the Torrent Power franchise of DVVNL (TERI18-AGRA p.14; franchise from 1 Apr 2010), and no Torrent Agra rate schedule was found. UPERC's state-discom orders list Torrent Agra's billing determinants by category and sub-category (FY2021-22 order, uperc.org), which suggests the state schedule's categories apply; not confirmed, so the HV-2 values stand as an ASSUMPTION for Agra city. Two Agra layouts were dropped because their day does not prove optimal in time: three shifts round the clock (gap 1.6% at 300 s) and a 1 t + 500 kg pair (gap 4.5% at 120 s). The round-the-clock case also showed a scheduler bug, fixed here: the MILP took every day's first heat as cold, while the evaluator lets yesterday's last heat keep it warm (the day repeats). The MILP now counts yesterday's heats, and keeps the "first heat is cold" cut only when no heat can end close enough to midnight; no number in `results.json` moves (regenerated and compared).

**Shop simulator (P3, 7.3).** A day's disturbances are drawn once and every policy meets the same ones:
- `usual`: the B2 day, run as a supervisor runs it today (each heat as soon as it can go at or after its time, on another furnace if its own is down);
- `plan`: Galai's standing plan for the month's ToD season (solved offline, every one proven), run the same way;
- `replan`: the plan, re-planned with `planning.replan` (3 s live limit) at each outage, trip, reline or line stop and when a heat runs 30 min late.

Disturbances (`simulator.Disturbances`): heat time x U(0.85, 1.3) with energy moving 0.27 x the time change (DERIVED from BEE_MAP p.137: 50 to 70 min came with 652 to 723 kWh/t); feeder outages 0.5 to 2.1 per month, 10 to 60 min (MSEDCL D5; borrowed for the other states, ASSUMPTION); a forced reline every 100 to 350 heats that takes the furnace out for the rest of the day (reline downtime NOT FOUND); furnace trips 0.1 per furnace-day, 15 to 60 min, and line stops 0.2 a day, 15 to 60 min (both ASSUMPTION, NOT FOUND). A heat cut by an outage or a trip is billed for what it drew and melted again from cold, as `replan` assumes. A late heat still runs if it taps within 1 h of the shift's end (ASSUMPTION, every policy); a heat the re-plan cannot fit under the moulding rules is run late the same way, so re-planning never loses throughput to a rule the other policies ignore. An undisturbed simulated day reproduces the evaluator's planned day to the rupee (tested). Realised days are priced by `evaluate.score_load` and billed month by month by `evaluate.month_bill` (zone units, zone MD, billing demand with its ratchet, every charge from `tariff.bill()`).

One behaviour is not sourced and moves the bill a lot: whether a supervisor lets a late heat start alongside the other furnace's, lifting the month's billed demand, or waits. Both are run. `guard`: a late heat waits rather than lift the load above the highest of the day's planned peak, the month's MD so far and the billing-demand floor, in the slots the billing demand counts, unless waiting would stop it tapping in time; the same rule for every policy (row 3b; row 5's guard held each policy to its own planned peak in every slot, which handicapped the usual day: its 966 kVA peak pushed late heats to the shift's end, where they overlapped). `no_guard`: it starts as soon as the supply has room. Since row 3b the headline is the guard reading: Galai's supervisor view shows an MD alert before a heat would lift the month's MD (`planning.md_alert`), which is what makes waiting possible; `no_guard` stays beside it.

**Results, 1,000 disturbed operating days per unit (41 months from April 2026), `replan` against `usual` on the same days, guard reading (row 3c; regenerated with holding by lid, the contract-demand cap and re-plans on events, see below).** Energy lines per day (every per-unit bill line and duty, Rs per good tonne): mean, 5th to 95th percentile. Whole bill per month (demand charge included): mean and 5th to 95th percentile over the 41 months; the no-guard reading in brackets. Re-plans stop after 100 branch-and-bound nodes, not at 3 s, so two runs give the same file to the byte (7.3, row 3c); 98 to 99% of re-plans prove within that.

| Unit | Energy saving per day | Bill saving per month (no guard) | Billed demand, usual vs replan | Heats not melted per day, usual vs replan | Benefit |
|---|---|---|---|---|---|
| Kolhapur medium | 2.9% (-0.7 to 6.3) | 3.0% (1.1 to 8.2) (6.9%) | 1,294 vs 1,247 kVA | 0.09 vs 0.07 | good |
| Kolhapur small | 2.8% (0.0 to 5.9) | 2.1% (1.4 to 2.9) (2.1%) | 417 vs 417 | 0.19 vs 0.17 | good |
| Rajkot | 4.2% (2.4 to 7.0) | 3.5% (3.0 to 3.9) (4.0%) | 894 vs 892 | 0.03 vs 0.01 | good |
| Belagavi | 1.1% (-0.9 to 3.2) | 0.9% (0.0 to 1.8) (0.9%) | 655 vs 655 | 0.02 vs 0.03 | moderate |
| Agra | 1.8% (-0.8 to 4.1) | 0.2% (-2.8 to 5.1) (3.5%) | 1,287 vs 1,408 | 0.14 vs 0.19 | moderate |

How to read it:
- The energy saving survives disturbed days: 2.9% on Kolhapur medium, 4.2% on Rajkot, 1.8 to 2.8% on Agra and Kolhapur small, about 1% on Belagavi. kWh per tonne stays within 0.6% of the usual day: scheduling moves rupees, not kWh.
- Against the previous table (guard reading; whole bill, energy lines, heats not melted per day under re-planning): Kolhapur medium 3.3% to 3.0%, 3.3% to 2.9%, 0.06 to 0.07; Rajkot 3.9% to 3.5%, 4.7% to 4.2%, 0.02 to 0.01; Agra -0.7% to +0.2%, 2.1% to 1.8%, 0.17 to 0.19, billed demand 1,516 to 1,408 kVA, benefit "low" to "moderate"; Belagavi 0.9%, 1.1%, 0.05 to 0.03; Kolhapur small unchanged. The usual day does not move. Causes: holding without a lid now costs 88.0 kW, not 31.5 (7.3), so plans and re-plans hold less and the energy lines save less; the contract-demand cap keeps Agra's re-planned days off its contract demand (no headroom: -1.1% and 1,527 kVA, same days); re-plans now come on events only (0.4 to 0.6 a day, from 0.6 to 1.4), and the moulding line runs in a re-plan's overtime. The cap costs no heats (Agra without it: 0.190 heats a day not melted, with it 0.188); the 0.016 a day more heats not melted on Agra and Kolhapur medium against the previous table come with the move to re-plans on events, which over the pilot's throughput test melts as many heats as the usual day or more on every unit (7.10).
- Against row 3b (guard reading): whole bill Kolhapur medium 2.4% to 3.3%, Rajkot 3.8% to 3.9%, Agra -1.3% to -0.7%, the others unchanged within 0.1 point; heats not melted fall on every unit with two crucibles (Kolhapur medium 0.09 to 0.06, Agra 0.22 to 0.17, Rajkot 0.035 to 0.02, Belagavi 0.07 to 0.05). Energy lines move by 0.1 point or less except Kolhapur medium, 3.5% to 3.3%: heats a re-plan used to drop are now melted, some in the overtime hour. Row 3b's figures ran at a 3 s wall-clock limit and moved by up to 0.1 point run to run.
- Row 5 reported 5.4% (no guard, headline) and 8.8% (guard) for Kolhapur medium; both were too high. Row 5's re-plans failed after 18% (no guard) and 5.5% (guard) of attempts, almost all after a moulding line stop, and the shop then kept running its plan as if the line had not stopped; and row 5's guard held the usual day to its own 966 kVA peak (it billed 1,611 kVA; under the fair guard 1,293). Row 3b fixed both (ablation over the same days: crediting moulds alone 5.4% to 4.5%; the tap log's cuts +0.4; month pricing -0.1, inside the rerun noise).
- Pricing re-plans for the month (7.3) moves the fleet's bills by 0.1 point or less, because no disturbance asks for extra heats; where a plan does set the month's MD it matters: row 4's synthetic month with one 18-heat day, planned at the 3 s live budget, bills 1,638 kVA and 0.85% more than the usual month when demand is priced as a year of identical days, 1,238 kVA and 5.37% less when priced for the month.
- Agra now saves 0.2% on the whole bill under the guard (was -0.7%), with 0.04 more heats a day not melted than its usual day, and is assessed "moderate" benefit (was "low"). Cause of its small saving (checked on replayed days): its standing plan packs 16 heats into UPPCL's cheap night band; heats running long delay the next heat on each furnace, the delays pile into the shift's last hour, where a late heat cannot wait for the other crucible, and the two crucibles meet at full power (1,625 kVA). Row 3c's slack takes the plan alone from -1.65% to -0.02%; re-planning still meets the end-of-shift squeeze on some days. Without the guard Agra saves 3.5%. Galai says this up front (`benefit`), rather than trading heats for rupees: throughput comes first (Challenge 4).
- Belagavi (changeover, 55% melt use, KERC ToD only December to June) saves about 1%: little room to move heats and half the year without ToD; its re-plans leave 0.01 more heats a day unmelted than its usual day (0.03 against 0.02).
- Re-plans: 0.4 to 0.6 a day, on events only; none fails on any unit but Rajkot (0.3%) and Kolhapur small (0.3%). Re-plan wall time is in `fleet_timing.json` (measured, varies with load; the live API keeps its 3 s budget).
- On the realised usual day the energy lines cost 13,195 Rs/t on Kolhapur medium against 12,824 for B2 in `results.json` (+2.9%): slow heats, re-melts and late heats in dearer bands.

**Calibration on the fleet.** Each unit's year before Galai (`simulator.year`: April 2025 to March 2026, the usual day with every disturbance, monthly tonnage x U(0.9, 1.1), billed PF N(0.95, 0.01), 0.5% meter noise, standby on days off) is billed and handed to row 4's `calibrate()`. The bill's tonnage is the castings made from the metal tapped. All five units recover inside every reported range (7.6 has the numbers); confidence is "low" on all, because tonnage is known only to 5%.

**Meter import** (`meter.read_csv`): interval or cumulative readings (a cumulative register is detected and differenced; Wh and VAh divided by 1,000), 1 to 60 min intervals (finer summed, coarser split with a warning that MD reads low), common timestamp formats, end-of-interval stamps by default, gaps and negative readings reported. `monthly_bills` turns whole months into the same bill record through `month_bill` (round trip to the rupee in the tests). `profile_hints` reads what a bill cannot: base load (the 2nd percentile of in-shift load; on Kolhapur medium only about 5% of in-shift slots have no furnace drawing, so it reports that share), standby, a lower bound on heats per day (one furnace's part-power last slot can hide the other's start), heat starts by hour, and the melt share per ToD zone. On a simulated year it recovers base load within 10%, standby within 5% and zone shares within 3 points (tested).

### 7.8 On-site solar (P7)
Built in P7 (`solar.py`; `ShopProfile.solar`; `evaluate.score`; `milp.solve`; `planning`; `data/pv/`; `sim/tests/test_solar.py`; results.json `solar`).

**PV profiles.** PVGIS 5.3, PVGIS-ERA5 hourly 2005-2023, c-Si, 1 kWp, 14% system loss, 10 degree tilt facing south (no account; the URL is stored in each `data/pv/<site>.json`; `galai pv-profiles --raw DIR [--fetch]` rebuilds them). Each PVGIS hour is a UTC hour's average, so it fills four IST quarter hours exactly (IST = UTC + 5:30); only days whose 96 slots are all covered are kept. Per month: the mean day (what every number is priced on) and a p10 day, the mean day's shape scaled to the 10th percentile of daily energy (what plans are made on, so no heat waits for sun that may not come; ASSUMPTION: a cloudy day keeps the clear day's shape). Annual yield: Kolhapur 1,431, Rajkot 1,534, Belagavi 1,453, Coimbatore 1,453, Agra 1,511 kWh/kWp; 88-90% of it falls in 09:00-17:00, the zone MSEDCL already discounts.

**Physics and settlement** (per 15-minute slot): import = max(load - PV, 0), self-consumed = min(load, PV), surplus = max(PV - load, 0), curtailed under zero export, exported under net metering.
- Behind the meter, zero export (`btm_zero_export`): import is priced slot by slot; no MSEDCL charge on such systems was found (ASSUMPTION: none). This is where melting into the plant's own solar pays: a curtailed kWh is lost.
- MSEDCL net metering (`net_metering`): each month's export is settled against import by ToD zone, same zone first (MERC Rooftop RE Regs 2019 Reg 11.4(d), p.13), then only to a slot of the same or lower tariff (Case 75 para 18.21-18.22, p.79): solar-hour (C) credit offsets C only, night (A, B) credit offsets A, B, C, peak (D) credit goes anywhere; across allowed zones the dearest first (ASSUMPTION). Credit left is valued at the year-end payout, Rs 2.82/kWh (Generic Tariff FY27; ASSUMPTION: carry-forward between months not modelled). Grid support charge Rs 1.42/kWh on all generation (Case 75 Table 9, p.83; para 21.14, p.84); GSC is levied on net-metering consumers only, on generation, once the State's rooftop capacity reaches 5,000 MW (para 21.7, p.83; 21.12, 21.14, p.84); reached: 5,178.81 MW on MSEDCL's letter of 20 Feb 2026 (para 21.8-21.9, p.83), 5,978.70 MW on MNRE's state-wise table as on 30.09.2026. Before it, 7.5% of export was kept in kind as the banking charge (para 21.13, p.84): that reading is a sweep. Zero-export systems pay neither. Export offsets billed kVAh one for one (ASSUMPTION: the conversion is NOT FOUND); per-kWh lines on net units (ASSUMPTION). The public Dec 2025 MSEDCL solar bill cannot confirm the netting order (its zone split comes from a billing adjustment); it is used only as a consistency check of the code.
- Demand is set by grid import; CO2 = grid import x CEA weighted average (BEE CCTS para 17(i): solar used on site is zero-emission; export earns the plant nothing). kWh/t is reported two ways: grid kWh/t (the bill, CO2) and total kWh/t (Challenge 4's SEC, unchanged by PV).

**The planner.** In each sunny slot a self-consumption variable (at most the PV, at most the load) lowers the import that the demand charge sees. Under zero export each kWh used saves that slot's price (or its grid CO2 under the CO2 objective), which moves heats into the sun; under net metering a kWh used is worth no more than one exported, so the plan moves only for demand. Plans are made on the p10 day and priced on the mean day. A plan with PV serves the per-slot split in `numbers.pv` (pv_kw, self_kw, export_kw, curtailed_kw, site_load_kw, solar_share_pct) and `numbers.load_kw` is what the grid meter sees. Plans without PV are unchanged.

**Sizing (an ECM) and attribution.** Rooftop size is capped by the roof: 10 m2 per kWp ("Typically, 1(one) kWp RTS plant requires about 10 sq. m area": MNRE Phase-II Grid Connected Rooftop Solar guidelines, 20 Aug 2019, para 1.2, p.1; 10-12 in a 2022 PIB note: swept) over the usable roof, 1.0 m2 per t/yr of good castings (ASSUMPTION, swept 0.5-1.75: no source gives foundry floor area per tonne; built-up anchors, SECONDARY: a Kolhapur foundry sale listing 0.31, the Kasturi Foundry Kagal expansion 1.75 m2 per t/yr), and by the net-metering cap min(5 MW, contract demand) (RT23 Reg 2.1(j)). Each size and arrangement is run for a year: twelve monthly plans proven optimal, days off on standby, settlement monthly, billing demand per month from grid import. So that nobody can credit Galai with the sun, five cases run on the same plant: the usual day without PV; the usual day with PV (what rooftop PV alone does: the ECM, "rooftop PV sized for this unit", and its investment case); Galai's plan without PV; Galai's no-PV plan with PV; Galai's plan made with PV. Galai's increment on top of PV is reported separately and split into its usual scheduling and melting into its own solar. The recommended size is the best net present value of the ECM that fits the roof; where a bigger size would pay better, the open-access alternative is named with its rules (results.json `solar.msedcl.open_access`; its cost basis was NOT FOUND, so no payback is given). Capex Rs 40,000/kWp (ASSUMPTION, swept 32,000-48,000), O&M Rs 600/kWp/yr (MERC RE Tariff Regs 2019 Reg 67, utility-scale proxy, not escalated), 25 years (Reg 6.1(d)), degradation 0.8%/yr (ASSUMPTION, swept 0.5-2.0), discount 10% (ASSUMPTION, swept 8-12%).

**Results (results.json `solar`; the archetype, a year of twelve proven monthly plans per case).** Kolhapur, MSEDCL HT-I(A): the usual day costs Rs 473.1 L a year at 1,192 kWh/t and 0.847 tCO2/t; Galai's plan alone saves Rs 13.1 L. The roof holds 288 kWp (2,880 m2).

| 288 kWp, Kolhapur | Rooftop PV alone (ECM) | Payback | NPV, 25 yr | Grid kWh/t | tCO2/t | Galai on top: scheduling + melting into the sun |
|---|---|---|---|---|---|---|
| Zero export | Rs 30.8 L/yr | 3.96 yr | Rs 132.6 L | 1,076 | 0.765 | Rs 13.3 L + 0.0 L |
| Net metering | Rs 31.5 L/yr (after Rs 5.9 L GSC) | 3.87 yr | Rs 139.0 L | 1,076 | 0.765 | Rs 13.1 L + 0.0 L |

How to read it:
- Total kWh/t stays 1,192 (Challenge 4's SEC); grid kWh/t and CO2 fall by the solar used on site. Under zero export 74 of 412 MWh a year are curtailed, mostly on days off, when the plant draws only standby.
- Under MSEDCL, Galai gains nothing from melting into its own sun: the solar hours (zone C) are already the cheapest, so the plan made without PV already melts there. The 13.3 L is about the scheduling saving without PV (13.1 L).
- Bigger systems pay more in total (1,500 kWp, the largest size run: NPV Rs 507.6 L zero export, Rs 566.8 L net metering) but do not fit on the roof; the open-access route is named instead. As PV grows past the midday load, melting into the sun starts to count under zero export: Rs 0.2 L at 750 kWp, 0.9 L at 1,000, 2.4 L at 1,500. At 500 kWp grid kWh/t is 991 and tCO2/t 0.704.
- Net metering beats zero export by only Rs 0.7 L a year at 288 kWp: the 74 MWh exported are credited, but the grid support charge on all 412 MWh generated (Rs 5.9 L) takes back most of it. Under the reading before the 5,000 MW trigger (7.5% of export lost, no GSC) the saving is Rs 36.9 L and payback 3.28 yr.
- Sweeps at 288 kWp, zero export: yield 1,350 to 1,560 kWh/kWp gives Rs 29.1 to 33.5 L and payback 4.21 to 3.62 yr; capex Rs 32,000 to 48,000/kWp, payback 3.17 to 4.76 yr; degradation 0.5 to 2.0%/yr, NPV Rs 138.4 to 111.4 L; discount 8 to 12%, NPV Rs 174.4 to 100.2 L; roof 0.5 to 1.75 m2 per t/yr gives 144 to 504 kWp and Rs 15.5 to 53.3 L; 12 m2 per kWp gives 240 kWp and Rs 25.8 L. Payback stays under 5 years in every sweep.
- Other tariffs, 288 kWp, zero export (each at its own site's yield): GERC Rajkot Rs 16.7 L/yr, payback 7.7 yr (cheap GERC energy); KERC Belagavi 22.7 L, 5.5 yr; TNERC Coimbatore 28.2 L, 4.4 yr; UPPCL Agra 28.0 L, 4.4 yr. Melting into the sun is worth at most Rs 0.15 L at roof size; at 1,000 kWp it is worth Rs 8.8 L (TNERC), 2.7 L (UPPCL), 2.6 L (GERC) and 1.6 L (KERC). It can be slightly negative (GERC and KERC at 288 kWp, Rs -0.01 and -0.02 L): plans are made on the cloudy p10 day and priced on the mean day, so a heat kept out of an uncertain sun costs a little on an average day. Galai's increment at 288 kWp: GERC 5.9 L, KERC 2.9 L, TNERC 8.5 L, UPPCL 4.3 L.

### 7.9 Per-heat energy analytics from meter data (P10)
Built in `heats.py` (the analytics), `losses.py` (the simulator's hidden causes, minute by minute) and `heats_validate.py` (`galai heats-validate` writes `data/heats_validation.json`); tests in `sim/tests/test_heats.py`.

**What it does.** From a furnace's meter (1 to 15-minute kW; a furnace panel meter or a clamp-on meter) and the heat log when there is one (switch-on and tap; optionally tap temperature, lid, charge), each heat is cut into lining re-heat, melt and holding, compared with its nominal heat from the profile, and its excess kWh split by cause: cold start, holding beyond the plan, power left on at part load while charging, a loose (boring-heavy) charge, an open top, a tap overshoot. Without a log, heats are found from the load (the furnace is off while it is tapped and recharged). Each record carries the nominal basis, the profile revision and a quality grade (1-min meter and logged taps: high; 15-min: medium; inferred: low) for the learning step (P9). `flag()` marks abnormal heats and the likely cause; `monthly()` gives kWh/t and the avoidable kWh/t by cause. Expected and avoidable kWh are always against the sourced nominal heat (the onboarded profile: form answers and sourced defaults), never a profile calibrated from bills, which would have absorbed the habitual losses; the validation, the pilot and the demo data all use the uncalibrated fleet profiles.

**How much each cause costs is learned, not assumed.** Physics only chooses what to measure (minutes below rated, a whole melt below rated, melt minutes with the top open, degrees above target); the kWh per unit of each is fitted across the month's heats (non-negative least squares). On the simulator the fitted values land near the sourced relations the generator used and the analytics never sees.

**The causes in the simulator** (each a hidden per-unit rate, drawn once per unit from fixed ranges with a seed, never tuned to the analytics): cold re-heat +20% [TERI14]; holding beyond the plan at holding kW [BEE_MAP p.136 Fig 59, p.42; IFC13 p.8]; part power while charging, energy elasticity 0.27 [BEE_MAP p.136, p.93; DERIVED from p.137]; loose charge drawing 79% of rated with +10.9% energy [BEE_MAP p.137: 60:40 vs 95:5, 70 vs 50 min, 723 vs 652 kWh/t]; open top, radiation 56.5 kW for 1 t (params.open_bath_kw: DERIVED, Stefan-Boltzmann, emissivity 0.4 and bath area ASSUMPTION), about 5% of a heat over half its melt (29.5 kWh/t on the fleet), inside BEE_MAP p.108's 5-10% and TERI14's 20-30 kWh/t; on a furnace without a lid the open bath while metal waits is nominal holding (7.3), not this cause; tap overshoot 0.5 kWh/t per degree [TERI14]. Heat-to-heat spread owed to no cause: 3% (ASSUMPTION). How often each happens is ASSUMPTION (the sources give that they happen and what they cost).

**Validation** (no circularity): the analytics reads the meter, the log and the profile only (a test fails if it imports the generator); thresholds were chosen on development seeds and units (2 units x 3 seeds), then frozen; the figures below are on a holdout of 5 fresh seeds x all five fleet units, 25 unit-months, 7,810 heats (`galai heats-validate`, `data/heats_validation.json`). Per mode: heats, mean error of each heat's kWh/t, correlation of the estimated with the true kWh per heat by cause, and what stays unexplained (kWh/t):

| Meter and log | heats | kWh/t error | cold start | holding | part power | loose charge | open top | overshoot | unexplained |
|---|---|---|---|---|---|---|---|---|---|
| Furnace meter, 1 min, log with tap temp and lid | 7,810 | 0.1% | 1.00 | 1.00 | 0.97 | 1.00 | 0.98 | 0.96 | -0.6 |
| Furnace meter, 1 min, log times only | 7,810 | 0.1% | 1.00 | 1.00 | 0.94 | 1.00 | - | - | 19.7 |
| Furnace meter, 1 min, no log (heats from the load) | 7,810 | 0.1% | 1.00 | 1.00 | 0.94 | 1.00 | - | - | 19.7 |
| Furnace meter, 15 min, log | 7,810 | 3.3% | 1.00 | 0.79 | 0.32 | 0.93 | 0.54 | 0.76 | -3.5 |
| Furnace meter, 15 min, no log | 7,617 | 2.3% | 1.00 | 0.59 | 0.04 | 0.70 | -0.14 | - | -5.1 |
| Site meter, 1 min, log with tap temp and lid | 7,810 | 1.5% | 0.99 | 0.99 | 0.62 | 0.98 | 0.89 | 0.94 | -0.9 |
| Site meter, 1 min, log times only | 7,810 | 1.5% | 0.99 | 0.99 | 0.78 | 1.00 | - | - | 25.8 |
| Site meter, 15 min, log | 7,810 | 4.7% | 0.99 | 0.69 | 0.51 | 0.39 | 0.74 | 0.85 | -1.3 |

Since holding without a lid is costed with the open bath's radiation (7.3), that radiation is part of each heat's nominal holding on these furnaces, not an open-top cause: the true open-top loss is the melt's share, 29.5 kWh/t (was 36.0, with holding's), and the true holding beyond the plan 10.1 kWh/t, now at 88.0 kW with the open bath (was 3.6 at 31.5 kW). Without the log's lid field the melt's share cannot be told from a slow melt, so the open top is not estimated (-; below 0.02 kWh/t on the site meter) and stays in "unexplained"; with it, it is recovered as before. Furnaces with lids (the lid runs below) do not move.

**Site meter** (the incomer: furnaces plus the rest of the works, as most HT units already have; an EM6400-class meter or the DISCOM's AMR, read by a Rs 5,000-8,000 gateway): `disaggregate()` splits the 1-min series into heats with the log. The works' load is the site's median on each day's minutes with no heat on (the profile's base load if too few); a minute with one heat on is that heat's; with several, each gets a share in proportion to its expected draw then (re-heat, rated until its nominal energy is in, holding to its logged tap), none above its rated kW. Minutes shared with another heat do not count towards judging a melt's level. The works' load in the simulator varies (5% sd, AR(1); ASSUMPTION), which the site meter sees and the furnace meters do not. In this fleet 4,899 of 7,810 heats overlap another heat; on those the site meter's kWh/t error is 2.4% (non-overlapping: 0.4%) and part power, which shows at the start of a melt while the other furnace taps, is the cause it loses (r 0.42 on overlapping heats, 0.90 on the rest; the month's part-power kWh/t reads 0.8 against 4.1). A 15-minute site meter gives each heat's kWh/t within about 6% and cold starts, little else.

**Lids.** No fleet furnace has a lid (the lid is a retrofit, BEE_MAP p.40: most furnaces lack one), so every heat's top is open and the open top is the largest avoidable loss (29.5 kWh/t over the melt, with the open bath while metal waits now in nominal holding; it also makes 82% of heats "abnormal" against a lid-closed nominal). To test telling open from closed, the same units were run with lids left open on some heats (44% here): with the log's lid field the open-top kWh is recovered heat by heat (r 1.00 furnace, 0.98 site); without it only heats that held show it (recall 0.41 furnace, 0.36 site).

**What this supports.** Three levels of evidence, each measured above: (0) the bill only: planning and monthly M&V, no heat analytics; (1) the site meter the unit already has, plus the supervisor's log: each heat's kWh/t within about 2%, cold starts, holding, a loose charge and (with tap temperatures) overshoot recovered heat by heat, part power and an open top on overlapping heats only roughly; (2) a meter per furnace: every cause recovered heat by heat. Separable only with log fields at any level: overshoot (tap temperature) and an open top on heats that do not hold (lid). The simulator's heats follow the mechanisms the features were designed around, so real heats will be noisier than these figures: they show what the method can recover, not a field accuracy.

### 7.10 Simulated pilot: 30 days observed, 30 with Galai (P17)
Built in `pilot.py` and `pilot_day.py` (`galai pilot` writes `data/pilot.json`, byte-identical across runs); tests in `sim/tests/test_pilot.py`.

**What it is.** A pilot as a foundry would run it, on the synthetic fleet: 30 operating days observed (the shop's usual day), then 30 days with Galai, per unit, over fresh seeds (P10's development and holdout seeds are not reused). Each unit runs on the minute-level shop of 7.9 with its hidden operational habits, plus row 5's disturbances (feeder outages, furnace trips, moulding-line stops), the same in every arm. Arms: the usual day; Galai's standing plan run as written (the rigid reference); Galai's plan re-planned live on the rig's triggers (a heat 15 min past its planned melt end, a heat 30 min late, a trip, a cut, a line stop; the re-plan gets the tap log, the overrunning furnace busy until it taps, and the day's metered highest quarter hour, so it does what the demand alert advises); and that plus the heat-analytics prompts of 7.9. The floor's guard (a heat waits rather than lift the plan's peak) is an ASSUMPTION swept at 30 and 60 min, the same in every arm.

**Levels.** Level 0 (bill only) is the plan with live re-plans: a supervisor reports what changed in the app, no meter. Level 1 adds the site meter and the heat log, which give the prompts: a cause above 2 kWh/t in the observe month (by the analytics, never the truth) gets a standing prompt; a prompt is acted on with probability 40, 60 or 80% (follow-through). What a followed prompt changes is sourced where a source gives it (a compacted charge melts as a normal one, BEE_MAP p.137; a closed lid stops the radiation, BEE_MAP p.108 and TERI14, only where a lid is fitted, and no fleet furnace has one) and otherwise an ASSUMPTION swept low / mid / high (holding minutes cut 25/50/75%, part-power minutes cut 25/50/75%, overshoot degrees cut 50/75/100%).

**Statistics.** kWh/t and tCO2/t (flat CEA) as ratios of sums over (seed, day) rows, Rs/t as the whole bill (`evaluate.month_bill`) over the period's days; 95% percentile bootstrap intervals (2,000 resamples; the bill rebilled on resampled days). Planning and prompts are split by a switchback, as a real pilot can: prompts on a random half of the Galai days, so prompts = days with minus days without, planning = days without minus observed. The simulator's own split (the same days run with and without prompts, which no real pilot can do) is reported beside it as the check. Bill-level M&V (P8) uses a monthly regression baseline with ASHRAE Guideline 14 intervals; this pilot's daily bootstrap is for meter data.

**Results** (`data/pilot.json`: 4 seeds x (30 + 30) operating days per unit; % change of the Galai period against the observed period, 95% interval in brackets). The headline, fixed before the run, is Level 1, mid effects, 60% follow-through, guard 60 min, Rs/t.

| Unit | Rs/t, Level 1 (headline) | kWh/t, Level 1 | tCO2/t, Level 1 | Rs/t, Level 0 | Rs/t, rigid plan | Heats tapped, Level 1 |
|---|---|---|---|---|---|---|
| Kolhapur medium | -2.9% [-4.6, -2.1] | -1.0% [-1.6, -0.4] | -1.0% [-1.6, -0.4] | -1.7% [-2.8, -0.9] | -2.4% [-3.0, -1.7] | +0.9% |
| Kolhapur small | -5.4% [-6.5, -4.5] | -2.4% [-3.3, -1.5] | -2.4% [-3.3, -1.5] | -2.2% [-3.1, -1.2] | -2.6% [-3.6, -1.5] | +1.9% |
| Rajkot shared | -8.0% [-8.6, -5.6] | -1.9% [-2.6, -1.2] | -1.9% [-2.6, -1.2] | -7.3% [-8.0, -5.0] | -4.3% [-5.5, -2.1] | +1.3% |
| Belagavi changeover | -7.1% [-7.6, -6.0] | -2.4% [-2.9, -1.9] | -2.4% [-2.9, -1.9] | -4.6% [-4.9, -3.4] | -1.7% [-2.5, -0.6] | -1.2% |
| Agra night | -0.6% [-1.3, -0.04] | +0.2% [-0.4, +0.8] | +0.2% [-0.4, +0.8] | +0.1% [-0.5, +0.6] | -1.0% [-1.4, -0.5] | -4.2% |

How to read it:
- With Level 1, Rs/t falls on every unit and every interval excludes zero (Agra's only just). kWh/t and tCO2/t fall 1.0 to 2.4% on four units; on Agra the change is inside the noise.
- Level 0 (plans and live re-plans, no meter) lowers Rs/t but leaves kWh/t unchanged within its interval on three units (it falls 1.2% on Rajkot and rises 0.9% on Agra): moving heats in time cuts the bill, not the energy. The energy saving comes from the prompts.
- Follow-through and effect size move the result in the expected direction: on Belagavi kWh/t is -1.5%, -2.4% and -3.2% at 40, 60 and 80% follow-through, and -2.0%, -2.4% and -2.9% for low, mid and high effects at 60%.
- The switchback split agrees with the simulator's own split where the prompts' effect is large (Belagavi, kWh/t: prompts -29.6 [-40.7, -18.9] by switchback, -31.8 by the simulator). Where it is small, the interval is too wide to separate prompts from planning (Rajkot: prompts -4.7 [-20.4, +9.7], the simulator -9.2). A 30 + 30 day switchback shows the prompts' effect only when it is above about 15 kWh/t.
- The rigid plan, run as written with no re-plan, beats live re-planning on Rs/t on three units (Kolhapur medium, Kolhapur small, Agra). On Agra the re-planned days tap 5% fewer heats (1,807 against 1,905 observed, guard 30 min). Re-planning wins on Rajkot and Belagavi. The lost heats were traced to the pilot's floor, not to Galai (see the re-run below); how much of the Rs/t gap they explain is measured in the re-run, after the holding fix.
- Re-plans: 2.0 (Kolhapur small) to 5.2 (Kolhapur medium) a day; 78% (Kolhapur small) to 99% finish within the node limit, and a failed re-plan keeps the current plan.
- The guard's wait (30 or 60 min) moves Level 0 Rs/t by about 1 point at most (Rajkot -6.3% at 30 min, -7.3% at 60). The guard also applies to the observed usual day, so the baseline moves with it.

**Re-run, registered 2026-11-12 before any fix was tried.** The results above are the first run (seeds 201-204; 201-210 are retired for checks and tuning). After the fixes (holding on furnaces without a lid, the contract-demand margin, and whatever the diagnosis of the two findings above changes), the pilot runs again on fresh seeds 211-220, with the same design and the same headline rule: Level 1, mid effects, 60% follow-through, guard 60 min, Rs/t, 95% interval. Fixes are diagnosed and tuned on the development seeds 301-304 only. `data/pilot.json` keeps the first run beside the re-run. A test (`test_galai_never_taps_fewer_heats_than_the_usual_day`, dev seeds 301-304) checks that the re-planned arm taps at least as many heats as the usual day on the same disturbances. The first run's floor dropped a heat the re-plan could not fit; row 5's simulator melts such a heat late, as soon as a furnace is free, as the static arms do, and the pilot's floor now does the same (the re-run has it, the first run did not). With that alone, Agra and Kolhapur small still tapped a few heats fewer (247 against 252, 125 against 126 over 16 dev days); the diagnosis below found why, and with its fixes every unit taps at least as many heats as the usual day on the dev seeds.

**Diagnosis of the two findings (dev seeds 301-304 only, before the re-run).** Each cause was isolated by re-running one replayed day, or one re-plan from it, with a single change.
- Moulds. The planner's moulding rules were stricter than the floor's: in a re-plan a moulding stop deleted the line's output, and the line stopped at the shift's end while heats could tap in the overtime hour, so a re-plan dropped heats the rigid plan still tapped. Now the line may run into the overtime slots in a re-plan, so a stop delays pours (row 5's rule), and the uncounted-moulds estimate follows the plan's own timeline instead of being clipped at the floor's cap (no floor-side count exists).
- The guard. The floor held a heat for the plan's peak even when waiting meant it could no longer tap in time; the simulator's guard already let such a heat start, and the pilot's floor now does the same, in every arm.
- Drift re-plans. A re-plan for a heat 30 min late (or 15 min past its melt) re-timed the rest of the day on nominal heat times, so the day's last heats landed later than the floor runs them and missed the overtime hour with no disturbance at all (Agra, seed 302, 7 January: 8 re-plans, 15 heats against 16).
- Not a cause: the node limit (no change without it on 12 days).

The policy was chosen by a rule fixed before Rs/t was looked at: heats at least the usual day's on every unit over the test's days, then the lower mean Rs/t, a tie going to the simpler option. Galai now re-plans on events only (a trip, a power cut, a moulding stop, a furnace down, the supervisor's "something changed"), and re-plans keep the plan's slack (busy_margin); drift is handled on the floor, where a heat starts when its furnace is free. The same trigger rule holds in the pilot's floor, the simulator and the rig. Over 12 days x 4 dev seeds, mean Rs/t against the usual day: re-plans on drift -1.00% (with fewer heats on Agra and Kolhapur small), events only -1.95%, events only with slack in re-plans -2.02%, equal or better on every unit. The slack's heat-time p90 is the simulator's spread (x1.255) until P9's learned p90 from the unit's own heats lands.

Drift re-plans gave more Rs/t on Kolhapur medium (-5.2% against -2.1%) but cost heats on Agra and Kolhapur small; the throughput-first policy chose events only. A drift re-plan that cannot push heats later is future work.

Open: on Belagavi the rigid plan's Rs/t was 10.4% above the usual day's over these 12 dev days (re-planned with events only: -3.5%). Not explained yet.

**Known bias.** The planner prices holding at the profile's holding fraction of rated kW; on a furnace without a lid an open bath radiates more, which the simulator includes, so planned holding costs more than the plan expects. This is fixed on a separate branch (open-bath radiation added to holding kW on furnaces without a lid); `data/pilot.json` is regenerated on the merged tip, and these numbers will move.

## 8. Backend

FastAPI + SQLModel (`sim/src/galai/api/`, row 6). SQLite locally; on a free host SQLite is lost on redeploy, so production uses a free Postgres (Neon or Supabase) through `DATABASE_URL`. Docker image: `docker build -f sim/Dockerfile -t galai-api .` (poppler-utils inside for the bill reader; 380 MB). Run locally: `cd sim && uv run galai-api` (demo seeded on an empty database; Swagger at /docs). The contract the web types from is `web/src/api/openapi.json` (`uv run python -m galai.api.openapi`).

- Live calls (plan, re-plan, what-if) run in the request under one wall-clock budget for the whole call (2.8 s): the solver gets what is left after a per-unit margin that moves with each call's wall time, and every plan says whether it is proven and its gap. Standing plans and the full audit (row 9) run in a one-worker process pool, never in the request.
- One HiGHS thread per solve and per process (a default-thread solve anywhere in the process breaks every later one-thread solve).
- The month's highest counted demand so far goes to every dated plan and re-plan as `md_so_far_kva` (row 3b): from the unit's meter series when one covers the month (`POST /units/{id}/meter`), else the stored month state. A plan of today carries `md_alert` (planning.md_alert); `GET /rig/state` adds it from the meter's kVA when the API holds the rig unit's plan.
- Every number the API returns comes from the evaluator or the bill engine; every synthetic record says so.

```
POST /auth/login  GET /auth/me  GET /health
GET  /units  POST /units (the wizard's form)  GET /units/{id}  PUT /units/{id}/profile
POST /units/{id}/share  GET|PUT /units/{id}/month/{YYYY-MM}           md so far
GET  /tariffs  GET /tariffs/{id}
POST /bills/read (preview)  GET|POST /units/{id}/bills  POST /units/{id}/bills/pdf  PATCH /units/{id}/bills/{bill}
POST /units/{id}/meter                                                  meter CSV -> month MD, monthly bills
POST /units/{id}/calibrate  GET /units/{id}/calibration
POST|GET /units/{id}/plans  GET /plans/{id}  POST /plans/{id}/replan  POST|GET /plans/{id}/taps
POST|GET /units/{id}/standing  GET /jobs/{id}                           proven offline
GET  /units/{id}/savings?month=  GET /units/{id}/audit  GET /units/{id}/dpr  POST /whatif
GET  /units/{id}/mv?share=&confidence=&baseline_from|to=&reporting_from|to=   savings verification report (P8)
GET  /share/{token}  POST /share/{token}/plans  POST /share/{token}/plans/{id}/replan|taps
GET  /fleet  GET /fleet/{key}  GET /cluster  GET /rig/state|registers  POST /rig/fault
```

## 9. UX

Simple by default; detail opens on request.

- **One action per screen** for the owner and supervisor. Advanced settings (mould buffer, cap factor, cold start, furnace balancing, cost vs CO2) live in an "Advanced" drawer, auditor only.
- **Supervisor**: large times, one lane per furnace, tariff bands as background colour, very little text, works printed. Buttons: "Plan tomorrow", "Something changed", "Tapped".
- **Owner**: the existing phone card, fed by measured savings. Bill entry looks like the bill (same field order and zone letters).
- **Auditor**: unit list with Rs/t and status, then the workbench, what-if and DPR.
- Languages: UI in English, Hindi, Marathi (strings only in locale files). Demo video in Hindi or English.
- Every modelled number carries a "model" marker until it is measured from a bill.
- **Meter panel (row 5b, shown in rows 8 and 9)**: large live readings (kW, kVA, PF, kVAh, current ToD zone) labelled on screen "Simulated meter · EM6400NG register map · Modbus TCP"; a "Raw registers" toggle lists address, raw value and decoded value. No Schneider logo and no copy of the device faceplate.
- **"Why this time"**: tap a heat to see what moving it would cost.

## 10. Data without a real foundry

No foundry will share bills or load data, so we do not plan on any. Instead:

- **Public sources**: BEE, UNIDO and SAMEEEKSHA audit reports for norms; SERC orders and public MSEDCL sample bills for tariffs and bill layout.
- **Synthetic fleet** (built, 7.7): 5 units across size bands and the tariff library, sized from TERI/SAMEEEKSHA cluster profiles: Kolhapur (MSEDCL) 2 x 1 t on one supply; Kolhapur small 500 kg single furnace; Rajkot (GERC) 3 x 500 kg on a shared supply; Belagavi (KERC/HESCOM) 2 x 500 kg on a changeover; Agra (UPPCL) 2 x 1 t on night and morning shifts. Coimbatore only as a footnote (about 10% of its units melt by induction, BEE_MAP p.29). Each gets 12 months of bills and 15-minute load profiles from the shop simulator, from known settings plus disturbances and noise. Labelled "synthetic" everywhere they appear. Sources disagree on melting mix and unit counts (Kolhapur: TERI12-KOL p.18 ~70% induction vs BEE21 p.27 ~75% cupola; Belgaum: TERI15-BEL p.10 90% of castings by induction vs BEE21 p.28 3 of 4 units cupola; Rajkot: TERI15-RAJ ~700 units, 0.46 Mt/yr vs BEE21 800-900 units, 1.34 Mt/yr); say so where cluster scale is used.
- **Validation**: calibration recovers the known settings; put the main uncertainties (moulding line flexibility, mould wait, spare melt capacity) to the Challenge 4 expert at the webinar.
- **Cluster scale**: bottom-up from the fleet with ranges (Kolhapur-Sangli 250-400 units, 0.6-0.8 Mt/yr). The 2012 cluster figures (1,185 GWh, Rs 870 crore) are internally inconsistent and are not used. Kolhapur's induction share conflicts between sources (SAM_KOL ~70% vs BEE_MAP ~25%); say so.
- **Claims we do not make**: that night shifts were set up because of the night tariff (no source; the proxy is MERC Case 217/2024 p.562, 34% of HT-industrial energy in the night zone); that foundries have already moved to daytime melting.

## 11. Constraints

- Free hosting only (frontend on Cloudflare Pages or Vercel; backend on a free container host; free Postgres). No paid APIs.
- Python with uv for the model and backend; Node 24 for the web app.
- `data/results.json` is generated, never edited by hand.
- User-facing text follows the writing rules in `galai_designer_pack/submission_pack.md` section 2 (no em dashes, no banned words).

## 12. Sessions

| # | Session | Done when |
|---|---|---|
| 0 | Spec (this file), push to GitHub | done when pushed |
| 1 | Tariff library as JSON, bill-verified MSEDCL values, GERC, UPPCL, KERC | **done** (merged a77f980): bill reconciles to the paisa, 58 tests |
| 2 | Archetype corrections (7.1) and generalised model (7.2) | **done** (merged c40bbd6): 90 tests, every plan proven optimal |
| 3 | Planning modes (weekly, daily, re-plan, heats range), "why this time" (P6) | **done** (`s3-planning`): archetype re-plans proven in 0.1-0.5 s, every plan and baseline checked by `rules.violations`, 188 tests |
| 4 | Bill calibration, baseline, monthly savings | **done** (`s4-calibration`): bill PDF read and reconciled to the paisa, settings recovered within the stated tolerance on 5 shops (7.6), savings within 1.5% of the bill |
| 5 | Synthetic fleet, stochastic shop simulator (P3), meter CSV import | **done** (`s5-fleet`, on `s4-calibration`): five units onboard through the wizard's answers and calibrate inside every range; three policies over 1,000 disturbed days per unit, savings as distributions in `data/fleet.json` (7.7); 249 tests |
| 5b | Software-in-the-loop rig (7.5) | **done** (`s5b-rig`): the gateway process reads the virtual EM6400NG over Modbus TCP or RTU, every 15-minute interval within 1 Wh of the meter on all five fleet units; a live fault re-plans in under 1 s; 265 tests |
| 5c | Rig fixes, maximum-demand alert, demo scenario (7.5) | **done** (`s5c-rig-fix`): every quarter hour read at the boundary at 60x, 600x and 1800x over TCP and RTU (the gateway refuses a speed its link cannot keep), `md_alert` in `/state`, `--scenario demo` |
| 3b | Planning correctness: the month so far, moulds made before now, evaluator-priced fallback, one HiGHS thread, load-proof tests, MD alert | **done** (`s3b-month`): no re-plan fails on Kolhapur medium (was 18%), fleet bills re-reported with the fair guard (7.7), `results.json` unchanged, 287 tests |
| 3c | Plans with slack for heat-time spread, overtime-aware re-plans, reproducible fleet runs, benefit per unit | **done** (`s3c-robust`): see 7.3 and 7.7 |
| 3d | The floor: no plan dearer than the usual day or the current plan | **done** (`s3d-floor`): see 7.3 |
| 6 | FastAPI backend, persistence, auth, share links | **done** (`s6-api`): every endpoint tested, e2e on the public bill PDF, OpenAPI published for the web |
| 7 | Web: app shell, API client, auditor portfolio, onboarding wizard | a new unit can be onboarded in the browser |
| 8 | Web: supervisor (plan tomorrow, something changed, tap, print, share) | works on a phone and on A4, three languages |
| 9 | Web: owner monthly card from bills, auditor workbench, pre-DPR, what-if, cluster and grid view (P5), meter panel | no view reads the static `results.json` |
| 10 | Deploy, end-to-end tests, translation fixes, performance | public URL works on a low-end phone |
| 11 | Submission: demo script, numbers synced into deck and form, video support | submitted by 5 Dec |

Rows 7 and 8 can run in parallel worktrees once the API from row 6 is fixed. Coordination between sessions happens outside the repo.

## 13. Submission: YouNoodle Phase 2 fields

Team: Nihal Pandey (builds the whole prototype), Anshika Srivastava (final presentation). Deck (idea round): `Galai (2).pdf`, 12 slides; Phase 2 allows up to 15.

If a real foundry ever agrees to share one bill, onboarding must work from that bill alone (PDF upload, section 3.1). Nothing in the plan depends on it.

| Field (* required) | Where it comes from |
|---|---|
| Prototype stage * | Working prototype, simulated data (state it plainly) |
| What it does, key features built * | Flows in section 3 that actually shipped |
| Architecture or flow diagram * (image/PDF) | Mermaid diagram exported with mmdc, session 11 |
| Technologies * | Python, uv, PuLP + HiGHS, FastAPI, SQLModel, Postgres, pymodbus, React, Vite, TypeScript, free hosts; no hardware (software-in-the-loop meter) |
| Third-party integrations | Free hosts and DB only; no paid APIs; Modbus TCP (EM6400NG register map); Tesseract if OCR ships |
| Data used: real, sample or simulated | Public sources (BEE, UNIDO, SAMEEEKSHA, SERC orders, public MSEDCL sample bill) + synthetic fleet, all labelled simulated |
| Demo video 3 to 5 min * | Hindi or English, Nihal records |
| Live demo link | Session 10 URL |
| Source repo * | https://github.com/Nihal-Pandey-2302/galai (public) |
| Deck PDF, max 15 slides * | The Phase 1 deck, unchanged (team decision) |
| Screenshots (zip) | Generated in session 11 |
| Problem today, with numbers * | MERC orders (tariff change, national ToD rule of 14 Jun 2023), bottom-up cluster ranges; not the 2012 Rs 870 crore figure |
| Results and how measured * | Simulation on the synthetic fleet, savings as a distribution over disturbed days, calibration recovery test, paisa-exact bill test; say "simulation" |
| Key success metric and improvement * | kWh/t and tCO2/t (Challenge 4's measure) with Rs/t beside them, vs the unit's own baseline at equal throughput |
| Cost to build and to scale * | Prototype Rs 0 (free tiers); scale: gateway Rs 5,000 to 8,000 per unit, hosting per unit per month |
| Business model | Slide 10 |
| Next steps: users and rollout * | ADEETIE-empanelled auditors in the listed foundry clusters (Rajkot, Belgaum, Coimbatore, Howrah, Ludhiana); Kolhapur through its Energy Management Centre and associations; first pilot |
| Broader impact | kWh and CO2 per tonne, cluster totals |
| Schneider Talent Community registration * | Both team members register (manual) |

### The Phase 1 deck is frozen: the prototype delivers its roadmap
The deck stays as submitted. The prototype is built to deliver the deck's roadmap stage 2 ("Build + test one real unit"), and the Phase 2 text fields explain any gap in plain words.

| Slide 11, stage 2 item | How the prototype meets it |
|---|---|
| Bill photo + nameplates -> daily heat plan | Bill PDF upload and manual entry; photo OCR if time allows (section 3.1) |
| Add UPPCL + GERC tariffs | Tariff library, session 1 |
| Supervisor plan in English, Hindi and Marathi | Supervisor view, session 8 |
| Benchmark energy card | Owner card fed by bills, session 9 |
| One ADEETIE-format pre-DPR | DPR from the unit's own profile, session 9 |
| Run the plan for one week and log furnace operation | A simulated week on a synthetic unit with the tap log |
| "We will demo a plan for one real foundry" | Not possible without field data. The demo unit is synthetic, calibrated from the public MSEDCL bill format; the form's "Data used" field says so. |

Numbers: the deck's figures (7 to 14 percent, Rs 41 to 61 crore, retrofit payback 0.85 yr, the old ToD row on slide 2) come from the earlier model; the retrofit payback in particular was far too optimistic (IGBT cost). The Phase 2 text fields use the regenerated numbers and say once why they moved: tariff values corrected from a real HT bill and the current MERC order, and the foundry model corrected from published audits (casting yield, furnace power, mould wait, retrofit cost). This makes a stronger story than hiding the change.

## 14. Open questions

- Rooftop and open-access solar: larger Kolhapur units are adopting it, but 2026 grid-support charges and banking limits squeeze it (Down To Earth, 29 Jun 2026). Out of scope unless time allows.
- ADEETIE 200 km rule for units near a listed cluster: unconfirmed.

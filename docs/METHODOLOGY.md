# Methodology

How our model turns an induction foundry's electricity bill into a heat plan, and how every number Galai shows is computed. Each step names the code that does it, so a reader can check it. The tests behind each claim, with commands and results, are in [VALIDATION.md](VALIDATION.md); the full design notes are in [PRODUCT.md](PRODUCT.md).

**Read this first.** No foundry has shared bills or load data with us. Every unit in this repository is synthetic, built from published cluster studies and labelled "synthetic" wherever it appears. The energy meter in the demo is simulated: it speaks Modbus with Schneider's published EM6400NG register map, but no physical meter is involved. Every result is a simulation. Section 10 lists the limits plainly.

## 1. The pipeline

```text
bill PDF or manual entry ─► bill reader ─► calibration ─► shop model (ShopProfile)
                                 ▲                              │
tariff library (orders, pages) ──┴── bill engine                ▼
                                                     MILP planner ─► evaluator ─► every number shown
                                                          ▲              ▲
                                       shop simulator (disturbed days) ──┘
```

1. **Tariff library and bill engine** (`sim/src/galai/tariff.py`, `sim/src/galai/tariffs/`): the tariff orders as data, with a source and page on every value.
2. **Bill reader** (`bill.py`): the MSEDCL HT bill PDF, or manual entry, into one bill record.
3. **Calibration** (`calibrate.py`): from one or more bills and the monthly tonnage, the unit's melt energy, base load and usual heat pattern, each with a range.
4. **Shop model** (`profile.py`, `shop.py`): furnaces, supplies, grades, shifts, moulding line, contract demand.
5. **Planner** (`milp.py`, `planning.py`): a mixed-integer program that places each heat in 15-minute slots.
6. **Evaluator** (`evaluate.py`): the single source of every rupee, kWh and tonne of CO2 the product shows.
7. **Shop simulator** (`simulator.py`): disturbed days, to judge how plans and re-plans hold up.

## 2. Tariff engine

Each tariff is a JSON file per DISCOM, category and effective date: energy charge and its unit (kVAh or kWh), wheeling, demand charge (flat or telescopic), time-of-day bands per season, billing-demand rule (floor % of contract demand, ratchet, zones excluded), FAC, duty, tax on sale and the load-factor incentive. Every value carries its source document and page in `provenance`; values not read from a primary source are labelled ASSUMPTION there.

| Tariff file | Used for | Main source |
|---|---|---|
| `msedcl/ht-ia/2026-04-01` | Kolhapur units (in force now) | MERC Case 75 of 2025, 25 Mar 2026, p.100; MYT order Case 217 of 2024 (ToD, billing demand, LF incentive) |
| `msedcl/ht-ia/2025-07-01` | the public bill test | the same orders, and MSEDCL's public Dec 2025 HT-IA bill |
| `msedcl/ht-ia/2024-04-01` | the pre-April-2025 ToD check | MTR order Case 226 of 2022 |
| `gerc/htp-i/2026-04-01` | Rajkot | GERC tariff schedule from 1 Apr 2026 |
| `kerc/ht-2a/2026-04-01` | Belagavi (HESCOM) | KERC order annexure |
| `uppcl/hv-2/2026-07-02` | Agra | UPERC order (Agra city's Torrent franchise rate: ASSUMPTION) |
| `tnerc/ht-ia/2025-07-01` | Coimbatore | TNERC revision of 1 Jul 2025 |

Two functions price the same energy two ways, and a test checks they agree to the paisa:

- `tariff.bill(...)`: a month's bill line by line, as the DISCOM prints it.
- `tariff.kwh_price(...)`: rupees per kWh drawn in each 15-minute slot, every per-unit line and its duty included, for the planner and the day evaluator.

Billing demand is computed by the order's rule: for MSEDCL, the highest maximum demand outside zone A, 75% of the highest billing demand of the previous 11 months (capped at the contract demand), and 75% of the contract demand. Duty for Tamil Nadu (5%), Gujarat (15%) and Uttar Pradesh (7.5%) is ASSUMPTION; FPPAS surcharges for GERC and UPPCL change monthly and are not modelled.

## 3. Bill reader and calibration

**Bill reader.** `pdftotext -layout` plus word positions for the zone maximum-demand bar chart. The public Dec 2025 sample is a scan with an OCR text layer, so some figures print cut short; each is recovered from a second printed figure (zone C and D units from their ToD charges, zones A and B from their printed shares). The parsed record is then rebuilt by the bill engine and compared line by line with the printed bill. Manual entry produces the same record.

**Calibration.** Known from the bill: kVAh and kWh per ToD zone, power factor, zone maximum demand. Known from the owner: tonnage, operating days, furnaces, shift times. Unknown: melt energy per tonne, base load, standby load outside the shifts, and how heats are spread over the day today. Each zone's energy is linear in these unknowns (base load in that zone's shift hours, standby in its other hours, furnace energy per tonne in each clock block), so the fit is linear algebra and small LPs (HiGHS):

1. The bills fix how well any setting can fit them. Settings within 1.5% of every bill's kWh and 3% of every zone's kWh, allowing each month's reported tonnage to be off by up to 5%, are "consistent" (thresholds: ASSUMPTION).
2. The point estimate is least squares on the zones with the cluster archetype as a prior (ASSUMPTION), kept inside the consistent set.
3. Every reported value has a range: its minimum and maximum over the consistent settings. Confidence is high if melt energy per good tonne is known to ±5%, medium to ±15%, low otherwise.

Bounds come from the published ranges: melt 550 to 700 kWh per liquid tonne, casting yield 0.55 to 0.75. Monthly bills identify only melt kWh per good tonne (melt per liquid tonne divided by yield); the split uses the owner's yield. Our synthetic units all come out "low" confidence, because a 5% tonnage tolerance leaves a wide range: we report that rather than hide it.

## 4. Shop model

A unit is a `ShopProfile`: furnaces (capacity, rated kW, thyristor or IGBT, lid), supplies (a changeover feeds one crucible at a time; a shared supply caps total kW), metal grades (kWh per tonne, extra superheat time, whether metal may wait), shifts (they may wrap past midnight or be split), the moulding line (pace, mould wait, floor space), base load, power factor and contract demand. Onboarding fills it from the owner's answers; any answer left out takes the archetype's value, and the profile records where every value came from.

The archetype is a medium Kolhapur grey-iron unit. Its sheet is `params.ARCHETYPE`, with the source of every value inline:

| Parameter | Value | Source or label |
|---|---|---|
| Good castings | 2,880 t/yr (240 t/month), 300 days | SAMEEEKSHA Kolhapur cluster profile p.5, p.7 (medium band); days ASSUMPTION |
| Casting yield | 0.65 (swept 0.55 to 0.75) | SAMEEEKSHA Kolhapur case K5 p.2: ~3,040 t liquid for 1,976 t castings |
| Melt energy | 600 kWh per liquid tonne (swept 550 to 700) | BEE/PwC Foundry Sector Energy Mapping 2021 p.36, p.92; UNIDO/BEE/DESL Coimbatore compendium p.19-20 |
| Base load | 230 kWh per good tonne | DERIVED: keeps total SEC near 1,150, inside 1,000 to 1,200 (SAMEEEKSHA p.19) |
| Furnaces | 2 x 1 t at 700 kW (0.7 MW/t; swept 0.4 to 1.0) | BEE/PwC p.92; SAMEEEKSHA cases K1, K3 |
| Supply | one shared 1,400 kW supply | SAMEEEKSHA K5 (one supply feeding three crucibles at once) |
| Contract demand | 1,650 kVA | DERIVED: (supply kW + base kW) / PF, rounded up |
| Power factor | 0.95 (swept 0.85) | ASSUMPTION; 12-pulse case 0.955, BEE/PwC p.107 |
| Moulding shifts | 07:00 to 23:00 | ASSUMPTION (not found) |
| Mould wait | at most 1 h (swept 0.25 to 3 h) | ASSUMPTION; green sand dries within 30 min (Pandit et al. 2025, p.5-6) |
| Moulding pace | up to 1.2 x its uniform rate | ASSUMPTION (not found); hand moulding in every Kolhapur case study |
| Cold start | +20% energy and draw time after 2 h idle | TERI 2014 (cold cycle at most 120% of normal); 2 h ASSUMPTION |
| Holding | 4.5% of rated kW, at most 30 min | ASSUMPTION, scaled from ~14 kW/t at 17.5 t (Inductotherm, IFC 2013 p.8) |
| Grid CO2 | 0.675 tCO2/MWh | CEA CO2 Baseline Database v22.0 (Aug 2026), FY2025-26 weighted average, User Guide Table S p.6. Figures made with v21 (FY2024-25, 0.710) are about 5% higher |

Four more synthetic units (Kolhapur small, Rajkot, Belagavi, Agra) are sized from TERI/SAMEEEKSHA cluster profiles; their shifts, supply layouts and standby loads are ASSUMPTION. Citations are in `fleet.SOURCES`.

**Melt-capacity utilisation** = daily melt kWh / (melt kW x shift hours): the share of what the furnaces could melt in the shift that the day's tonnage needs. The rest is the room a plan has to move heats. The archetype runs at 40%.

## 5. Planner

**Decision.** Which furnace starts a heat of which grade in which 15-minute slot, and how long its metal waits before the tap.

**Constraints**, the shop floor's, not the optimiser's:

- each grade's tonnes are melted (throughput is kept);
- a changeover supply feeds one crucible at a time; a shared supply caps total kW; load stays within the contract demand;
- a furnace holds one heat at a time (lining re-heat, draw, wait, tap and recharge);
- every heat melts and taps inside a shift;
- every tap needs moulds finished by then; the moulding line runs at most its maximum pace; a finished mould waits at most the mould wait; the floor holds a limited number of moulds;
- metal may wait only as long as its grade allows (SG iron pours at once);
- a heat on a furnace idle 2 h or more is cold: its lining is re-heated first.

**Objective.** The day's bill lines in rupees (energy, ToD, wheeling, FAC, tax, duty), plus the demand charge whenever the plan can move the billed demand. In planning modes that know the month, only the rise in the month's billed demand above what it already is counts. An alternative objective minimises CO2.

**Solver.** PuLP builds the model; HiGHS solves it on one thread. Optimality is read from the solver's own status: PuLP labels a time-limit stop "Optimal", so we never trust that label. Every plan carries `proven_optimal` and the MIP gap. The data files hold only proven plans (scenarios) or plans solved to a fixed node limit (disturbed days), so they do not depend on machine load. The live API gives HiGHS a 3-second budget and shows whether the plan is proven, with its gap.

**Planning modes** (`planning.py`, plain dicts in and out): a day plan; a weekly standing plan per weekday pattern; a re-plan from "now" after a furnace trip, power cut, moulding-line stop or extra heats (heats already started are kept as they ran); "why this time" (moving each heat one slot earlier or later, priced by the evaluator or blocked by a named rule); and a maximum-demand alert before a late heat would lift the month's billed demand.

**Independent rule check.** `rules.violations` re-reads the shop-floor rules from scratch, apart from the MILP's rows. Every plan is checked before it is returned.

## 6. Evaluator

Every number shown to a user comes from `evaluate.py`, never from the solver's objective or a hard-coded value. Given a schedule, it builds the 15-minute load (base, draw, holding, cold re-heat), prices it with the tariff, computes billed demand by the order's rule, and reports:

- **Rs per tonne** in two labelled forms: energy lines (every per-unit bill line and duty, no demand charge) and whole bill (demand charge included).
- **kWh per good tonne**, whole site, split by cause (melt, base, cold start, holding).
- **tCO2 per good tonne** with the CEA flat factor (CEA v22, FY2025-26; the figure we claim; the factor, its version and source are recorded in `results.json` under `grid_co2`) and with an hourly grid profile (shown as upside, never claimed: neither CEA nor Grid-India publishes an hourly or marginal factor).

Savings are always against the same unit's usual day, at the same tonnage.

**Baselines and the fairness rule.** B2 is the usual day (two shifts, heats spaced evenly as moulds come). B1 is the night-heavy pattern that suited the old tariff. Both obey every shop-floor rule the planner obeys, checked by `rules.violations`. R1, "melt back to back when the cheap hours open", ignores the moulding line by design and is labelled as such.

## 7. Disturbed days

A plan that works only on a calm day is not worth much on a foundry floor. The simulator runs each synthetic unit for 1,000 operating days. Each day's disturbances are drawn once, and three policies meet the same ones: `usual` (the usual day, run as a supervisor runs it today), `plan` (Galai's standing plan) and `replan` (the plan, re-planned at each event).

| Disturbance | Value | Source or label |
|---|---|---|
| Heat time | x U(0.85, 1.3), energy moving 0.27 x the time change | DERIVED from BEE/PwC p.137 (50 to 70 min with 652 to 723 kWh/t) |
| Feeder outages | 0.5 to 2.1 a month, 10 to 60 min | MSEDCL D5 reliability reports; borrowed for other states (ASSUMPTION) |
| Forced reline | every 100 to 350 heats, rest of the day | vendor ranges; downtime not found (ASSUMPTION) |
| Furnace trips | 0.1 per furnace-day, 15 to 60 min | ASSUMPTION (not found) |
| Moulding-line stops | 0.2 a day, 15 to 60 min | ASSUMPTION (not found) |
| Late heats | may tap up to 1 h after the shift | ASSUMPTION, every policy |

Whether a supervisor lets a late heat start beside the other crucible (lifting the month's billed demand) or waits is not sourced, and it moves the bill. Both readings are run. The headline is `guard` (the late heat waits, which Galai's demand alert makes possible); `no_guard` is reported beside it. Months are billed through `tariff.bill()`.

## 8. Cluster scale-up

The Kolhapur-Sangli figures in `data/views.json` scale per-tonne savings from the two Kolhapur units by bottom-up ranges: 250 to 400 units, 0.6 to 0.8 million tonnes of castings a year, and an induction share of 25% to 70% (two sources disagree: BEE/PwC p.27 and SAMEEEKSHA p.8; both ends are carried). The low end takes the fewest tonnes, the least induction and the less favourable unit; the high end the opposite. Older cluster totals (1,185 GWh, Rs 870 crore, c.2012) are not used: they are internally inconsistent.

## 9. Value to the grid

For MSEDCL units, `grid.unit_value` prices the energy a plan moves between hours at what that energy is worth to the distribution company, and `grid.cluster_value` scales it to Kolhapur-Sangli as in section 8 (`cluster.grid` in `data/views.json`). Other tariffs have no sourced price set and return nothing. Full notes: [PRODUCT.md 7.12](PRODUCT.md#712-value-to-the-grid-p13).

- **Method.** For each price band: the usual day's kWh minus the plan's kWh, times the band's price; summed, per good tonne, then times induction tonnage.
- **Basis: a typical working day.** `fleet.json` keeps no per-hour load for the disturbed days, so the per-band kWh come from each unit's standing plan against its usual day, the same basis as the cluster's evening-peak MW. The data carries a check, `cluster.grid.basis_check`: per unit, the disturbed days' re-planned energy-line saving per tonne as a share of the typical day's. The typical day overstates the move by about that share; the figure is not scaled down by it.
- **Prices: two published sets, shown as two labelled ranges, never merged.** The headline uses the exchange rates MERC allowed in MSEDCL's power purchase cost: Rs 5.50/kWh in the evening peak, 4.50 in other hours (MERC Case 217 of 2024 p.398 para 5.9.44). Beside it, as a sensitivity, the exchange clearing price by time of day from MERC's own analysis: Rs 3.71/kWh 00:00-06:00, 2.84 09:00-17:00, 6.36 17:00-24:00 (Case 217 p.563 para 7.13.56; Case 75 of 2025 p.75 para 18.9).
- **ASSUMPTION:** the exchange price stands in for MSEDCL's marginal purchase cost. MSEDCL publishes none by hour, and exchange buying is 0.97% of its approved FY2026-27 purchase (Case 217 p.405 Table 259).
- **ASSUMPTION:** the exchange set has no price for 06:00-09:00; that band is swept between the set's lowest and highest price.
- **ASSUMPTION:** the allowed evening rate covers 17:00-24:00, MERC's peak hours (Case 217 p.561 para 7.13.50).
- **At the meter.** No gross-up for network losses.
- **Reserve window.** Load moved out of 18:30-20:15, the blocks where MSLDC reports upward reserve margins low or negligible (MSLDC annual report 2025, PDF p.105-106, p.113), is reported as average MW. No sourced figure for the cluster's connected or evening load exists (the 2012 cluster energy figure, SAMEEEKSHA Kolhapur p.19, is internally inconsistent), so the MW is scaled per tonne and not capped by a capacity source; the data gives its share of the usual day's own load in that window instead.
- **Not claimed.** A cut in Maharashtra's peak demand: the 2025 state peak, 30,307 MW, came at 15:45, in solar hours, where plans add load (MSLDC annual report PDF p.151). Credit toward MSEDCL's demand flexibility obligation, which is measured at the state peak (MERC DF and DSM Regulations 2024, p.45 Reg. 4(c)). A net gain to MSEDCL: its time-of-day rates pay the foundry for the same move. CO2 by time of day: CEA publishes annual factors only, and no official hourly or marginal factor was found. The cluster view's hourly-mix CO2 tile is upside only and says it rests on a secondary hourly shape (Ember, via Down To Earth).

## 10. Limitations

- **No field data.** Every unit is synthetic. Calibration is tested by generating bills from known settings and recovering them, not on a real foundry's bills.
- **Simulated meter.** The rig serves Schneider's published EM6400NG register map over Modbus, so a real meter would connect by changing the address, but no physical meter has been read.
- **The moulding line is the main uncertainty.** How far a hand-moulding line can speed up or slow down, and how long a mould can wait, decide how much room a plan has. Both are ASSUMPTION and swept; at a 15-minute mould wait no plan keeps every rule.
- **Scheduling saves money, not energy.** On our models it keeps kWh per tonne within 0.4% of the usual day; the energy cut comes from the retrofit package. Hourly CO2 is shown only as upside.
- **Savings depend on spare melt capacity.** A unit with one crucible at a time and little slack gains little; Galai says so up front (`benefit` in `data/fleet.json`).
- **Supervisor behaviour is modelled, not observed.** Late heats, the guard reading and re-plan timing are assumptions; both guard readings are reported.
- **Tariff gaps.** Duty rates for three states, FPPAS for two, and Agra's franchise tariff are assumptions or not modelled, as listed in each tariff file.
- **The contract-demand headroom has a cost we count and a benefit we do not.** Plans keep 2.6% below the contract demand. That costs money only where the contract demand sits within 2.6% of the full draw (in `results.json`, the 500 kW/t utilisation case); staying under the contract demand when the power factor wanders is not priced. See [PRODUCT.md 7.3](PRODUCT.md#73-planning-and-robustness-rows-3-and-5).
- **Cluster figures are ranges.** They scale two synthetic units by published cluster sizes whose sources disagree.

## 11. Source documents

Links checked on 12 Nov 2026. Where the publisher's copy is gone or its domain has changed hands, the link is an Internet Archive copy of the same file.

| Source | Link |
|---|---|
| MERC Case 75 of 2025 (tariff order, 25 Mar 2026) | https://www.mahadiscom.in/wp-content/uploads/2026/07/Tariff-Order_Case-No.-75-of-2025-dated-25th-March-2026.pdf |
| MERC MYT order, Case 217 of 2024 | https://www.mahadiscom.in/consumer/wp-content/uploads/2025/08/MSEDCL-MYT-Order_Case_no_217-of-2024.pdf |
| MERC MTR order, Case 226 of 2022 | https://merc.gov.in/wp-content/uploads/2023/04/Order-226-of2022.pdf |
| MSEDCL public HT-IA bill, Dec 2025 | https://www.mahadiscom.in/wp-content/uploads/2026/01/510_202512_normal.pdf |
| MERC Demand Flexibility and DSM Regulations 2024 (Gazette, 19 Nov 2024) | https://merc.gov.in/wp-content/uploads/2024/11/DSM-Regulations-English-and-Marathi.pdf |
| MSLDC Annual Operations and Performance Report 2025 (PDF page = printed page + 1) | https://mahasldc.in/assets/public-ui/files/Annual_Operations_and_Performance_Report_%E2%80%93_2025.pdf |
| GERC tariff schedule from 1 Apr 2026 | https://gercin.org/viewdocument/dGFyaWZmc2NoZWR1bGVfcGRmXzE3ODYwOTcyMjFfNzk2NA== |
| KERC tariff order 2025, Annexure-2 (republished by HRECS) | https://hrecs.co.in/app/documents/TariffRates2026-27-28.pdf |
| UPERC tariff order FY2026-27, Annexure-I (hosted by PVVNL) | https://pvvnl.org/uploads/pdf_file/1783407079.pdf |
| TNERC Tariff Order No. 6 of 2025 | https://tnerc.tn.gov.in/Orders/files/TO-Order%20No6300620252131.pdf |
| SAMEEEKSHA, Kolhapur (Foundry) cluster profile | https://sameeeksha.org/brouchres/Cluster-Profile-Report-Kolhapur-(Foundry)-Cluster.pdf |
| SAMEEEKSHA, Kolhapur case study K5 (K1, K3, K8, K10 at the same path) | https://sameeeksha.org/pdf/CS_Foundry_Kolhapur-K5.pdf |
| BEE/PwC, Foundry Sector Energy Mapping, 2021 (archive copy, 26 May 2025) | https://web.archive.org/web/20250526215017/http://beeindia.gov.in/sites/default/files/Foundry_Sector_Energy_Mapping_Report.pdf |
| UNIDO/BEE/DESL, Coimbatore foundry technology compendium, 2020 (archive copy, 14 Oct 2024) | https://web.archive.org/web/20241014091600/https://www.industrialenergyaccelerator.org/wp-content/uploads/Technology-Compedium-Coimbatore-Foundry-Cluster_resized.pdf |
| CEA CO2 Baseline Database v22.0, User Guide, Aug 2026 (FY2025-26; Table S, PDF p.6) | https://cea.nic.in/api/cdm-report-version/view-pdf/en/82 |
| Inductotherm, Indian Foundry Congress 2013 | https://foundryinfo-india.org/images/pdf/3B1.pdf |
| Schneider EM6400 / PM2xxx register list v1040 (archive copy, 16 Apr 2021) | https://web.archive.org/web/20210416082256/https://download.schneider-electric.com/files?p_enDocType=Firmware&p_File_Name=Public_EM6400_PM2xxx+PMC+Register+List_v1040.xls&p_Doc_Ref=PM2100_PM2200_Register_List |

Contract-demand change terms (`contract_demand_change` in each tariff file; the key is the one the tariff file cites):

| Key | Source | Link |
|---|---|---|
| SC21 | MERC Supply Code and Standards of Performance Regulations 2021 (MSEDCL copy) | https://www.mahadiscom.in/consumer/wp-content/uploads/2025/08/MERC-SOP-including-PQ-Reg-2021.pdf |
| SC24 | MERC Supply Code and SoP (First Amendment) Regulations 2024 | https://merc.gov.in/wp-content/uploads/2024/07/SOP-1st-amendment-Regulation-2024.pdf |
| PD21 | MERC Practice Direction, Revision of Contract Demand in a Billing Cycle, 26 May 2021 (lapsed 31 Mar 2022; cited for when a change takes effect) | https://merc.gov.in/wp-content/uploads/2022/07/Practice_Direction-26.05.2021.pdf |
| GSC | GERC Supply Code 2015, consolidated to Sep 2024 | https://gercin.org/viewdocument/cmVndWxhdGlvbl9lbmdfMTc2NzY4OTgwMF8xNTc1 |
| GERC_SD | GERC (Security Deposit) Regulations 2005 | https://gercin.org/viewdocument/cmVndWxhdGlvbl9lbmdfMTc2NzY5MjM5Nl85ODIz |
| GERC_REC | GERC (Licensee's Power to Recover Expenditure) Regulations 2005 | https://gercin.org/viewdocument/cmVndWxhdGlvbl9lbmdfMTc2NzY5MjgzMF85MzYw |
| KERC_COS | KERC Conditions of Supply of Electricity, 2006, compiled 2013 | https://kerc.karnataka.gov.in/storage/pdf-files/Regulations/ConditionsofSupplyofElectricitywithIandIIAmendments.pdf |
| KERC_REC | KERC (Recovery of Expenditure for Supply of Electricity) Regulations 2004 | https://kerc.karnataka.gov.in/uploads/media_to_upload1658992215.pdf |
| TN_C15 | TNERC Supply Code and Distribution Code, consolidated to 31 Mar 2015 | https://tnerc.tn.gov.in/Regulation/files/Reg-160620220646Eng.pdf |
| TN_MC22 | TNERC Order No. 10 of 2022, non-tariff miscellaneous charges | https://tnerc.tn.gov.in/Circular/files/09092022-120920221137.pdf |
| ESC | UP Electricity Supply Code 2005, PVVNL compilation to the 12th amendment | https://pvvnl.org/uploads/1757480085.pdf |
| UPERC_CDB | UPERC Cost Data Book, 31 Dec 2025 (scanned) | https://www.uperc.org/App_File/CostDataBook-2025-PDF1231202551020PM.pdf |

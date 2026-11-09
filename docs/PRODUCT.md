# Galai product spec (Prototype Round)

Yuva Yodha 2026, Challenge 4. Prototype submission on YouNoodle by **7 Dec 2026, 23:59 IST**; we aim for 5 Dec.
This file is the source of truth for every build session. If code and this file disagree, fix one of them in the same commit.

## 1. What Galai is

A planning layer for an induction foundry's electricity bill. Since April 2025 the tariff pays for *when* a unit melts. Galai sets up a unit once from what it already has (the bill, furnace nameplates, shift times, monthly tonnage), then:

- **daily**: tells the supervisor when to run each heat;
- **monthly**: tells the owner what that saved, measured from the bill;
- **once per audit**: ranks retrofits and writes the ADEETIE pre-DPR for the auditor.

No new sensors. A meter import is optional and only sharpens the model.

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

Outputs: phone view, A4 print, share via a `wa.me` link carrying the plan URL (no WhatsApp Business API).

### 3.3 Monthly check (savings from the bill)
The owner enters the new bill. Galai reprices the unit's **baseline pattern** (calibrated from pre-Galai bills) at this month's tonnage and tariff, and compares it with the actual bill. This is whole-facility measurement from the bill, the same idea as IPMVP Option C. The card shows Rs per tonne, saving this month, the zone shift (D share down, C share up), and one recommended action.

### 3.4 Audit and DPR
Benchmark against cluster norms, free-money flags (over-contracted demand, PF, zone-A demand), ECM ranking from the UNIDO table with capex and payback, and the ADEETIE pre-DPR as a printable page built from the unit's own profile.

## 4. Data model

- **Unit**: id, name, cluster, owner, auditor, tariff_id, planning_mode.
- **ShopProfile** (versioned): furnaces[], shifts[], moulding {rate, cap_factor, buffer_h}, grades[] {name, share, kwh_per_t}, base_load_kw, cold_start_kwh, holding_kw, pf, contract_demand_kva, operating_days, calibration {fitted values, residual, confidence}.
- **Furnace**: id, capacity_t, rated_kw, type, has_lid, available.
- **Tariff** (versioned JSON, section 6).
- **Bill**: month, kwh, kvah, rkvah, zone_kvah {A..D}, zone_md_kva {A..D}, billing_demand_kva, charges {energy, demand, tod, fac, duty, tax}, tonnage.
- **Plan**: unit, date or weekday, inputs, heats[] {furnace, start_slot, grade}, score, status.
- **PlanChange**: plan, time, kind, payload.
- **TapLog**: plan, heat, actual_slot.
- **MeterSeries** (optional): 15-minute kWh/kVAh rows from a CSV.

## 5. Calibration from the bill

Known from the bill: kVAh per zone, kWh, PF, zone MD. Known from the owner: tonnage, furnaces, shift times.
Unknown: kWh per tonne melted, base load kW, how heats are spread over the day today.

Method: base load runs only in shift hours (known), heat count follows from tonnage (known), so each zone's energy is base load in that zone plus melt energy in that zone. Four zone equations, two or three unknowns: a bounded least-squares fit (melt SEC 550 to 800 kWh/t, base load from cluster prior). The fitted melt share per zone **is** the baseline pattern. Residual and the fit's spread give the confidence shown on screen. Zone MD checks the result (a zone whose MD is near one furnace's kVA had melting in it).

Prove it on the synthetic fleet: generate bills from known settings, recover them, and report the error.

## 6. Tariff library

`tariffs/<discom>/<category>/<effective_date>.json`: energy charge, unit (kVAh or kWh), wheeling, demand charge, ToD bands per season, billing-demand rule (floor %, ratchet months, zones excluded), FAC, duty, tax, and the source document with page.

Prototype scope: MSEDCL HT-I, TNERC HT-I, GERC HT (Rajkot cluster), UPPCL HT (the deck's tech stack and roadmap name UPPCL and GERC), and KERC HT-2(a) for HESCOM (Belagavi is an ADEETIE foundry cluster; added 2026-11-09, pending Nihal's confirmation).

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

Keep the current archetype as a regression fixture: after each change it must still solve and its numbers may move only for a stated reason.

1. Tariff from JSON; billing-demand rule as in section 6.
2. ShopProfile replaces `params.FOUNDRY` and `build_shop`; furnaces may differ (capacity, kW).
3. Shift windows that wrap past midnight; more than one window per day.
4. Demand limit in kVA (contract demand less base load) instead of the hard "one furnace draws at a time".
5. Metal grades: per-heat kWh and, if needed, superheat time.
6. Holding loss: kW drawn while molten metal waits for moulds.
7. Heats as a range with a penalty for heats below target.
8. Re-plan: fix heats before `now`, apply availability changes, solve the rest.
9. Solve time target: under 3 s for a day (today about 1.6 s for the archetype).

## 8. Backend

FastAPI + SQLModel. SQLite locally; on a free host SQLite is lost on redeploy, so production uses a free Postgres (Neon or Supabase). The solver runs in the request (no queue) while it stays under 3 s.

```
POST /auth/login                      owner | auditor
GET  /units                           portfolio
POST /units                           create
GET  /units/{id}  PUT /units/{id}/profile
POST /units/{id}/bills                add a bill
POST /units/{id}/calibrate            fit profile + baseline from bills
POST /units/{id}/meter                CSV import
GET  /tariffs   GET /tariffs/{id}
POST /units/{id}/plans                {date | weekday, inputs} -> plan
POST /plans/{id}/replan               {now, change} -> plan
POST /plans/{id}/taps                 tap log
GET  /units/{id}/savings?month=       monthly check
GET  /units/{id}/audit                benchmark, flags, ECM ranking
GET  /units/{id}/dpr                  printable pre-DPR
POST /whatif                          profile + overrides -> scenarios
GET  /share/{token}                   supervisor view, no login
```

## 9. UX

Simple by default; detail opens on request.

- **One action per screen** for the owner and supervisor. Advanced settings (mould buffer, cap factor, cold start, furnace balancing, cost vs CO2) live in an "Advanced" drawer, auditor only.
- **Supervisor**: large times, one lane per furnace, tariff bands as background colour, very little text, works printed. Buttons: "Plan tomorrow", "Something changed", "Tapped".
- **Owner**: the existing phone card, fed by measured savings. Bill entry looks like the bill (same field order and zone letters).
- **Auditor**: unit list with Rs/t and status, then the workbench, what-if and DPR.
- Languages: UI in English, Hindi, Marathi (strings only in locale files). Demo video in Hindi or English.
- Every modelled number carries a "model" marker until it is measured from a bill.

## 10. Data without a real foundry

No foundry will share bills or load data, so we do not plan on any. Instead:

- **Public sources**: BEE, UNIDO and SAMEEEKSHA audit reports for norms; SERC orders and public MSEDCL sample bills for tariffs and bill layout.
- **Synthetic fleet**: 4 to 5 archetype units across the SAMEEEKSHA size bands and three states (for example a 500 kg single-furnace unit, the current 2 x 1 t unit, a 3-furnace unit, a TNERC Coimbatore unit, a GERC Rajkot unit). Each gets 12 months of bills and 15-minute load profiles generated from known settings plus noise. Labelled "synthetic" everywhere they appear.
- **Validation**: calibration recovers the known settings; put the main uncertainty (moulding line flexibility) to the Challenge 4 expert at the webinar.

## 11. Constraints

- Free hosting only (frontend on Cloudflare Pages or Vercel; backend on a free container host; free Postgres). No paid APIs.
- Python with uv for the model and backend; Node 24 for the web app.
- `data/results.json` is generated, never edited by hand.
- User-facing text follows the writing rules in `galai_designer_pack/submission_pack.md` section 2 (no em dashes, no banned words).

## 12. Sessions

| # | Session | Done when |
|---|---|---|
| 0 | Spec (this file), push to GitHub | done when pushed |
| 1 | Tariff library as JSON, bill-verified MSEDCL values, GERC and UPPCL | archetype re-run; changed numbers explained |
| 2 | ShopProfile and generalised model (section 7, items 2 to 6) | archetype fixture passes; a test per new constraint |
| 3 | Planning modes: weekly, daily, re-plan, heats range | re-plan under 3 s with a valid plan |
| 4 | Bill calibration, baseline, monthly savings | settings recovered from synthetic bills within stated error |
| 5 | Synthetic fleet; meter CSV import | every fleet unit onboards and calibrates end to end |
| 6 | FastAPI backend, persistence, auth, share links | API tests green; OpenAPI complete |
| 7 | Web: app shell, API client, auditor portfolio, onboarding wizard | a new unit can be onboarded in the browser |
| 8 | Web: supervisor (plan tomorrow, something changed, tap, print, share) | works on a phone and on A4, three languages |
| 9 | Web: owner monthly card from bills, auditor workbench, DPR, what-if | no view reads the static `results.json` |
| 10 | Deploy, end-to-end tests, translation fixes, performance | public URL works on a low-end phone |
| 11 | Submission: demo script, numbers synced into deck and form, video support | submitted by 5 Dec |

Sessions 1 and 2 can run in parallel worktrees; so can 7 and 8 once the API from session 6 is fixed.

## 13. Submission: YouNoodle Phase 2 fields

Team: Nihal Pandey (builds the whole prototype), Anshika Srivastava (final presentation). Deck (idea round): `Galai (2).pdf`, 12 slides; Phase 2 allows up to 15.

If a real foundry ever agrees to share one bill, onboarding must work from that bill alone (PDF upload, section 3.1). Nothing in the plan depends on it.

| Field (* required) | Where it comes from |
|---|---|
| Prototype stage * | Working prototype, simulated data (state it plainly) |
| What it does, key features built * | Flows in section 3 that actually shipped |
| Architecture or flow diagram * (image/PDF) | Mermaid diagram exported with mmdc, session 11 |
| Technologies * | Python, uv, PuLP + HiGHS, FastAPI, SQLModel, Postgres, React, Vite, TypeScript, free hosts |
| Third-party integrations | Free hosts and DB only; no paid APIs; Tesseract if OCR ships |
| Data used: real, sample or simulated | Public sources (BEE, UNIDO, SAMEEEKSHA, SERC orders, public MSEDCL sample bill) + synthetic fleet, all labelled simulated |
| Demo video 3 to 5 min * | Hindi or English, Nihal records |
| Live demo link | Session 10 URL |
| Source repo * | https://github.com/Nihal-Pandey-2302/galai (public) |
| Deck PDF, max 15 slides * | The Phase 1 deck, unchanged (team decision) |
| Screenshots (zip) | Generated in session 11 |
| Problem today, with numbers * | Slides 2 and 3, refreshed numbers |
| Results and how measured * | Simulation on the synthetic fleet + calibration recovery test; say "simulation" |
| Key success metric and improvement * | Energy cost per tonne vs the unit's own baseline |
| Cost to build and to scale * | Prototype Rs 0 (free tiers); scale: gateway Rs 5,000 to 8,000 per unit, hosting per unit per month |
| Business model | Slide 10 |
| Next steps: users and rollout * | ADEETIE auditors, KEA, COINDIA; first pilot |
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

Numbers: the deck's figures (7 to 14 percent, Rs 41 to 61 crore, the old ToD row on slide 2) come from the earlier model. The Phase 2 text fields use the regenerated numbers and say once why they moved: the MSEDCL tariff values were corrected from a real HT bill. This makes a stronger story than hiding the change.

## 14. Open questions

- Rooftop solar: many units are adding it (MSEDCL also publishes a solar bill sample). Out of scope unless time allows.

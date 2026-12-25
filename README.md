# Galai

**Galai turns an Indian induction foundry's electricity bill into tomorrow's heat plan, timed to the time-of-day tariff, so the same castings cost less to melt.**

**[Open the live demo](https://nihal-pandey-2302.github.io/galai/): the whole app in your browser, no sign-in; Plan it live and re-plans solve on a hosted server.** · [Watch the demo video](https://youtu.be/N5JG1GZEt2I) (3 min 41 s)

<a href="https://nihal-pandey-2302.github.io/galai/">
<picture>
<source media="(max-width: 700px)" srcset="docs/screenshots/readme_hero.phone.png">
<img alt="Tomorrow's plan for the Kolhapur medium unit: the saving against the usual day, the day's electricity cost, the highest load and the heats, then each heat on furnaces A and B against the normal, cheap and dear hours, with the usual day's heats in a faint strip beneath. Opens the live demo." src="docs/screenshots/readme_hero.png" width="100%">
</picture>
</a>

<!-- numbers:top (docs/readme_numbers.py writes this block; do not edit by hand) -->

Maharashtra's tariff now makes the evening dear. Tomorrow's plan for a synthetic two-furnace foundry: orange is Galai's plan, blue the usual day. Same 15 heats, Rs 4,119 cheaper, with one fewer in the dear evening hours.

The five units are synthetic, built from published cluster audits, and the meter is simulated on Schneider's EM6400NG register map; the tariffs and the bill engine are real.

<!-- /numbers:top -->

**What's new.** Monitoring software such as EcoStruxure Power Monitoring Expert raises demand alarms as the month's peak builds. Galai prices that moment under the tariff's billing-demand rules, then re-plans the remaining heats from the bill, against the shop's own rules.

## For the judges

<!-- numbers:rubric (docs/readme_numbers.py writes this block; do not edit by hand) -->

<picture>
<source media="(max-width: 700px)" srcset="docs/img/judges.phone.png">
<img alt="For the judges, one card per criterion. Impact and measurability: 3.2% lower energy charges per tonne. From the plan alone, on the shop's own shifts, with no new equipment and no extra energy per tonne. Problem: 4.2% dearer per tonne. The night melting pattern shops built for the old tariff, under Maharashtra's new one. Architecture and design: 25 of 25 scenario plans proven optimal. The solver's objective equals the independent evaluator's price. The simulated meter serves Schneider's EM6400NG map over Modbus. Feasibility and affordability: Rs 0 to start. A live meter, about Rs 8,000 to 26,000, pays back in weeks to months on 4 of 5 units. Sustainability: 10.8% less energy and CO₂ per tonne. A furnace lid, a compressor drive and an IGBT furnace supply, ranked by payback; passes ADEETIE's 10% test." src="docs/img/judges.png" width="100%">
</picture>

Evidence for each card, with the video chapter, the code and the test: [Impact](docs/RUBRIC.md#impact-and-measurability) · [Problem](docs/RUBRIC.md#problem) · [Architecture](docs/RUBRIC.md#architecture-and-design) · [Feasibility](docs/RUBRIC.md#feasibility-and-affordability) · [Sustainability](docs/RUBRIC.md#sustainability).

<!-- /numbers:rubric -->

## The problem

<!-- numbers:problem (docs/readme_numbers.py writes this block; do not edit by hand) -->

From April 2025 Maharashtra's industrial tariff made the solar hours cheap and the evening dear (MERC Case 75 of 2025). On our model foundry, the night pattern shops built for the old tariff now costs Rs 13,361 a tonne in energy charges against Rs 12,824 for a plain two-shift day: 4.2% dearer.

Melting everything the moment the cheap band opens is no answer. Both furnaces run together, billed demand climbs from 1,238 to 1,619 kVA, the year nets only Rs 2.2 lakh, and the moulding line cannot keep up. Galai's plan keeps every shop-floor rule and nets Rs 11.7 lakh a year.

<!-- /numbers:problem -->

## How it works

<!-- numbers:how (docs/readme_numbers.py writes this block; do not edit by hand) -->

<picture>
<source media="(max-width: 700px)" srcset="docs/img/how.phone.png">
<img alt="How Galai works, in four steps. 1. Bill to model: Every line checked to the paisa. Bill (PDF, photo or typed), then Bill engine (rebuilds every line), then Shop model (calibrated from bills). Photos and scans are read by Superlinked SIE (optional). 2. Plan: Tomorrow's heats, timed to the tariff. Tariff library (state orders, page cited), then MILP planner (PuLP + HiGHS, says when proven), then Supervisor's phone (English, Hindi, Marathi). 3. Live day: Warn before a costly start, re-plan after a trip. EM6400NG meter (simulated in the demo), then Modbus gateway (on the shop floor), then Alert, re-plan (change said or typed). The public demo plans live on a hosted solver (Modal). 4. Proof: One evaluator for every number. Evaluator (prices every plan), then Savings check (from later bills), then Owner, auditor (card, pre-DPR). Where it sits in Schneider's EcoStruxure: the meter is a connected product, the gateway is edge control, and Galai is an app in the apps, analytics and services layer. Galai advises; the supervisor starts every heat." src="docs/img/how.png" width="100%">
</picture>

The full architecture, in the three layers of Schneider's EcoStruxure: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

<!-- /numbers:how -->

### Schneider Electric in Galai

| Schneider product | What Galai does with it |
|---|---|
| EM6400NG meter | Reads its published register map; refuses a meter whose Product ID is not an EM6400NG's ([map](sim/src/galai/rig/registers.py), [check](sim/src/galai/rig/gateway.py), [test](sim/tests/test_rig.py)) |
| EM6400NG readings, live | Prices a start that would lift the month's billed kVA, then re-plans the rest of the day ([code](sim/src/galai/rig/driver.py), [test](sim/tests/test_rig.py)) |
| Monitoring software such as Power Monitoring Expert | Can read Galai's next heat, demand alert and rupees at risk as a generic Modbus device; untested with PME ([registers](docs/galai_registers.md), [test](sim/tests/test_rig_outputs.py)) |
| VarSet-class APFC bank, Altivar-class drive | Named in the auditor's findings, each with a public source ([sources](docs/schneider_classes.json), [test](web/src/test/schneider-class.test.tsx)) |

In the demo the meter is simulated over Modbus TCP; a real EM6400NG speaks Modbus RTU on RS485 through an EGX300-class gateway.

What a shop buys next because of Galai: PowerTag-class energy sensors on its furnace feeders, a detuned APFC bank and compressor drives, then EcoStruxure Power Monitoring Expert once every feeder is metered. Galai is not a Schneider product and has not been tested with any Schneider software; the sensors, the bank and the drive are named as product classes.

## A live day

<!-- numbers:live (docs/readme_numbers.py writes this block; do not edit by hand) -->

The scripted demo day on the simulated meter: one costly start avoided, one furnace trip re-planned.

<picture>
<source media="(max-width: 700px)" srcset="docs/img/live.phone.png">
<img alt="Chart: kVA on the scripted demo day (simulated meter), 06:00 to midnight, with the cheap hours, 09:00 to 17:00 and the dear hours, 17:00 to midnight shaded. Lines: billed on 1,238 kVA (contract demand floor); highest load this month so far, 1,198 kVA; start furnace B at 10:00: 1,619 kVA. 10:00, Demand alert: Starting furnace B now would add Rs 2,66,536 this month. Galai says wait 15 minutes; it starts at 10:15 at no extra cost. 13:05, Furnace A trips: Galai re-plans the rest of the day and proves it best: 15 of 15 heats still tap, Rs 3,154 more for the day. A re-plan takes a median 0.3 s, 1.2 s on the hosted demo." src="docs/img/live.png" width="100%">
</picture>

<!-- /numbers:live -->

## See it

In the [live demo](https://nihal-pandey-2302.github.io/galai/), pick the supervisor's seat, open Tomorrow and tap a heat to see why it sits at that time; Plan it live and a furnace trip on Something changed solve on the hosted server ([how, and how fast](deploy/README.md#3-the-hosted-live-solver-modal)).

Three things the demo does, in English, Hindi and Marathi:

![Three phones, each with an English label under it. In English, Tomorrow after Plan it live: the plan solved on the hosted server, with its badge, Solved live and Best plan (proven). In Hindi, Something changed: a furnace stop typed in the Say it or type it box, read as a furnace down, with furnace B and the end time filled in. In Marathi, the bill check: a simulated phone photo of a public MSEDCL bill, read by Superlinked SIE (a recorded response) and accepted to the paisa.](docs/screenshots/readme_live_features.png)

A real public MSEDCL bill, rebuilt by Galai's bill engine line by line:

![The bill check: the summary across three public MSEDCL bills, and the first lines of the HT industrial bill, each printed figure beside Galai's bill engine with a tick](docs/screenshots/readme_bill_check.png)

## The evidence

<!-- numbers:evidence (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **A real bill, to the paisa.** Rs 3,54,798.96 rebuilt line by line; 30 of 31 printed lines match across three public MSEDCL bills.
- **Calibration from bills** recovers known settings inside its stated range on 5 of 5 units.
- **1,000 disturbed days per unit**, re-planned as they happen: energy charges per tonne fall 0.9% to 2.8%, and re-planning melts fewer heats than the usual day on Agra night (0.02 more a day not melted).
- **Measured from bills** (IPMVP Option C): Rs 40.8 lakh avoided in a year on Kolhapur medium, of which Rs 7.8 lakh from timing heats and Rs 31.7 lakh from a lower monthly peak (furnaces kept apart, and an alert before a costly start), plus Rs 1.3 lakh from volume, against bills with no demand guard. The saving clears zero, and over 500 simulated years (100 a unit) the 90% interval holds the true saving in 89.8% (nominal 90%); this year's simulated truth, Rs 35.2 lakh, sits outside it. The bills read above the planned day's Rs 11.7 lakh because the year before Galai had overlaps and overruns (highest demand 1,663 kVA on a 1,650 kVA contract), while the planned day's usual day already keeps the furnaces apart.
- **A simulated pilot** with its rules fixed before it ran: cost per tonne falls on 5 of 5 units, every interval clear of zero.
- **Kolhapur-Sangli cluster**, the two synthetic Kolhapur units scaled per tonne to the cluster's published size: Rs 4.0 to 19.6 crore a year off energy charges, and 5.8 to 33.3 MW moved out of the evening peak ([how](docs/METHODOLOGY.md#9-cluster-figures-are-ranges-scaled-from-two-units)).
- **For the auditor**: retrofits ranked by payback, contract demand and power factor checks, and a pre-DPR; the package clears ADEETIE's energy test on 5 of 5 units.

<!-- /numbers:evidence -->

## What changed since the idea round

<!-- numbers:changed (docs/readme_numbers.py writes this block; do not edit by hand) -->

The idea-round deck claimed 7 to 14% from scheduling alone. The tariff did not cause the drop: that first model on today's bill-checked tariff still saves 7.3% (`results.json` `v1_fixture`). Correcting the shop from published audits (casting yield, mould wait, cold starts, holding on open baths, and a usual day that keeps the same rules) brought it to 3.6%; the energy guard, which keeps a plan's energy per tonne at the usual day's, takes it to 3.2%.

<!-- /numbers:changed -->

## Run it locally

The full system also runs locally and solves every request:

```bash
docker compose -f deploy/compose.yaml up --build   # then open http://localhost:7860
cd sim && uv run pytest                             # the model's tests
```

Sign in as `auditor@demo`, password `galai-demo`. Without Docker, and to regenerate every number: [docs/RESULTS.md](docs/RESULTS.md#regenerate-the-numbers-and-run-the-tests).

## Go deeper

- [Results in detail](docs/RESULTS.md): the model foundry, the five units, the pilot, the owner, the auditor and the cluster
- [Methodology](docs/METHODOLOGY.md) and [validation](docs/VALIDATION.md): the model step by step, and how each claim is checked
- [Architecture](docs/ARCHITECTURE.md) and the [rubric map](docs/RUBRIC.md)
- [Design notes](docs/PRODUCT.md): the spec and the build log
- [Words used here](docs/RESULTS.md#words-used-here) and [sources](docs/RESULTS.md#sources)

Built by Nihal Pandey and Anshika Srivastava for Schneider Electric Yuva Yodha 2026, Challenge 4 (Smart Manufacturing).

MIT License. See [LICENSE](LICENSE).

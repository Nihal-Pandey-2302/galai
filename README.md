# Galai

**Galai turns an Indian induction foundry's electricity bill into tomorrow's heat plan, timed to the time-of-day tariff, so the same castings cost less to melt.**

**[Watch the demo video](https://youtu.be/N5JG1GZEt2I)** (3 min 41 s) · **[Open the live demo](https://nihal-pandey-2302.github.io/galai/)** (runs in the browser, no sign-in)

[![Tomorrow's plan on the supervisor's phone, and the live demand alert](docs/screenshots/readme_hero.png)](https://youtu.be/N5JG1GZEt2I)

<!-- numbers:top (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **3.6% lower energy charges per tonne** from the plan alone, on the shop's own shifts and with no new equipment: Rs 13.1 lakh a year on our model foundry.
- **10.4% less energy and CO₂ per tonne** once the plan runs with the retrofit package Galai ranks for the unit's auditor, clearing ADEETIE's 10% energy test.
- **Rs 3,54,798.96**: a real public MSEDCL HT bill rebuilt by our bill engine, line by line, to the paisa.
- **5 of 5 units** cut their cost per tonne in a simulated pilot, every 95% interval clear of zero.

The five units are synthetic, built from published cluster audits, and the meter is simulated on Schneider's EM6400NG register map; the tariffs and the bill engine are real.

<!-- /numbers:top -->

## For the judges

<!-- numbers:rubric (docs/readme_numbers.py writes this block; do not edit by hand) -->

| Criterion | Evidence | More |
|---|---|---|
| **Impact and measurability** (25) | The plan alone cuts energy charges per tonne by 3.6%, with no new equipment. | [Map](docs/RUBRIC.md#impact-and-measurability-25-points) |
| **Problem** (20) | Under Maharashtra's new tariff, the old night melting pattern costs 4.2% more per tonne than a day shift. | [Map](docs/RUBRIC.md#problem-20-points) |
| **Architecture and design** (20) | Schneider's EM6400NG register map over Modbus, a gateway, then Galai: 78 registers checked against Schneider's list. | [Map](docs/RUBRIC.md#architecture-and-design-20-points) |
| **Feasibility and affordability** (20) | Starts from the unit's bills, with no new sensors; calibration recovers known settings on 5 of 5 units. | [Map](docs/RUBRIC.md#feasibility-and-affordability-20-points) |
| **Sustainability** (15) | With the ranked retrofit package, energy and CO₂ per tonne fall 10.4%. | [Map](docs/RUBRIC.md#sustainability-15-points) |

<!-- /numbers:rubric -->

## How it works

```mermaid
flowchart LR
    BILL["Electricity bill<br/>(PDF or typed)"] --> MODEL["Shop model,<br/>calibrated from bills"]
    MODEL --> PLAN["Planner<br/>MILP, HiGHS"]
    TARIFF["Tariff library"] --> PLAN
    PLAN --> EVAL["Evaluator<br/>prices every plan"]
    EVAL --> APP["Supervisor, owner<br/>and auditor screens"]
    METER["Meter, EM6400NG map<br/>(simulated in the demo)"] -->|Modbus| GW["Gateway"]
    GW -->|live demand| PLAN
```

1. **Bill to model.** Galai reads the bill, checks every line, and calibrates a model of the shop.
2. **Plan.** A mixed-integer planner places tomorrow's heats against the tariff, the contract demand and the moulding line.
3. **Live day.** The meter drives a demand alert, and a furnace trip or power cut, said or typed in Hindi, Marathi or English, re-plans the rest of the day.
4. **Proof.** A separate evaluator prices every plan, and the saving is measured from later bills.

Galai sits in the apps and analytics layer of Schneider's EcoStruxure architecture: [the architecture in three layers](docs/ARCHITECTURE.md).

## The problem

<!-- numbers:problem (docs/readme_numbers.py writes this block; do not edit by hand) -->

From April 2025 Maharashtra's industrial tariff made the solar hours cheap and the evening dear (MERC Case 75 of 2025). On our model foundry, the night pattern shops built for the old tariff now costs Rs 13,361 a tonne against Rs 12,824 for a plain two-shift day: 4.2% dearer. Most shops still run it.

Melting everything the moment the cheap band opens is no answer. Both furnaces run together, billed demand climbs from 1,238 to 1,619 kVA, the year nets only Rs 2.2 lakh, and the moulding line cannot keep up. Galai's plan keeps every shop-floor rule and nets Rs 13.1 lakh a year.

<!-- /numbers:problem -->

## A live day

<!-- numbers:live (docs/readme_numbers.py writes this block; do not edit by hand) -->

At 11:30, starting furnace B would lift the month's billed demand to 1,619 kVA and add Rs 2,66,536 to the bill, so Galai says wait 15 minutes. When furnace A trips with a heat in it, Galai re-plans the rest of the day in under a second, proves the plan best, and 15 of 15 heats still tap.

```mermaid
sequenceDiagram
    participant M as Meter (simulated, Modbus)
    participant G as Galai
    participant S as Supervisor
    M->>G: Live kW and kVA
    Note over G: 11:30 starting furnace B now would lift billed demand to 1,619 kVA
    G->>S: Wait 15 min, start 11:45, no extra cost. Start now, Rs 2,66,536 more this month
    S->>G: Waits
    M->>G: Furnace A trips with a heat in it
    G->>G: Re-plans the rest of the day and proves it best
    G->>S: New plan, 15 of 15 heats still tap, the day costs Rs 5,539 more
```

<!-- /numbers:live -->

## See it

Open the [live demo](https://nihal-pandey-2302.github.io/galai/), pick the supervisor's seat, open Tomorrow and tap a heat to see why it sits at that time. "Plan it live" there, and a furnace trip on Something changed, are solved in the request by the same planner on a hosted server ([how, and how fast](deploy/README.md#3-the-hosted-live-solver-modal)). The same screens run in English, Hindi and Marathi:

![The same plan in English, Hindi and Marathi on a 360 px phone](docs/screenshots/readme_languages.png)

A real public MSEDCL bill, rebuilt by Galai's bill engine line by line:

![The bill check: every printed line of a public MSEDCL HT bill against Galai's bill engine](docs/screenshots/readme_bill_check.png)

## The evidence

<!-- numbers:evidence (docs/readme_numbers.py writes this block; do not edit by hand) -->

- **A real bill, to the paisa.** Rs 3,54,798.96 rebuilt line by line; 30 of 31 printed lines match across three public MSEDCL bills.
- **Five synthetic units** on the tariffs of four states (Gujarat, Karnataka, Maharashtra and Uttar Pradesh), each built from a published cluster audit.
- **Calibration from bills** recovers known settings inside its stated range on 5 of 5 units.
- **1,000 disturbed days per unit**, re-planned as they happen: energy charges per tonne fall 1.1% to 3.4%, and no unit melts fewer heats.
- **Measured from bills** (IPMVP Option C): Rs 42.2 lakh avoided in a year on Kolhapur medium; the simulated truth, Rs 39.2 lakh, sits inside the 90% interval.
- **A simulated pilot** with its rules fixed before it ran: cost per tonne falls on 5 of 5 units, every interval clear of zero.
- **For the auditor**: retrofits ranked by payback, contract demand and power factor checks, and a pre-DPR; the package clears ADEETIE's energy test on 5 of 5 units.

<!-- /numbers:evidence -->

## Run it locally

The live demo is the static build, with every plan worked out beforehand. The live system solves in the request:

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

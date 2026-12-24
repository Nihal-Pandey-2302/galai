# Galai architecture

This page is for a reader, a judge or an engineer, who wants to see how Galai's parts fit together and where each one sits.
It draws Galai in the three layers Schneider Electric uses for its EcoStruxure architecture: connected products, edge control, and apps, analytics and services ([Schneider Electric's EcoStruxure architecture overview](https://web.archive.org/web/20260420004015/https://www.productinfo.schneider-electric.com/nadigest/5c51d645347bdf0001f1f280/Master/17729_MAIN%20%28bookmap%29_0000085940.xml/$/IoT-enabledArchitectureAndPlatform-1F8237D3), Internet Archive copy of 20 Apr 2026).
Galai sits in the top layer. It reads an EM6400NG-class energy meter (a connected product) through a Modbus gateway on the shop floor (the edge), and it plans and prices the day in the apps layer.
Galai is not an EcoStruxure product and has not been tested with any Schneider software. The layers say where each part sits, so a reader who knows Schneider's stack can place it.

## Contents

- [Galai sits in the apps layer, above a meter and an edge gateway](#galai-sits-in-the-apps-layer-above-a-meter-and-an-edge-gateway)
- [Each layer's code has a test](#each-layers-code-has-a-test)
- [Design choices that the tests hold](#design-choices-that-the-tests-hold)
- [What this does not claim](#what-this-does-not-claim)

## Galai sits in the apps layer, above a meter and an edge gateway

![Galai in three layers: connected products, edge control, and apps, analytics and services](architecture.png)

The image is drawn from `docs/architecture.mmd` (the source) by `docs/arch_layers.py`; a test fails if the source changes and the image is not redrawn ([PDF](architecture.pdf)). Dashed boxes are simulated in the demo.

<details><summary>The same diagram as Mermaid source</summary>

```mermaid
flowchart TB
    classDef input fill:#eef4ff,stroke:#3b6fd8,color:#10233f
    classDef model fill:#effaf1,stroke:#2f8f4e,color:#0f2a18
    classDef core fill:#fff7e6,stroke:#c98a12,color:#3a2700
    classDef api fill:#f4efff,stroke:#7a4fd0,color:#21123f
    classDef web fill:#fdeff3,stroke:#c23f6b,color:#3d0f1f
    classDef sim fill:#f2f2f2,stroke:#777,color:#222,stroke-dasharray: 4 3
    classDef plant fill:#ffffff,stroke:#555,color:#222

    subgraph IN["What the unit already has"]
        PDF["MSEDCL HT bill PDF<br/>(text layer, pdftotext)"]:::input
        PHOTO["Photos or scans of the bill pages"]:::input
        MAN["Manual bill entry<br/>(same fields and zone letters as the bill)"]:::input
        ONB["Onboarding wizard<br/>furnaces, shifts, moulding line, tonnage"]:::input
    end

    subgraph APPS["Apps, analytics and services: Galai"]
        subgraph MODEL["Model (Python, uv)"]
            BR["Bill reader<br/>bill record, reconciled line by line"]:::model
            SIER["Bill reader for photos and scans<br/>(Superlinked SIE, optional; replays offline)"]:::model
            TL["Tariff library<br/>versioned JSON per DISCOM order,<br/>source and page on every value<br/>MSEDCL, TNERC, GERC, UPPCL, KERC"]:::model
            BE["Bill engine<br/>reproduces a public MSEDCL bill to the paisa"]:::model
            CAL["Calibration<br/>melt kWh/t, casting yield, base load,<br/>usual heat pattern, with confidence"]:::model
            SHOP["Shop model<br/>ShopProfile: furnaces, supplies,<br/>grades, shifts, moulds, contract demand"]:::model
            PLAN["MILP planner (PuLP + HiGHS)<br/>daily, weekly standing, re-plan from now,<br/>month-to-date maximum demand,<br/>demand alert before a heat lifts the month's bill"]:::core
            EVAL["Evaluator<br/>the only source of numbers:<br/>Rs, kWh/t, tCO2/t, billed demand"]:::core
            SIM["Shop simulator and demo rig<br/>disturbed days: heat time, outages,<br/>furnace trips, line stops;<br/>labelled scripted day for the demo"]:::sim
            VIEWS["Views<br/>owner card, audit and ECM ranking,<br/>pre-DPR, cluster ranges"]:::model
        end
        LIVE["Hosted solver (Modal, scale to zero)<br/>for the public demo"]:::api
        subgraph BACK["Backend"]
            API["FastAPI + SQLModel<br/>SQLite locally, Postgres in production<br/>units, bills, calibrate, plans, re-plan,<br/>taps, savings, audit, pre-DPR, what-if;<br/>each plan carries its kVA per 15 minutes (load_kva)"]:::api
        end
        subgraph WEB["Web (React, Vite, TypeScript; English, Hindi, Marathi;<br/>one design kit in shell/ui.tsx)"]
            SUP["Supervisor<br/>today and tomorrow, something changed,<br/>demand alert, planned load against the limits,<br/>heat log, print,<br/>live meter panel (fault buttons on the demo rig)"]:::web
            OWN["Owner<br/>monthly card from the bill"]:::web
            AUD["Auditor<br/>units, onboarding, workbench (what we found first),<br/>pre-DPR, what-if, cluster view"]:::web
            HOME["Home and the public pages<br/>what the model finds, bill check,<br/>pilot, cluster, guided tour"]:::web
        end
        SHARE["Share link per unit<br/>(no login; sent with a wa.me link)"]:::web
    end

    subgraph EDGE["Edge control: on the shop floor"]
        GW["Gateway<br/>polls Modbus TCP or RTU,<br/>closes 15-min intervals"]:::input
        CSV["Meter CSV upload<br/>(15-min kWh and kVAh rows, when there is no gateway)"]:::input
    end

    subgraph PRODUCTS["Connected products"]
        EM["Energy meter, EM6400NG register map<br/>(simulated in the demo, pymodbus)"]:::sim
        FURN["Induction furnaces and their panels<br/>(started by hand; Galai switches nothing)"]:::plant
    end

    PDF --> BR
    MAN --> BR
    PHOTO --> SIER
    SIER -->|"the same bill record"| BR
    BR --> CAL
    TL --> BE
    BE -. "checks every bill" .-> BR
    ONB --> SHOP
    CAL --> SHOP
    FURN -->|"metered"| EM
    EM -->|"Modbus"| GW
    GW --> CAL
    CSV --> CAL
    GW -. "live meter state" .-> API
    SHOP --> PLAN
    TL --> PLAN
    PLAN --> EVAL
    TL --> EVAL
    SIM -->|"executes the plan"| EVAL
    PLAN -. "re-plan after a fault" .- SIM
    SIM -. "drives the simulated meter" .-> EM
    EVAL --> VIEWS
    EVAL --> API
    VIEWS --> API
    PLAN --> API
    SUP -->|"Plan it live"| LIVE
    LIVE -->|"runs"| PLAN
    API --> SUP
    API --> OWN
    API --> AUD
    API --> HOME
    API --> SHARE
    SHARE --> SUP
    SUP -. "demo faults" .-> SIM
    SUP -. "the supervisor starts each heat" .-> FURN
```

</details>

## Each layer's code has a test

| Layer (Schneider's name) | What Galai has there |
|---|---|
| Connected products | The energy meter. In the demo it is simulated: it serves Schneider's published EM6400NG register list ([v1040, Internet Archive copy](http://web.archive.org/web/20210416082256/https://download.schneider-electric.com/files?p_enDocType=Firmware&p_File_Name=Public_EM6400_PM2xxx+PMC+Register+List_v1040.xls&p_Doc_Ref=PM2100_PM2200_Register_List)) over Modbus TCP, or Modbus RTU on a serial line. A real EM6400NG speaks Modbus RTU over RS485 only, so on a shop floor it would connect through an RS485 link: an EGX300-class gateway to Ethernet, or the gateway's RTU path on a serial port. The furnaces and their panels stay as they are: the supervisor starts every heat and Galai switches nothing. |
| Edge control | The gateway, a process on site: it polls the meter, refuses a meter whose Product ID is not an EM6400NG's, closes 15-minute intervals and sends the live state to the API. Where no gateway is fitted, a meter CSV upload carries the same intervals. |
| Apps, analytics and services | Galai itself. The bill reader, the tariff library and the bill engine; an optional reader for photos and scans of a bill (Superlinked SIE), whose answer is accepted only when the bill engine rebuilds every printed line to the paisa, and which replays recorded calls offline; calibration of the shop from its bills; the MILP planner (daily, weekly, re-plan from now, the demand alert); the evaluator, the only source of numbers; an independent check of every shop-floor rule; the shop simulator; the owner, auditor and cluster views; the API and the web app in English, Hindi and Marathi; and, for the public demo, a hosted solver on Modal that scales to zero and runs the same planner when a visitor presses Plan it live. |

Code, and what checks it, layer by layer:

<details><summary>The code and its tests, layer by layer</summary>

- **Connected products.** Code: `sim/src/galai/rig/meter.py`, `sim/src/galai/rig/registers.py`. Checked by `sim/tests/test_rig.py::test_map_follows_the_list`, `test_meter_over_modbus_tcp`, `test_rtu_over_a_virtual_serial_cable`.
- **Edge control.** Code: `sim/src/galai/rig/gateway.py`, `sim/src/galai/meter.py`. Checked by `test_rig.py::test_gateway_reads_equal_simulator_truth`, `test_gateway_refuses_another_map`, `test_gateway_keeps_every_quarter_hour_at_speed`; `sim/tests/test_meter.py::test_round_trip_and_bills`.
- **Apps, analytics and services.** Code: `sim/src/galai/` (`bill.py`, `tariff.py`, `tariffs/`, `calibrate.py`, `milp.py`, `planning.py`, `evaluate.py`, `rules.py`, `simulator.py`, `views.py`, `api/`), `web/src/`. Checked by [VALIDATION.md](VALIDATION.md) sections 1 to 30.
- **Bill reader for photos and scans.** Code: `sim/src/galai/bill_reader.py`, `sim/src/galai/sie.py`, `sim/src/galai/api/scan_api.py`. Checked by `sim/tests/test_bill_reader.py::test_sie_dec_2025_reads_the_same_bill_as_the_text_layer`, `test_unread_fields_are_flagged_not_guessed`; `sim/tests/test_scan_api.py::test_text_layer_pdf_needs_no_sie_call`.
- **Hosted solver.** Code: `sim/src/galai/live.py`, `deploy/modal_app.py`. Checked by `sim/tests/test_live.py::test_live_plan_is_the_demos_plan_when_proven`, `test_live_replan_of_a_scripted_fault_is_the_demos_replan_when_proven`, `test_rate_limit_per_caller_and_in_total`.

</details>

## Design choices that the tests hold

- **One price for everything.** The planner, the evaluator, the monthly bill and the simulator price energy from the same tariff file, and the solver's objective equals the evaluator's price of its plan ([VALIDATION.md](VALIDATION.md) 2).
- **The solver never reports a number.** Every figure on a screen comes from the evaluator or the bill engine ([VALIDATION.md](VALIDATION.md) 2, 4).
- **Rules checked twice.** `rules.py` checks every plan against the shop floor with code written apart from the solver's rows ([VALIDATION.md](VALIDATION.md) 5, 6).
- **Proven or labelled.** A plan says whether HiGHS proved it optimal and what gap is left; a live solve that runs out of time falls back to a greedy plan that keeps every rule ([VALIDATION.md](VALIDATION.md) 4).
- **Byte-identical data.** The same inputs give the same data files, so a diff shows what a change moved ([VALIDATION.md](VALIDATION.md) 8).
- **Advice, not control.** Galai never switches a furnace. The supervisor sees the plan, the reason for each heat's time and the rupee cost of starting early, and decides.

## What this does not claim

- Galai has not been tested with EcoStruxure Power Monitoring Expert or any other Schneider software (see the top of this page). Its gateway can publish Galai's outputs as a generic Modbus device ([galai_registers.md](galai_registers.md)), which such software could read.
- The photo bill reader (Superlinked SIE) is optional: the tests and the public demo replay recorded calls, and a PDF with a text layer needs no call.
- The other limits (a simulated meter, synthetic units) are stated once, in [METHODOLOGY 14](METHODOLOGY.md#14-what-the-model-cannot-show).

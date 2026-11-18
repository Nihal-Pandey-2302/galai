# Galai architecture

The diagram below is the same as `docs/architecture.mmd` (the source). GitHub renders it directly.

```mermaid
flowchart LR
    classDef input fill:#eef4ff,stroke:#3b6fd8,color:#10233f
    classDef model fill:#effaf1,stroke:#2f8f4e,color:#0f2a18
    classDef core fill:#fff7e6,stroke:#c98a12,color:#3a2700
    classDef api fill:#f4efff,stroke:#7a4fd0,color:#21123f
    classDef web fill:#fdeff3,stroke:#c23f6b,color:#3d0f1f
    classDef sim fill:#f2f2f2,stroke:#777,color:#222,stroke-dasharray: 4 3

    subgraph IN["What the unit already has"]
        PDF["MSEDCL HT bill PDF<br/>(text layer, pdftotext)"]:::input
        MAN["Manual bill entry<br/>(same fields and zone letters as the bill)"]:::input
        ONB["Onboarding wizard<br/>furnaces, shifts, moulding line, tonnage"]:::input
        subgraph METER["Meter path (optional)"]
            EM["Energy meter, EM6400NG register map<br/>(simulated in the demo, pymodbus)"]:::sim
            GW["Gateway<br/>polls Modbus TCP or RTU,<br/>closes 15-min intervals"]:::input
            CSV["Meter CSV upload<br/>(15-min kWh and kVAh rows)"]:::input
        end
    end

    subgraph MODEL["Model (Python, uv)"]
        BR["Bill reader<br/>bill record, reconciled line by line"]:::model
        TL["Tariff library<br/>versioned JSON per DISCOM order,<br/>source and page on every value<br/>MSEDCL, TNERC, GERC, UPPCL, KERC"]:::model
        BE["Bill engine<br/>reproduces a public MSEDCL bill to the paisa"]:::model
        CAL["Calibration<br/>melt kWh/t, casting yield, base load,<br/>usual heat pattern, with confidence"]:::model
        SHOP["Shop model<br/>ShopProfile: furnaces, supplies,<br/>grades, shifts, moulds, contract demand"]:::model
        PLAN["MILP planner (PuLP + HiGHS)<br/>daily, weekly standing, re-plan from now,<br/>month-to-date maximum demand,<br/>demand alert before a heat lifts the month's bill"]:::core
        EVAL["Evaluator<br/>the only source of numbers:<br/>Rs, kWh/t, tCO2/t, billed demand"]:::core
        SIM["Shop simulator and demo rig<br/>disturbed days: heat time, outages,<br/>furnace trips, line stops;<br/>labelled scripted day for the demo"]:::sim
        VIEWS["Views<br/>owner card, audit and ECM ranking,<br/>pre-DPR, cluster ranges"]:::model
    end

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

    PDF --> BR
    MAN --> BR
    BR --> CAL
    TL --> BE
    BE -. "checks every bill" .-> BR
    ONB --> SHOP
    CAL --> SHOP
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
    API --> SUP
    API --> OWN
    API --> AUD
    API --> HOME
    API --> SHARE
    SHARE --> SUP
    SUP -. "demo faults" .-> SIM
```

"""
Parameter sheet for the SME foundry ToD-scheduling simulator.
Every number carries its source. Nothing here is invented; where a value is an
assumption it is labelled ASSUMPTION and is swept in the sensitivity analysis.
"""

SOURCES = {
    "UNIDO_CBE": "UNIDO/BEE Technology Compendium, Coimbatore Foundry Cluster "
                 "(decarbonization.unido.org/.../Technology-Compedium-Coimbatore-Foundry-Cluster_resized.pdf)",
    "SAM_KOL":   "SAMEEEKSHA Cluster Profile Report, Kolhapur (Foundry) Cluster "
                 "(sameeeksha.org/brouchres/Cluster-Profile-Report-Kolhapur-(Foundry)-Cluster.pdf)",
    "MERC_PN":   "MERC Press Note, MSEDCL MYT Order FY2025-26 to FY2029-30, 28 Mar 2025 "
                 "(merc.gov.in/wp-content/uploads/2025/03/Press-Note_MSEDCL-MYT-Order_English.pdf)",
    "MERC_75":   "MERC Order Case 75 of 2025 (post-remand, Mar 2026) as summarised by PWRNXT "
                 "(pwrnxt.in/blog/merc-myt-order-maharashtra-ci-regulatory-insight.html)",
    "TNERC":     "TNERC tariff effective 1 Jul 2025 as summarised by PWRNXT "
                 "(pwrnxt.in/blog/tamil-nadu-ci-tariff-decoded)",
    "CEA_V22":   "CEA (CE&ET Division), CO2 Baseline Database for the Indian Power Sector, User Guide v22.0 (Aug 2026), FY2025-26 factors, Table S p.6 (cea.nic.in/api/cdm-report-version/view-pdf/en/82)",
    "EMBER_26":  "Ember, India hourly fossil generation H1-2026, via Down To Earth 12 Aug 2026",
    "MERC_OLD":  "MSEDCL ToD structure FY2020-25 (pre-April-2025 regime), MERC MYT Order Case 322 of 2019",
}

# ---------------------------------------------------------------- Foundry archetype
# A medium Kolhapur/Coimbatore grey-iron foundry, induction melting.
FOUNDRY = {
    "good_castings_tpa": 2880,        # ASSUMPTION: ~9.6 t/day, inside SAMEEEKSHA 'medium' band 1,001-10,000 t/y [SAM_KOL]
    "operating_days":    300,         # ASSUMPTION: 25 d/month, swept 250-330
    "sec_total_kwh_t":   1100,        # kWh per tonne good castings, mid of 1,000-1,200 [SAM_KOL p.19; UNIDO_CBE]
    "sec_melt_kwh_t":    650,         # kWh/t good castings for melting, mid of 600-700 [SAM_KOL p.19]; UNIDO_CBE reads 70-80% share -> swept to 770
    "furnace_kw":        1000,        # 1-tonne induction furnace ~1 MW; UNIDO range 100 kW(150 kg) to 2 MW(5 t) [UNIDO_CBE]
    "furnace_t_per_heat":1.0,
    "n_furnaces":        2,           # ASSUMPTION: two 1-t furnaces, one running at a time under contract demand
    "heat_kwh":          650,         # kWh per 1-t heat of molten metal at 0.65 kWh/kg [UNIDO_CBE: thyristor 0.66, IGBT 0.60]
    "heat_power_slots":  3,           # 45 min of power draw per heat (650 kWh / 1000 kW = 39 min + ramp) ASSUMPTION
    "heat_cycle_slots":  4,           # +15 min tap / recharge; furnace occupied 60 min per heat ASSUMPTION
    "casting_yield":     1.0,         # heats/day derived directly from melting SEC: heats = sec_melt * good_t / heat_kwh (returns are inside the SEC figure)
    "contract_demand_kva": 1500,      # ASSUMPTION: one furnace (~870 kW avg / 0.85 PF ~ 1,020 kVA) + shift base load (~330 kVA); two furnaces cannot draw together
    "pf_baseline":       0.95,        # ASSUMPTION: HT units already run APFC >=0.95 (MERC penalises <0.9); swept to 0.85 for units without APFC
    "billing":           "kVAh",      # MSEDCL HT is billed on kVAh [MERC_PN]; TNERC on kWh with PF penalty
    "moulding_shift":    ("07:00", "23:00"),   # ASSUMPTION: two moulding/pouring shifts
    "mould_buffer_h":    6,           # ASSUMPTION: green-sand moulds can wait up to 6 h before pouring
    "mould_cap_factor":  1.2,         # ASSUMPTION: moulding line can run 20% above the uniform rate; 1.6 requires extra crew (costed)
    "cold_start_kwh":    50,          # ASSUMPTION: lining re-heat energy for a furnace restarted after >=2 h idle (~8% of a 650 kWh heat)
    "extra_crew_lakh_yr":4.5,         # ASSUMPTION: one extra moulder/helper if mould_cap_factor > 1.3 (reviewer estimate Rs 4-5 lakh/yr)
    "shift_change_lakh_yr": 1.0,      # ASSUMPTION: allowance/transport cost for moving a shift by 1 h
    "duty_fac_pct":      0.0,         # electricity duty + FAC not modelled in base; swept +10%
}

# ---------------------------------------------------------------- Tariffs
# MSEDCL (Kolhapur) HT-I industrial, FY2025-26. Two published readings of the
# energy charge exist; both are swept. ToD bands are consistent across sources.
MSEDCL_2025 = {
    "name": "MSEDCL HT-I FY2025-26 (new ToD, from Apr 2025)",
    "energy_charge_rs_kwh": 7.48,     # Rs per kVAh billed [MERC_PN]; 8.68 Rs/kVAh reading [MERC_75] swept
    "energy_charge_alt":    8.68,
    "wheeling_rs_kwh":      0.74,     # [MERC_75]
    "demand_charge_rs_kva_month": 555, # [MERC_PN]; alt 600 [MERC_75]
    # ToD as fraction of energy charge, by band; (start_h, end_h, Apr-Sep, Oct-Mar)
    "tod_bands": [
        (0,  6,  -0.10, -0.10),       # off-peak midnight-6am: -10% [MERC_PN]  (PWRNXT reads 0%; swept)
        (6,  9,   0.00,  0.00),       # morning: 0%
        (9,  17, -0.15, -0.25),       # solar hours: -15% Apr-Sep, -25% Oct-Mar (FY26-27); -20/-30 from FY28 [MERC_PN]
        (17, 24, +0.25, +0.25),       # evening peak: +25% industrial/commercial [MERC_PN]; +20% other
    ],
    "season_split": 0.5,              # half the year in each seasonal band
}

MSEDCL_OLD = {
    "name": "MSEDCL HT-I pre-Apr-2025 (legacy ToD)",
    "energy_charge_rs_kwh": 7.48,     # hold energy charge constant to isolate the ToD effect
    "wheeling_rs_kwh":      0.74,
    "demand_charge_rs_kva_month": 555,
    # legacy structure: Rs/kWh adders [MERC_OLD]: 22-06 -1.50; 06-09 & 12-18 0; 09-12 +0.80; 18-22 +1.10
    "tod_rs_kwh": [
        (0,  6,  -1.50),
        (6,  9,   0.00),
        (9,  12, +0.80),
        (12, 18,  0.00),
        (18, 22, +1.10),
        (22, 24, -1.50),
    ],
}

TNERC_2025 = {
    "name": "TANGEDCO HT-I FY2025-26 (from 1 Jul 2025)",
    "energy_charge_rs_kwh": 7.50,     # [TNERC]
    "wheeling_rs_kwh":      0.00,     # bundled
    "demand_charge_rs_kva_month": 608, # [TNERC]
    "tod_bands": [
        (0,  5,  -0.05, -0.05),       # night 22:00-05:00: -5% [TNERC]
        (5,  6,   0.00,  0.00),
        (6,  10, +0.25, +0.25),       # morning peak 06-10: +25% [TNERC]
        (10, 18,  0.00,  0.00),       # normal
        (18, 22, +0.25, +0.25),       # evening peak 18-22: +25% [TNERC]
        (22, 24, -0.05, -0.05),
    ],
    "season_split": 0.5,
}

# ---------------------------------------------------------------- Emissions
CEA = {
    "weighted_avg_tco2_mwh": 0.675,   # FY2025-26 [CEA_V22]
    "operating_margin":      0.963,   # simple OM [CEA_V22]
}
# Stylised hourly grid carbon-intensity SHAPE. Anchors from Ember H1-2026 hourly
# fossil generation: 125 GW at 13:00 (low), 174 GW at 19:00 (peak), 168 GW avg 17:00-07:00
# [EMBER_26]. Demand shape is an ASSUMPTION (all-India H1-2026 average-day profile).
# The curve is rescaled so its demand-weighted mean equals the CEA annual average,
# so the *level* is CEA's and only the *shape* is Ember's. Flat-CI is also reported.
HOURLY_ANCHORS = {
    # hour: (demand_GW, fossil_GW)
    0:  (195, 172), 2: (185, 168), 4: (178, 165), 6: (190, 165), 8: (210, 158),
    10: (225, 138), 12: (230, 127), 13: (232, 125), 14: (232, 128), 16: (228, 145),
    18: (235, 168), 19: (238, 174), 20: (236, 173), 22: (215, 172), 24: (195, 172),
}

# ---------------------------------------------------------------- ECM package (UNIDO_CBE technology table)
# Applied in the "scheduler + ECM" scenario. Each: (name, capex_lakh_mid, effect)
ECM = [
    ("Thyristor -> IGBT induction furnace",  16.5, {"melt_sec_factor": 0.60/0.66}),   # 0.66 -> 0.60 kWh/kg [UNIDO_CBE]
    ("Furnace lid mechanism",                 3.25, {"melt_sec_factor": 0.97}),        # ASSUMPTION 3% radiation-loss saving; UNIDO payback <1 yr
    ("VFD screw compressor + air network",    9.0,  {"base_factor": 0.90}),           # ASSUMPTION 10% of base load; UNIDO payback <1-1.5 yr
]

# Cluster scale-up
CLUSTERS = {
    "Kolhapur-Sangli": {"units": 300, "tpa": 600_000, "gwh": 1185, "bill_cr": 870, "src": "SAM_KOL"},
    "Coimbatore":      {"units": 600, "tpa": 600_000, "gwh": None, "bill_cr": None, "src": "UNIDO_CBE"},
}

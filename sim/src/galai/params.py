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
    "CEA_V21":   "CEA CO2 Baseline Database v21.0 (Nov 2025), FY2024-25 factors",
    "EMBER_26":  "Ember, India hourly fossil generation H1-2026, via Down To Earth 12 Aug 2026",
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
    "moulding_shift":    ("07:00", "23:00"),   # ASSUMPTION: two moulding/pouring shifts
    "mould_buffer_h":    6,           # ASSUMPTION: green-sand moulds can wait up to 6 h before pouring
    "mould_cap_factor":  1.2,         # ASSUMPTION: moulding line can run 20% above the uniform rate; 1.6 requires extra crew (costed)
    "cold_start_kwh":    50,          # ASSUMPTION: lining re-heat energy for a furnace restarted after >=2 h idle (~8% of a 650 kWh heat)
    "extra_crew_lakh_yr":4.5,         # ASSUMPTION: one extra moulder/helper if mould_cap_factor > 1.3 (reviewer estimate Rs 4-5 lakh/yr)
    "shift_change_lakh_yr": 1.0,      # ASSUMPTION: allowance/transport cost for moving a shift by 1 h
}

# ---------------------------------------------------------------- Tariffs
# Tariffs live in the library (src/galai/tariffs/<discom>/<category>/<date>.json),
# each value with its source; see tariff.py.

# ---------------------------------------------------------------- Emissions
CEA = {
    "weighted_avg_tco2_mwh": 0.710,   # FY2024-25 [CEA_V21]
    "operating_margin":      0.961,   # thermal-only [CEA_V21]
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

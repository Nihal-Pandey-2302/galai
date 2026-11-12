"""
Parameter sheet for the SME foundry ToD-scheduling simulator.
Every number carries its source. Nothing here is invented; where a value is an
assumption it is labelled ASSUMPTION and is swept in the sensitivity analysis.
"""

import math

SOURCES = {
    "UNIDO_CBE": "UNIDO/BEE/DESL, Technology Compendium for EE & RE Technologies in Coimbatore Foundry Cluster, Sept 2020 "
                 "(web.archive.org/web/20241014091600/https://www.industrialenergyaccelerator.org/wp-content/uploads/"
                 "Technology-Compedium-Coimbatore-Foundry-Cluster_resized.pdf)",
    "SAM_KOL":   "SAMEEEKSHA Cluster Profile Report, Kolhapur (Foundry) Cluster, data c. 2012 "
                 "(sameeeksha.org/brouchres/Cluster-Profile-Report-Kolhapur-(Foundry)-Cluster.pdf)",
    "SAM_K":     "SAMEEEKSHA unit case studies, Kolhapur foundries K1-K10, 2012-14 (sameeeksha.org/pdf/CS_Foundry_Kolhapur-K5.pdf; K1, K3, K8, K10 same path)",
    "BEE_MAP":   "BEE / PwC, Foundry Sector Energy Mapping, National Report, Oct 2021 (archived copy of 26 May 2025: https://web.archive.org/web/20250526215017/http://beeindia.gov.in/sites/default/files/Foundry_Sector_Energy_Mapping_Report.pdf; the original beeindia.gov.in address is offline as of Nov 2026; pages cited are the PDF's)",
    "TERI14":    "E. Nand Gopal (TERI), Energy Conservation in Induction Furnace, 11 Aug 2014 (63 Kolhapur, 15 Belgaum units)",
    "IFC13":     "G. Cooper (Inductotherm), Technology Improving Your Meltshop Performance, 61st Indian Foundry Congress, 2013 (foundryinfo-india.org/images/pdf/3B1.pdf)",
    "MPER25":    "Pandit, Padmakumar, Deshpande, Time-Dependent Green Sand Moulding Parameters, Mgmt & Prod. Eng. Review 16(4), Dec 2025",
    "CEA_V22":   "CEA (CE&ET Division), CO2 Baseline Database for the Indian Power Sector, User Guide v22.0 (Aug 2026), FY2025-26 factors, Table S p.6 (cea.nic.in/api/cdm-report-version/view-pdf/en/82)",
    "EMBER_26":  "Ember, India hourly fossil generation H1-2026, via Down To Earth 12 Aug 2026",
    "MERC_M":    "MERC Case 217 of 2024, MSEDCL MYT order FY2025-26 to FY2029-30, 28 Mar 2025 (https://www.mahadiscom.in/consumer/wp-content/uploads/2025/08/MSEDCL-MYT-Order_Case_no_217-of-2024.pdf); page numbers are printed numbers, equal to PDF pages in this copy",
    "MERC_F":    "MERC Case 75 of 2025, post-remand tariff order for MSEDCL, 25 Mar 2026 (https://www.mahadiscom.in/wp-content/uploads/2026/07/Tariff-Order_Case-No.-75-of-2025-dated-25th-March-2026.pdf)",
    "MERC_DFR":  "MERC (Demand Flexibility and Demand Side Management) Regulations, 2024, Maharashtra Gazette 19 Nov 2024 (https://merc.gov.in/wp-content/uploads/2024/11/DSM-Regulations-English-and-Marathi.pdf)",
    "MSLDC_AR":  "MSLDC, Annual Operations and Performance Report 2025 (CY2025), Jan 2026 (https://mahasldc.in/assets/public-ui/files/Annual_Operations_and_Performance_Report_%E2%80%93_2025.pdf); PDF pages, printed = PDF - 1",
}

# ---------------------------------------------------------------- Foundry archetypes
# Sourced sheets; profile.archetype() turns one into a ShopProfile, and nothing
# else reads them. Both use the same keys.
#
# ARCHETYPE is the Kolhapur medium unit after the 2026-11-09 research pass
# (docs/PRODUCT.md 7.1). ARCHETYPE_V1 is the deck's original unit, frozen as a
# regression fixture: run with ECM_V1 it reproduces the v1/row-1 numbers exactly.
ARCHETYPE = {
    "name":                  "Kolhapur medium unit, 2 x 1 t on a shared supply (synthetic archetype)",
    "good_castings_tpa":     2880,        # ASSUMPTION: 240 t/month, inside SAMEEEKSHA 'medium' 1,001-10,000 t/y [SAM_KOL p.5]; top of the typical 50-200 t/month [SAM_KOL p.7]
    "operating_days":        300,         # ASSUMPTION (NOT FOUND): 25 d/month, swept 250
    "casting_yield":         0.65,        # good castings per tonne melted: K5 ~3,040 t liquid for 1,976 t castings [SAM_K K5 p.2]; swept 0.55-0.75
    "melt_kwh_per_t_liquid": 600,         # 580-800 kWh/t liquid metal [BEE_MAP p.36]; induction SEC 580-850 kWh/t [BEE_MAP p.92]; "600-700 kWh per ton of molten metal" [UNIDO_CBE p.19-20]; K5 550 [SAM_K]; swept 550-700
    "base_kwh_per_good_t":   230,         # DERIVED: keeps total SEC at ~1,150 inside 1,000-1,200 kWh/t good [SAM_KOL p.19; UNIDO_CBE p.19-20] with melting ~80% [SAM_KOL p.18; BEE_MAP p.36]
    "n_furnaces":            2,           # ASSUMPTION: two 1 t crucibles, kept from v1
    "furnace_t":             1.0,
    "furnace_kw_per_t":      700,         # 0.7 MW/t; audited ~0.4 MW/t [BEE_MAP p.92], Kolhapur 0.67-1.17 MW/t [SAM_K K1, K3]; swept 400-1,000
    "furnace_type":          "thyristor", # most cluster furnaces; IGBT is the retrofit [UNIDO_CBE p.17, p.33; BEE_MAP p.93]
    "supply":                "shared",    # one supply feeding both crucibles, total kW capped (K5: 1,250 kW to three crucibles "at the same time") [SAM_K K5; IFC13 p.9]
    "supply_kw":             1400,        # DERIVED: both crucibles at full power. K5's ratio (1,250 kW per 1,976 t/yr) gives ~1,820 kW for this tonnage, so 1,400 is not oversized
    "draw_shape":            "rated",     # the furnace draws its rated kW; the last 15-min slot carries the remainder
    "tap_recharge_min":      15,          # charging, slag, spectro and tap after the draw; cycle 50-70 min [BEE_MAP p.92], here 51 min draw + 15 = 66 -> 75 min in slots
    "contract_demand_kva":   None,        # DERIVED: (melt supply kW + base kW) / PF, rounded up to 50 kVA: (1,400 + 138) / 0.95 -> 1,650; no survey of CD vs rating found
    "pf_baseline":           0.95,        # ASSUMPTION: HT units run APFC >= 0.95; 12-pulse case 0.955 [BEE_MAP p.107]; swept to 0.85
    "moulding_shift":        ("07:00", "23:00"),   # ASSUMPTION (NOT FOUND): two moulding and pouring shifts
    "mould_buffer_h":        1,           # ASSUMPTION: green sand dries within 30 min, authors recommend 10 min [MPER25 p.5-6]; swept 0.25-3 h
    "mould_cap_factor":      1.2,         # ASSUMPTION (NOT FOUND): hand moulding [SAM_K] can run 20% above its uniform pace
    "mould_max_waiting_t":   1.5,         # ASSUMPTION (NOT FOUND): floor space for about 1.5 heats of finished moulds
    "cold_start_kwh":        0,
    "cold_start_frac":       0.20,        # cold-start cycle up to 120% of normal [TERI14]: +20% energy and draw time on that heat
    "cold_gap_h":            2,           # ASSUMPTION (NOT FOUND): idle time after which a restart is cold
    "holding_frac":          0.045,       # ASSUMPTION: holding power 3-6% of rating, scaled from ~14 kW/t at 17.5 t [IFC13 p.8]
    "max_hold_min":          30,          # ASSUMPTION (NOT FOUND): metal waits at most 30-45 min
    "grades":                (("Grey iron", 1.0, 1.0, True),),   # (name, share of melt, kWh factor, can hold)
    "extra_crew_lakh_yr":    4.5,         # ASSUMPTION: one extra moulder/helper if mould_cap_factor > 1.3
    "shift_change_lakh_yr":  1.0,         # ASSUMPTION: allowance/transport cost for moving a shift by 1 h
}

# SG (ductile) iron: median 727 vs 656 kWh/t for grey [BEE_MAP p.132 Table 37]; poured
# right after magnesium treatment, so it cannot wait in the furnace.
SG_IRON = ("SG iron", 727 / 656, False)

ARCHETYPE_V1 = {
    "name":                  "v1 deck archetype, 2 x 1 t, one furnace draws at a time (regression fixture)",
    "good_castings_tpa":     2880,
    "operating_days":        300,
    "casting_yield":         1.0,         # v1: returns inside the 650 kWh/t good melt SEC
    "melt_kwh_per_t_liquid": 650,
    "base_kwh_per_good_t":   450,         # v1: SEC total 1,100 - melt 650
    "n_furnaces":            2,
    "furnace_t":             1.0,
    "furnace_kw_per_t":      1000,
    "furnace_type":          "thyristor",
    "supply":                "changeover",
    "supply_kw":             None,
    "draw_shape":            "uniform",   # v1: 650 kWh spread evenly over 45 min
    "tap_recharge_min":      15,
    "contract_demand_kva":   1500,
    "pf_baseline":           0.95,
    "moulding_shift":        ("07:00", "23:00"),
    "mould_buffer_h":        6,
    "mould_cap_factor":      1.2,
    "mould_max_waiting_t":   None,
    "cold_start_kwh":        50,          # v1: flat lining re-heat, billed but not metered as demand
    "cold_start_frac":       0.0,
    "cold_gap_h":            2,
    "holding_frac":          0.0,
    "max_hold_min":          0,
    "grades":                (("Grey iron", 1.0, 1.0, True),),
    "extra_crew_lakh_yr":    4.5,
    "shift_change_lakh_yr":  1.0,
}

# Furnace energy relative to a thyristor furnace without a lid.
FURNACE_KWH_FACTOR = {
    "thyristor": 1.0,
    "igbt":      0.60 / 0.66,         # 0.66 -> 0.60 kWh/kg [UNIDO_CBE p.33 Table 12]; "5-15% more efficient" [BEE_MAP p.93]
}
LID_KWH_FACTOR = 0.97                 # 3% saving; radiation losses 5-10% [BEE_MAP p.108], lid 20-30 kWh/t [TERI14]

# Holding power. A lidded furnace holds at ARCHETYPE "holding_frac" of its rating. A furnace without a lid
# also radiates from the open bath while metal waits (BEE_MAP p.108: lid and ladle radiation losses 5-10%,
# "depending upon ... time for which metal is stored"). DERIVED: sigma x emissivity x T^4 x bath area.
#   emissivity 0.4 (ASSUMPTION, swept 0.3-0.5): molten iron 0.35 at 1,810-1,860 K (Ratanapupech and
#     Bautista, High Temperature Science 14(4), 1981, as tabulated by IFRF, "emissivity of metals as a
#     function of temperature"); a slag-covered grey-iron bath reads higher
#   bath 1,450 C (ASSUMPTION: grey iron held near its tapping temperature)
#   bath 0.6 m across for a 1 t crucible, area scaled as capacity^(2/3) (ASSUMPTION; a 1 t crucible's bore:
#     NOT FOUND; 1.5 t furnaces list coil bores of 700-730 mm, SECONDARY, vendor catalogue)
# 1 t: 56.5 kW. Cross-check: a 15 t furnace's loss rises from about 275 kW to about 600 kW with the lid open
# (OTTO JUNKER, "Saving energy when melting metals in induction furnaces", Foundry-Planet, 10 Jul 2024),
# +325 kW, i.e. +53 kW at 1 t on the same area scaling.
# Contract-demand headroom: plans, re-plans and the live guard keep the load below CD x (1 - h), as an
# MD controller's set point sits below the contract demand. h = 2.6% (ASSUMPTION, swept 0-4%): the billed PF
# two standard deviations low, 0.93 against the planned 0.95 (2.1%; the spread is simulator.year's own,
# N(PF, 0.01), ASSUMPTION), plus a class 0.5S meter (0.5%; IEC 62053-22; the EM6400NG's active-energy class
# in Schneider's EM6400NG user manual, feature summary). The usual day keeps no headroom: it runs as shops do.
CD_HEADROOM_PCT = 2.6
CD_HEADROOM_BASIS = {           # the parts of CD_HEADROOM_PCT, as the auditor's card states them
    "pf_planned": 0.95, "pf_billed_low": 0.93, "pf_part_pct": 2.1,      # 1 - 0.93/0.95 = 2.1%
    "meter_class": "0.5S", "meter_part_pct": 0.5,
    "source": "the billed PF two standard deviations below the planned 0.95 (simulator.year's spread, N(PF, 0.01), "
              "ASSUMPTION); class 0.5S meter, IEC 62053-22 (EM6400NG user manual, feature summary)",
}

OPEN_BATH = {"emissivity": 0.4, "bath_c": 1450.0, "diameter_m_1t": 0.6}
STEFAN_BOLTZMANN = 5.670e-8           # W/m2K4


def open_bath_kw(capacity_t: float, emissivity: float | None = None) -> float:
    """kW radiated by an open bath of molten iron (see OPEN_BATH)."""
    eps = OPEN_BATH["emissivity"] if emissivity is None else emissivity
    area = math.pi * (OPEN_BATH["diameter_m_1t"] / 2) ** 2 * capacity_t ** (2 / 3)
    return STEFAN_BOLTZMANN * eps * (OPEN_BATH["bath_c"] + 273.15) ** 4 * area / 1e3

# ---------------------------------------------------------------- Emissions
# Indian grid, adjusted for cross-border transfers, including RES and captive injection [CEA_V22].
# Older value: v21.0 (Nov 2025), FY2024-25: weighted average 0.710, operating margin 0.961.
CEA = {
    "weighted_avg_tco2_mwh": 0.675,   # FY2025-26 [CEA_V22]
    "operating_margin":      0.963,   # simple OM [CEA_V22]
    "version": "22.0", "year": "FY2025-26", "source": "CEA_V22",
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

# ---------------------------------------------------------------- ECM package
# Applied in the "scheduler + ECM" scenario as a change to the ShopProfile.
# Capex is flat (lakh) or per kW of melting supply (lakh_per_kw).
ECM = [
    {"name": "Thyristor -> IGBT induction furnace", "lakh_per_kw": 0.075, "effect": {"furnace_type": "igbt"}},
    # Rs 7-8 lakh per 100 kW: K1 175 kW Rs 12.7 L, K3 100 kW Rs 10.5 L, K5 1,250 kW Rs 99.6 L [SAM_K];
    # UNIDO case 750 kg furnace Rs 25 L [UNIDO_CBE p.33]; cluster range Rs 8-25 L [UNIDO_CBE p.17]
    {"name": "Furnace lid mechanism", "lakh": 3.25, "effect": {"furnace_lid": True}},
    # Rs 2.5-4 L, payback < 1 yr [UNIDO_CBE p.17]
    {"name": "VFD screw compressor + air network", "lakh": 8.5, "effect": {"base_factor": 0.935}},
    # K10: Rs 8.5 L, 108,930 kWh/yr, ~5-8% of non-melt load [SAM_K K10 p.2]; Rs 3-15 L [UNIDO_CBE p.17]
]

# The v1 package, kept for the regression fixture (midpoints of UNIDO_CBE p.17 ranges, VFD 10% of base).
ECM_V1 = [
    {"name": "Thyristor -> IGBT induction furnace", "lakh": 16.5, "effect": {"furnace_type": "igbt"}},
    {"name": "Furnace lid mechanism", "lakh": 3.25, "effect": {"furnace_lid": True}},
    {"name": "VFD screw compressor + air network", "lakh": 9.0, "effect": {"base_factor": 0.90}},
]

# Cluster scale-up
CLUSTERS = {
    "Kolhapur-Sangli": {"units": 300, "tpa": 600_000, "gwh": 1185, "bill_cr": 870, "src": "SAM_KOL"},
    "Coimbatore":      {"units": 600, "tpa": 600_000, "gwh": None, "bill_cr": None, "src": "UNIDO_CBE"},
}

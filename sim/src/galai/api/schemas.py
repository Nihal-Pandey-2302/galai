"""The API contract: request and response bodies (docs/PRODUCT.md 8).

Every number in a response comes from the model's evaluator or the bill
engine (tariff.bill), never from a solver objective. Synthetic records carry
`synthetic: true`. Times are "HH:MM" clock times; slots are 15-minute slots
on the plan's timeline (from midnight before the first shift, past 96 after
the next midnight). Money is Rs, energy kWh, demand kVA, mass tonnes.

Large model outputs (a plan, a calibration, a savings check) are typed for
the fields the web reads and pass every other field through unchanged
(`extra = "allow"`), so the web can show more without a contract change.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["owner", "auditor"]


class Open(BaseModel):
    """A model output: typed fields below, every other field passed through."""
    model_config = ConfigDict(extra="allow")


# ---------------------------------------------------------------- auth
class LoginIn(BaseModel):
    username: str = Field(description="Login name, e.g. 'auditor@demo'")
    password: str


class UserOut(BaseModel):
    id: int
    username: str
    name: str
    role: Role = Field(description="'owner' sees own units; 'auditor' sees a portfolio and advanced settings")
    synthetic: bool = Field(description="A demo account")


class LoginOut(BaseModel):
    token: str = Field(description="Send as 'Authorization: Bearer <token>'")
    user: UserOut


# ---------------------------------------------------------------- tariffs
class TariffSummary(BaseModel):
    id: str = Field(description="Library id, e.g. 'msedcl/ht-ia/2026-04-01'")
    name: str
    discom: str
    state: str
    effective_from: str
    billing_unit: Literal["kVAh", "kWh"]


class TariffBand(BaseModel):
    start_h: float
    end_h: float
    frac: float = Field(description="Year-weighted ToD adder as a fraction of the energy charge (-0.25 = 25% rebate)")


class TariffOut(Open):
    id: str
    name: str
    billing_unit: Literal["kVAh", "kWh"]
    energy_charge: float = Field(description="Rs per billed unit")
    bands: list[TariffBand] = Field(description="Year-weighted ToD bands for the timeline background")
    provenance: dict[str, Any] = Field(description="Source document and page for every value")


# ---------------------------------------------------------------- units
class UnitSummary(BaseModel):
    """One row of the auditor's portfolio."""
    id: int
    name: str
    cluster: str
    tariff_id: str
    synthetic: bool
    owner_id: int | None
    auditor_id: int | None
    planning_mode: Literal["daily", "weekly"]
    furnaces: str = Field(description="Short description, e.g. '2 x 1 t, 700 kW each'")
    good_t_month: float = Field(description="Good castings per month")
    rs_t: float | None = Field(description="Energy cost per good tonne on the usual day (model), Rs/t")
    kwh_t: float | None = Field(description="kWh per good tonne on the usual day (model)")
    melt_utilisation_pct: float | None = Field(
        description="Daily melt kWh / (melt kW x shift hours): the share of melt capacity the tonnage needs")
    calibration_confidence: Literal["high", "medium", "low"] | None = Field(
        description="None until the unit is calibrated from bills")
    bills: int = Field(description="Bills stored for the unit")
    status: str = Field(description="'needs bills' | 'calibrated' | 'planning'")
    fleet_key: str | None = Field(None, description="The synthetic fleet unit it was seeded from (keys of /fleet "
                                                    "and /pilot); null for a real unit")


class OnboardIn(BaseModel):
    """The onboarding wizard's answers (spec 3.1); fleet.onboard's form. Anything
    left out or "unknown" takes the archetype default and is recorded as such."""
    unit: dict[str, Any] = Field(description="{name, cluster, tariff_id}")
    furnaces: dict[str, Any] | list[dict[str, Any]] = Field(
        description="{count, capacity_t, rated_kw, type, has_lid} or a list of furnaces {id, capacity_t, rated_kw, "
                    "type, has_lid, supply}")
    supplies: list[dict[str, Any]] | None = Field(None, description="[{id, kind: shared|changeover, kw}]")
    shop_floor: dict[str, Any] | None = Field(
        None, description="{shifts: [['07:00','23:00']], mould_buffer_h, mould_cap_factor, mould_rate_t_h, "
                          "mould_max_waiting_heats, grades: [{name, share}]}")
    output: dict[str, Any] = Field(description="{good_t_month, operating_days}")
    bill: dict[str, Any] | None = Field(None, description="{pf, contract_demand_kva} from a bill, if known")
    priors: dict[str, Any] | None = Field(None, description="{melt_kwh_per_t_liquid, casting_yield, ...}")
    planning_mode: Literal["daily", "weekly"] = "daily"
    owner_id: int | None = Field(None, description="Owner account; default: the caller if an owner")


class UnitOut(UnitSummary):
    profile: dict[str, Any] = Field(description="ShopProfile JSON (sim/src/galai/profile.py)")
    provenance: dict[str, str] = Field(description="Where each profile value came from: owner, a source, or default")
    share_token: str | None = Field(description="Supervisor link token: /share/<token>")


class ProfileIn(BaseModel):
    profile: dict[str, Any] = Field(description="A full ShopProfile JSON; validated before it is stored")


class MonthStateIn(BaseModel):
    md_so_far_kva: float = Field(description="Highest demand recorded this month so far, by the tariff's billing rule")
    source: str = Field("manual", description="'manual' | 'bill' | 'meter' | 'taps'")


class MonthStateOut(MonthStateIn):
    unit_id: int
    month: str = Field(description="YYYY-MM")


# ---------------------------------------------------------------- bills
class BillOut(BaseModel):
    id: int
    unit_id: int
    month: str = Field(description="YYYY-MM")
    source: Literal["pdf", "manual", "synthetic", "sie"]
    synthetic: bool
    record: dict[str, Any] = Field(
        description="The Bill record (spec 4): kwh, kvah, zone_units {A..D}, zone_md_kva, billing_demand_kva, "
                    "contract_demand_kva, pf, rates, charges, tonnage, operating_days, source, warnings, missing")
    missing: list[str] = Field(description="Fields the form must still ask for (e.g. 'tonnage', 'zone_md_kva.A')")
    warnings: list[str] = Field(description="What the reader inferred or could not read")
    reconcile: dict[str, Any] | None = Field(
        description="Each printed line against tariff.bill() on the parsed figures: {ok, lines: {line: {printed, "
                    "model, diff}}}. None if the bill has no printed charges")


class BillIn(BaseModel):
    """Manual entry: the same record the PDF reader makes (bill.bill_record)."""
    month: str = Field(description="YYYY-MM")
    kwh: float
    zone_units: dict[str, float] = Field(description="Billed units per ToD zone, in the tariff's billing unit")
    billing_demand_kva: float
    contract_demand_kva: float
    kvah: float | None = None
    tariff_id: str | None = Field(None, description="Default: the unit's tariff")
    zone_md_kva: dict[str, float | None] | None = None
    tonnage: float | None = Field(None, description="Good castings in the month, t")
    operating_days: float | None = None
    rates: dict[str, float] | None = None
    charges: dict[str, float] | None = None


class BillPatch(BaseModel):
    """Fill what the reader could not: tonnage, operating days, unread zone MD, unread zone units. Zone units
    change the bill, so the bill is rebuilt line by line again (a bill read by SIE is verified only when every
    printed line then matches to the paisa)."""
    tonnage: float | None = None
    operating_days: float | None = None
    zone_md_kva: dict[str, float | None] | None = None
    zone_units: dict[str, float] | None = Field(default=None, description="Units per ToD zone as printed, "
                                                "typed by the owner when the reader could not read them")


class MeterOut(BaseModel):
    id: int
    unit_id: int
    start: str = Field(description="Start of the first 15-min interval")
    slots: int
    has_kvah: bool
    warnings: list[str]
    months: list[dict[str, Any]] = Field(
        description="Per calendar month in the series: {month, md_counted_kva}: the highest kVA in the zones the "
                    "tariff counts, which every plan of that month takes as md_so_far_kva")
    bills: list[dict[str, Any]] = Field(description="Bill records for whole calendar months (not stored)")


# ---------------------------------------------------------------- calibration
class Range(BaseModel):
    value: float | None
    low: float | None
    high: float | None


class CalibrateIn(BaseModel):
    bill_ids: list[int] | None = Field(None, description="Default: every bill of the unit with tonnage")
    yield_known: bool = Field(False, description="The owner knows the casting yield (bounds melt kWh/t directly)")
    tonnage_tolerance: float = Field(0.05, description="How far reported tonnage may be from what the melting made")


class CalibrationOut(Open):
    id: int
    unit_id: int
    bills: list[str] = Field(description="Months used")
    confidence: Literal["high", "medium", "low"]
    reasons: list[str] = Field(description="Why the confidence is what it is, in plain words")
    fitted: dict[str, Range] = Field(
        description="melt_kwh_per_good_t, furnace_kwh_per_good_t, base_kw, off_shift_kw, overtime_kwh_day, "
                    "base_kwh_per_good_t, melt_kwh_per_t_liquid, casting_yield: each {value, low, high}")
    pattern: dict[str, Range] = Field(description="Melt share per ToD zone today (the baseline pattern), 0-1")
    residual_pct: float
    checks: list[dict[str, Any]] = Field(description="Zone MD against the fit: {code, ok, month, zone, detail}")
    seconds: float


# ---------------------------------------------------------------- plans
class PlanIn(BaseModel):
    date: str | None = Field(None, description="YYYY-MM-DD; picks the ToD season. Default: tomorrow")
    inputs: dict[str, Any] = Field(
        default_factory=dict,
        description="planning.plan_day inputs: heats (15 | {min, target} | per grade), furnaces ['A'], shifts, "
                    "shortfall_rs_per_heat, objective ('cost'|'co2'), changes [...]")
    md_so_far_kva: float | None = Field(
        None, description="This month's highest demand so far; default: the unit's stored month state")


class HeatWhy(Open):
    ok: bool = Field(description="False: the move breaks a rule (see rule)")
    rule: str | None = Field(None, description="past | outside_shift | hold | furnace_busy | furnace_down | "
                                               "power_cut | supply | contract_demand | moulds")
    rs: float | None = Field(None, description="Change in the day's Rs if moved (+ costs more)")


class HeatRow(Open):
    id: str
    furnace: str
    grade: str
    tonnes: float
    status: Literal["planned", "running", "tapped"]
    cold: bool = Field(description="Starts cold: re-heats the lining first (from 'first')")
    first: str = Field(description="First busy time (lining re-heat for a cold heat)")
    start: str = Field(description="Melt starts")
    melt_end: str
    tap: str
    free: str = Field(description="Furnace free again (tap and recharge)")
    hold_min: int = Field(description="Minutes molten metal waits for moulds")
    zone: str = Field(description="ToD zone at the start")
    why: dict[str, HeatWhy] | None = Field(None, description="'earlier' and 'later': one slot either way")


class PlanNumbers(Open):
    good_t: float
    energy_rs: float = Field(description="Every per-unit bill line and its duty, for the day")
    demand_rs: float = Field(description="Demand charge per operating day if every day ran like this")
    total_rs: float
    kwh: float
    kwh_t: float
    rs_t: float
    tco2_t: float = Field(description="CEA flat grid factor (the claim)")
    tco2_t_hourly: float = Field(description="Hourly grid factor (upside only, never the claim)")
    peak_kva: float
    billing_demand_kva: float
    cold_starts: int
    hold_min: float
    kwh_by_cause: dict[str, float] = Field(description="melt, cold_start, holding, base, off_shift, lost")
    load_kw: list[float] = Field(description="96 values: average kW per 15-min slot, from midnight")
    load_kva: list[float] = Field(description="96 values: load_kw / the shop's power factor, the evaluator's kVA "
                                              "(its max is peak_kva; its max over the slots the bill counts is "
                                              "counted_md_kva)")


class Solver(Open):
    proven_optimal: bool = Field(description="False: the time limit stopped the solver; mip_gap says how close")
    mip_gap: float | None
    seconds: float = Field(description="Solver seconds")
    time_limit_s: float
    energy_guard: dict | None = Field(None, description="Row X13: cap_kwh (the usual day's holding plus cold-start "
                                      "kWh), kwh (this plan's), held, cold_starts_over; null: price only")


class PlanCd(BaseModel):
    """The plan against its contract demand: plans keep the load below CD x (1 - headroom), as an MD
    controller's set point, unless that would cost a heat; the contract demand itself is never crossed."""
    contract_demand_kva: float
    headroom_pct: float = Field(description="params.CD_HEADROOM_PCT (ASSUMPTION, swept 0-4%) or the profile's own")
    cap_kva: float = Field(description="contract_demand_kva x (1 - headroom_pct / 100)")
    over_cap_kva: float = Field(description="kVA the plan rises above cap_kva (0: the headroom is kept)")
    reason: Literal["cd_headroom"] | None = Field(description="cd_headroom: keeping the cap would have cost a heat")


class PlanBody(Open):
    """planning.plan_day / replan output, stored as is."""
    kind: Literal["day"]
    date: str | None
    month: int | None
    tariff_id: str | None
    now: str | None = Field(description="The re-plan time; None for a fresh plan")
    heats: list[HeatRow]
    lost: list[dict[str, Any]] = Field(description="Heats cut short by a trip or power cut")
    targets: list[dict[str, Any]] = Field(description="Per grade: {grade, min, target, planned}")
    shortfall: int
    cd: PlanCd | None = Field(None, description="Absent on plans stored before the contract-demand cap")
    numbers: PlanNumbers
    solver: Solver
    changes: list[dict[str, Any]]
    vs_usual: dict[str, float] | None = Field(None, description="Against the usual day (heats evenly spaced)")
    usual_heats: list[HeatRow] | None = Field(None, description="The usual day's heats (the day vs_usual prices), "
                                              "as rows like heats; present whenever vs_usual is")
    vs_previous: dict[str, float] | None = Field(None, description="After a re-plan: against the plan before")


class TodBand(BaseModel):
    zone: str = Field(description="The tariff's zone label, as in heats[].zone ('C', 'solar', 'night')")
    start_h: float
    end_h: float
    value: float = Field(description="As in the tariff: a fraction of the energy charge (pct) or Rs (rs)")
    adder_rs: float = Field(description="Rs per billed unit this band adds to the energy charge (negative: rebate)")
    kind: Literal["cheap", "normal", "dear"]


class TodBlock(BaseModel):
    """The ToD bands in force on the plan's date (seasons differ: MSEDCL zone C is -15% Apr-Sep, -25% Oct-Mar)."""
    tariff_id: str
    name: str
    month: int
    tod_kind: Literal["pct", "rs"]
    energy_charge: float
    billing_unit: Literal["kVAh", "kWh"]
    bands: list[TodBand]


class MdAlert(BaseModel):
    """Starting the next planned heat now would lift the month's billed demand: what it would add this
    month, and how long to wait to avoid it (or the shop-floor rule that waiting would break)."""
    heat_id: str
    furnace: str
    planned_start: str
    now_kva: float
    md_so_far_kva: float
    floor_kva: float
    start_now_kva: float
    cd_cap_kva: float | None = Field(None, description="Contract demand less its headroom: Galai keeps the load "
                                                       "below it unless the month's MD is already above")
    reason: Literal["md", "cd_headroom"] | None = Field(
        None, description="md: starting now lifts the month's billed demand; cd_headroom: it lifts the load "
                          "above cd_cap_kva without raising the bill")
    rs_month: float = Field(description="Demand charge this month if started now, minus as is (duty included)")
    wait_min: int | None
    start_at: str | None
    wait_rs: float | None = Field(description="Evaluator's cost today of waiting wait_min")
    wait_blocked: str | None = Field(description="rules.py code if waiting breaks a rule (wait_min is then null)")


class PlanOut(BaseModel):
    id: int
    unit_id: int
    date: str | None
    parent_id: int | None = Field(description="The plan this one re-planned")
    kind: Literal["live", "standing"]
    synthetic: bool
    wall_s: float = Field(description="Whole API call, seconds (the live budget covers this)")
    tod: TodBlock = Field(description="ToD bands for the plan's date, for the timeline background")
    md_alert: MdAlert | None = Field(
        None, description="For a plan of today: set when starting the next heat now would lift the month's MD "
                          "(planning.md_alert, from the plan's load); null otherwise")
    plan: PlanBody


class ReplanIn(BaseModel):
    now: str = Field(description="'HH:MM': nothing new starts before this")
    changes: list[dict[str, Any]] = Field(
        description="Each one of: {kind: furnace_down, furnace, from?, until?} | {kind: power_cut, from, until} | "
                    "{kind: mould_line_stop, from, until} | {kind: extra_heats, n, grade?} | {kind: heats, heats} | "
                    "{kind: actual, heats: [{furnace, start, grade?, hold_min?}]}")
    moulds_ready: float | None = Field(
        None, description="Tonnes of metal the moulds made before `now` can take (supervisor input): sent to the "
                          "planner as a {kind: moulds_ready, tonnes} change")


class TapIn(BaseModel):
    heat_id: str | None = Field(None, description="The plan's heat id (H1, ...); or give furnace")
    furnace: str | None = None
    start: str = Field(description="'HH:MM' the melt actually started")
    grade: str | None = None
    hold_min: int = 0


class TapOut(BaseModel):
    id: int
    plan_id: int
    heat_id: str | None
    furnace: str
    start: str
    grade: str | None
    hold_min: int
    planned_start: str | None = Field(description="The plan's start for this heat, for adherence")
    late_min: int | None = Field(description="Minutes after the planned start (negative: early)")


class StandingIn(BaseModel):
    patterns: dict[str, dict[str, Any]] = Field(
        description="Weekday pattern -> plan inputs, e.g. {'weekday': {}, 'saturday': {'heats': 10}}")
    days: dict[str, str | None] = Field(description="{'Mon': 'weekday', ..., 'Sun': None}")
    month: int | None = Field(None, description="ToD season the standing plan is priced in")


class JobOut(BaseModel):
    id: int
    unit_id: int
    kind: str
    status: Literal["queued", "running", "done", "failed"]
    error: str | None
    result: dict[str, Any] | None = Field(description="When done: the proven standing plan (plan_week output)")


# ---------------------------------------------------------------- savings, audit, what-if
class MVReportOut(Open):
    """Savings verification report (mv.report): whole-facility measurement from the bills (IPMVP Option C),
    uncertainty per ASHRAE Guideline 14. Every number comes from the bill engine on the unit's own bills."""
    title: str
    method: dict[str, Any] = Field(
        description="name, baseline_period [from, to], baseline_months, reporting_period, model, coefficients, "
                    "fit {kwh|units|rs: {n, p, dof, r2, cv_rmse_pct, nmbe_pct, rho, n_eff}}, uncertainty (formula), "
                    "adjustments {routine, non_routine, not_adjusted}, sources {key: citation}")
    months: list[dict[str, Any]] = Field(
        description="Per reporting month: actual and baseline {kwh, units, rs, billing_demand_kva, zone_share}, "
                    "avoided {kwh, units, rs, pct}, per_t, decomposition {tod_shift_rs, tod_shift_rs_interval, "
                    "demand_rs, volume_and_other_rs}")
    total: dict[str, Any] = Field(
        description="avoided_rs with avoided_rs_low/high at `confidence`, avoided_pct, avoided_kwh (+ low/high), "
                    "fsu_pct, fsu_68_pct, tod_shift_rs (+ low/high)")
    compliance: list[dict[str, Any]] = Field(description="{code, ok, value, rule}: each criterion with its source")
    invoice: dict[str, Any] = Field(
        description="share, share_basis, invoice_on (lower_bound by default), amount_due_rs, avoided_rs, "
                    "avoided_rs_lower_bound, on_point_estimate_rs, on_lower_bound_rs, lines [{month, avoided_rs, "
                    "share_rs}], note")
    synthetic: bool


class SavingsOut(Open):
    month: str
    actual_rs: float
    baseline_rs: float = Field(description="The calibrated baseline repriced at this month's tonnage and tariff")
    saving_rs: float
    saving_pct: float
    saving_range_rs: list[float] = Field(description="[low, high] over every setting consistent with the bills")
    rs_t: dict[str, float]
    kwh_t: dict[str, float]
    tco2_t: dict[str, float]
    zones: dict[str, dict[str, Any]] = Field(description="Per zone: actual_pct, baseline_pct, shift_pp, hours")
    action: dict[str, Any] = Field(
        description="{code: peak|move_heats|contract_demand|keep, text, params}: params fill a localised text "
                    "(peak: billing_demand_kva; move_heats: dear_zone, dear_hours, dear_pct, cheap_zone, cheap_hours; "
                    "contract_demand: floor_pct, contract_demand_kva, md_kva, new_contract_demand_kva, "
                    "rs_month_before_duty; keep: none). params arrive with row 9's calibrate change")
    normalised: list[str]
    not_normalised: list[str]
    confidence: str
    measured: bool = Field(description="True: from a bill (measured); the web marks model numbers 'model'")
    card: dict[str, Any] | None = Field(
        None, description="Row 9's owner card (views.owner_card) when available; for fleet units it carries "
                          "`benefit` {level, reasons[{code, params, text}], bill_saving_pct, energy_saving_pct}")


class AuditOut(Open):
    """With row 9's views.audit: the full audit (ranges, sources, scheduler, package, ADEETIE test) once
    computed in the background; until then the quick evaluator audit."""
    unit_id: int
    status: Literal["quick", "computing", "done"] = Field(
        description="quick: views.audit not available; computing: the full audit is running (poll again); done")
    benchmark: dict[str, Any] = Field(description="kWh/t, Rs/t, tCO2/t on the usual day against the cluster range")
    flags: list[dict[str, Any]] = Field(description="Free-money flags. Quick audit: {code, text, rs_month?, recommended_kva?} (over_contracted / under_contracted from the contract-demand optimiser, load_factor); full audit: {code, applies, evidence, rule, source}")
    ecm: list[dict[str, Any]] = Field(
        description="Retrofit measures ranked by payback: {name, capex_lakh, saving_lakh_yr, payback_yr, "
                    "kwh_t_cut_pct}; each from the evaluator on this unit")
    synthetic: bool


class WhatIfIn(BaseModel):
    unit_id: int | None = Field(None, description="Start from this unit's profile")
    profile: dict[str, Any] | None = Field(None, description="Or a full ShopProfile JSON")
    overrides: dict[str, Any] = Field(
        default_factory=dict,
        description="Profile fields to change: good_t_month, base_load_kw, pf, contract_demand_kva, shifts, "
                    "furnaces (list), supplies (list), operating_days, mould_buffer_h, mould_cap_factor")
    tariff_id: str | None = None
    month: int | None = None


class WhatIfOut(Open):
    usual: PlanNumbers = Field(description="The usual day (heats evenly spaced)")
    plan: PlanNumbers = Field(description="Galai's plan")
    saving_rs_day: float
    saving_pct: float
    melt_utilisation_pct: float
    solver: Solver


class ClusterOut(Open):
    """Cluster and grid view (P5): bottom-up ranges, evening-peak shiftable MW, hourly CO2 as upside only;
    `grid`: value to the grid of the load moved (P13, galai.grid), null where no price set is sourced."""
    synthetic: bool


class ShareOut(BaseModel):
    unit: UnitSummary
    today: PlanOut | None
    tomorrow: PlanOut | None
    tariff_bands: list[TariffBand]


class RigFaultIn(BaseModel):
    kind: Literal["furnace_trip", "power_cut", "mould_line_stop"]
    furnace: str | None = None
    minutes: int = 30


class Health(BaseModel):
    ok: bool
    version: str
    db: str
    highs_threads: int = Field(description="Always 1: one HiGHS thread per process")

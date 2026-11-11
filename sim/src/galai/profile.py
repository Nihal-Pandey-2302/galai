"""ShopProfile: what Galai knows about one unit's shop floor.

Onboarding fills it from what the unit already has (bill, nameplates, shift
times, tonnage); calibration (row 4) refines it. shop.from_profile turns it into
the solver-ready Shop. Plain data, so the backend can store it as JSON.

Units: tonnes, kW, kWh, minutes and "HH:MM" clock times. A shift whose end is
not after its start runs past midnight ("22:00"-"06:00").
"""

import math
from dataclasses import asdict, dataclass, field, replace

from . import params


@dataclass(frozen=True)
class Supply:
    """A melting power supply. "changeover": one switch, so one crucible is on
    it at a time (melting or holding). "shared": every crucible on it may draw,
    total kW capped at `kw`."""
    id: str
    kind: str = "changeover"
    kw: float | None = None           # cap for a shared supply; None = the sum of its crucibles' ratings


@dataclass(frozen=True)
class Furnace:
    id: str
    capacity_t: float                 # metal per heat
    rated_kw: float                   # nameplate power
    type: str = "thyristor"           # "thyristor" | "igbt" (params.FURNACE_KWH_FACTOR)
    has_lid: bool = False
    available: bool = True
    supply: str | None = None         # Supply.id; None = a supply of its own


@dataclass(frozen=True)
class Grade:
    name: str
    share: float                      # share of tonnes melted
    kwh_per_t: float                  # per tonne melted, thyristor furnace without lid
    superheat_min: float = 0.0        # extra draw time before tap (higher tapping temperature); its energy is inside kwh_per_t
    can_hold: bool = True             # False: pour right after the melt (SG iron after magnesium treatment)


@dataclass(frozen=True)
class Moulding:
    cap_factor: float                 # line can run this many times its uniform rate
    buffer_h: float                   # a finished mould waits at most this long for metal
    min_factor: float = 0.0           # floor on the pace; 0 lets the line pause
    rate_t_h: float | None = None     # uniform rate; None = the day's tonnes spread over the shift hours
    max_waiting_t: float | None = None   # finished moulds the floor can hold, in tonnes of metal


@dataclass(frozen=True)
class Solar:
    """On-site PV (P7, solar.py). kWp is AC. Arrangements:
    "btm_zero_export": behind the meter, export curtailed (no MSEDCL charge found: ASSUMPTION);
    "net_metering": export settled by ToD zone (the tariff's net_metering rules; tariff.net_meter)."""
    kwp: float
    arrangement: str = "btm_zero_export"
    site: str = "kolhapur"                 # data/pv/<site>.json (PVGIS-ERA5)
    degradation_pct_yr: float = 0.8       # ASSUMPTION (AIS18 field mean 1.22, international 0.6-0.8); swept 0.5-2.0
    year: int = 1                         # years in service: output x (1 - degradation)^(year - 1)
    yield_scale: float = 1.0              # ASSUMPTION sweep of the resource (Kolhapur ERA5 1,431 vs NSRDB 1,554 kWh/kWp)
    roof_m2: float | None = None          # usable roof; None: solar.ROOF_M2_PER_TPA x tonnage (ASSUMPTION)


ARRANGEMENTS = ("btm_zero_export", "net_metering")


@dataclass(frozen=True)
class ShopProfile:
    name: str
    good_t_month: float               # good castings
    operating_days: int               # per year
    furnaces: tuple[Furnace, ...]
    grades: tuple[Grade, ...]
    shifts: tuple[tuple[str, str], ...]   # moulding and pouring shifts
    moulding: Moulding
    base_load_kw: float               # everything except melting, averaged over shift hours
    pf: float
    contract_demand_kva: float
    supplies: tuple[Supply, ...] = ()
    metal_per_good_t: float = 1.0     # tonnes melted per tonne of good castings (1 / casting yield)
    draw_shape: str = "rated"         # "rated": full power, remainder in the last slot; "uniform": energy spread evenly
    cold_start_kwh: float = 0.0       # flat lining re-heat on a cold heat, billed but not metered as demand (v1)
    cold_start_frac: float = 0.0      # a cold heat takes this much more energy and draw time
    cold_gap_h: float = 2.0           # idle time after which a restart is cold
    holding_frac: float = 0.0         # holding power as a share of rated kW, while molten metal waits for moulds (lidded)
    open_bath_emissivity: float | None = None   # an unlidded furnace also radiates while holding; None: params.OPEN_BATH
    cd_headroom_pct: float | None = None   # plans keep the load below CD x (1 - h); None: params.CD_HEADROOM_PCT
    max_hold_min: float = 0.0         # longest metal may wait; 0 = tap as soon as the melt ends
    tap_recharge_min: float = 15.0    # furnace busy after the draw ends
    balance_furnaces: bool = True     # identical furnaces take equal heats (lining wear, crew routine)
    off_shift_kw: float = 0.0         # load outside the shifts on an operating day (lighting, security, idle auxiliaries); fitted from the bill
    calibration: dict | None = field(default=None, compare=False)   # calibrate.calibrate(): fitted values, ranges, residual, confidence
    solar: Solar | None = None        # on-site PV (P7); None: none
    sources: dict[str, str] = field(default_factory=dict, compare=False)

    @property
    def good_t_day(self) -> float:
        return self.good_t_month * 12 / self.operating_days

    def to_dict(self) -> dict:
        d = asdict(self)
        if d.get("solar") is None:
            d.pop("solar", None)          # profiles without PV serialise exactly as before P7
        for k in ("open_bath_emissivity", "cd_headroom_pct"):
            if d.get(k) is None:
                d.pop(k, None)            # the sourced default: profiles serialise as before
        return d

    @staticmethod
    def from_dict(d: dict) -> "ShopProfile":
        d = dict(d)
        d["furnaces"] = tuple(Furnace(**f) for f in d["furnaces"])
        d["grades"] = tuple(Grade(**g) for g in d["grades"])
        d["supplies"] = tuple(Supply(**s) for s in d.get("supplies", ()))
        d["shifts"] = tuple(tuple(s) for s in d["shifts"])
        d["moulding"] = Moulding(**d["moulding"])
        if d.get("solar") is not None:
            d["solar"] = Solar(**d["solar"])
        return ShopProfile(**d)


def validate(p: ShopProfile) -> None:
    if not p.furnaces or not any(f.available for f in p.furnaces):
        raise ValueError(f"{p.name}: no furnace available")
    if len({f.id for f in p.furnaces}) != len(p.furnaces):
        raise ValueError(f"{p.name}: furnace ids must be unique")
    if p.solar is not None:
        if p.solar.arrangement not in ARRANGEMENTS:
            raise ValueError(f"{p.name}: solar arrangement {p.solar.arrangement}")
        if p.solar.kwp < 0 or p.solar.kwp > p.contract_demand_kva + 1e-9:
            raise ValueError(f"{p.name}: solar {p.solar.kwp} kWp must be within the contract demand (RT23 Reg 2.1(j))")
    supplies = {s.id: s for s in p.supplies}
    for s in p.supplies:
        if s.kind not in ("changeover", "shared"):
            raise ValueError(f"{p.name}: supply {s.id} kind {s.kind}")
    for f in p.furnaces:
        if f.type not in params.FURNACE_KWH_FACTOR:
            raise ValueError(f"{p.name}: furnace {f.id} type {f.type}")
        if f.capacity_t <= 0 or f.rated_kw <= 0:
            raise ValueError(f"{p.name}: furnace {f.id} needs capacity and kW")
        if f.supply is not None and f.supply not in supplies:
            raise ValueError(f"{p.name}: furnace {f.id} on unknown supply {f.supply}")
    if not p.grades or not math.isclose(sum(g.share for g in p.grades), 1.0, abs_tol=1e-9):
        raise ValueError(f"{p.name}: grade shares must sum to 1")
    if p.cd_headroom_pct is not None and not 0 <= p.cd_headroom_pct < 20:
        raise ValueError(f"{p.name}: contract-demand headroom {p.cd_headroom_pct}% must be in [0, 20)")
    if p.open_bath_emissivity is not None and not 0 < p.open_bath_emissivity <= 1:
        raise ValueError(f"{p.name}: open-bath emissivity {p.open_bath_emissivity} must be in (0, 1]")
    if not p.shifts:
        raise ValueError(f"{p.name}: no shift")
    if not 0 < p.pf <= 1:
        raise ValueError(f"{p.name}: pf {p.pf}")
    if p.draw_shape not in ("rated", "uniform"):
        raise ValueError(f"{p.name}: draw_shape {p.draw_shape}")


def melt_supply_kw(p: ShopProfile) -> float:
    """kW of melting supply: what an IGBT retrofit replaces."""
    on = {}
    for f in p.furnaces:
        on.setdefault(f.supply or f"own:{f.id}", []).append(f.rated_kw)
    total = 0.0
    for sid, kws in on.items():
        s = next((s for s in p.supplies if s.id == sid), None)
        if s is None or s.kind == "changeover":
            total += max(kws)
        else:
            total += min(s.kw, sum(kws)) if s.kw is not None else sum(kws)
    return total


def with_ecm(p: ShopProfile, names: bool | tuple[str, ...] = True,
             catalogue: list[dict] | None = None) -> tuple[ShopProfile, float]:
    """The profile after the retrofit package (or the named measures), and its capex in lakh."""
    capex = 0.0
    for m in params.ECM if catalogue is None else catalogue:
        if names is not True and m["name"] not in names:
            continue
        capex += m.get("lakh", 0.0) + m.get("lakh_per_kw", 0.0) * melt_supply_kw(p)
        eff = m["effect"]
        if "furnace_type" in eff:
            p = replace(p, furnaces=tuple(replace(f, type=eff["furnace_type"]) for f in p.furnaces))
        if "furnace_lid" in eff:
            p = replace(p, furnaces=tuple(replace(f, has_lid=eff["furnace_lid"]) for f in p.furnaces))
        if "base_factor" in eff:
            p = replace(p, base_load_kw=p.base_load_kw * eff["base_factor"])
    return p, capex


def archetype(sheet: dict | None = None, **overrides) -> ShopProfile:
    """A synthetic archetype from a sourced sheet (params.ARCHETYPE by default,
    params.ARCHETYPE_V1 for the regression fixture). Overrides are sheet keys,
    so a sensitivity row reads like the sheet."""
    f = dict(params.ARCHETYPE if sheet is None else sheet)
    f.update(overrides)
    good_t_day = f["good_castings_tpa"] / f["operating_days"]
    a, b = f["moulding_shift"]
    shift_h = (_minutes(b) - _minutes(a)) % 1440 / 60 or 24
    rated = f["furnace_t"] * f["furnace_kw_per_t"]
    supply = Supply("S1", f["supply"], f["supply_kw"])
    base_kw = f["base_kwh_per_good_t"] * good_t_day / shift_h
    cd = f["contract_demand_kva"]
    if cd is None:            # DERIVED: what the melt supply and base load can draw, rounded up to 50 kVA
        melt = rated if f["supply"] == "changeover" else min(f["supply_kw"] or math.inf, rated * f["n_furnaces"])
        cd = math.ceil(round((melt + base_kw) / f["pf_baseline"] / 50, 9)) * 50
    src = "params sheet; sources inline there"
    return ShopProfile(
        name=f["name"],
        good_t_month=f["good_castings_tpa"] / 12,
        operating_days=f["operating_days"],
        furnaces=tuple(Furnace(id=chr(ord("A") + k), capacity_t=f["furnace_t"], rated_kw=rated,
                               type=f["furnace_type"], supply="S1") for k in range(f["n_furnaces"])),
        supplies=(supply,),
        grades=tuple(Grade(n, share, f["melt_kwh_per_t_liquid"] * k, can_hold=hold) for n, share, k, hold in f["grades"]),
        shifts=(tuple(f["moulding_shift"]),),
        moulding=Moulding(cap_factor=f["mould_cap_factor"], buffer_h=f["mould_buffer_h"],
                          max_waiting_t=f["mould_max_waiting_t"]),
        base_load_kw=base_kw,
        pf=f["pf_baseline"],
        contract_demand_kva=cd,
        metal_per_good_t=1 / f["casting_yield"],
        draw_shape=f["draw_shape"],
        cold_start_kwh=f["cold_start_kwh"],
        cold_start_frac=f["cold_start_frac"],
        cold_gap_h=f["cold_gap_h"],
        holding_frac=f["holding_frac"],
        open_bath_emissivity=f.get("open_bath_emissivity"),
        cd_headroom_pct=f.get("cd_headroom_pct"),
        max_hold_min=f["max_hold_min"],
        tap_recharge_min=f["tap_recharge_min"],
        sources={k: src for k in ("good_t_month", "operating_days", "furnaces", "supplies", "grades", "shifts",
                                  "moulding", "base_load_kw", "pf", "contract_demand_kva", "metal_per_good_t",
                                  "cold_start_frac", "holding_frac", "max_hold_min")},
    )


def _minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)

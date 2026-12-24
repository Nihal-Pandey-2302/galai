"""The solver-ready shop, compiled from a ShopProfile.

Everything the scheduler and the evaluator need about the shop floor: tonnes
to melt per grade, what one heat of each grade costs on each furnace (kWh,
draw time, busy time), base load over the shift, the moulding line and the
contract demand. The retrofit (ECM) package is applied to the profile first.
"""

import math
from dataclasses import dataclass, field, replace
from typing import NamedTuple

from . import params
from .profile import ShopProfile, archetype, validate, with_ecm
from .tariff import SLOT_H, SLOTS


def hhmm_to_slot(s: str) -> int:
    h, m = s.split(":")
    return (int(h) * 60 + int(m)) // 15


class Heat(NamedTuple):
    """One heat in a schedule. A plain (furnace, start) pair reads as grade 0, no hold."""
    furnace: int
    start: int                 # slot the draw starts; may be >= SLOTS for a shift past midnight
    grade: int = 0
    hold: int = 0              # slots molten metal waits in the furnace between melt end and tap
    run: int = 0               # a started heat's draw slots when it ran faster than its kind (0: as its kind;
                               # set only by planning.replan's tap-log rebuild, see shop.Shop.kind)


def as_heat(h) -> Heat:
    return h if isinstance(h, Heat) else Heat(*h)


def heat_row(h) -> list:
    """A heat as a JSON row: furnace, start slot, grade, wait slots, and run only when the heat was
    clipped (Heat.run), so unclipped heats serialize exactly as before; Heat(*row) reads both."""
    h = as_heat(h)
    return [h.furnace, h.start, h.grade, h.hold] + ([h.run] if h.run else [])


_CLIPPED: dict = {}


def _clipped(k: "HeatKind", run: int) -> "HeatKind":
    """k drawing only its first `run` slots (a started heat that ran faster than nominal)."""
    key = (id(k), run)
    if key not in _CLIPPED:
        kept = k.kw_slots[:run]
        _CLIPPED[key] = (k, replace(k, kw_slots=kept, kwh=k.kwh * sum(kept) / sum(k.kw_slots)))
    return _CLIPPED[key][1]


@dataclass(frozen=True)
class Day:
    """What is different about one day on the shop floor (docs/PRODUCT.md 3.2).

    Slots are on the plan's own timeline: clock slots counted from midnight
    before the first shift, so past 96 after the next midnight. The default is
    an ordinary day: the shop's tonnes, nothing fixed, nothing down.
    """
    heats: tuple[tuple[int, int], ...] | None = None   # (min, target) heats per grade; None: the shop's tonnes
    shortfall_rs: float | None = None      # Rs per heat below target; None: a heat is dropped only if it cannot fit
    fixed: tuple[Heat, ...] = ()           # heats already started, kept as they ran
    now: int | None = None                 # nothing new starts (nor re-heats its lining) before this slot
    furnace_off: tuple[tuple[int, frozenset[int]], ...] = ()   # (furnace, slots it cannot be used)
    no_power: frozenset[int] = frozenset()   # power cut: no furnace draw, no base load
    mould_off: frozenset[int] = frozenset()  # moulding line stopped
    lost_kw: tuple[tuple[int, float], ...] = ()   # (slot, kW) drawn by a heat cut short: billed, never tapped
    # Re-planning from `now`: tonnes of finished moulds waiting on the floor at
    # now (moulds for the heats still melting included). None: the started
    # heats that have not tapped yet (their moulds were made before now).
    moulds_ready: float | None = None
    # The month so far (docs/PRODUCT.md 3.2): kVA up to this is billed anyway
    # (the month's MD so far, its standing plan's demand cap, the billing-demand
    # floor); kVA above it costs the monthly demand charge, spread over
    # `demand_spread_days` days (1: today alone carries the rise).
    # None: a year of identical days (how a standing plan chooses its cap).
    demand_threshold_kva: float | None = None
    demand_spread_days: float = 1.0
    # Re-planning (row 3c): new heats may tap up to this many slots after the
    # last shift's end, the base load running until the last tap (the crew stays
    # to pour; the shop simulator allows every policy the same, Disturbances.overtime_min).
    overtime_slots: int = 0
    # Which PV day the plan is made or scored on (P7, solar.py): "mean" (the
    # expected day: every reported number) or "p10" (a cloudy day: plans).
    pv: str = "mean"
    # Pace (planning.PACE_K; docs/PRODUCT.md 7.4): (slot, heats) pairs on the timeline. A plan made
    # ahead starts at least that many heats (melt start) before each slot, so the hours a cheaper plan
    # would leave a furnace idle early are not lost for good when a furnace goes down later. (): none.
    pace: tuple[tuple[int, int], ...] = ()
    # End slack: a plan made ahead taps its heats this many slots before the last shift's end. 0: none.
    end_slack_slots: int = 0
    # Energy guard (row X13): the day's holding plus cold-start kWh (as evaluate.kwh_breakdown counts
    # them) at most this; planning sets it to the usual day's for the same heats. None: price only.
    energy_cap_kwh: float | None = None

    def off(self, f: int) -> frozenset[int]:
        return next((s for g, s in self.furnace_off if g == f), frozenset())


@dataclass(frozen=True)
class HeatKind:
    """One heat of one grade on one furnace."""
    t: float                         # tonnes
    kwh: float                       # warm heat
    kw_slots: tuple[float, ...]      # average kW in each draw slot
    cold_pre_kw: tuple[float, ...]   # a cold heat first re-heats the lining in these slots, before the melt starts
    recharge_slots: int              # tap and recharge after the draw (and any wait)
    hold_kw: float                   # while molten metal waits
    max_hold: int                    # slots metal may wait; 0 for a grade that pours at once

    @property
    def power_slots(self) -> int:
        return len(self.kw_slots)

    @property
    def cold_extra(self) -> int:
        return len(self.cold_pre_kw)

    @property
    def cold_kw_slots(self) -> tuple[float, ...]:
        """A cold heat end to end: lining re-heat, then the melt."""
        return self.cold_pre_kw + self.kw_slots

    @property
    def cycle_slots(self) -> int:
        return self.power_slots + self.recharge_slots

    @property
    def kw(self) -> float:
        return max(self.kw_slots)


@dataclass(frozen=True)
class Shop:
    good_t_day: float
    melt_t: tuple[float, ...]                       # tonnes to melt per grade per day
    kinds: tuple[tuple[HeatKind | None, ...], ...]  # [furnace][grade]; None if the furnace is unavailable
    furnace_group: tuple[int, ...]                  # furnaces with the same group are identical
    supply_of: tuple[int, ...]                      # index into supplies, per furnace
    supplies: tuple[tuple[str, float], ...]         # (kind, kW cap) per supply
    heat_list: tuple[tuple[int, int], ...]          # (furnace, grade) of each heat as the shop runs them today
    base_kw: float             # moulding, sand plant, compressors etc. over the standard shift
    shift_slots: int           # length of the standard shift
    window: tuple[tuple[int, int], ...]
    cold_start_kwh: float      # flat, billed but not metered as demand
    cold_gap_slots: int        # idle slots after which a furnace restart is cold
    pf: float
    contract_demand_kva: float
    operating_days: int
    mould_buffer_slots: int
    mould_cap_factor: float
    mould_min_factor: float = 0.0
    mould_rate_t_slot: float | None = None
    mould_max_waiting_t: float | None = None
    balance_furnaces: bool = True
    ecm_capex_lakh: float = 0.0
    cd_headroom_pct: float = 0.0     # plans keep the load below contract_demand_kva x (1 - h/100)
    melt_kw: float = 0.0       # most kW the furnaces can draw together (supply caps applied)
    off_shift_kw: float = 0.0  # load outside the shift window on an operating day
    solar: object | None = field(default=None, compare=False)   # profile.Solar (P7); None: no PV
    pv_site: dict | None = field(default=None, compare=False, repr=False)   # data/pv/<site>.json

    # ---- summaries for a shop whose heats all look alike (the archetype)
    @property
    def n_furnaces(self) -> int:
        return len(self.kinds)

    @property
    def heats(self) -> int:
        return len(self.heat_list)

    @property
    def _first(self) -> HeatKind:
        f, g = self.heat_list[0]
        return self.kinds[f][g]

    @property
    def heat_kwh(self) -> float:
        return self._first.kwh

    @property
    def power_slots(self) -> int:
        return self._first.power_slots

    @property
    def cycle_slots(self) -> int:
        return self._first.cycle_slots

    @property
    def heat_kw(self) -> float:
        return self._first.kw

    @property
    def cd_cap_kva(self) -> float:
        """The most kVA a plan may draw: the contract demand less its headroom (params.CD_HEADROOM_PCT)."""
        return self.contract_demand_kva * (1 - self.cd_headroom_pct / 100)

    def kind(self, h) -> HeatKind:
        """The heat's kind; a started heat that ran faster (h.run) draws only its first h.run slots,
        with the kWh of those slots (the tail slots are dropped)."""
        h = as_heat(h)
        k = self.kinds[h.furnace][h.grade]
        if 0 < h.run < k.power_slots:
            return _clipped(k, h.run)
        return k

    def melt_utilisation(self, window=None) -> float:
        """Daily melt energy over what the furnaces could draw in the shift:
        sum of heat kWh / (melt kW x shift hours). The share of melt capacity
        the day's tonnage uses; the rest is the room a plan has to move heats."""
        window = window or self.window
        melt_kwh = sum(self.kinds[f][g].kwh for f, g in self.heat_list)
        return melt_kwh / (self.melt_kw * len(window_slots(window)) * SLOT_H)

    def summary(self) -> dict:
        """The fields the dashboard reads (results.json "shop")."""
        k = self._first
        return {
            "good_t_day": self.good_t_day, "heats": self.heats, "heat_kwh": self.heat_kwh,
            "power_slots": self.power_slots, "cycle_slots": self.cycle_slots, "heat_kw": self.heat_kw,
            "kw_slots": list(k.kw_slots), "cold_pre_kw": list(k.cold_pre_kw), "hold_kw": k.hold_kw,
            "max_hold_slots": k.max_hold, "base_kw": self.base_kw, "shift_slots": self.shift_slots,
            "n_furnaces": self.n_furnaces, "supplies": [list(s) for s in self.supplies],
            "melt_kw": self.melt_kw, "melt_utilisation_pct": 100 * self.melt_utilisation(),
            "melt_t_day": sum(self.melt_t), "cold_start_kwh": self.cold_start_kwh,
            "cold_gap_slots": self.cold_gap_slots, "pf": self.pf, "contract_demand_kva": self.contract_demand_kva,
            "operating_days": self.operating_days, "mould_buffer_slots": self.mould_buffer_slots,
            "mould_cap_factor": self.mould_cap_factor, "mould_max_waiting_t": self.mould_max_waiting_t,
            "balance_furnaces": self.balance_furnaces, "ecm_capex_lakh": self.ecm_capex_lakh,
        }


# Windows are lists of (start_slot, end_slot) with end exclusive; an end past
# 96 wraps into the next morning (night shift 22:00-06:00 is (88, 120)).
WINDOWS = {
    "day_07_23": [(28, 92)],
    "day_06_22": [(24, 88)],
    "legacy_night": [(48, 80), (88, 120)],   # 12-20h and 22-06h
}


def window_of(shifts) -> list[tuple[int, int]]:
    """Shifts as a window: sorted, contiguous shifts merged, the night wrapped past 96."""
    segs = []
    for a, b in shifts:
        sa, sb = hhmm_to_slot(a), hhmm_to_slot(b)
        segs.append((sa, sb if sb > sa else sb + SLOTS))
    segs.sort()
    out: list[list[int]] = []
    for a, b in segs:
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    if len(out) > 1 and out[-1][1] >= out[0][0] + SLOTS:      # last shift runs into the first one
        a, b = out.pop(0)
        out[-1][1] = max(out[-1][1], b + SLOTS)
        out.sort()
    if sum(b - a for a, b in out) > SLOTS:
        raise ValueError(f"shifts overlap by more than a day: {shifts}")
    return [(a, b) for a, b in out]


def window_slots(window) -> list[int]:
    return [s % SLOTS for a, b in window for s in range(a, b)]


def shifted_window(hours: int, base=(28, 92)) -> list[tuple[int, int]]:
    """The standard 16 h shift moved by whole hours (negative = earlier)."""
    return [(base[0] + 4 * hours, base[1] + 4 * hours)]


def base_kw_in(shop: Shop, window) -> float:
    """Base load spread over the window so its daily energy stays constant."""
    return shop.base_kw * shop.shift_slots / len(window_slots(window))


def _shape(kwh: float, rated_kw: float, slots: int, shape: str) -> tuple[float, ...]:
    """Average kW per draw slot. "rated": full power until the energy is in, the
    remainder spread over the slots left; "uniform": evenly (v1)."""
    if shape == "uniform":
        return (kwh / (slots * SLOT_H),) * slots
    full = min(slots, int(round(kwh / (rated_kw * SLOT_H), 9)))
    if full == slots:
        return (kwh / (slots * SLOT_H),) * slots
    rest = (kwh - full * rated_kw * SLOT_H) / ((slots - full) * SLOT_H)
    return (rated_kw,) * full + (rest,) * (slots - full)


def heat_kind(p: ShopProfile, f, g) -> HeatKind:
    kwh = f.capacity_t * g.kwh_per_t * params.FURNACE_KWH_FACTOR[f.type] * (params.LID_KWH_FACTOR if f.has_lid else 1.0)
    minutes = kwh / f.rated_kw * 60 + g.superheat_min
    slots = max(1, math.ceil(round(minutes / 15, 9)))
    # A cold heat takes cold_start_frac more energy and time (TERI: cycle <= 120%);
    # the extra goes into re-heating the lining before the charge melts.
    extra_kwh = kwh * p.cold_start_frac
    pre = math.ceil(round(minutes * (1 + p.cold_start_frac) / 15, 9)) - slots
    if extra_kwh > 0:
        pre = max(pre, 1)
    return HeatKind(
        t=f.capacity_t, kwh=kwh,
        kw_slots=_shape(kwh, f.rated_kw, slots, p.draw_shape),
        cold_pre_kw=_shape(extra_kwh, f.rated_kw, pre, p.draw_shape) if pre else (),
        recharge_slots=round(p.tap_recharge_min / 15),
        hold_kw=p.holding_frac * f.rated_kw
        + (0.0 if f.has_lid else params.open_bath_kw(f.capacity_t, p.open_bath_emissivity)),
        max_hold=int(p.max_hold_min // 15) if g.can_hold else 0,
    )


def _supplies(p: ShopProfile) -> tuple[tuple[int, ...], tuple[tuple[str, float], ...], float]:
    """Supply index per furnace, (kind, kW cap) per supply, and the most kW the furnaces can draw together."""
    ids, out, of = [], [], []
    for f in p.furnaces:
        sid = f.supply or f"own:{f.id}"
        if sid not in ids:
            ids.append(sid)
            s = next((s for s in p.supplies if s.id == sid), None)
            out.append([s.kind if s else "shared", s.kw if s else None])
        of.append(ids.index(sid))
    melt = 0.0
    for k, (kind, cap) in enumerate(out):
        kws = [f.rated_kw for f, i in zip(p.furnaces, of) if i == k and f.available]
        full = max(kws, default=0.0) if kind == "changeover" else sum(kws)
        if cap is None:
            cap = full if kind == "shared" else float("inf")
        out[k][1] = cap
        melt += min(full, cap)
    return tuple(of), tuple((k, c) for k, c in out), melt


def _heat_list(furnaces, melt_t) -> tuple[tuple[int, int], ...]:
    """Heats as the shop runs them today: available furnaces in turn, each heat
    of the grade with the most tonnes still to melt, until every grade is met."""
    left = list(melt_t)
    avail = [i for i, f in enumerate(furnaces) if f.available]
    out = []
    k = 0
    while any(x > 1e-6 for x in left):
        f = avail[k % len(avail)]
        g = max(range(len(left)), key=lambda j: (left[j], -j))
        out.append((f, g))
        left[g] -= furnaces[f].capacity_t
        k += 1
    return tuple(out)


def from_profile(p: ShopProfile, ecm: bool | tuple[str, ...] = False, catalogue: list[dict] | None = None) -> Shop:
    """ecm=True applies the whole retrofit package; a tuple of names applies just those measures."""
    validate(p)
    capex = 0.0
    if ecm:
        p, capex = with_ecm(p, ecm, catalogue)
    melt = p.good_t_day * p.metal_per_good_t
    melt_t = tuple(melt * g.share for g in p.grades)
    spec = [(f.capacity_t, f.rated_kw, f.type, f.has_lid, f.supply) for f in p.furnaces]
    window = tuple(window_of(p.shifts))
    supply_of, supplies, melt_kw = _supplies(p)
    return Shop(
        good_t_day=p.good_t_day,
        melt_t=melt_t,
        kinds=tuple(tuple(heat_kind(p, f, g) for g in p.grades) if f.available else (None,) * len(p.grades)
                    for f in p.furnaces),
        furnace_group=tuple(spec.index(s) for s in spec),
        supply_of=supply_of,
        supplies=supplies,
        melt_kw=melt_kw,
        heat_list=_heat_list(p.furnaces, melt_t),
        base_kw=p.base_load_kw,
        shift_slots=len(window_slots(window)),
        window=window,
        cold_start_kwh=p.cold_start_kwh,
        cold_gap_slots=round(p.cold_gap_h * 4),
        pf=p.pf,
        contract_demand_kva=p.contract_demand_kva,
        cd_headroom_pct=params.CD_HEADROOM_PCT if p.cd_headroom_pct is None else p.cd_headroom_pct,
        operating_days=p.operating_days,
        mould_buffer_slots=int(p.moulding.buffer_h * 4),
        mould_cap_factor=p.moulding.cap_factor,
        mould_min_factor=p.moulding.min_factor,
        mould_rate_t_slot=None if p.moulding.rate_t_h is None else p.moulding.rate_t_h * SLOT_H,
        mould_max_waiting_t=p.moulding.max_waiting_t,
        balance_furnaces=p.balance_furnaces,
        ecm_capex_lakh=capex,
        off_shift_kw=p.off_shift_kw,
        solar=p.solar,
        pv_site=_pv_site(p.solar.site) if p.solar is not None and p.solar.kwp > 0 else None,
    )


def _pv_site(site: str) -> dict:
    from .solar import load_profile
    return load_profile(site)


def archetype_shop(ecm: bool | tuple[str, ...] = False, **sheet_overrides) -> Shop:
    """The archetype, compiled."""
    return from_profile(archetype(**sheet_overrides), ecm=ecm)


def v1_shop(ecm: bool | tuple[str, ...] = False, **sheet_overrides) -> Shop:
    """The v1 regression fixture, compiled with the v1 retrofit package."""
    return from_profile(archetype(params.ARCHETYPE_V1, **sheet_overrides), ecm=ecm, catalogue=params.ECM_V1)


def with_overrides(shop: Shop, **kw) -> Shop:
    return replace(shop, **kw)

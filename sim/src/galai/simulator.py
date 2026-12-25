"""Stochastic shop simulator (P3, docs/PRODUCT.md 7.3): a plan meets a real day.

A day's disturbances are drawn once and every policy meets the same ones
(common random numbers), so the difference between two policies on a day is
the policy, not the luck:

    usual    the shop's usual day (B2: heats spaced evenly as moulds come),
             run as the supervisor runs it today: each heat as soon as it can
             go at or after its time, on another furnace if its own is down
    plan     Galai's standing plan for the day, run the same way, no re-plan
    replan   Galai's plan, re-planned (planning.replan) at each disturbance
             and whenever a heat is running 30 min late. Every re-plan is told
             the month's highest demand so far (counted zones only): the
             earlier days of the month as they ran, and today's load before
             now (docs/PRODUCT.md 3.2, the month so far)

What a day can bring (DISTURBANCES; sources and ASSUMPTION labels there):
heat time spread, feeder outages, furnace trips, a forced reline, moulding
line stops. A heat cut by an outage or a trip is billed for what it drew and
melted again from cold at full energy, the same conservative rule as
planning.replan, so the re-planner and the realised day agree.

The realised day is a 15-minute load; evaluate.score_load prices it with the
same tariff lines as a planned day, and evaluate.month_bill turns a month of
them into the bill record row 4 calibrates from. year() makes a unit's
pre-Galai year (meter series and 12 bills); disturbed_days() and summarise() run the three
policies over many disturbed days.
"""

import calendar
import datetime as dt
import math
import random
import time
from dataclasses import dataclass, field, replace

from .baselines import as_moulds_come
from .moulding import FloorLine
from .evaluate import counted_md_kva, demand_floor_kva, load_kw, month_bill, score_load
from .planning import LIVE_LIMIT_S, plan_day, replan
from .profile import ShopProfile
from .rules import on_timeline
from .shop import Heat, Shop, _shape, base_kw_in, from_profile, window_of, window_slots
from .tariff import SLOT_H, SLOTS, zones


# ---------------------------------------------------------------- disturbances
MOULD_STOP_RULES = ("push_all", "catch_up")


def mould_stop_shift(rule: str, pour: float, at: float, until: float) -> float:
    """How much later a heat due to pour at `pour` moves for a moulding stop from `at` to `until`, with no
    re-plan (Disturbances.usual_on_mould_stop). Any time unit, as long as all three share it. Under
    "catch_up" no heat is moved by the rule: the floor's moulding line (moulding.FloorLine) decides when
    each heat can go, so the floor catches up no faster than the line makes moulds."""
    if rule == "catch_up":
        return 0
    return until - at if pour >= at else 0


@dataclass(frozen=True)
class Disturbances:
    """Rates for one unit. Each value carries its source or ASSUMPTION label."""
    heat_time: tuple[float, float] = (0.85, 1.3)
    # draw time x U(lo, hi): 50 vs 70 min per batch from charge quality [BEE_MAP p.137];
    # cold-start cycle <= 120% [TERI14]; the 0.85-1.3 range is the one in docs/PRODUCT.md 7.3 (disturbance ranges;
    # outages from MSEDCL D5 reports, below)
    heat_energy_elasticity: float = 0.27
    # DERIVED: BEE_MAP p.137, 50 -> 70 min (x1.40) came with SEC 652 -> 723 kWh/t (x1.109): 0.109 / 0.40
    outages_per_month: tuple[float, float] = (0.5, 2.1)
    # MSEDCL D5 reports, Kolhapur/Ichalkaranji/Sangli town feeders: 0.5 (Feb-24) to 2.1 (Oct-24) per feeder-month;
    # 0 on dedicated 33 kV foundry feeders. Outside Maharashtra: ASSUMPTION (same range; no D5 read)
    outage_min: tuple[float, float] = (10, 60)
    # D5: ~14 min each (Oct/Nov-24) to ~64 min (Feb-24)
    trips_per_furnace_day: float = 0.1
    # ASSUMPTION (NOT FOUND): an inverter or earth-fault trip about every other week per furnace
    trip_min: tuple[float, float] = (15, 60)
    # ASSUMPTION (NOT FOUND)
    lining_heats: tuple[float, float] = (100, 350)
    # one forced reline per 100-350 heats [ALLIED p.3; vendor pages, SECONDARY]; the furnace is then down
    # for the rest of the day (ASSUMPTION: reline downtime NOT FOUND)
    mould_stops_per_day: float = 0.2
    # ASSUMPTION (NOT FOUND): a sand plant or moulding stop about once a week
    mould_stop_min: tuple[float, float] = (15, 60)
    # ASSUMPTION (NOT FOUND)
    replan_late_min: float | None = None
    # Galai re-plans on events (a trip, a power cut, a moulding stop, a furnace down, the supervisor's
    # "something changed"), not on drift: re-plans for a heat running late put the day's last heats later
    # than the floor runs them and cost heats on Agra and Kolhapur small (P17 diagnosis, docs/PRODUCT.md
    # 7.10). Drift is handled on the floor (a heat starts when its furnace is free). A number of minutes
    # late restores the drift trigger, for comparison only
    overtime_min: float = 60
    # ASSUMPTION: a heat pushed late still runs if it taps within 1 h of the shift's end (the crew stays to
    # pour it, and the base load runs until it does); later than that it is not melted. Same for every policy;
    # plans themselves never use it
    usual_on_mould_stop: str = "catch_up"
    # ASSUMPTION (NOT FOUND): what a shop with no re-plan does with the heats after a moulding stop.
    # "push_all": every heat due to pour at or after the stop's start moves later by the stop's length.
    # "catch_up": no heat is moved; each goes when the floor's moulding line will have its moulds
    # (moulding.FloorLine: the planner's line, at most mould_cap_factor x its pace), so the floor pours
    # from the moulds already waiting and then catches up as fast as the line allows (the default).
    # Applies to the usual day and the plan run as written, never to re-plans. In every arm the floor
    # keeps the line's moulds either way.
    # Swept: docs/METHODOLOGY.md section 7 states both rules and what each does to the fleet's figures

    def __post_init__(self):
        if self.usual_on_mould_stop not in MOULD_STOP_RULES:
            raise ValueError(f"usual_on_mould_stop is one of {MOULD_STOP_RULES}, not {self.usual_on_mould_stop!r}")

    def to_dict(self) -> dict:
        # every field, the moulding-stop rule included, so the data says which rule it was built with
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


DEDICATED_FEEDER = {"outages_per_month": (0.0, 0.0)}    # D5: 0 outages on dedicated 33 kV feeders
TONNAGE_SPREAD = 0.10   # ASSUMPTION: a month's good tonnage x U(1 - 0.10, 1 + 0.10), in the year before Galai
                        # (year) and in every simulated month after it (views.galai_month)


@dataclass
class DayDraw:
    """One day's disturbances, the same for every policy. Slots on the plan's timeline."""
    factors: list[list[float]]                        # [furnace][n-th heat it starts today]
    outages: list[tuple[int, int]]                    # (from slot, until slot)
    trips: list[tuple[int, int, int]]                 # (furnace, from, until)
    reline: list[tuple[int, int]]                     # (furnace, after its n-th tap today, 1-based)
    mould_stops: list[tuple[int, int]]


def _poisson(rng: random.Random, lam: float) -> int:
    n, p, limit = 0, rng.random(), math.exp(-lam)
    while p > limit:
        n += 1
        p *= rng.random()
    return n


def draw_day(rng: random.Random, shop: Shop, window, dist: Disturbances, heats_per_furnace: list[float]) -> DayDraw:
    o, end = window[0][0], window[-1][1]
    nf = shop.n_furnaces
    factors = [[rng.uniform(*dist.heat_time) for _ in range(64)] for _ in range(nf)]

    def spell(lo_min, hi_min, a=o, b=end):
        t = rng.uniform(a * 15, b * 15)
        d = rng.uniform(lo_min, hi_min)
        return int(t // 15), max(int(t // 15) + 1, math.ceil((t + d) / 15))

    outages = []
    lam = rng.uniform(*dist.outages_per_month) / 30          # per calendar day, any hour
    for _ in range(_poisson(rng, lam)):
        a, b = spell(*dist.outage_min, o - SLOTS + (end - o), end)   # a day's 24 h ending at the shift's end
        if b > o:
            outages.append((max(a, o), b))
    trips = []
    for f in range(nf):
        if all(k is None for k in shop.kinds[f]):
            continue
        for _ in range(_poisson(rng, dist.trips_per_furnace_day)):
            a, b = spell(*dist.trip_min)
            trips.append((f, a, b))
    reline = []
    mean_life = sum(dist.lining_heats) / 2
    for f, n in enumerate(heats_per_furnace):
        if n > 0 and rng.random() < n / mean_life:
            reline.append((f, rng.randint(1, max(1, round(n)))))
    mould = [spell(*dist.mould_stop_min) for _ in range(_poisson(rng, dist.mould_stops_per_day))]
    return DayDraw(factors, sorted(outages), sorted(trips, key=lambda x: x[1]), reline, sorted(mould))


# ---------------------------------------------------------------- one heat as it runs
def realised_draw(shop: Shop, h: Heat, factor: float, elasticity: float) -> tuple[float, ...]:
    """kW per slot of a heat whose draw takes `factor` times its usual time.
    Its energy moves by elasticity x (factor - 1) (BEE_MAP p.137); the furnace
    never draws above its usual top kW, so a fast heat is only as fast as its
    energy allows. factor 1 gives the planned draw exactly."""
    k = shop.kind(h)
    if factor == 1.0:
        return k.kw_slots
    top = k.kw
    minutes_nom = k.kwh / top * 60
    kwh = k.kwh * (1 + elasticity * (factor - 1))
    minutes = max(minutes_nom * factor, kwh / top * 60)
    slots = max(1, math.ceil(round(minutes / 15, 9)))
    return _shape(kwh, top, slots, "rated")


@dataclass
class Ran:
    """A heat that started today, as it ran."""
    id: str
    furnace: int
    grade: int
    first: int                  # first busy slot (lining re-heat if cold)
    start: int                  # draw start
    kw: dict[int, float]        # slot -> kW actually drawn
    hold: int
    tap: int                    # tap instant (slot), as it ran
    free: int                   # furnace free again
    cold: bool
    nominal_free: int           # when the plan's numbers said it would be free
    cut: int | None = None      # slot an outage or trip cut it
    pre: frozenset = frozenset()   # slots of the lining re-heat
    hold_slots: frozenset = frozenset()
    poured: bool = False        # its metal is in moulds (moulding.FloorLine)
    mould_wait: int = 0         # slots it held its metal for moulds


@dataclass
class Pending:
    id: str
    furnace: int
    grade: int
    hold: int
    first: int                  # planned first busy slot
    start: int                  # planned draw start
    remelt: bool = False


@dataclass
class DayResult:
    policy: str
    kw: list[float]                      # 96 clock slots
    tapped: int
    target: int
    cut: int
    replans: int = 0
    replan_failures: int = 0
    late_slots: int = 0
    overtime_slots: int = 0
    cold_starts: int = 0
    hold_slots: int = 0
    tonnes: float = 0.0
    furnace_kwh: float = 0.0             # melt, re-heat, holding and cut heats: everything but base and standby
    furnace_kw: list[float] = field(default_factory=list)   # 96 clock slots, furnaces only
    kwh_by_cause: dict = field(default_factory=dict)        # melt (warm draw of tapped heats), cold_start, holding, lost
    seconds: float = 0.0
    events: list[str] = field(default_factory=list)
    replan_log: list[dict] = field(default_factory=list)   # solver outcome of each re-plan
    replan_wall_s: list[float] = field(default_factory=list)   # wall time of each replan() call, failures included
    mould_wait_slots: int = 0                              # slots heats held their metal for moulds (moulding.FloorLine)
    moulds_scrapped_t: float = 0.0                         # moulds that waited past the buffer and were made again


def furnace_order(policy: str, own: int, late: bool, own_down: bool, n_furnaces: int) -> list[int]:
    """The furnaces a pending heat may start on now, its own first (_Day._furnace_order; the pilot's
    minute-level floor, pilot_day, calls it too): another furnace when its own is down, under the static
    policies for every heat, under re-planning only for a heat melted late (`late`: a re-melt, or one
    the re-plan could not fit)."""
    order = [own]
    if (policy != "replan" or late) and own_down:
        order += [f for f in range(n_furnaces) if f != own]
    return order


# ---------------------------------------------------------------- the day
class _Day:
    def __init__(self, profile: ShopProfile, shop: Shop, window, tariff: dict, month: int | None,
                 draw: DayDraw, dist: Disturbances, policy: str, standby_kw: float | None = None,
                 plan: dict | None = None, live_limit: float = LIVE_LIMIT_S, max_replans: int = 10,
                 md_before_kva: float | None = None, node_limit: int | None = None):
        self.profile, self.shop, self.window, self.tariff, self.month = profile, shop, window, tariff, month
        self.draw, self.dist, self.policy, self.plan = draw, dist, policy, plan
        self.live_limit, self.max_replans = live_limit, max_replans
        self.o, self.end = window[0][0], window[-1][1]
        self.last = self.end + round(dist.overtime_min / 15)     # latest tap
        self.horizon = self.end + 32                     # a started heat may finish past the shift
        self.in_shift = set()
        for a, b in window:
            self.in_shift.update(range(a, b))
        self.standby_kw = profile.off_shift_kw if standby_kw is None else standby_kw
        nf = shop.n_furnaces
        self.free = [None] * nf                          # slot furnace is free again (None: not used today)
        self.started_n = [0] * nf
        self.tapped_n = [0] * nf
        self.off: list[set[int]] = [set() for _ in range(nf)]
        self.no_power: set[int] = set()
        self.ran: list[Ran] = []
        self.pending: list[Pending] = []
        self.result = DayResult(policy, [], 0, 0, 0)
        self.triggered: set[str] = set()
        self.k = 0
        self.guard_kw: float | None = None
        self.cd_kw: float | None = None                # Galai's guard: CD less its headroom, at the plan's PF
        self.base = base_kw_in(shop, window)
        self.md_before_kva = md_before_kva            # the month's counted MD before today
        self.node_limit = node_limit                  # re-plans stop on work, not time (reproducible runs)
        self.floor_kva = demand_floor_kva(tariff, shop.contract_demand_kva)
        excluded = set(tariff["billing_demand"].get("md_excluded_zones", []))
        self.counted = {s for s, z in enumerate(zones(tariff, month or 1)) if z not in excluded}
        self._level: dict[int, float] = {}
        self.line = FloorLine(shop, window, self.last)   # the planner's moulding line, on the floor

    # ---- helpers
    def _id(self) -> str:
        self.k += 1
        return f"R{self.k}"

    def _supply_kw(self, s: int, t: int) -> float:
        return sum(r.kw.get(t, 0.0) for r in self.ran if self.shop.supply_of[r.furnace] == s)

    def _supply_busy(self, s: int, t: int) -> bool:
        return any(r.first <= t < (r.tap if r.cut is None else r.cut)
                   for r in self.ran if self.shop.supply_of[r.furnace] == s)

    def _is_cold(self, f: int, t: int) -> bool:
        return self.free[f] is None or t - self.free[f] >= self.shop.cold_gap_slots

    def _fits(self, p: Pending, f: int, t: int) -> tuple[bool, Ran | None]:
        """Can heat p start its first busy slot at t on furnace f? Returns the Ran it would be."""
        shop = self.shop
        k = shop.kinds[f][p.grade]
        if k is None:
            return False, None
        if self.free[f] is not None and self.free[f] > t:
            return False, None
        cold = self._is_cold(f, t)
        start = t + (k.cold_extra if cold else 0)
        if not cold and t < p.start:
            return False, None                   # a warm heat draws from its planned start
        if cold and t < p.first:
            return False, None
        h = Heat(f, start, p.grade, p.hold)
        if start + k.power_slots + p.hold > self.last:
            return False, None                   # would tap after the overtime allowance: it does not start
        if t in self.no_power or t in self.off[f]:
            return False, None
        draw = realised_draw(shop, h, self.draw.factors[f][min(self.started_n[f], 63)], self.dist.heat_energy_elasticity)
        kw: dict[int, float] = {}
        if cold:
            for i, v in enumerate(k.cold_pre_kw):
                kw[t + i] = v
        for i, v in enumerate(draw):
            kw[start + i] = v
        tap = start + len(draw) + p.hold
        for i in range(p.hold):
            kw[start + len(draw) + i] = k.hold_kw
        if self.guard_kw is not None and tap + 2 <= self.last:
            # Delayed heats wait rather than lift the month's billed demand, while waiting
            # still lets them tap in time. The level is the highest of the day's planned
            # peak, the month's MD so far and the billing-demand floor (kVA up to it is
            # billed anyway), in the slots the billing demand counts. Every policy, the
            # same rule (row 3b; was the planned peak alone, in every slot)
            level = self._guard_level(t)
            for x, v in kw.items():
                if x % SLOTS not in self.counted:
                    continue
                load = v + sum(r.kw.get(x, 0.0) for r in self.ran)
                load += self.base if x in self.in_shift and x not in self.no_power else 0.0
                if load > level + 1e-6:
                    return False, None
        if self.cd_kw is not None and tap + 2 <= self.last:
            # Galai's supervisor also keeps the contract demand's headroom (params.CD_HEADROOM_PCT,
            # the plan's cap) in every slot, as an MD controller's set point; the usual day does not
            for x, v in kw.items():
                load = v + sum(r.kw.get(x, 0.0) for r in self.ran)
                load += self.base if x in self.in_shift and x not in self.no_power else 0.0
                if load > max(self.cd_kw, self._running_kw(x)) + 1e-6:
                    return False, None
        s = shop.supply_of[f]
        kind, cap = shop.supplies[s]
        if kind == "changeover":
            if any(self._supply_busy(s, x) for x in range(t, tap)):
                return False, None
        elif any(self._supply_kw(s, x) + v > cap + 1e-6 for x, v in kw.items()):
            return False, None
        if not self.line.ready_by(t, tap, k.t, self._melting(), self._waiting(t, p)):
            return False, None                   # its moulds would not be ready when it taps
        nominal_free = start + k.power_slots + p.hold + k.recharge_slots
        return True, Ran(p.id, f, p.grade, t, start, kw, p.hold, tap, tap + k.recharge_slots, cold, nominal_free,
                         pre=frozenset(range(t, start)) if cold else frozenset(),
                         hold_slots=frozenset(range(start + len(draw), tap)))

    # ---- the moulding line (moulding.FloorLine)
    def _tonnes(self, f: int, g: int) -> float:
        k = self.shop.kinds[f][g] or next(ks[g] for ks in self.shop.kinds if ks[g] is not None)
        return k.t

    def _melting(self) -> list[tuple[int, float]]:
        """(tap slot, tonnes) of the heats started and not yet poured."""
        return [(r.tap, self._tonnes(r.furnace, r.grade)) for r in self.ran if r.cut is None and not r.poured]

    def _waiting(self, t: int, but: Pending | None = None) -> list[tuple[int, float]]:
        """(soonest tap slot, tonnes) of the heats still to start, at their planned times or now if late."""
        out = []
        for p in self.pending:
            if p is but:
                continue
            k = self.shop.kinds[p.furnace][p.grade]
            out.append((max(p.start, t) + (k.power_slots if k else 0) + p.hold, self._tonnes(p.furnace, p.grade)))
        return out

    def _pour(self, t: int) -> None:
        """Heats tapping at t pour into the line's moulds; a heat whose moulds are not ready holds
        its metal one more slot, at holding power. Past the overtime the line makes no more, and
        what is still melting is poured as it is."""
        for r in sorted((r for r in self.ran if r.cut is None and not r.poured and r.tap <= t), key=lambda r: r.tap):
            q = self._tonnes(r.furnace, r.grade)
            if self.line.pour(t, q) or t >= self.last:
                r.poured = True
                continue
            r.kw[t] = self.shop.kinds[r.furnace][r.grade].hold_kw
            r.hold_slots = r.hold_slots | {t}
            r.tap, r.free, r.mould_wait = t + 1, r.free + 1, r.mould_wait + 1
            self.free[r.furnace] = max(self.free[r.furnace] or 0, r.free)
            self.result.mould_wait_slots += 1

    def _make(self, t: int) -> None:
        self.line.make(t, [(max(x, t), q) for x, q in self._melting()] + self._waiting(t + 1))

    def _start(self, r: Ran, p: Pending) -> None:
        self.ran.append(r)
        self.free[r.furnace] = r.free
        self.started_n[r.furnace] += 1
        self.result.late_slots += max(0, r.first - p.first)

    def _cut(self, r: Ran, t: int) -> None:
        r.cut = t
        r.kw = {s: v for s, v in r.kw.items() if s < t}
        self.free[r.furnace] = t
        self.result.cut += 1

    # ---- disturbances at slot t
    def _events(self, t: int) -> list[dict]:
        """Apply what happens at t; return the changes to tell the re-planner."""
        shop, out = self.shop, []
        for a, b in self.draw.outages:
            if a == t:
                self.no_power.update(range(a, b))
                self.line.stop(a, b)
                out.append({"kind": "power_cut", "from": a, "until": b})
                self.result.events.append(f"outage {a}-{b}")
                for r in self.ran:
                    if r.cut is None and r.first <= t < r.tap:
                        self._cut(r, t)
                        self._remelt(r, b)
        for f, a, b in self.draw.trips:
            if a == t:
                self.off[f].update(range(a, b))
                out.append({"kind": "furnace_down", "furnace": self.profile.furnaces[f].id, "from": a, "until": b})
                self.result.events.append(f"trip {self.profile.furnaces[f].id} {a}-{b}")
                for r in self.ran:
                    if r.furnace == f and r.cut is None and r.first <= t < r.tap:
                        self._cut(r, t)
                        self._remelt(r, b)
        for f, n in self.draw.reline:
            done = sorted((r for r in self.ran if r.furnace == f and r.cut is None and r.tap <= t), key=lambda r: r.tap)
            if len(done) == n and done[-1].tap == t:
                self.off[f].update(range(t, self.horizon))
                out.append({"kind": "furnace_down", "furnace": self.profile.furnaces[f].id, "from": t})
                self.result.events.append(f"reline {self.profile.furnaces[f].id} from {t}")
        for a, b in self.draw.mould_stops:
            if a == t:
                self.line.stop(a, b)
                out.append({"kind": "mould_line_stop", "from": a, "until": b})
                self.result.events.append(f"mould stop {a}-{b}")
                if self.policy != "replan":
                    self._push_pending(a, b - a)
        return out

    def _remelt(self, r: Ran, at: int) -> None:
        """The cut heat's charge melts again, from cold (planning.replan's rule).
        Under re-planning the re-planner places it; if it cannot, this stands."""
        self.pending.append(Pending(self._id(), r.furnace, r.grade, 0, at, at, remelt=True))

    def _push_pending(self, at: int, d: int) -> None:
        """Without a re-plan, a moulding stop delays the heats after it (Disturbances.usual_on_mould_stop, ASSUMPTION)."""
        for p in self.pending:
            k = self.shop.kinds[p.furnace][p.grade]
            s = mould_stop_shift(self.dist.usual_on_mould_stop, p.start + (k.power_slots if k else 0) + p.hold, at, at + d)
            p.first += s
            p.start += s

    # ---- re-planning
    def md_so_far(self, t: int) -> float:
        """The month's counted MD (kVA) before slot t: earlier days, and today's load as it ran."""
        kw = [0.0] * SLOTS
        for x in range(self.o, t):
            if x in self.in_shift and x not in self.no_power:
                kw[x % SLOTS] += self.base
        for r in self.ran:
            for x, v in r.kw.items():
                if x < t:
                    kw[x % SLOTS] += v
        today = counted_md_kva(self.tariff, kw, self.shop.pf, self.month)
        return max(today, self.md_before_kva or 0.0)

    def _guard_level(self, t: int) -> float:
        """kW a delayed heat may lift the load to at slot t without raising the month's bill."""
        if t not in self._level:
            billed = max(self.md_so_far(t), self.floor_kva) * self.shop.pf
            self._level = {t: max(self.guard_kw, billed)}
        return self._level[t]

    def _replan(self, t: int, changes: list[dict]) -> None:
        if self.result.replans + self.result.replan_failures >= self.max_replans:
            return
        prof = self.profile
        extra = []
        for r in self.ran:   # a heat running long holds its furnace past the plan's numbers (ASSUMPTION: known exactly)
            if r.cut is None and r.free > r.nominal_free:
                extra.append({"kind": "furnace_down", "furnace": prof.furnaces[r.furnace].id,
                              "from": r.nominal_free, "until": r.free})
        actual = {"kind": "actual", "heats": [
            {"id": r.id, "furnace": prof.furnaces[r.furnace].id, "start": r.start,
             "grade": prof.grades[r.grade].name, "hold_min": r.hold * 15, "cut": r.cut} for r in self.ran]}
        t0 = time.perf_counter()
        try:
            new = replan(self.plan, t, changes + extra + [actual], profile=prof, tariff=self.tariff,
                         time_limit=self.live_limit, why=False, md_so_far_kva=self.md_so_far(t),
                         node_limit=self.node_limit)
        except (RuntimeError, ValueError) as e:
            self.result.replan_failures += 1
            self.result.replan_wall_s.append(time.perf_counter() - t0)
            self.result.events.append(f"re-plan failed at {t}: {str(e)[:80]}")
            return
        self.result.replan_wall_s.append(time.perf_counter() - t0)
        self.result.replans += 1
        sv = new["solver"]
        self.result.replan_log.append({"t": t, "proven": sv["proven_optimal"], "gap": sv["mip_gap"],
                                       "seconds": sv["seconds"], "heats": len(new["heats"]),
                                       "shortfall": new["shortfall"], "energy_guard": sv.get("energy_guard")})
        self.plan = new
        if self.guard_kw is not None:
            self.guard_kw = max(self.guard_kw, max(new["numbers"]["load_kw"]))
            self._level = {}
        self.pending = [Pending(h["id"], self._fi(h["furnace"]), self._gi(h["grade"]), h["hold_min"] // 15,
                                h["first_slot"], h["start_slot"]) for h in new["heats"] if h["status"] == "planned"]
        # A heat the re-plan could not fit (it keeps every rule, the moulds' freshness included) is
        # melted as soon as a furnace can take it, late, as the static policies do with a late heat:
        # on a furnace that is up now (a relined or tripped one cannot start it), else the soonest free
        want = [hi for _lo, hi in ((t["min"], t["target"]) for t in new["targets"])]
        have = [sum(1 for r in self.ran if r.cut is None and r.grade == g) + sum(1 for p in self.pending if p.grade == g)
                for g in range(len(want))]
        for g, (w, h) in enumerate(zip(want, have)):
            for i in range(max(0, w - h)):
                f = min(range(self.shop.n_furnaces),
                        key=lambda f: (self.shop.kinds[f][g] is None, t in self.off[f], self.free[f] or 0, f))
                self.pending.append(Pending(self._id(), f, g, 0, t, t, remelt=True))

    def _furnace_order(self, p: Pending, t: int) -> list[int]:
        """Furnaces heat p may start on at slot t, its own first. The supervisor uses another furnace
        when its own is down: under the static policies for every heat; under re-planning the plan's
        heats are already on live furnaces, so only a heat melted late (a re-melt, or one the re-plan
        could not fit) whose furnace has since gone down. The shop simulator and the rig (LiveDay)
        both start heats through this."""
        return furnace_order(self.policy, p.furnace, p.remelt, t in self.off[p.furnace], self.shop.n_furnaces)

    def _fi(self, fid: str) -> int:
        return next(i for i, f in enumerate(self.profile.furnaces) if f.id == fid)

    def _gi(self, name: str) -> int:
        return next(i for i, g in enumerate(self.profile.grades) if g.name == name)

    # ---- run
    def _running_kw(self, x: int) -> float:
        """kW at slot x from what has already started, with the base load: a guard cannot undo it."""
        load = sum(r.kw.get(x, 0.0) for r in self.ran)
        return load + (self.base if x in self.in_shift and x not in self.no_power else 0.0)

    def run(self, heats: list[Pending], guard_kw: float | None = None) -> DayResult:
        t0 = time.perf_counter()
        self.guard_kw = guard_kw
        if guard_kw is not None and self.policy != "usual":
            self.cd_kw = self.shop.cd_cap_kva * self.shop.pf
        self.pending = list(heats)
        self.result.target = len(heats)
        for t in range(self.o, self.horizon):
            changes = self._events(t)
            if self.policy == "replan":
                late = [p for p in self.pending if self.dist.replan_late_min is not None and not p.remelt
                        and (p.id, p.first) not in self.triggered and t - p.first >= self.dist.replan_late_min / 15]
                for p in late:
                    self.triggered.add((p.id, p.first))
                if changes or late:
                    if not changes:
                        self.result.events.append(f"late {late[0].id} at {t}")
                    self._replan(t, changes)
            self._pour(t)
            # start what can start, earliest planned first
            for p in sorted(self.pending, key=lambda p: (p.first, p.furnace)):
                for f in self._furnace_order(p, t):
                    ok, r = self._fits(p, f, t)
                    if ok:
                        self._start(r, p)
                        self.pending.remove(p)
                        break
            self._make(t)
            # a heat that can no longer tap inside the shift is dropped
            self.pending = [p for p in self.pending
                            if t + 1 + (self.shop.kinds[p.furnace][p.grade].power_slots
                                        if self.shop.kinds[p.furnace][p.grade] else 0) + p.hold <= self.last]
        return self._close(time.perf_counter() - t0)

    def _close(self, seconds: float) -> DayResult:
        shop, res = self.shop, self.result
        kw = [0.0] * SLOTS
        base = base_kw_in(shop, self.window)
        last_tap = max((r.tap for r in self.ran if r.cut is None), default=self.end)
        res.overtime_slots = max(0, last_tap - self.end)
        for t in range(self.o, self.o + SLOTS):
            if t in self.in_shift or self.end <= t < last_tap:
                if t not in self.no_power:
                    kw[t % SLOTS] += base
            elif t not in self.no_power:
                kw[t % SLOTS] += self.standby_kw
        tonnes, fkwh, fkw = 0.0, 0.0, [0.0] * SLOTS
        cause = {"melt": 0.0, "cold_start": 0.0, "holding": 0.0, "lost": 0.0}
        for r in self.ran:
            for s, v in r.kw.items():
                kw[s % SLOTS] += v
                fkw[s % SLOTS] += v
                fkwh += v * SLOT_H
                c = ("lost" if r.cut is not None else "cold_start" if s in r.pre
                     else "holding" if s in r.hold_slots else "melt")
                cause[c] += v * SLOT_H
            if r.cut is None:
                res.tapped += 1
                tonnes += shop.kinds[r.furnace][r.grade].t
                res.hold_slots += r.hold
            res.cold_starts += r.cold
        res.kwh_by_cause = cause
        res.moulds_scrapped_t = self.line.scrapped
        res.kw, res.tonnes, res.furnace_kwh, res.furnace_kw, res.seconds = kw, tonnes, fkwh, fkw, seconds
        return res


def _pending_from_schedule(schedule: list[Heat], shop: Shop, window) -> list[Pending]:
    from .evaluate import cold_starts
    sched = [on_timeline(h, window) for h in schedule]
    cold = set(cold_starts(sched, shop))
    out = []
    for i, h in enumerate(sorted(sched, key=lambda h: (h.start, h.furnace))):
        lead = shop.kind(h).cold_extra if h in cold else 0
        out.append(Pending(f"U{i + 1}", h.furnace, h.grade, h.hold, h.start - lead, h.start))
    return out


def _pending_from_plan(plan: dict, profile: ShopProfile) -> list[Pending]:
    fi = {f.id: i for i, f in enumerate(profile.furnaces)}
    gi = {g.name: i for i, g in enumerate(profile.grades)}
    return [Pending(h["id"], fi[h["furnace"]], gi[h["grade"]], h["hold_min"] // 15, h["first_slot"], h["start_slot"])
            for h in plan["heats"]]


def run_day(profile: ShopProfile, tariff: dict, policy: str, draw: DayDraw, dist: Disturbances,
            month: int | None = None, plan: dict | None = None, schedule: list[Heat] | None = None,
            standby_kw: float | None = None, live_limit: float = LIVE_LIMIT_S, guard: bool = False,
            md_before_kva: float | None = None, replan_node_limit: int | None = None) -> DayResult:
    """One disturbed day under one policy. "usual" runs `schedule` (default:
    the B2 baseline); "plan" and "replan" run `plan` (a planning.plan_day dict).
    md_before_kva: the month's counted MD before today, for the re-planner.
    replan_node_limit: re-plans stop after that many branch-and-bound nodes
    instead of at live_limit, so the day is the same on any machine load
    (offline reports); None: the live wall-clock budget.
    guard: a late heat waits rather than lift the month's billed demand above
    max(the day's planned peak, the month's MD so far, the floor), as long as
    it can still tap in time; without it, it starts as soon as the supply has
    room. Both are reported: neither supervisor behaviour is sourced. Galai's
    supervisor view shows the alert that makes the guard possible
    (planning.md_alert)."""
    shop = from_profile(profile)
    window = [tuple(w) for w in window_of(profile.shifts)]
    if policy == "usual":
        schedule = schedule if schedule is not None else as_moulds_come(shop, window)
        heats = _pending_from_schedule(schedule, shop, window)
        peak = max(load_kw([on_timeline(h, window) for h in schedule], shop, window))
    elif policy in ("plan", "replan"):
        heats = _pending_from_plan(plan, profile)
        peak = max(plan["numbers"]["load_kw"])
    else:
        raise ValueError(f"unknown policy {policy}")
    d = _Day(profile, shop, window, tariff, month, draw, dist, policy, standby_kw, plan, live_limit,
             md_before_kva=md_before_kva, node_limit=replan_node_limit)
    return d.run(heats, peak if guard else None)


def score_day(res: DayResult, profile: ShopProfile, tariff: dict, month: int | None) -> dict:
    """The evaluator's numbers for a realised day."""
    shop = from_profile(profile)
    nominal_t = sum(shop.kinds[f][g].t for f, g in shop.heat_list)
    good_t = shop.good_t_day * res.tonnes / nominal_t
    sc = score_load(res.kw, shop.pf, tariff, good_t, month, cold_starts=res.cold_starts, hold_slots=res.hold_slots)
    return {"policy": res.policy, "energy_rs": sc.cost, "kwh": sc.kwh, "tco2": sc.co2_flat / 1e3,
            "good_t": good_t, "rs_t": sc.cost_t, "kwh_t": sc.kwh_t, "tco2_t": sc.co2_flat_t / 1e3,
            "peak_kva": sc.peak_kva, "tapped": res.tapped, "target": res.target,
            "short": max(0, res.target - res.tapped), "cut": res.cut, "replans": res.replans,
            "replan_failures": res.replan_failures, "late_min": res.late_slots * 15, "overtime_min": res.overtime_slots * 15,
            "cold_starts": res.cold_starts, "seconds": res.seconds, "replan_wall_s": res.replan_wall_s,
            # the energy guard on each re-plan (row X13): re-plans whose plan is over the usual day's cap, and
            # by how many cold starts (a change that leaves a furnace idle long enough forces one)
            "guard_over": sum(1 for r in res.replan_log if r.get("energy_guard") and not r["energy_guard"]["held"]),
            "guard_cold_over": sum(r["energy_guard"]["cold_starts_over"] for r in res.replan_log
                                   if r.get("energy_guard"))}


# ---------------------------------------------------------------- calendars
def operating_dates(start: dt.date, n_months: int, days_per_month: int) -> list[list[dt.date]]:
    """Per calendar month, the first `days_per_month` days that are not Sundays
    (ASSUMPTION: Sunday is the weekly off; the rest of the year's off days fall
    at the month's end)."""
    out, y, m = [], start.year, start.month
    for _ in range(n_months):
        days = [dt.date(y, m, d) for d in range(1, calendar.monthrange(y, m)[1] + 1)]
        out.append([d for d in days if d.weekday() != 6][:days_per_month])
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def _rng(*key) -> random.Random:
    return random.Random("|".join(map(str, key)))


def _heats_per_furnace(shop: Shop) -> list[float]:
    n = [0.0] * shop.n_furnaces
    for f, _g in shop.heat_list:
        n[f] += 1
    return n


# ---------------------------------------------------------------- a pre-Galai year (bills and meter series)
def year(profile: ShopProfile, tariff: dict, start: str = "2025-04", months: int = 12, seed: int = 0,
         dist: Disturbances | None = None, standby_kw: float | None = None, tonnage_spread: float = TONNAGE_SPREAD,
         pf_sd: float = 0.01, meter_noise: float = 0.005) -> dict:
    """A unit's year before Galai: every operating day run as the usual day
    (B2) through the simulator, monthly tonnage varied, then metered and
    billed. Returns the 15-minute meter series, one bill record per month
    (evaluate.month_bill, labelled synthetic) and the truth the bills came
    from, for the calibration test.

    The tonnage on each bill is the good castings the tapped heats made
    (tonnes tapped x casting yield), so whole heats that melt a little more
    than the month's target show up as more castings.

    ASSUMPTIONs: monthly good tonnage x U(1 - spread, 1 + spread); billed PF
    per month N(profile PF, pf_sd) capped at 0.995; meter noise N(0, 0.5%) on
    each 15-minute reading (class 0.5S meters are within 0.5% at load); the
    standby load (lights, offices, cooling water pumps) runs outside the shift
    and on days off."""
    dist = dist or Disturbances()
    standby_kw = profile.off_shift_kw if standby_kw is None else standby_kw
    s0 = dt.date.fromisoformat(start + "-01")
    window = [tuple(w) for w in window_of(profile.shifts)]
    days_per_month = round(profile.operating_days / 12)
    cal = operating_dates(s0, months, days_per_month)
    rng = _rng("year", profile.name, tariff["id"], seed)
    kwh_rows, kvah_rows = [], []
    bills, history, truth = [], [], []
    ins = {x % SLOTS for x in window_slots(window)}
    off_kwh, off_h = 0.0, 0.0
    for mi, op in enumerate(cal):
        y, m = op[0].year, op[0].month
        u = rng.uniform(1 - tonnage_spread, 1 + tonnage_spread)
        prof_m = replace(profile, good_t_month=profile.good_t_month * u)
        shop_m = from_profile(prof_m)
        usual = as_moulds_come(shop_m, window)
        pf = min(0.995, rng.gauss(profile.pf, pf_sd))
        op_set = set(op)
        days_kw, good_t, fkwh, melt_by_slot = [], 0.0, 0.0, [0.0] * SLOTS
        cause = {"melt": 0.0, "cold_start": 0.0, "holding": 0.0, "lost": 0.0}
        for d in range(1, calendar.monthrange(y, m)[1] + 1):
            date = dt.date(y, m, d)
            if date in op_set:
                draw = draw_day(_rng("day", profile.name, seed, date), shop_m, window, dist, _heats_per_furnace(shop_m))
                res = run_day(prof_m, tariff, "usual", draw, dist, m, schedule=usual, standby_kw=standby_kw)
                # the bill's tonnage is what was dispatched: castings from the metal actually tapped
                # (whole heats; the yield applies to every tonne), not the month's target
                good_t += res.tonnes / prof_m.metal_per_good_t
                fkwh += res.furnace_kwh
                for c, v in res.kwh_by_cause.items():
                    cause[c] += v
                kw = res.kw
                for s in range(SLOTS):
                    melt_by_slot[s] += res.furnace_kw[s]
            else:
                kw = [standby_kw] * SLOTS
            off_kwh += sum(v for x, v in enumerate(kw) if x not in ins) * SLOT_H
            off_h += (SLOTS - len(ins)) * SLOT_H
            kw = [max(0.0, v * (1 + rng.gauss(0, meter_noise))) for v in kw]
            days_kw.append(kw)
            kwh_rows.extend(v * SLOT_H for v in kw)
            kvah_rows.extend(v * SLOT_H / pf for v in kw)
        rec, basis = month_bill(tariff, f"{y:04d}-{m:02d}", days_kw, pf, profile.contract_demand_kva, history,
                                tonnage=good_t, operating_days=len(op))
        history.append(basis)
        bills.append(rec)
        from .tariff import zones
        zone = zones(tariff, m)
        share: dict[str, float] = {}
        for z, v in zip(zone, melt_by_slot):
            share[z] = share.get(z, 0.0) + v
        tot = sum(share.values()) or 1.0
        truth.append({"month": rec["month"], "good_t": good_t, "furnace_kwh": fkwh, "kwh_by_cause": cause,
                      "melt_kwh_per_good_t": cause["melt"] / good_t if good_t else None,
                      "furnace_kwh_per_good_t": fkwh / good_t if good_t else None,
                      "pattern": {z: v / tot for z, v in share.items()}, "pf": pf, "tonnage_factor": u})
    series = {"start": s0.isoformat() + "T00:00", "interval_min": 15, "tz": "Asia/Kolkata",
              "kwh": kwh_rows, "kvah": kvah_rows, "synthetic": True}
    total_t = sum(x["good_t"] for x in truth)
    return {"series": series, "bills": bills, "truth": {
        "months": truth, "base_kw": profile.base_load_kw, "off_shift_kw": standby_kw,
        "off_shift_kw_realised": off_kwh / off_h if off_h else 0.0,
        "melt_kwh_per_good_t": sum(x["kwh_by_cause"]["melt"] for x in truth) / total_t,
        "furnace_kwh_per_good_t": sum(x["furnace_kwh"] for x in truth) / total_t,
        "definitions": {
            "melt_kwh_per_good_t": "warm melt: the draw of heats that tapped, as they ran (slow heats included), "
                                   "per good tonne; no lining re-heat, holding or cut heats",
            "furnace_kwh_per_good_t": "every kWh the furnaces drew (melt, cold starts, holding, heats cut short) "
                                      "per good tonne",
            "off_shift_kw_realised": "average load outside the shift hours over every day of the year, days off "
                                     "included: the standby load plus heats run late into overtime"},
        "melt_kwh_per_t_liquid": profile.grades[0].kwh_per_t, "casting_yield": 1 / profile.metal_per_good_t,
        "disturbances": dist.to_dict()}}


# ---------------------------------------------------------------- policies over disturbed days
POLICIES = ("usual", "plan", "replan")


def standing_plans(profile: ShopProfile, tariff: dict, months, time_limit: float = 120.0) -> dict[int, dict]:
    """Galai's standing plan for each month's ToD season, solved offline (docs/PRODUCT.md 7.1, live solving)."""
    return {m: plan_day(profile, tariff, None, {}, time_limit=time_limit, why=False, month=m) for m in sorted(set(months))}


def disturbed_days(profile: ShopProfile, tariff: dict, dates: list[dt.date], plans: dict[int, dict], seed: int = 0,
                   dist: Disturbances | None = None, standby_kw: float | None = None,
                   live_limit: float = LIVE_LIMIT_S, guard: bool = False,
                   replan_node_limit: int | None = None, policies: tuple[str, ...] = POLICIES) -> list[dict]:
    """Every policy (or those named) on each date's disturbed day; one row per (date, policy).
    Dates run in order; each policy carries its own month's counted MD from
    day to day (the re-planner is told it), so pass whole months, in order."""
    dist = dist or Disturbances()
    shop = from_profile(profile)
    window = [tuple(w) for w in window_of(profile.shifts)]
    usual = as_moulds_come(shop, window)
    hpf = _heats_per_furnace(shop)
    rows = []
    md: dict[tuple[str, str], float] = {}            # (policy, "YYYY-MM") -> counted MD so far
    for date in dates:
        draw = draw_day(_rng("day", profile.name, seed, date), shop, window, dist, hpf)
        for pol in policies:
            key = (pol, date.isoformat()[:7])
            res = run_day(profile, tariff, pol, draw, dist, date.month, plan=plans.get(date.month),
                          schedule=usual, standby_kw=standby_kw, live_limit=live_limit, guard=guard,
                          md_before_kva=md.get(key), replan_node_limit=replan_node_limit)
            md[key] = max(md.get(key, 0.0), counted_md_kva(tariff, res.kw, profile.pf, date.month))
            row = score_day(res, profile, tariff, date.month)
            row["date"] = date.isoformat()
            row["kw"] = res.kw
            row["events"] = res.events
            rows.append(row)
    return rows


def _q(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    if not xs:
        return float("nan")
    i = (len(xs) - 1) * q
    lo, hi = math.floor(i), math.ceil(i)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def dist_summary(xs: list[float]) -> dict:
    return {"mean": sum(xs) / len(xs), "p5": _q(xs, 0.05), "p25": _q(xs, 0.25), "p50": _q(xs, 0.5),
            "p75": _q(xs, 0.75), "p95": _q(xs, 0.95), "min": min(xs), "max": max(xs), "n": len(xs)}


def summarise(rows: list[dict], profile: ShopProfile, tariff: dict) -> dict:
    """Savings as distributions: per day (energy lines) and per month (whole
    bill, demand charge included, from evaluate.month_bill), each policy
    against the usual day on the same disturbed days."""
    by_date: dict[str, dict[str, dict]] = {}
    for r in rows:
        by_date.setdefault(r["date"], {})[r["policy"]] = r
    days = [by_date[d] for d in sorted(by_date)]
    out: dict = {"days": len(days), "policies": {}}
    for pol in POLICIES:
        rs_t = [(d["usual"]["rs_t"] - d[pol]["rs_t"]) / d["usual"]["rs_t"] * 100 for d in days
                if d[pol]["good_t"] > 0 and d["usual"]["good_t"] > 0]
        kwh_t = [(d["usual"]["kwh_t"] - d[pol]["kwh_t"]) / d["usual"]["kwh_t"] * 100 for d in days
                 if d[pol]["good_t"] > 0 and d["usual"]["good_t"] > 0]
        out["policies"][pol] = {
            "energy_rs_t_saving_pct": dist_summary(rs_t),
            "kwh_t_saving_pct": dist_summary(kwh_t),
            "days_short_pct": 100 * sum(d[pol]["short"] > 0 for d in days) / len(days),
            "heats_short_per_day": sum(d[pol]["short"] for d in days) / len(days),
            "heats_cut_per_day": sum(d[pol]["cut"] for d in days) / len(days),
            "replans_per_day": sum(d[pol]["replans"] for d in days) / len(days),
            "replan_failures_per_day": sum(d[pol]["replan_failures"] for d in days) / len(days),
            "late_min_per_day": sum(d[pol]["late_min"] for d in days) / len(days),
            "overtime_min_per_day": sum(d[pol]["overtime_min"] for d in days) / len(days),
            "rs_t": sum(d[pol]["rs_t"] for d in days) / len(days),
            "kwh_t": sum(d[pol]["kwh_t"] for d in days) / len(days),
            "tco2_t": sum(d[pol]["tco2_t"] for d in days) / len(days),
            "peak_kva": dist_summary([d[pol]["peak_kva"] for d in days]),
            "day_seconds_max": max((d[pol]["seconds"] for d in days), default=0.0),   # simulating the whole day
            "replan_wall_s": dist_summary([x for d in days for x in d[pol]["replan_wall_s"]] or [0.0]),
            "replan_failure_share_pct": 100 * sum(d[pol]["replan_failures"] for d in days)
                                        / max(1, sum(d[pol]["replans"] + d[pol]["replan_failures"] for d in days)),
            "energy_guard_over_share_pct": 100 * sum(d[pol].get("guard_over", 0) for d in days)
                                           / max(1, sum(d[pol]["replans"] for d in days)),
            "energy_guard_cold_over_per_day": sum(d[pol].get("guard_cold_over", 0) for d in days) / len(days),
        }
    # whole bills, month by month
    months: dict[str, list[dict]] = {}
    for d in days:
        months.setdefault(d["usual"]["date"][:7], []).append(d)
    hist = {p: [] for p in POLICIES}
    bills = {p: [] for p in POLICIES}
    for mkey in sorted(months):
        for pol in POLICIES:
            ds = months[mkey]
            rec, basis = month_bill(tariff, mkey, [d[pol]["kw"] for d in ds], profile.pf,
                                    profile.contract_demand_kva, hist[pol],
                                    tonnage=sum(d[pol]["good_t"] for d in ds), operating_days=len(ds))
            hist[pol].append(basis)
            bills[pol].append(rec)
    for pol in POLICIES:
        per_t = [(u["charges"]["total"] / u["tonnage"] - b["charges"]["total"] / b["tonnage"])
                 / (u["charges"]["total"] / u["tonnage"]) * 100 for u, b in zip(bills["usual"], bills[pol])]
        out["policies"][pol]["bill_rs_t_saving_pct"] = dist_summary(per_t)
        out["policies"][pol]["bill_rs_t"] = sum(b["charges"]["total"] for b in bills[pol]) / sum(b["tonnage"] for b in bills[pol])
        out["policies"][pol]["billing_demand_kva"] = sum(b["billing_demand_kva"] for b in bills[pol]) / len(bills[pol])
    out["months"] = len(months)
    return out

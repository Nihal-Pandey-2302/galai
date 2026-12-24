"""The heat scheduler: a mixed integer program at 15-minute resolution.

Decision: which furnace starts a heat of which grade in which slot, and how
long its metal waits before the tap. Constraints are the shop floor's, not the
optimiser's:

  - each grade's tonnes are melted (throughput is preserved)
  - a changeover supply feeds one crucible at a time (melting or holding);
    a shared supply caps the kW of the crucibles on it
  - furnace draw + holding + base load stays inside the contract demand (kVA)
  - a furnace holds one heat at a time (draw, wait, tap and recharge)
  - every heat melts, waits and taps inside a shift; shifts may be split or
    run past midnight
  - every tap needs moulds finished by then; the moulding line runs at most
    `mould_cap_factor` x its uniform rate, a finished mould waits at most
    `mould_buffer_slots`, and the floor holds at most `mould_max_waiting_t`
  - metal may wait up to the grade's `max_hold` slots, drawing holding power;
    a grade that cannot hold (SG iron) taps when the melt ends
  - a heat on a furnace idle >= cold_gap_slots is cold: the lining is re-heated
    first, so more energy and time (same rule as evaluate.cold_starts)
  - (default) identical furnaces take equal heats, within one

Each heat variable x[f, g, i, d] (furnace, grade, start, wait) has a fixed
footprint: kW per slot, supply use, furnace time and tap instant. Its cold
variable c adds what a cold start costs (lining re-heat before the start), so
every row stays linear and coldness never moves a tap.

The objective is the day's bill lines (Rs, duty included; the demand charge
too once the plan can move the billed demand) or CO2 (kg). The schedule is
then scored by evaluate.score, so the solver never reports its own numbers.

A day can differ from the shop's usual one (shop.Day, docs/PRODUCT.md 3.2):
heats as a range with a shortfall penalty, heats already started (fixed), a
furnace down, a power cut, a moulding line stop, nothing new before `now`.

Three families of valid inequalities keep the relaxation tight (row 3; the
archetype's root gap fell from 1.8% to under 0.3% and its solve from ~5 s to
~0.2 s, with the same optimum everywhere):
  - mould windows: tonnes poured in any span are at most what the line can
    make for it, rounded down to whole heats (_mould_cuts)
  - pigeonhole on billed demand: N heats x p full-power slots in fewer counted
    slots forces k heats to draw at once somewhere (md_floor)
  - cliques on a shared-supply cap or the contract demand: loads above half
    the room left cannot run together (_clique)

Time runs from the first shift's start (slot o) for L slots; slot t is clock slot (o + t) % 96.
"""

import math
import time
from dataclasses import dataclass, field, replace
from fractions import Fraction

import pulp

from .evaluate import annualise, hourly_ci, month_demand, score
from .rules import cd_limit_kva, mould_schedule, mould_span, moulds_waiting
from .shop import Day, Heat, Shop, base_kw_in, window_slots
from .tariff import SLOT_H, SLOTS, kwh_price, zones


# HiGHS on one thread is deterministic unless the wall-clock limit stops it, so
# results.json depends only on the inputs. Default: HiGHS's own 0.01%.
MIP_GAP = 1e-4

# The thread rule: every HiGHS solve in a process runs on one thread. HiGHS
# keeps one global thread pool; a single solve with more threads (or PuLP's
# default) makes every later one-thread solve in the process stop at once with
# no plan (row 4 finding; tests/test_milp.py reproduces it). Every solve,
# calibrate's LPs included, gets its solver from highs().
THREADS = 1


def highs(**kw) -> pulp.HiGHS:
    """PuLP's in-memory HiGHS on one thread. The only way Galai builds a solver."""
    if kw.pop("threads", THREADS) != THREADS:
        raise ValueError("HiGHS runs on one thread in Galai (milp.THREADS): see the thread rule in milp.py")
    return pulp.HiGHS(msg=False, threads=THREADS, **kw)


def reset_highs_threads() -> None:
    """Rebuild HiGHS's global thread pool, for a process where something else
    already ran HiGHS on more threads. Not safe while another solve runs."""
    import highspy
    highspy.Highs.resetGlobalScheduler(True)


class _NodeLimitAsIteration:
    """highspy model seen by PuLP with a node-limit stop reported as an
    iteration-limit stop (PuLP 3.3 has no entry for kSolutionLimit)."""

    def __init__(self, model):
        self._m = model

    def __getattr__(self, name):
        return getattr(self._m, name)

    def getModelStatus(self):
        import highspy
        st = self._m.getModelStatus()
        return highspy.HighsModelStatus.kIterationLimit if st == highspy.HighsModelStatus.kSolutionLimit else st


class _HiGHS(pulp.HiGHS):
    """PuLP's in-memory HiGHS, plus a MIP start (PuLP passes warm starts only
    to the command-line solver) and a branch-and-bound node limit: a stop on
    work done, not on the clock, so a run gives the same plan on any machine
    load (row 3c: reproducible offline reports)."""

    def __init__(self, start: dict | None = None, node_limit: int | None = None, **kw):
        if kw.get("threads", THREADS) != THREADS:
            raise ValueError("HiGHS runs on one thread in Galai (milp.THREADS): see the thread rule in milp.py")
        super().__init__(**kw)
        self.start = start or {}
        self.node_limit = node_limit

    def callSolver(self, lp):
        if self.node_limit is not None:
            lp.solverModel.setOptionValue("mip_max_nodes", int(self.node_limit))
        if self.start:
            idx = [v.index for v in self.start]
            lp.solverModel.setSolution(len(idx), idx, [float(self.start[v]) for v in self.start])
        lp.solverModel.run()

    def findSolutionValues(self, lp):
        model = lp.solverModel
        lp.solverModel = _NodeLimitAsIteration(model)
        try:
            return super().findSolutionValues(lp)
        finally:
            lp.solverModel = model


@dataclass
class Plan:
    schedule: list[Heat]
    moulds: list[float]                   # tonnes of moulds finished per slot, from the first shift's start
    status: str
    objective: float
    proven_optimal: bool = True           # False: the time limit stopped HiGHS with a plan in hand
    mip_gap: float | None = 0.0           # HiGHS's final relative gap; None: no bound yet (greedy fallback)
    short: list[int] = field(default_factory=list)   # heats below target, per grade (Day.heats ranges)
    bound: float | None = None            # HiGHS's dual bound: no plan can cost less
    seconds: float = 0.0


class NoPlanInTime(RuntimeError):
    """The time limit stopped HiGHS before it found any plan. `terms` says
    what the objective held, so a plan found another way is priced the same."""

    def __init__(self, bound: float | None, terms: dict | None = None):
        super().__init__("scheduler: no plan found in the time limit")
        self.bound = bound
        self.terms = terms or {}


@dataclass
class _Foot:
    """Where one heat variable puts load, supply use, furnace time and its tap."""
    load: dict[int, float]                # slot -> kW (draw + holding)
    use: list[int]                        # slots the supply is busy (draw + holding)
    busy: list[int]                       # slots the furnace is busy (+ tap and recharge)
    tap: int                              # instant metal is poured
    cost: float                           # Rs (or kg CO2) of the energy


def _footprints(k, i: int, d: int, price: list[float], flat_kwh: float, cold_ok: bool,
                margin: int = 0) -> tuple[_Foot, _Foot]:
    """Warm footprint, and what a cold start adds: the lining re-heat in the
    slots before i (load, supply use, furnace time) and the flat top-up (cost).
    A cold start never moves the tap. `margin` keeps the furnace for that many
    slots more after its recharge (slack for a heat that runs long)."""
    P, e, R = k.power_slots, k.cold_extra, k.recharge_slots
    load = {i + s: v for s, v in enumerate(k.kw_slots)}
    for s in range(d):
        load[i + P + s] = k.hold_kw
    tap = i + P + d
    warm = _Foot(load, list(range(i, tap)), list(range(i, tap + R + margin)), tap,
                 sum(price[t] * v * SLOT_H for t, v in load.items()))
    if not cold_ok:
        return warm, _Foot({}, [], [], tap, 0.0)
    pre = {i - e + s: v for s, v in enumerate(k.cold_pre_kw)}
    cost = sum(price[t] * v * SLOT_H for t, v in pre.items()) + sum(price[i + s] * flat_kwh / P for s in range(P))
    return warm, _Foot(pre, list(pre), list(pre), tap, cost)


def _demand_rs_day(m, shop: Shop, tariff: dict, seasons, excluded, load_kva, o, md_floor=None):
    """Demand charge per operating day, duty included, for a year of identical days.

    The same rule as tariff.annual_billing_demand: per season, billing demand =
    max(MD outside the excluded zones, ratchet % of the highest basis value,
    floor % of contract demand, minimum kVA). Load never exceeds the contract
    demand here, so a ratchet cap at CD never binds. Seasons whose zones count
    the same slots share one MD. Telescopic slabs rise, so the cheaper slab
    fills first without binaries.
    """
    rule = tariff["billing_demand"]
    floor = max(rule["cd_floor_pct"] / 100 * shop.contract_demand_kva, rule.get("min_kva", 0.0))
    basis_kind = rule.get("ratchet_basis", "billing_demand")
    groups: dict[tuple, int] = {}
    for months, z in seasons:
        key = tuple(t for t in load_kva if z[(o + t) % SLOTS] not in excluded)
        groups[key] = groups.get(key, 0) + months
    recorded = None
    if rule.get("ratchet_months") and basis_kind == "recorded_md":
        recorded = pulp.LpVariable("md_all", lowBound=0)
        for e in load_kva.values():
            m += recorded >= e
    bd, basis = [], []
    for k, counted_slots in enumerate(groups):
        counted = pulp.LpVariable(f"md_{k}", lowBound=0)
        b = pulp.LpVariable(f"bd_{k}", lowBound=floor)
        for t in counted_slots:
            m += counted >= load_kva[t]
        if md_floor is not None:
            m += counted >= md_floor(set(counted_slots))
        m += b >= counted
        bd.append(b)
        basis.append({"billing_demand": b, "recorded_md": recorded, "counted_md": counted}[basis_kind])
    if rule.get("ratchet_months"):
        for b in bd:
            for v in basis:
                if v is not b:
                    m += b >= rule["ratchet_pct"] / 100 * v
    duty = 1 + tariff["duty"]["pct"] / 100 * ("demand" in tariff["duty"]["base"])
    rs = []
    dc = tariff["demand_charge"]
    for k, b in enumerate(bd):
        if isinstance(dc, list):
            lo, parts = 0.0, []
            for j, slab in enumerate(dc):
                hi = slab["up_to_kva"]
                p = pulp.LpVariable(f"slab_{k}_{j}", lowBound=0, upBound=None if hi is None else hi - lo)
                parts.append((p, slab["rs"]))
                lo = hi if hi is not None else lo
            m += b == pulp.lpSum(p for p, _ in parts)
            rs.append(pulp.lpSum(r * p for p, r in parts))
        else:
            rs.append(dc * b)
    return pulp.lpSum(months * r for months, r in zip(groups.values(), rs)) * duty / shop.operating_days


def _slabs_above(tariff: dict, threshold: float) -> list[tuple[float | None, float]]:
    """(kVA width or None for no limit, Rs/kVA) of the demand charge above `threshold`, cheapest first."""
    dc = tariff["demand_charge"]
    if not isinstance(dc, list):
        return [(None, dc)]
    out, lo = [], 0.0
    for slab in dc:
        hi = slab["up_to_kva"]
        if hi is None or hi > threshold:
            out.append((None if hi is None else hi - max(lo, threshold), slab["rs"]))
        lo = hi if hi is not None else lo
    return out


def _demand_rise_rs(m, tariff: dict, counted_slots, load_kva, threshold: float, spread: float, md_floor=None):
    """The month so far (shop.Day.demand_threshold_kva): kVA of today's counted
    MD above the threshold, at the monthly demand charge (duty included),
    spread over `spread` days. Telescopic slabs rise, so the cheaper fills
    first without binaries. Same rule as evaluate.month_demand."""
    counted = pulp.LpVariable("md_month", lowBound=0)
    for t in counted_slots:
        m += counted >= load_kva[t]
    if md_floor is not None:
        m += counted >= md_floor(set(counted_slots))
    parts = [(pulp.LpVariable(f"rise_{j}", lowBound=0, upBound=w), r) for j, (w, r) in enumerate(_slabs_above(tariff, threshold))]
    m += pulp.lpSum(p for p, _ in parts) >= counted - threshold
    duty = 1 + tariff["duty"]["pct"] / 100 * ("demand" in tariff["duty"]["base"])
    return pulp.lpSum(r * p for p, r in parts) * duty / spread


def solve(shop: Shop, window, tariff: dict, objective: str = "cost",
          energy_charge: float | None = None, time_limit: float = 900, threads: int = 1,
          start: list[Heat] | None = None, mip_gap: float = MIP_GAP, month: int | None = None,
          day: Day | None = None, deadline: float | None = None, busy_margin: dict | None = None,
          node_limit: int | None = None) -> Plan:
    """The cost- (or CO2-) optimal day.

    `start` seeds HiGHS with a known plan (for a re-plan, the current one); the
    heats of it that still fit are passed and HiGHS completes the rest. `month`
    prices the day in that month's ToD season. `day` carries the day's own
    conditions (shop.Day): heats as a range, heats already started, furnaces
    down, a power cut, a moulding line stop, nothing new before `now`.
    `deadline` (time.perf_counter() value) caps HiGHS's limit at what is left
    after building the model, so a live budget covers the whole call.
    `busy_margin` {(furnace, grade): slots}: a heat not yet started keeps its
    furnace that many slots past its recharge (plans with slack, planning.py).
    `node_limit`: stop after that many branch-and-bound nodes, a limit on work
    rather than time, so the result does not depend on machine load (offline
    runs; keep time_limit and deadline out of reach so the node limit binds).
    """
    t_start = time.perf_counter()
    if threads != THREADS:
        raise ValueError("HiGHS runs on one thread in Galai (milp.THREADS): see the thread rule in milp.py")
    day = day or Day()
    window = sorted(tuple(w) for w in (window or shop.window))
    o = window[0][0]
    L = window[-1][1] - o
    segs = [(a - o, b - o) for a, b in window]
    n = len(window_slots(window))
    in_shift = [any(a <= t < b for a, b in segs) for t in range(L)]
    now = 0 if day.now is None else min(max(day.now - o, 0), L)
    replanning = bool(day.fixed or day.furnace_off or now)

    if objective == "cost":
        w = kwh_price(tariff, shop.pf, energy_charge, month)
    elif objective == "co2":
        w = hourly_ci()
    else:
        raise ValueError(objective)
    # footprints may spill past the shift end, and a started heat's lining re-heat before its start
    price = {t: w[(o + t) % SLOTS] for t in range(-SLOTS, L + SLOTS)}

    F = [f for f, ks in enumerate(shop.kinds) if ks[0] is not None]
    G = range(len(shop.melt_t))
    K = {(f, g): shop.kinds[f][g] for f in F for g in G}
    cap = {f: K[f, 0].t for f in F}
    simple = all(k.max_hold == 0 for k in K.values())
    rel = lambda s: s - o if s >= o else s - o + SLOTS          # a heat's start on this timeline
    off = {f: {s - o for s in day.off(f)} for f in F}
    cut = {s - o for s in day.no_power}
    fixed = {(h.furnace, h.grade, rel(h.start), h.hold) for h in day.fixed}
    followed = {j for j in fixed if any(o_[0] == j[0] and o_[2] > j[2] for o_ in fixed)}   # a later started heat on its furnace
    # a started heat that ran faster (Heat.run, planning.replan's tap-log rebuild) keeps its clipped draw
    run = {(h.furnace, h.grade, rel(h.start), h.hold): h.run for h in day.fixed if h.run}
    m = pulp.LpProblem("galai_heats", pulp.LpMinimize)

    # ---- variables: a heat melts, waits d slots and taps inside one shift
    x, c, foot = {}, {}, {}

    def add(j, first):
        f, g, i, d = j
        k = shop.kind(Heat(f, 0, g, 0, run.get(j, 0)))
        cold_ok = i - k.cold_extra >= first                   # the lining re-heat happens inside the shift
        # slack after every heat, started or tapped, until the next heat on its furnace has started: a re-plan
        # keeps the plan's own slack for the heats still to come (a started heat that kept none, or a tapped
        # one that dropped it, let a re-plan follow it a slot sooner than any plan made ahead could, and price
        # a day with nothing changed below the morning's proven plan). Between two started heats the floor's
        # own record stands
        mg = 0 if j in fixed and j in followed else (busy_margin or {}).get((f, g), 0)
        warm, extra = _footprints(k, i, d, price, shop.cold_start_kwh, cold_ok, mg)
        if j not in fixed:
            if off[f] & set(warm.busy[:len(warm.busy) - mg]) or cut & set(warm.load):
                return
            if cold_ok and (off[f] & set(extra.busy) or cut & set(extra.load)):
                cold_ok = False
                warm, extra = _footprints(k, i, d, price, shop.cold_start_kwh, False, mg)
        name = f"{f}_{i}" if simple and len(G) == 1 else f"{f}_{g}_{i}_{d}"
        x[j] = pulp.LpVariable(f"x_{name}", cat="Binary")
        if j in fixed:
            x[j].lowBound = 1
        foot[j] = (warm, extra)
        # c only adds load, time and cost, so it sits at max(0, x - warm)
        c[j] = pulp.LpVariable(f"c_{name}", lowBound=0, upBound=1 if cold_ok else 0)

    ot = day.overtime_slots
    for (f, g), k in K.items():
        for a, b in segs:
            last_tap = b + (ot if b == L else 0)          # overtime after the last shift (re-plans)
            if b == L and not replanning:
                last_tap -= day.end_slack_slots           # end slack (plans made ahead)
            for i in range(max(a, now), b):
                for d in range(k.max_hold + 1):
                    if i + k.power_slots + d <= last_tap and (f, g, i, d) not in fixed:
                        add((f, g, i, d), max(a, now))
    for j in fixed:                       # as they ran, even if the old plan's window was different
        if j[0] not in F:
            raise RuntimeError(f"scheduler: started heat on furnace {j[0]}, which is not in use today")
        add(j, -SLOTS)
    by_f = {f: [j for j in x if j[0] == f] for f in F}
    n_heats = {f: pulp.lpSum(x[j] for j in by_f[f]) for f in F}

    def per_slot(attr, js):
        """slot -> [(coef, var)] from the warm footprint (on x) and the cold delta (on c)."""
        out: dict[int, list] = {}
        for j in js:
            for src, var in ((foot[j][0], x[j]), (foot[j][1], c[j])):
                vals = getattr(src, attr)
                for t, v in (vals.items() if isinstance(vals, dict) else ((t, 1.0) for t in vals)):
                    out.setdefault(t, []).append((v, var))
        return out

    obj = [foot[j][0].cost * x[j] + foot[j][1].cost * c[j] for j in x]

    # ---- energy guard (row X13, Day.energy_cap_kwh): holding + cold-start kWh, as evaluate.kwh_breakdown
    # counts them (hold_kw per waiting slot; a cold heat's lining re-heat plus the flat top-up), at most the cap
    if day.energy_cap_kwh is not None:
        def _extra_kwh(j):
            f, g, i, d = j
            k = shop.kind(Heat(f, 0, g, 0, run.get(j, 0)))
            return k.hold_kw * d * SLOT_H, sum(k.cold_pre_kw) * SLOT_H + shop.cold_start_kwh
        guard = []
        for j in x:
            hold, cold = _extra_kwh(j)
            if hold:
                guard.append(hold * x[j])
            if c[j].upBound:
                guard.append(cold * c[j])
        m += pulp.lpSum(guard) <= day.energy_cap_kwh + 1e-6, "energy_guard"

    # ---- load per slot, for supplies, the contract demand and the demand charge
    base_kva = base_kw_in(shop, window) / shop.pf
    smallest = min(max(k.kw_slots) for k in K.values()) / shop.pf
    if base_kva + smallest > shop.contract_demand_kva + 1e-9:
        raise RuntimeError(f"scheduler: contract demand {shop.contract_demand_kva:.0f} kVA is less than the base load "
                           f"({base_kva:.0f} kVA) plus one furnace ({smallest:.0f} kVA)")
    lost = {}
    for s, v in day.lost_kw:
        lost[s - o] = lost.get(s - o, 0.0) + v / shop.pf
    load = per_slot("load", x)
    # overtime (day.overtime_slots): the base load runs in slot L + s while any heat taps after it
    ot_on = {}
    for s in range(ot):
        late = [x[j] for j in x if foot[j][0].tap > L + s and j not in fixed]
        if late:
            u = pulp.LpVariable(f"ot_{s}", lowBound=0, upBound=1)
            for v in late:
                m += u >= v
            ot_on[L + s] = u
            if L + s not in cut:                       # its energy (Rs or kg CO2)
                obj.append(price[L + s] * base_kw_in(shop, window) * SLOT_H * u)
    base_at = lambda t: (base_kva * (0 <= t < L and in_shift[t] and t not in cut) + lost.get(t, 0.0)
                         + (base_kva * ot_on[t] if t in ot_on and t not in cut else 0))
    load_kva = {t: base_at(t) + pulp.lpSum(v / shop.pf * var for v, var in load.get(t, []))
                for t in sorted(set(load) | {t for t in range(L) if in_shift[t]} | set(lost) | set(ot_on))}

    # heats per grade: (min, target); min None = exactly the target
    same_cap = len(set(cap.values())) == 1
    cmax = max(cap.values())
    if day.heats is None:
        rng = [(None, math.ceil(round(shop.melt_t[g] / cmax, 6))) for g in G]
    else:
        rng = [tuple(r) for r in day.heats]

    def md_floor(counted: set[int]) -> float:
        """Pigeonhole: N heats each draw at least kW_min in p slots; if the shift
        has fewer counted slots than N x p (less what the uncounted shift slots
        can take), some counted slot carries k such draws at once."""
        kw_min = min(k.kw for k in K.values())
        p = min(sum(v >= kw_min - 1e-9 for v in k.kw_slots) for k in K.values())
        n_heats = sum(lo if lo is not None else hi for lo, hi in rng)
        shift = [t for t in range(L) if in_shift[t] and t not in cut]
        n_counted = sum(t in counted for t in shift)
        spare = len(F) * (len(shift) - n_counted)
        if not n_counted:
            return 0.0
        k = math.ceil(round(max(0, n_heats * p - spare) / n_counted, 9))
        k = min(k, len(F))
        return min(base_at(t) for t in shift if t in counted) + k * kw_min / shop.pf if k else 0.0

    # ---- on-site PV (P7, solar.py): the grid sees the load less the PV it uses. s_t, the PV used in
    # slot t, is at most the PV and at most the load. Zero export: each kWh used saves that slot's price
    # (or its grid CO2), which is what moves heats into the sun. Net metering: export is credited
    # against the same zone's import, so a kWh used is worth no more than one exported; s_t then only
    # lowers the import the demand charge sees (and the grid CO2, which exports do not cut).
    from .solar import pv_day
    pv = pv_day(shop, month, day.pv)
    solar_on = pv is not None
    pv_self = {}
    if solar_on:
        pv_priced = shop.solar.arrangement != "net_metering" or objective == "co2"
        for t in sorted(load_kva):
            g = pv[(o + t) % SLOTS]
            if g <= 1e-9:
                continue
            s_t = pulp.LpVariable(f"pv_self_{t}", lowBound=0, upBound=g)
            m += s_t <= shop.pf * load_kva[t]
            if pv_priced:
                obj.append(-price[t] * SLOT_H * s_t)
            pv_self[t] = s_t
            load_kva[t] = load_kva[t] - s_t / shop.pf

    # ---- demand charge, once the plan can move the billed demand
    excluded = set(tariff["billing_demand"].get("md_excluded_zones", []))
    seasons = [(len(s["months"]), zones(tariff, s["months"][0])) for s in tariff["tod"]["seasons"]]
    supplies_used = {shop.supply_of[f] for f in F}
    one_changeover = len(supplies_used) == 1 and shop.supplies[supplies_used.pop()][0] == "changeover"
    peaks = {round(max(k.kw_slots + k.cold_pre_kw), 9) for k in K.values()}
    peak_fixed = (one_changeover and len(peaks) == 1 and all(k.hold_kw <= max(peaks) for k in K.values())
                  and not any(z[(o + t) % SLOTS] in excluded for _n, z in seasons for t in load_kva)
                  and not day.no_power and not lost and not solar_on)
    cd_binds = base_kva + shop.melt_kw / shop.pf > shop.cd_cap_kva + 1e-9
    cd_hard = cd_limit_kva(shop, window, day, headroom=False)
    cd_soft = cd_limit_kva(shop, window, day)
    cd_over = pulp.LpVariable("cd_over", lowBound=0) if cd_binds else None
    month_mode = day.demand_threshold_kva is not None
    if (objective == "cost" and not peak_fixed) or cd_binds:
        for t, e in list(load_kva.items()):
            v = pulp.LpVariable(f"kva_{t}", lowBound=0)
            m += v == e
            load_kva[t] = v
    demand_terms = None
    md_load = load_kva
    if objective == "cost" and not peak_fixed and any((busy_margin or {}).values()):
        # only heats tapping in the last END_WINDOW_SLOTS of their shift: earlier, a late
        # heat can wait for the other crucible; there, it must still tap in time
        seg_end = lambda i: next(b for a, b in segs if a <= i < b) if any(a <= i < b for a, b in segs) else L
        env_margin = {j: busy_margin.get((j[0], j[1]), 0) for j in x
                      if j not in fixed and foot[j][0].tap >= seg_end(j[2]) - END_WINDOW_SLOTS}
        md_load = _late_start_load(x, c, foot, env_margin, base_at, shop.pf, load_kva)
        md_load = {t: e - pv_self[t] / shop.pf if t in pv_self else e for t, e in md_load.items()}
    if objective == "cost" and not peak_fixed:
        if month_mode:
            zm = zones(tariff, month or 1)
            counted = [t for t in md_load if zm[(o + t) % SLOTS] not in excluded]
            obj.append(_demand_rise_rs(m, tariff, counted, md_load, day.demand_threshold_kva,
                                       day.demand_spread_days, None if replanning or solar_on else md_floor))
            demand_terms = "month"
        else:
            obj.append(_demand_rs_day(m, shop, tariff, seasons, excluded, md_load, o,
                                      None if replanning or solar_on else md_floor))
            demand_terms = "year"

    # ---- throughput: each grade's heats (or tonnes, when furnaces differ in
    # size). An exact heat count keeps the relaxation tight; a range (min,
    # target) pays `shortfall_rs` per heat below target, by default more than
    # the whole day could cost, so a heat is dropped only if it cannot fit.
    penalty = day.shortfall_rs
    if penalty is None:
        dc = tariff["demand_charge"]
        dc_max = max(s["rs"] for s in dc) if isinstance(dc, list) else dc
        demand_day = dc_max * shop.contract_demand_kva * 12 * (1 + tariff["duty"]["pct"] / 100) / shop.operating_days
        penalty = 2 * (max(w) * shop.melt_kw * (L + SLOTS) * SLOT_H + (demand_day if objective == "cost" else 0))
    short = []
    for g, (lo, hi) in enumerate(rng):
        heats_g = pulp.lpSum(v for j, v in x.items() if j[1] == g)
        if lo is None or lo >= hi:
            sh = 0
        else:
            sh = pulp.LpVariable(f"short_{g}", lowBound=0, upBound=hi - lo)
            obj.append(penalty * sh)
        short.append(sh)
        if same_cap:
            m += heats_g + sh == hi
        elif lo is None:
            m += pulp.lpSum(K[j[0], g].t * v for j, v in x.items() if j[1] == g) >= shop.melt_t[g] - 1e-6
            m += heats_g >= hi
        else:          # heats of the largest furnace's size
            m += pulp.lpSum(K[j[0], g].t * v for j, v in x.items() if j[1] == g) + cmax * sh >= cmax * hi - 1e-6
    exact = all(not isinstance(sh, pulp.LpVariable) for sh in short)
    # ---- pace (plans made ahead): at least day.pace's heats started before each slot. Soft, at a tenth
    # of a lost heat per heat behind, so it outranks any rupee saving but never makes a day infeasible
    if day.pace and not replanning:
        for t_abs, need in day.pace:
            t = t_abs - o
            behind = pulp.LpVariable(f"behind_{t}", lowBound=0)
            m += pulp.lpSum(v for j, v in x.items() if j[2] < t) + behind >= need
            obj.append(penalty / 10 * behind)
    # ---- contract demand less its headroom (params.CD_HEADROOM_PCT): kept unless holding it would
    # cost a heat. The kVA above it costs half a heat's shortfall penalty across the whole headroom
    # band, so no rupee saving buys it, and no heat is dropped for it; the contract demand itself is hard.
    cd_rs_kva = penalty / 2 / max(shop.contract_demand_kva - shop.cd_cap_kva, 1.0) if cd_over is not None else 0.0
    if cd_over is not None:
        obj.append(cd_rs_kva * cd_over)
    total = sum(hi for _lo, hi in rng) if same_cap and exact else None
    m += pulp.lpSum(obj)

    # ---- identical furnaces: equal heats within one; the first takes the
    # earliest heat. Both are left out when re-planning: the furnaces are no
    # longer interchangeable once heats have started or one is down.
    groups: dict[int, list[int]] = {}
    for f in F:
        groups.setdefault(shop.furnace_group[f], []).append(f)
    lowest_heats: dict[int, int] = {}
    for members in groups.values():
        if replanning:
            continue
        if shop.balance_furnaces and len(members) > 1:
            if total is not None and len(members) == len(F):
                lo, hi = total // len(F), -(-total // len(F))
                lowest_heats.update({f: lo for f in members})
                for f in members:
                    m += n_heats[f] >= lo
                    m += n_heats[f] <= hi
            else:
                for a in members:
                    for b in members:
                        if a < b:
                            m += n_heats[a] - n_heats[b] <= 1
                            m += n_heats[b] - n_heats[a] <= 1
        for a, b in zip(members, members[1:]):
            for i in range(L):
                later = [x[j] for j in by_f[b] if j[2] == i]
                if later:
                    m += pulp.lpSum(later) <= pulp.lpSum(x[j] for j in by_f[a] if j[2] < i)

    # ---- supplies, contract demand, and one heat per furnace (from now on)
    supply_rows = []
    for s, (kind, kw_cap) in enumerate(shop.supplies):
        fs = [f for f in F if shop.supply_of[f] == s]
        js = [j for f in fs for j in by_f[f]]
        if kind == "changeover" and len(fs) > 1:
            supply_rows.append((None, per_slot("use", js)))
        elif kind == "shared" and kw_cap < sum(max(K[f, g].kw for g in G) for f in fs) - 1e-9:
            supply_rows.append((kw_cap, per_slot("load", js)))
    busy = {f: per_slot("busy", by_f[f]) for f in F}
    for t in sorted(set(range(L)) | set(load)):
        if t < now:
            continue                       # the past is as it ran
        for lim, rows in supply_rows:
            if t in rows:
                if lim is None:
                    m += pulp.lpSum(var for _v, var in rows[t]) <= 1
                else:
                    m += pulp.lpSum(v * var for v, var in rows[t]) <= lim
                    _clique(m, rows[t], lim)
        if cd_binds and t in load_kva:
            m += load_kva[t] <= cd_hard[(o + t) % SLOTS]
            m += load_kva[t] - cd_over <= cd_soft[(o + t) % SLOTS]
            room = cd_hard[(o + t) % SLOTS] - (base_kva if t in ot_on else base_at(t))
            _clique(m, [(v / shop.pf, var) for v, var in load.get(t, [])], room)
        for f in F:
            if t in busy[f]:
                m += pulp.lpSum(var for _v, var in busy[f][t]) <= 1

    # ---- cold start: warm only if the furnace's previous heat ended (tap +
    # recharge) less than cold_gap_slots before. The day repeats (as in
    # evaluate.cold_starts): yesterday's heats, a day earlier on the timeline,
    # can keep the first heat warm when the shifts run round the clock.
    gap = shop.cold_gap_slots
    for f in F:
        ends: dict[int, list] = {}
        for j in by_f[f]:
            ends.setdefault(foot[j][0].tap + K[f, j[1]].recharge_slots, []).append(x[j])
        for j in by_f[f]:
            i = j[2]
            m += c[j] >= x[j] - pulp.lpSum(v for u in ends if i - gap < u <= i or i - gap < u - SLOTS <= i
                                           for v in ends[u])
        # The day's first heat on a furnace is cold, unless yesterday's last
        # heat can end within the gap of midnight-to-shift. Stated outright when
        # the furnace is sure to run, it closes most of the root gap.
        overnight = max(ends, default=0) - SLOTS > -gap
        if lowest_heats.get(f, 0) >= 1 and not overnight:
            m += pulp.lpSum(c[j] for j in by_f[f]) >= 1

    # ---- moulds, in tonnes: a tap needs moulds finished by then; a mould
    # finished at t is poured by t + buffer; the floor holds so many. When
    # re-planning (day.now set) the past is not re-made: R tonnes of moulds
    # wait at now (rules.moulds_waiting: by default those of the heats still
    # melting) and the rows run from now over the taps still to come, as in
    # rules._mould_pass: moulds of heats still melting wait for them, the rest
    # count as finished at now (poured within the wait, or scrapped).
    nominal_t = sum(shop.kinds[f][g].t for f, g in shop.heat_list)
    rate = shop.mould_rate_t_slot if shop.mould_rate_t_slot is not None else nominal_t / n
    stopped = {s - o for s in day.mould_off} | cut          # the sand plant is electric: a power cut stops it too
    state = day.now is not None
    R = moulds_waiting(shop, window, day) if state else 0.0
    first = now if state else 0
    # A re-plan that may run into overtime lets the line run there too (rules.mould_span), as a
    # stop delays the day's later pours rather than losing them (simulator, row 5's ASSUMPTION)
    Lm, in_line = mould_span(window, day)
    ub = [shop.mould_cap_factor * rate if in_line[t] and t not in stopped and t >= first else 0.0 for t in range(Lm)]
    mould = [pulp.LpVariable(f"m_{t}", lowBound=min(ub[t], shop.mould_min_factor * rate) if t < L and in_shift[t]
                             else 0, upBound=ub[t]) if t >= first else 0.0 for t in range(Lm)]
    if not state:      # (row order kept from row 3: HiGHS then picks the same plan among equal-cost ones)
        m += pulp.lpSum(mould) == (total * cap[F[0]] if total is not None else pulp.lpSum(cap[f] * n_heats[f] for f in F))
    taps: dict[int, list] = {}
    melting = [0.0] * (Lm + 2)             # tonnes of started heats not yet tapped by t
    for j in x:
        tap = min(foot[j][0].tap, Lm)
        if tap >= first:
            taps.setdefault(tap, []).append(cap[j[0]] * x[j])
            if j in fixed:
                for t in range(first, tap):
                    melting[t] += cap[j[0]]
    keep = sum(cap[j[0]] for j in fixed if j in x and min(foot[j][0].tap, Lm) >= first) if state else 0.0
    # tonnes poured by each instant, one variable each, keeps every row short
    poured, last = [0] * first, 0
    for t in range(first, Lm + 1):
        p = pulp.LpVariable(f"poured_{t}", lowBound=0)
        m += p == last + pulp.lpSum(taps.get(t, []))
        poured.append(p)
        last = p
    made = [0] * first + [pulp.LpVariable(f"made_{t}", lowBound=0) for t in range(first, Lm + 1)]   # finished before t
    scrap = pulp.LpVariable("moulds_scrap", lowBound=0, upBound=max(0.0, R - keep)) if state else 0
    m += made[first] == R - scrap
    for t in range(first, Lm):
        m += made[t + 1] == made[t] + mould[t]
    buf = shop.mould_buffer_slots
    floor = shop.mould_max_waiting_t
    if state:
        if floor is not None:
            floor = max(floor, R)
        m += made[Lm] == poured[Lm]
    for t in range(first, Lm + 1):
        m += poured[t] <= made[t]
        if t - buf >= first:
            m += poured[t] + melting[t] >= made[t - buf]
        if floor is not None:
            m += made[t] - poured[t] <= floor
    _mould_cuts(m, poured, ub, buf, floor, first, set(cap.values()), R)

    # The seed: the heats of `start` that still fit. A complete seed is passed
    # with every other heat at 0; a partial one as it is, for HiGHS to complete.
    want = {(h.furnace, h.grade, rel(h.start), h.hold) for h in start or ()} | fixed
    seed = {x[j]: 1 for j in want if j in x} if start else {}
    if seed and len(seed) == len(want):
        seed.update({v: 0 for v in x.values() if v not in seed})
    if deadline is not None:
        time_limit = min(time_limit, max(0.05, deadline - time.perf_counter()))
    m.solve(_HiGHS(start=seed, node_limit=node_limit, msg=False, timeLimit=time_limit, threads=threads,
                   gapRel=mip_gap))
    status = pulp.LpStatus[m.status]
    info = m.solverModel.getInfo()
    if status == "Not Solved" and m.sol_status == pulp.LpSolutionNoSolutionFound:
        raise NoPlanInTime(info.mip_dual_bound if info.mip_node_count >= 0 else None,
                           {"demand": demand_terms, "penalty": penalty, "targets": rng, "objective": objective,
                            "energy_charge": energy_charge, "month": month, "cd_rs_kva": cd_rs_kva})
    if status != "Optimal":
        raise RuntimeError(f"scheduler: {status}")
    # PuLP reports a time-limit stop with a plan as "Optimal"; only sol_status tells them apart.
    proven = m.sol_status == pulp.LpSolutionOptimal
    gap = info.mip_gap if info.mip_node_count >= 0 else 0.0
    if gap is not None and not math.isfinite(gap):
        gap = None                         # a plan (say the seed) but no bound yet

    chosen = [j for j, v in x.items() if v.value() > 0.5]
    schedule = sorted((Heat(f, (o + i) % SLOTS, g, d, run.get((f, g, i, d), 0)) for f, g, i, d in chosen),
                      key=lambda h: (h.start, h.furnace))
    return Plan(schedule=schedule, moulds=[v.value() if isinstance(v, pulp.LpVariable) else v for v in mould],
                status=status,
                objective=pulp.value(m.objective), proven_optimal=proven, mip_gap=gap,
                short=[round(pulp.value(sh) or 0) if isinstance(sh, pulp.LpVariable) else 0 for sh in short],
                bound=(info.mip_dual_bound if math.isfinite(info.mip_dual_bound) else None)
                if info.mip_node_count >= 0 else pulp.value(m.objective),
                seconds=time.perf_counter() - t_start)


# Plans with slack (row 3c): heats tapping this close to their shift's end are
# priced as if they could start up to their margin late. ASSUMPTION: the last
# hour, the time a late heat may run into overtime (simulator.Disturbances.overtime_min).
END_WINDOW_SLOTS = 4


def _late_start_load(x, c, foot, margin, base_at, pf, load_kva) -> dict:
    """kVA per slot for the demand charge of a plan with slack (row 3c): a heat in
    `margin` ({heat variable: slots}) counts as drawing, in each slot, the most
    it would draw there if it started up to its margin later (the envelope of
    its draw over that delay; a cold heat's lining re-heat included). So two
    crucibles' full draws closer than the margin are priced as if they met,
    which is what a heat running long does to the next one. Energy and every
    shop-floor row stay on the nominal load."""
    def env(ld: dict, mg: int) -> dict:
        out: dict[int, float] = {}
        for t, v in ld.items():
            for dd in range(mg + 1):
                out[t + dd] = max(out.get(t + dd, 0.0), v)
        return out

    rows: dict[int, list] = {}
    for j in x:
        mg = margin.get(j, 0)
        warm = env(foot[j][0].load, mg)
        cold = env({**foot[j][1].load, **foot[j][0].load}, mg) if foot[j][1].load else warm
        for t, v in warm.items():
            rows.setdefault(t, []).append((v / pf, x[j]))
        for t, v in cold.items():
            dv = v - warm.get(t, 0.0)
            if dv > 1e-9:
                rows.setdefault(t, []).append((dv / pf, c[j]))
    return {t: base_at(t) + pulp.lpSum(v * var for v, var in rows.get(t, [])) for t in sorted(set(load_kva) | set(rows))}


def _clique(m, items, room: float) -> None:
    """Any two loads above half the room left cannot run together: at most one of them."""
    big = [var for v, var in items if v > room / 2 + 1e-9]
    if len(big) > 1:
        m += pulp.lpSum(big) <= 1


def _mould_cuts(m, poured, ub, buf, floor, now, sizes, ready: float = 0.0) -> None:
    """Valid inequalities from the moulding line, rounded to whole heats.

    Metal poured at instants s..e needs moulds finished before e, and every mould
    finished before s - 1 - buf was poured by s - 1 (and no more than `floor`
    tonnes wait at s - 1). So the tonnes poured in [s, e] are at most the line's
    output over [s - 1 - buf, e) (or `floor` plus its output over [s - 1, e)),
    plus the `ready` moulds waiting at now when re-planning (ub is 0 before now).
    Heats come in whole sizes, so the bound rounds down to a multiple of their
    common unit. The LP relaxation knows the unrounded bound; on the archetype
    the rounding lifts the root bound from 1.8% to 0.3% below the optimum.
    """
    unit = 0.0
    for t in sizes:
        q = Fraction(t).limit_denominator(1000)
        unit = q if not unit else Fraction(math.gcd(unit.numerator * q.denominator, q.numerator * unit.denominator),
                                           unit.denominator * q.denominator)
    unit = float(unit)
    L = len(ub)
    prefix = [0.0]
    for v in ub:
        prefix.append(prefix[-1] + v)
    for s in range(L + 1):
        t = s - 1
        for e in range(max(s, now), L + 1):
            lo = t - buf if t - buf >= now and t - buf >= 0 else 0
            bound = prefix[e] - prefix[lo] + ready
            if floor is not None and t >= now and t >= 0:
                bound = min(bound, floor + prefix[e] - prefix[t])
            k = math.floor(bound / unit + 1e-9)
            if bound / unit - k > 0.05:
                m += poured[e] - (poured[t] if t >= 0 else 0) <= k * unit


# ---------------------------------------------------------------- live path
# A plan must come back inside the request (docs/PRODUCT.md 8). Most days
# prove optimal well inside a second. On the hard ones (several grades, a
# binding shared-supply cap) HiGHS's bound closes fast but its plan lags; it
# returns the best plan it has with its gap. Two ways to improve that plan in
# the same budget were tried and dropped (row 3): fix-and-optimise over 5-12 h
# spans of the day stalled 6-9% above the optimum (the billed demand and the
# mould buffer tie the day together), and seeding HiGHS with the greedy plan
# below made its 3 s plan no better. If HiGHS has no plan at all when time
# runs out, the greedy plan is returned.
LIVE_RESERVE_S = 0.25        # kept back for the greedy fallback and its pricing
OFFLINE_CAP_S = 3600         # with a node limit: a wall-clock cap only, far out of reach


def solve_live(shop: Shop, window, tariff: dict, budget: float, objective: str = "cost",
               energy_charge: float | None = None, start: list[Heat] | None = None, month: int | None = None,
               day: Day | None = None, started: float | None = None, busy_margin: dict | None = None,
               node_limit: int | None = None) -> Plan:
    """The best plan in `budget` seconds, with its proven flag and its gap
    against HiGHS's bound. The budget runs from `started` (a
    time.perf_counter() value; default now) and covers building the model,
    HiGHS and the fallback: HiGHS stops LIVE_RESERVE_S before its end."""
    t0 = time.perf_counter() if started is None else started
    day = day or Day()
    kw = dict(objective=objective, energy_charge=energy_charge, month=month)
    if node_limit:          # offline and reproducible: work, not the clock, stops HiGHS
        budget = OFFLINE_CAP_S
    try:
        p = solve(shop, window, tariff, time_limit=max(0.05, budget - LIVE_RESERVE_S), start=start, day=day,
                  deadline=None if node_limit else t0 + budget - LIVE_RESERVE_S, busy_margin=busy_margin,
                  node_limit=node_limit, **kw)
    except NoPlanInTime as e:
        # the same slack the solve was given, unless the greedy plan cannot keep it (as _solve_core falls back)
        sched = greedy(shop, window, day, busy_margin) or (greedy(shop, window, day) if busy_margin else None)
        if sched is None:
            raise RuntimeError("scheduler: no plan found in the time limit") from e
        p = priced(sched, shop, window, tariff, day, e.terms)
        known = e.bound is not None and math.isfinite(e.bound)
        gap = max(0.0, (p.objective - e.bound) / abs(p.objective)) if known and p.objective else None
        p = replace(p, bound=e.bound if known else None, mip_gap=gap)
    return replace(p, seconds=time.perf_counter() - t0)


def objective_value(schedule, shop: Shop, window, tariff: dict, day: Day, terms: dict) -> float:
    """What solve()'s objective would say of `schedule`, from the evaluator:
    the heats' energy (Rs, or kg CO2), the demand term solve() held (a year
    of identical days, or the rise above the month's threshold) and the
    shortfall penalty. The base load's own cost is the same for every plan,
    so it is left out, as in solve(): priced without PV, since solve() credits
    all the PV the plant uses (base load included) to the plan."""
    ec, month = terms.get("energy_charge"), terms.get("month")
    sc = score(schedule, shop, window, tariff, ec, month, day)
    bare = replace(shop, solar=None, pv_site=None) if getattr(shop, "solar", None) is not None else shop
    empty = score([], bare, window, tariff, ec, month, day)
    if terms.get("objective", "cost") == "co2":
        val = sc.co2 - empty.co2
    else:
        val = sc.cost - empty.cost
    if terms.get("demand") == "year":
        val += annualise(sc, shop, tariff)["annual_demand_cost_lakh"] * 1e5 / shop.operating_days
    elif terms.get("demand") == "month":
        md = month_demand(tariff, sc.load_kw, shop.pf, month, day.demand_threshold_kva)
        val += md["rise_rs"] / day.demand_spread_days
    for g, (lo, hi) in enumerate(terms.get("targets") or ()):
        if lo is not None and lo < hi:
            val += (terms.get("penalty") or 0.0) * max(0, hi - sum(1 for h in schedule if h.grade == g))
    if terms.get("cd_rs_kva"):
        from .rules import over_cap_kva
        val += terms["cd_rs_kva"] * over_cap_kva(schedule, shop, window, day)
    return val


def priced(schedule, shop: Shop, window, tariff: dict, day: Day, terms: dict) -> Plan:
    """A plan made without HiGHS (greedy), priced by the evaluator, never by a
    solve (row 4 finding: a short solve to price it could itself run out of time)."""
    window = sorted(tuple(w) for w in window)
    moulds = mould_schedule(schedule, shop, window, day)
    if moulds is None:
        raise RuntimeError("scheduler: the fallback plan breaks the moulding line")
    short = []
    for g, (lo, hi) in enumerate(terms.get("targets") or ()):
        short.append(max(0, hi - sum(1 for h in schedule if h.grade == g)) if lo is not None and lo < hi else 0)
    sched = sorted((h._replace(start=h.start % SLOTS) for h in schedule), key=lambda h: (h.start, h.furnace))
    return Plan(schedule=sched, moulds=moulds, status="Greedy", objective=objective_value(schedule, shop, window,
                tariff, day, terms), proven_optimal=False, mip_gap=None, short=short, bound=None)


def greedy(shop: Shop, window, day: Day | None = None, busy_margin: dict | None = None) -> list[Heat] | None:
    """A plan the shop floor can run, built heat by heat: the shop's usual heat
    list, each heat on the furnace and at the earliest slot where every rule
    still holds (rules.violations on the plan so far), keeping the contract
    demand's headroom if it can. None if it gets stuck.

    `busy_margin` {(furnace, grade): slots}: the slack solve() keeps, the same way: a heat not yet
    started keeps its furnace that many slots past its recharge (row X6: a floor built without it is
    a plan the solver may not make, and could be kept over the solver's proven plan)."""
    for keep in (True, False):
        out = _greedy(shop, window, day, keep, busy_margin)
        if out is not None:
            return out
    return None


def _slack_kept(sched: list[Heat], h: Heat, shop: Shop, fixed: set, margin: dict, now: int | None = None) -> bool:
    """Does `h`, beside the heats on its furnace in `sched`, keep the slack solve() keeps? The slot
    after a heat's recharge stays free for busy_margin slots, whether that heat is planned, melting or
    tapped (`now` is kept for callers; it no longer changes the rule)."""
    from .rules import span
    from .evaluate import cold_starts
    on_f = sorted([x for x in sched if x.furnace == h.furnace] + [h], key=lambda x: x.start)
    if len(on_f) < 2:
        return True
    cold = set(cold_starts(on_f, shop))
    for a, b in zip(on_f, on_f[1:]):
        if h not in (a, b):
            continue
        mg = margin.get((a.furnace, a.grade), 0)
        if mg and span(b, shop, b in cold)[0] < span(a, shop, a in cold)[3] + mg:
            return False
    return True


def _greedy(shop: Shop, window, day: Day | None, keep: bool, busy_margin: dict | None = None) -> list[Heat] | None:
    from .rules import violations
    day = day or Day()
    window = sorted(tuple(w) for w in window)
    o, end = window[0][0], window[-1][1]
    sched = [h._replace(start=h.start % SLOTS + (SLOTS if h.start % SLOTS < o else 0)) for h in day.fixed]
    fixed = set(sched)
    margin = busy_margin if busy_margin and any(busy_margin.values()) else None
    # with slack, solve()'s end slack too: a plan made ahead taps its last shift's heats that many slots early
    replanning = bool(day.fixed or day.furnace_off or day.now)
    last = window[-1]
    end_cut = last[1] - day.end_slack_slots if margin and day.end_slack_slots and not replanning else None
    todo = list(shop.heat_list)
    for g in range(len(shop.melt_t)):          # heats already started count towards their grade
        for _ in range(sum(h.grade == g for h in sched)):
            k = next((i for i, (_f, gg) in enumerate(todo) if gg == g), None)
            if k is not None:
                todo.pop(k)
    if day.heats is not None:
        want = [hi for _lo, hi in day.heats]
        todo = [(None, g) for g in range(len(want)) for _ in range(max(0, want[g] - sum(h.grade == g for h in sched)))]
    t0 = max(o, day.now or o)
    for _f, g in todo:
        placed = None
        for t in range(t0, end):
            for f in sorted(range(shop.n_furnaces), key=lambda f: sum(h.furnace == f for h in sched)):
                if shop.kinds[f][g] is None:
                    continue
                h = Heat(f, t, g, 0)
                if margin and not _slack_kept(sched, h, shop, fixed, margin, day.now):
                    continue
                if end_cut is not None and last[0] <= t < last[1] and t + shop.kinds[f][g].power_slots > end_cut:
                    continue
                if not violations(sched + [h], shop, window, day, first_only=True, cd_cap=keep):
                    placed = h
                    break
            if placed:
                break
        if placed is None:
            return None
        sched.append(placed)
        t0 = placed.start
    return sched

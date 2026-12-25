"""The driver: the row 5 shop simulator runs today's plan live and drives the meter.

The simulator's day (simulator._Day) normally runs a whole day in one call.
LiveDay runs the same per-slot body one 15-minute slot at a time, so the day
can unfold against a clock (60x by default: a slot every 15 s), and a fault
can arrive at any moment: furnace trip, power cut, moulding line stop. Under
the "replan" policy each fault calls planning.replan at once, exactly as the
simulator's own re-planner does on a disturbed day.

The meter sees the shop minute by minute: each tick the driver tells it the
kW the shop draws now (base load or standby, every running heat's draw and
holding), and the meter integrates energy. A fault takes effect on the meter
at the minute it is injected; the simulator's 15-minute book counts it from
the start of that slot (its resolution). The meter, not the book, is what the
gateway reads and what gets priced.
"""

import datetime as dt
import json
import math
import threading
import time
from dataclasses import replace
from pathlib import Path

from .. import tariff as tariffs
from ..planning import LIVE_LIMIT_S, clock as hhmm, md_alert, plan_day
from ..profile import ShopProfile
from ..shop import from_profile, window_of
from ..baselines import as_moulds_come
from ..simulator import (DayDraw, Disturbances, _Day, _heats_per_furnace, _pending_from_plan,
                         _pending_from_schedule, _rng, draw_day)
from ..tariff import SLOTS, zones
from .meter import LABEL, MeterConfig, VirtualMeter

SLOT_S = 900
FAULTS = ("furnace_trip", "power_cut", "mould_line_stop")


class LiveDay(_Day):
    """simulator._Day, one slot at a time, with faults injected from outside."""

    def begin(self, heats, guard_kw: float | None = None) -> None:
        self.guard_kw = guard_kw
        self.pending = list(heats)
        self.result.target = len(heats)
        self.held: dict[str, int] = {}        # heat id -> first slot it may start (the floor waits on an MD alert)
        self._t0 = time.perf_counter()

    def step(self, t: int) -> None:
        """Slot t, as in _Day.run: what happens, re-plan if needed, start what can start."""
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
        self.start_ready(t)
        self._make(t)
        self.pending = [p for p in self.pending
                        if t + 1 + (self.shop.kinds[p.furnace][p.grade].power_slots
                                    if self.shop.kinds[p.furnace][p.grade] else 0) + p.hold <= self.last]

    def start_ready(self, t: int) -> None:
        for p in sorted(self.pending, key=lambda p: (p.first, p.furnace)):
            if self.held.get(p.id, -1) > t:
                continue
            for f in self._furnace_order(p, t):           # the shop simulator's rule
                ok, r = self._fits(p, f, t)
                if ok:
                    self._start(r, p)
                    self.pending.remove(p)
                    break

    def inject(self, t: int, fault: dict) -> list[dict]:
        """Apply a fault at slot t (already stepped); return the changes for the re-planner.
        Only the new event is applied: the day's other draws are left alone."""
        n = max(1, math.ceil(float(fault.get("minutes", 30)) / 15))
        kind = fault["kind"]
        ev = replace(self.draw, outages=[], trips=[], reline=[], mould_stops=[])
        if kind == "power_cut":
            ev.outages = [(t, t + n)]
        elif kind == "furnace_trip":
            ids = [f.id for f in self.profile.furnaces]
            fid = fault.get("furnace") or ids[0]
            if fid not in ids:
                raise ValueError(f"no furnace {fid!r}; furnaces are {ids}")
            ev.trips = [(ids.index(fid), t, t + n)]
        elif kind == "mould_line_stop":
            ev.mould_stops = [(t, t + n)]
        else:
            raise ValueError(f"unknown fault {kind!r}; faults are {FAULTS}")
        keep, self.draw = self.draw, ev
        try:
            changes = self._events(t)
        finally:
            self.draw = keep
        self.draw.outages += ev.outages
        self.draw.trips += ev.trips
        self.draw.mould_stops += ev.mould_stops
        return changes

    def close(self):
        return self._close(time.perf_counter() - self._t0)


def _draw(shop, window, dist: Disturbances, disturb: str, seed, date) -> DayDraw:
    """none: heats run exactly as planned; spread: heat times vary (simulator's
    heat_time range); all: the day's random outages, trips, relines and line
    stops too (row 5's disturbance rates). Live faults come on top."""
    nf = shop.n_furnaces
    if disturb == "all":
        return draw_day(_rng("rig", seed, date), shop, window, dist, _heats_per_furnace(shop))
    if disturb == "spread":
        rng = _rng("rig", seed, date)
        return DayDraw([[rng.uniform(*dist.heat_time) for _ in range(64)] for _ in range(nf)], [], [], [], [])
    if disturb == "none":
        return DayDraw([[1.0] * 64 for _ in range(nf)], [], [], [], [])
    raise ValueError(f"disturb is none, spread or all, not {disturb!r}")


class Driver:
    """Runs one unit's day against a clock and keeps the virtual meter in step.

    Time is the plan's timeline in seconds from midnight of `date` (slot =
    seconds // 900; past 96 after the next midnight). tick() advances
    `tick_s` simulated seconds; run() calls it in real time at `speed`.
    """

    def __init__(self, profile: ShopProfile, tariff: dict | str, date: str | dt.date, unit: str = "unit",
                 policy: str = "replan", disturb: str = "spread", seed: int = 0, plan: dict | None = None,
                 dist: Disturbances | None = None, standby_kw: float | None = None, meter: VirtualMeter | None = None,
                 start: str | int | None = None, tick_s: int = 60, speed: float = 60.0,
                 live_limit: float = LIVE_LIMIT_S, plan_limit: float = 60.0, out_dir: str | Path | None = None,
                 scenario: str | None = None, overrun_at: str | None = None, trip_at: str | None = "13:05",
                 md_response: str | None = None, overrun_factor: float = 1.3):
        if SLOT_S % tick_s:
            raise ValueError("tick_s must divide 900 s")
        if scenario not in (None, "demo"):
            raise ValueError(f"scenario is demo or none, not {scenario!r}")
        if scenario == "demo":
            # a scripted day for the video: no random spread, and the one overrunning heat draws full
            # power for its extra time (a slow charge: wet or heavy scrap). ASSUMPTION, scripted on purpose
            disturb = "none"
            dist = replace(dist or Disturbances(), heat_energy_elasticity=1.0)
        self.profile, self.unit, self.policy, self.disturb, self.seed = profile, unit, policy, disturb, seed
        self.tariff = tariffs.load(tariff) if isinstance(tariff, str) else tariff
        self.date = dt.date.fromisoformat(date) if isinstance(date, str) else date
        self.month = self.date.month
        self.zone = zones(self.tariff, self.month)
        self.dist = dist or Disturbances()
        self.tick_s, self.speed = tick_s, speed
        self.shop = from_profile(profile)
        self.window = [tuple(w) for w in window_of(profile.shifts)]
        t0 = time.perf_counter()
        self.plan0 = plan or plan_day(profile, self.tariff, self.date, {}, time_limit=plan_limit)
        self.plan_s = time.perf_counter() - t0
        draw = _draw(self.shop, self.window, self.dist, disturb, seed, self.date)
        # a live demo takes more faults than the simulator's 10 re-plans a day
        self.day = LiveDay(profile, self.shop, self.window, self.tariff, self.month, draw, self.dist, policy,
                           standby_kw, self.plan0, live_limit, max_replans=1000)
        if policy == "usual":           # the shop's usual day (B2), run as the supervisor runs it today
            heats = _pending_from_schedule(as_moulds_come(self.shop, self.window), self.shop, self.window)
        elif policy in ("plan", "replan"):
            heats = _pending_from_plan(self.plan0, profile)
        else:
            raise ValueError(f"policy is usual, plan or replan, not {policy!r}")
        self.day.begin(heats)
        self.o = self.day.o
        s0 = self.o - 4 if start is None else (start if isinstance(start, int) else _slot_of(start, self.o))
        # at most 24 h from the start, so each clock quarter hour is metered (and priced) once
        self.end_slot = min(self.day.horizon, self.o + SLOTS, s0 + SLOTS)
        self.label = LABEL                    # the transport the gateway reads over; the CLI sets the RTU label
        self.schedule: list[tuple[int, dict]] = []    # (simulated seconds, fault) to inject when the clock gets there
        self.T = s0 * SLOT_S
        self.next_slot = min(s0, self.o)      # a late start runs the morning's slots first (the meter starts at 0)
        self.meter = meter or VirtualMeter(MeterConfig.for_contract_demand(profile.contract_demand_kva))
        self.truth_wh: dict[int, float] = {}          # slot -> Wh the meter integrated (ground truth)
        self.truth_vah: dict[int, float] = {}
        self.faults: list[dict] = []
        self.replans: list[dict] = []
        self.lock = threading.RLock()
        self.out = Path(out_dir) if out_dir else None
        self.done = False
        self.result = None
        self.alert, self.alert_slot = None, None
        # what the floor does on a demand alert: "wait" holds the heat until the alert's start_at (the
        # supervisor follows the advice; the demo default); "start" starts it at once (the floor as in
        # row 5, no guard; the default otherwise). Waiting that breaks a rule is never applied.
        self.md_response = md_response or ("wait" if scenario == "demo" else "start")
        if self.md_response not in ("wait", "start"):
            raise ValueError(f"md_response is wait or start, not {self.md_response!r}")
        self.md_events: list[dict] = []
        self.hold: dict | None = None         # {"event", "heat_id", "until"} while a heat waits on its alert
        self.scenario = None
        if scenario == "demo":
            # where the overrun goes: given by hand, else demo_cue's rule (the same as the static demo's)
            cue = demo_cue(profile, self.tariff, self.date, self.plan0, unit=unit, dist=dist, standby_kw=standby_kw,
                           factor=overrun_factor) if overrun_at is None else \
                {"due": overrun_at, "wait_possible": None, "label": "placed by hand (--overrun-at)",
                 "reason": "placed by hand", "tried": []}
            if cue["due"] is None:
                raise NoDemoCue(f"demo: {cue['reason']}")
            trip = demo_trip(cue["due"], trip_at)
            self.scenario = self._demo(cue["due"], trip, overrun_factor)
            self.scenario["placement"] = cue
            if self.scenario["trip"] and trip != trip_at:
                self.scenario["trip"]["moved_from"] = trip_at
        self._process_slots(s0)
        self.kw_now = self.kw_at(s0)
        self.meter.start(self.clock(), self.kw_now, self.pf, self.powered(s0))
        self._write_plan()

    # ---- time
    @property
    def slot(self) -> int:
        return self.T // SLOT_S

    @property
    def pf(self) -> float:
        return self.profile.pf

    def clock(self, T: int | None = None) -> dt.datetime:
        return dt.datetime.combine(self.date, dt.time()) + dt.timedelta(seconds=self.T if T is None else T)

    def powered(self, t: int) -> bool:
        return t not in self.day.no_power

    def kw_at(self, t: int) -> float:
        """What the shop draws in slot t, as far as the day has gone (simulator._Day._close's rule, live:
        base load in the shift and while a started heat has still to tap after it; standby otherwise)."""
        d = self.day
        if t in d.no_power:
            return 0.0
        furnaces = sum(r.kw.get(t, 0.0) for r in d.ran)
        working = t in d.in_shift or (t >= d.end and any(r.cut is None and r.tap > t for r in d.ran))
        return furnaces + (d.base if working else d.standby_kw)

    def _process_slots(self, upto: int) -> None:
        while self.next_slot <= upto:
            t = self.next_slot
            if self.o <= t < self.day.horizon:
                self._check_md(t)
                self._write_alert(t)
                self.day.step(t)
                self._sync_plan()
                self._track_md(t)
            self.next_slot += 1

    def _sync_plan(self) -> None:
        """Log re-plans the day made on its own (a heat 30 min late, random disturbances)."""
        log = self.day.result.replan_log
        while len(self.replans) < len(log):
            r = dict(log[len(self.replans)])
            r.update({"cause": "late heat or disturbance", "clock": hhmm(r["t"])})
            self.replans.append(r)
            self._write_plan()

    def tick(self) -> None:
        """Advance one tick: the meter integrates the power that held, then reads the new power."""
        with self.lock:
            if self.done:
                return
            s = self.slot
            wh = self.kw_now * 1e3 * self.tick_s / 3600
            self.truth_wh[s] = self.truth_wh.get(s, 0.0) + wh
            self.truth_vah[s] = self.truth_vah.get(s, 0.0) + (wh / self.pf if self.kw_now > 0 else 0.0)
            self.T += self.tick_s
            t = self.slot
            self._process_slots(t)
            self.kw_now = self.kw_at(t)
            self.meter.step(self.clock(), self.kw_now, self.pf, self.powered(t))
            if self.T % SLOT_S == 0:
                self._md_outcomes()
            if t >= self.end_slot:
                self.done = True
                self.result = self.day.close()
                return
            while self.schedule and self.schedule[0][0] <= self.T:
                _T, f = self.schedule.pop(0)
                if self.o <= t:
                    self.inject(f)

    def _demo(self, overrun_at: str, trip_at: str | None, factor: float = 1.3, trip_min: int = 30) -> dict:
        """The scripted demo day: the plan's heat that falls due at `overrun_at` on one furnace, and
        the heat running beside it on another furnace runs `factor` x its time at full power, so the
        due heat would start beside it (md_alert fires); optionally a furnace trip at `trip_at`.
        Nothing is drawn at random, so every run of the scenario is the same day."""
        s = _slot_of(overrun_at, self.o)
        heats = self.plan0["heats"]
        due = [h for h in heats if h["first_slot"] == s]
        if not due:
            raise ValueError(f"no planned heat falls due at {overrun_at}; due times: "
                             f"{', '.join(sorted({h['first'] for h in heats}))}")
        x = due[0]
        beside = [h for h in heats if h["furnace"] != x["furnace"] and h["start_slot"] < s <= h["tap_slot"]]
        if not beside:
            raise ValueError(f"no heat on another furnace runs at {overrun_at}, beside {x['id']}")
        y = max(beside, key=lambda h: h["start_slot"])
        fy = next(i for i, f in enumerate(self.profile.furnaces) if f.id == y["furnace"])
        n = sorted(h["start_slot"] for h in heats if h["furnace"] == y["furnace"]).index(y["start_slot"])
        self.day.draw.factors[fy][n] = factor
        out = {"name": "demo", "label": "scripted demo scenario",
               "overrun": {"heat_id": y["id"], "furnace": y["furnace"], "planned_tap": y["tap"], "time_factor": factor,
                           "beside": x["id"], "beside_furnace": x["furnace"], "due": overrun_at},
               "trip": None,
               "note": "scripted on purpose for the demo: one slow charge (wet or heavy scrap) draws full power for "
                       "30% longer"}
        if trip_at:
            fid = self.profile.furnaces[0].id
            T = _slot_of(trip_at, self.o) * SLOT_S + (int(trip_at[3:]) % 15) * 60
            self.schedule = sorted(self.schedule + [(T, {"kind": "furnace_trip", "furnace": fid, "minutes": trip_min})],
                                   key=lambda x_: x_[0])
            out["trip"] = {"furnace": fid, "at": trip_at, "minutes": trip_min}
        return out

    def schedule_faults(self, mode: str, seed: int = 0) -> list[dict]:
        """Faults to inject live (the same path as POST /fault) as the clock reaches them.
        script: a fixed day (trip on the first furnace at shift + 4 h 05, 45 min; power cut at
                + 7 h 35, 30 min; moulding line stop at + 10 h 05, 30 min), whatever the seed;
        random: times and lengths drawn with `seed` from row 5's disturbance rates
                (simulator.Disturbances: feeder outages, furnace trips, line stops; relines are
                left to --disturb all), inside the shift; often none on a given day;
        none:   nothing (in the live demo, faults come from the buttons)."""
        o = self.o
        if mode == "none":
            plan = []
        elif mode == "script":
            plan = [(o + 16, 5, {"kind": "furnace_trip", "furnace": self.profile.furnaces[0].id, "minutes": 45}),
                    (o + 30, 5, {"kind": "power_cut", "minutes": 30}),
                    (o + 40, 5, {"kind": "mould_line_stop", "minutes": 30})]
        elif mode == "random":
            rng = _rng("rig-faults", seed, self.date)
            d = draw_day(rng, self.shop, self.window, self.dist, _heats_per_furnace(self.shop))
            plan = [(a, rng.randrange(15), {"kind": "power_cut", "minutes": (b - a) * 15}) for a, b in d.outages]
            plan += [(a, rng.randrange(15), {"kind": "furnace_trip", "furnace": self.profile.furnaces[f].id,
                                             "minutes": (b - a) * 15}) for f, a, b in d.trips]
            plan += [(a, rng.randrange(15), {"kind": "mould_line_stop", "minutes": (b - a) * 15})
                     for a, b in d.mould_stops]
        else:
            raise ValueError(f"faults is script, random or none, not {mode!r}")
        plan = sorted(((a * SLOT_S + m * 60, f) for a, m, f in plan if o <= a < self.end_slot and a * SLOT_S + m * 60 > self.T),
                      key=lambda x: x[0])
        self.schedule = sorted(self.schedule + plan, key=lambda x: x[0])
        return [{"clock": self.clock(T).strftime("%H:%M"), **f} for T, f in plan]

    def advance(self, until_T: int) -> None:
        while self.T < until_T and not self.done:
            self.tick()

    def run(self, stop: threading.Event | None = None) -> None:
        """Tick in real time at `speed` until the day is done or `stop` is set."""
        stop = stop or threading.Event()
        period = self.tick_s / self.speed
        nxt = time.monotonic()
        while not self.done and not stop.is_set():
            nxt += period
            stop.wait(max(0.0, nxt - time.monotonic()))
            if not stop.is_set():
                self.tick()

    # ---- faults
    def inject(self, fault: dict) -> dict:
        """A fault now. Under "replan", planning.replan runs at once; returns what happened and how long it took."""
        with self.lock:
            if self.done:
                raise RuntimeError("the day is over")
            t = self.slot
            if t < self.o:
                raise RuntimeError("the shift has not started")
            w0 = time.perf_counter()
            before = len(self.day.result.replan_log)
            rs_before = self.day.plan["numbers"]["energy_rs"]
            changes = self.day.inject(t, fault)
            replanned, err = False, None
            if self.policy == "replan":
                fails = self.day.result.replan_failures
                self.day._replan(t + 1, changes)        # heats placed from the next slot boundary
                replanned = len(self.day.result.replan_log) > before
                if self.day.result.replan_failures > fails:
                    err = self.day.result.events[-1]
            wall = time.perf_counter() - w0
            self.kw_now = self.kw_at(t)
            self.meter.step(self.clock(), self.kw_now, self.pf, self.powered(t))
            rec = {"kind": fault["kind"], "furnace": fault.get("furnace"), "minutes": fault.get("minutes", 30),
                   "clock": self.clock().strftime("%H:%M"), "slot": t, "replanned": replanned,
                   "replan_wall_s": round(wall, 3), "error": err}
            if replanned:
                # the current plan's whole-day energy Rs before and after, as the evaluator priced each
                # plan (the basis of the gateway's priced.current_plan_day_rs); the UI must not subtract
                log = self.day.result.replan_log[-1]
                after = self.day.plan["numbers"]["energy_rs"]
                rec.update(proven=log["proven"], gap=log["gap"], plan_day_rs_before=rs_before,
                           plan_day_rs_after=after, change_rs=after - rs_before)
            self.faults.append(rec)
            if replanned:
                r = dict(self.day.result.replan_log[-1])
                r.update({"cause": fault["kind"], "clock": hhmm(r["t"]), "wall_s": round(wall, 3)})
                self.replans.append(r)
                self._write_plan()
            return rec

    # ---- outputs
    def _write_plan(self) -> None:
        if self.out:
            self.out.mkdir(parents=True, exist_ok=True)
            tmp = self.out / "plan.json.tmp"
            tmp.write_text(json.dumps({"unit": self.unit, "date": self.date.isoformat(), "tariff_id": self.tariff.get("id"),
                                       "pf": self.pf, "month": self.month, "original": _plan_view(self.plan0),
                                       "current": _plan_view(self.day.plan), "replans": len(self.replans)}))
            tmp.replace(self.out / "plan.json")

    def published_alert(self, t: int) -> dict | None:
        """The demand alert a monitoring system sees at slot t (outputs.py, alert.json): the live alert
        while its decision is open (as /state shows it), else an alert that fired at t and was answered by
        starting at once, for that quarter hour. planning.md_alert's own numbers, with the heat's furnace
        and the slot the heat may start at without the extra charge (None if no wait does)."""
        if self.alert and self.alert_slot == t:
            hid, until = self.alert["heat_id"], self.hold["until"] if self.hold else None
            a = self.alert
        else:
            ev = next((e for e in reversed(self.md_events) if e["slot"] == t), None)
            if ev is None:
                return None
            hid, until, a = ev["heat_id"], None, ev["alert"]
        p = next((p for p in self.day.pending if p.id == hid), None) or next((r for r in self.day.ran if r.id == hid), None)
        fid = self.profile.furnaces[p.furnace].id if p is not None else None
        return {"slot": t, "clock": hhmm(t), "heat_id": hid, "furnace": fid, "start_at_slot": until,
                "alert": {k: a.get(k) for k in ("rs_month", "start_now_kva", "threshold_kva", "wait_min", "start_at",
                                                 "wait_blocked")}}

    def _write_alert(self, t: int) -> None:
        """alert.json for the gateway's Modbus outputs: rewritten when the published alert changes."""
        if not self.out:
            return
        a = self.published_alert(t)
        key = json.dumps({k: v for k, v in (a or {}).items() if k not in ("slot", "clock")}, sort_keys=True, default=str)
        if key == getattr(self, "_alert_key", None):
            return
        self._alert_key = key
        self.out.mkdir(parents=True, exist_ok=True)
        tmp = self.out / "alert.json.tmp"
        tmp.write_text(json.dumps({"alert": a}, default=str))
        tmp.replace(self.out / "alert.json")

    def heats_actual(self) -> list[dict]:
        p = self.profile
        return [{"id": r.id, "furnace": p.furnaces[r.furnace].id, "grade": p.grades[r.grade].name,
                 "first": hhmm(r.first), "start": hhmm(r.start), "tap": hhmm(r.tap),
                 "status": "cut" if r.cut is not None else ("tapped" if r.tap <= self.slot else "running"),
                 "cut": hhmm(r.cut) if r.cut is not None else None, "cold": r.cold}
                for r in sorted(self.day.ran, key=lambda r: (r.first, r.furnace))]

    def state(self) -> dict:
        with self.lock:
            v = self.meter.values()
            t = self.slot
            return {
                "label": self.label, "synthetic": True, "unit": self.unit, "date": self.date.isoformat(),
                "tariff_id": self.tariff.get("id"), "policy": self.policy, "disturb": self.disturb,
                "clock": self.clock().strftime("%H:%M"), "slot": t, "speed": self.speed, "done": self.done,
                "zone": self.zone[t % SLOTS],
                "meter": {k: v.get(k) for k in ("kw", "kva", "kvar", "pf", "v_ll", "i_avg", "hz",
                                                "kwh_del_f", "kvah_del_f")},
                "furnaces": [{"id": f.id, "down": t in self.day.off[i], "busy": any(
                    r.furnace == i and r.cut is None and r.first <= t < r.tap for r in self.day.ran)}
                    for i, f in enumerate(self.profile.furnaces)],
                "power_cut": t in self.day.no_power,
                "heats_actual": self.heats_actual(),
                "plan_original": _plan_view(self.plan0),
                "plan_current": _plan_view(self.day.plan),
                "faults": list(self.faults), "replans": list(self.replans),
                "events": list(self.day.result.events),
                "md_alert": self.alert if self.alert and self.alert_slot == t else None,
                "md_events": [dict(e) for e in self.md_events],
                "scenario": self.scenario,
            }

    # ---- maximum demand alert
    def metered_md_kva(self) -> float:
        """The day's highest 15-minute kVA so far in the slots the tariff's billing demand counts,
        from the energy the meter integrated over each finished quarter hour."""
        excluded = set(self.tariff["billing_demand"].get("md_excluded_zones", []))
        return max((vah / 1e3 / 0.25 for s, vah in self.truth_vah.items()
                    if (s + 1) * SLOT_S <= self.T and self.zone[s % SLOTS] not in excluded), default=0.0)

    def due_heat(self, t: int) -> str | None:
        """The plan's heat that is due at slot t (its first busy slot now, or up to 2 h late) and has
        not started on the floor: what the supervisor is about to start."""
        ids = {h["id"] for h in self.day.plan["heats"] if h["status"] == "planned"}
        due = [p for p in self.day.pending if p.id in ids and not p.remelt and t - 8 <= p.first <= t]
        return max(due, key=lambda p: (p.first, p.furnace)).id if due else None

    def _check_md(self, t: int) -> None:
        """At the start of quarter hour t, before the floor starts what is due: planning.md_alert for
        the due heat, with the meter's kVA at that instant and the day's metered MD so far (the month's,
        if the plan carries a higher one). An alert is live in /state only while its decision is open:
        with "wait" (and a wait that breaks no rule) the heat is held until the alert's start_at and the
        alert stays up until then; otherwise the heat starts now and the alert becomes an event at once.
        Either way md_events records what happened, the model's numbers and, as its quarter hours
        close, the metered outcome."""
        if self.hold:                                       # a heat waiting on its alert
            if t < self.hold["until"]:
                self.alert_slot = t
                return
            self.hold, self.alert = None, None              # the wait is over: the heat may start now
        self.alert, self.alert_slot = None, t
        if self.policy == "usual" or not self.powered(t):
            return
        hid = self.due_heat(t)
        if hid is None or any(e["heat_id"] == hid for e in self.md_events):
            return
        md = max(self.metered_md_kva(), (self.day.plan.get("month_inputs") or {}).get("md_so_far_kva") or 0.0)
        # the meter as it reads at the first instant of quarter hour t: what is running now
        # (a heat that overruns included), before the due heat starts
        kva = self.kw_at(t) / self.pf
        # what the heats already running will draw from now on (a heat running long included):
        # ASSUMPTION, the supervisor knows from the furnace when the running heat will tap
        running = [r for r in self.day.ran if r.cut is None and r.first < t and max(r.kw, default=-1) >= t]
        ahead = {s: sum(r.kw.get(s, 0.0) for r in running) for s in range(t, t + 24)}
        a = md_alert(self.day.plan, t, meter_kva=kva, md_so_far_kva=md,
                     profile=self.profile, tariff=self.tariff, heat_id=hid, running_kw=ahead)
        if a is None:
            return
        p = next(p for p in self.day.pending if p.id == hid)
        fid = self.profile.furnaces[p.furnace].id
        beside = sorted({self.profile.furnaces[r.furnace].id for r in self.day.ran
                         if r.cut is None and r.kw.get(t, 0.0) > 0 and r.furnace != p.furnace})
        can_wait = bool(a["wait_min"]) and not a["wait_blocked"]
        ev = {"clock": hhmm(t), "slot": t, "heat_id": hid, "furnace": fid, "beside": beside,
              "response": "waited" if self.md_response == "wait" and can_wait else "started",
              "reason": None, "started_at": None, "wait_min": 0,
              "alert": {k: a[k] for k in ("start_now_kva", "threshold_kva", "md_so_far_kva", "floor_kva", "rs_month",
                                          "wait_min", "start_at", "wait_rs", "wait_blocked")},
              "outcome": {"md_kva": None, "rs_month": None, "avoided_rs_month": None, "final": False}}
        if ev["response"] == "waited":
            until = t + a["wait_min"] // 15
            ev["wait_min"] = a["wait_min"]
            self.day.held[hid] = until
            self.hold = {"heat_id": hid, "until": until}
            self.alert = a                                  # live until the hold ends
        else:
            if self.md_response == "wait":
                ev["reason"] = f"wait_blocked:{a['wait_blocked']}" if a["wait_blocked"] else "no_wait_fits"
            self.alert = None                               # the heat starts now: the alert is an event
        self.md_events.append(ev)

    def _track_md(self, t: int) -> None:
        """After the floor's step at t: note when each alerted heat actually started."""
        for ev in self.md_events:
            if ev["started_at"] is None:
                r = next((r for r in self.day.ran if r.id == ev["heat_id"]), None)
                if r is not None:
                    ev["started_at"] = hhmm(r.first)
                    ev["wait_min"] = max(0, (r.first - ev["slot"]) * 15)
        if self.hold and any(e["heat_id"] == self.hold["heat_id"] and e["started_at"] for e in self.md_events):
            self.hold, self.alert = None, None

    def _demand_rs(self, kva: float) -> float:
        """This month's demand charge, duty included, on `kva` (planning.md_alert's pricing)."""
        t = self.tariff
        duty = 1 + t["duty"]["pct"] / 100 * ("demand" in t["duty"]["base"])
        return tariffs.demand_rs(t, kva) * duty

    def _md_outcomes(self) -> None:
        """Each alerted heat's metered outcome: the highest counted 15-min kVA over the quarter hours
        it drew that have closed, and the month's demand charge it added above the alert's threshold
        (for a hold, the charge avoided against starting at once, as the alert priced it). Final once
        the heat has tapped (or was cut) and its last quarter hour closed."""
        excluded = set(self.tariff["billing_demand"].get("md_excluded_zones", []))
        for ev in self.md_events:
            o = ev["outcome"]
            if o["final"] or ev["started_at"] is None:
                continue
            r = next((r for r in self.day.ran if r.id == ev["heat_id"]), None)
            if r is None:
                continue
            last = r.cut if r.cut is not None else r.tap
            slots = [s for s in range(r.first, last) if (s + 1) * SLOT_S <= self.T
                     and self.zone[s % SLOTS] not in excluded and s in self.truth_vah]
            if not slots:
                continue
            md = max(self.truth_vah[s] / 1e3 / 0.25 for s in slots)
            thr = ev["alert"]["threshold_kva"]
            rs = max(0.0, self._demand_rs(max(md, thr)) - self._demand_rs(thr))
            o.update(md_kva=md, rs_month=rs,
                     avoided_rs_month=ev["alert"]["rs_month"] - rs if ev["response"] == "waited" else None,
                     final=last * SLOT_S <= self.T)

    def truth_series(self) -> dict:
        """The energy the meter integrated, per slot (kWh, kVAh), keyed by timeline slot."""
        return {s: (w / 1e3, self.truth_vah.get(s, 0.0) / 1e3) for s, w in sorted(self.truth_wh.items())}


def _plan_view(plan: dict) -> dict:
    n = plan["numbers"]
    return {"heats": [{k: h.get(k) for k in ("id", "furnace", "grade", "first", "start", "tap", "status", "zone",
                                              "first_slot", "start_slot", "tap_slot", "hold_min", "cold")}
                      for h in plan["heats"]],
            "now": plan.get("now"), "shortfall": plan.get("shortfall"),
            "energy_rs": n["energy_rs"], "kwh": n["kwh"], "peak_kva": n["peak_kva"], "load_kw": n["load_kw"],
            "solver": plan.get("solver"), "lost": plan.get("lost", [])}


def _slot_of(hhmm_: str, o: int) -> int:
    h, m = map(int, hhmm_.split(":"))
    s = (h * 60 + m) // 15
    return s + SLOTS if s < o - SLOTS // 2 else s


# ---------------------------------------------------------------- where the scripted demo's overrun goes
# One rule for the live rig (--scenario demo) and the static demo (demo_data.rig_file), so both tell the
# same story: the first heat that falls due beside another furnace's melting heat (2 h or more into the
# shift) whose demand alert can wait within every shop-floor rule; if none can, the first whose alert
# fires, labelled with why waiting was not possible (the alert then advises a re-plan). No other unit
# or day is searched for a "wait" scene.
DEMO_WAIT_LABEL = "placed where waiting is possible, to show the alert's advice"
DEMO_NO_WAIT_LABEL = "no overlap today allows waiting within the mould rule; the alert advises a re-plan"


class NoDemoCue(ValueError):
    """The plan has no heat that falls due beside another furnace's heat: no demo overrun to script."""


def demo_trip(cue: str, trip_at: str | None) -> str | None:
    """The scripted trip is kept clear of the alert's story: one within an hour of the cue (either side)
    would cut the overrunning heat or the waiting one, so it moves to 65 min after the cue."""
    if trip_at is None:
        return None
    m = lambda x: int(x[:2]) * 60 + int(x[3:])               # noqa: E731
    if abs(m(trip_at) - m(cue)) >= 60:
        return trip_at
    t = (m(cue) + 65) % 1440
    return f"{t // 60:02d}:{t % 60:02d}"


def demo_candidates(plan: dict, shift0_slot: int) -> list[dict]:
    """Heats, 2 h or more into the shift, that fall due while a heat on another furnace is still melting."""
    heats = plan["heats"]
    return [x for x in sorted(heats, key=lambda h: h["first_slot"]) if x["first_slot"] >= shift0_slot + 8
            and any(h["furnace"] != x["furnace"] and h["start_slot"] < x["first_slot"] <= h["tap_slot"] for h in heats)]


def demo_cue(profile: ShopProfile, tariff, date, plan: dict, unit: str = "unit", dist: Disturbances | None = None,
             standby_kw: float | None = None, factor: float = 1.3) -> dict:
    """The demo overrun's time by the rule above: {"due" (None: no candidate), "heat_id", "wait_possible",
    "label", "reason", "tried": per candidate, whether its alert fired and what the floor did}.
    Each candidate is tried on the scripted day itself (run to its due time, the alert answered "wait")."""
    cands = demo_candidates(plan, window_of(profile.shifts)[0][0])
    if not cands:
        return {"due": None, "heat_id": None, "wait_possible": False, "label": None,
                "reason": "no heat falls due beside another furnace's heat", "tried": []}
    tried = []
    for x in cands:
        d = Driver(profile, tariff, date, unit=unit, policy="replan", dist=dist, standby_kw=standby_kw, plan=plan,
                   scenario="demo", overrun_at=x["first"], trip_at=None, md_response="wait", overrun_factor=factor)
        d.advance((x["first_slot"] + 1) * SLOT_S)
        ev = next((e for e in d.md_events if e["heat_id"] == x["id"]), None)
        tried.append({"due": x["first"], "heat_id": x["id"], "alert": ev is not None,
                      "response": ev["response"] if ev else None, "reason": ev["reason"] if ev else None})
        if ev and ev["response"] == "waited":
            return {"due": x["first"], "heat_id": x["id"], "wait_possible": True, "label": DEMO_WAIT_LABEL,
                    "reason": f"first heat due beside another furnace's whose alert can wait ({x['id']})",
                    "tried": tried}
    fired = [t for t in tried if t["alert"]]
    pick = (fired or tried)[0]
    reasons = sorted({t["reason"] for t in fired if t["reason"]})
    if not fired:
        label = "no overlap today raises a demand alert"
    elif reasons == ["wait_blocked:moulds"]:
        label = DEMO_NO_WAIT_LABEL
    else:
        label = f"no overlap today allows waiting ({', '.join(reasons) or 'no wait fits'}); the alert advises a re-plan"
    return {"due": pick["due"], "heat_id": pick["heat_id"], "wait_possible": False, "label": label,
            "reason": "no alert could wait: " + (", ".join(reasons) or "none raised") + "; first overlap with an alert kept",
            "tried": tried}

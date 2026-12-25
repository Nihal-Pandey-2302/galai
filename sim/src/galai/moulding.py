"""The moulding line on the simulated floor: the planner's line model, run as the day unfolds.

The planner (milp, rules._mould_pass) keeps every tap to a moulding line that makes moulds at
its uniform pace, at most `mould_cap_factor` times faster (ASSUMPTION, params.py), keeps a
finished mould at most `mould_buffer_slots` before metal reaches it, and holds at most
`mould_max_waiting_t` tonnes of finished moulds on the floor (counted after the pours of the
moment). The simulated floor (simulator._Day, the rig and pilot_day) keeps the same line, in
every arm:

  - the line runs in the plan window's slots and the overtime after the last shift
    (rules.mould_span), except while it is stopped or the power is off (the sand plant is
    electric), at up to the planner's top pace;
  - it makes the moulds for the pours due within the buffer (the heats melting at their tap, the
    heats still to start at their soonest tap), as far as its pace and the floor space allow: the
    most the planner's line could have finished by then, so a day run as planned is never held up;
  - a finished mould that waits longer than the buffer is broken up (green sand dries) and
    made again;
  - a heat starts only if the line will have its moulds when it taps (ASSUMPTION: the
    supervisor knows the tap time as the heat will run, the knowledge pilot_day and the rig
    already give the re-planner for an overrun), and a heat that taps before its moulds are
    ready holds its metal, at holding power, until they are.

So a floor that does not re-plan catches up after a stop or a trip no faster than the line
makes moulds, as the re-plan does.

Time is in units: `per_slot` units per 15-minute slot (1 for the slot-level simulator, 15 for
the minute-level pilot day), on the plan's timeline.
"""

from bisect import bisect_right
from itertools import accumulate

from .shop import Shop, window_slots

TOL = 1e-6


class FloorLine:
    def __init__(self, shop: Shop, window, last: int, per_slot: int = 1):
        """`window`: the plan's shift window in slots; `last`: the latest tap, in units (the overtime's end)."""
        window = sorted(tuple(w) for w in window)
        self.u = per_slot
        n = len(window_slots(window))
        nominal_t = sum(shop.kinds[f][g].t for f, g in shop.heat_list)
        rate = shop.mould_rate_t_slot if shop.mould_rate_t_slot is not None else nominal_t / n
        self.hi = shop.mould_cap_factor * rate / per_slot           # tonnes of moulds per unit, at the top pace
        self.buf = shop.mould_buffer_slots * per_slot
        self.cap = shop.mould_max_waiting_t
        self.end = window[-1][1] * per_slot
        self.last = last
        self.slots = {s for a, b in window for s in range(a, b)}
        self.off: set[int] = set()                  # units the line is stopped or has no power
        self.batches: list[list[float]] = []        # [finished at (unit), tonnes], oldest first
        self.made = 0.0
        self.scrapped = 0.0

    # ---- state
    def runs(self, x: int) -> bool:
        return (x // self.u in self.slots or self.end <= x < self.last) and x not in self.off

    def stop(self, a: int, b: int) -> None:
        """The line makes nothing in units a..b-1 (a moulding stop or a power cut)."""
        self.off.update(range(a, b))

    def _fresh(self, x: int, batches=None) -> list[list[float]]:
        bs = self.batches if batches is None else batches
        keep = [b for b in bs if b[0] >= x - self.buf]
        if batches is None:
            self.scrapped += sum(b[1] for b in bs if b[0] < x - self.buf)
            self.batches = keep
        return keep

    def waiting(self, x: int) -> float:
        return sum(b[1] for b in self._fresh(x))

    # ---- the floor's calls
    def pour(self, x: int, tonnes: float) -> bool:
        """Pour `tonnes` at x into the oldest fresh moulds; False (nothing poured) if too few wait."""
        if self.waiting(x) < tonnes - TOL:
            return False
        self.batches = _take(self.batches, tonnes)
        return True

    def make(self, x: int, demand: list[tuple[int, float]]) -> None:
        """The line's work in unit x. `demand`: (tap unit, tonnes) of every heat still to pour today,
        those melting at their tap and those waiting to start at their soonest tap. The line makes
        moulds for the pours due within the buffer, at its top pace and within the floor space after
        the pours due at x + 1: the most the planner's line could have finished by then."""
        if self.runs(x):
            first = min((t for t, q in demand if q > TOL), default=None)
            self.batches = self._make(x, self.batches, sum(q for t, q in demand if t <= x + 1 + self.buf),
                                      sum(q for t, q in demand if t <= x + 1), first)

    def _make(self, x: int, batches: list[list[float]], due_by: float, due_next: float,
              first: int | None) -> list[list[float]]:
        """One unit of the line's work on `batches`; returns the batches after it. Moulds that would be
        stale before the next pour due (`first`) are broken up now and made again."""
        real = batches is self.batches
        if first is not None:
            stale = [b for b in batches if b[0] < first - self.buf]
            if stale:
                batches = [b for b in batches if b[0] >= first - self.buf]
                if real:
                    self.scrapped += sum(b[1] for b in stale)
        w = sum(b[1] for b in batches)
        room = due_by - w
        if self.cap is not None:
            room = min(room, self.cap + due_next - w)
        q = min(self.hi, room)
        if q > TOL:
            batches = batches + [[x + 1, q]]
            if real:
                self.made += q
        return batches

    def ready_by(self, x: int, tap: int, tonnes: float, melting: list[tuple[int, float]],
                 waiting: list[tuple[int, float]] = ()) -> bool:
        """Will the line have `tonnes` of moulds for a heat starting now (unit x) that taps at `tap`,
        after the heats already melting pour (`melting`: (tap unit, tonnes))? `waiting`: the other
        heats still to start, at their soonest tap (the line makes for them too, as make() does).
        The line's known stops count; one not yet known does not."""
        if tap > self.last:
            return False
        batches = [list(b) for b in self._fresh(x)]
        melting = sorted(melting)
        mt = [t for t, _q in melting]
        mc = list(accumulate((q for _t, q in melting), initial=0.0))
        waiting = sorted(waiting)
        wt = [t for t, _q in waiting]
        wc = list(accumulate((q for _t, q in waiting), initial=0.0))
        owed = 0.0                                    # tonnes of melting heats that tapped and wait for moulds
        i = 0
        for y in range(x, tap + 1):
            batches = self._fresh(y, batches)
            while i < len(melting) and melting[i][0] <= y:
                owed += melting[i][1]
                i += 1
            if owed > TOL:
                q = min(owed, sum(b[1] for b in batches))
                batches = _take(batches, q)
                owed -= q
            if y == tap:
                return owed <= TOL and sum(b[1] for b in batches) >= tonnes - TOL
            if self.runs(y):
                due = []
                for thr in (y + 1 + self.buf, y + 1):
                    due.append(owed + mc[bisect_right(mt, thr)] - mc[i] + (tonnes if tap <= thr else 0.0)
                               + wc[bisect_right(wt, thr)])
                first = y if owed > TOL else min([tap] + mt[i:i + 1] + wt[:1])
                batches = self._make(y, batches, *due, max(first, y + 1) if owed <= TOL else y)
        return False


def _take(batches: list[list[float]], tonnes: float) -> list[list[float]]:
    out, left = [], tonnes
    for f, q in batches:
        if left > TOL:
            use = min(q, left)
            left -= use
            q -= use
        if q > TOL:
            out.append([f, q])
    return out

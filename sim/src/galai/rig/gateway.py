"""The gateway: polls the meter over Modbus as a field gateway would.

Run as its own process (`python -m galai.rig.gateway`, started by `galai
rig`). Nothing here knows the meter is simulated except what the meter
answers: it reads the register blocks of registers.BLOCKS, checks the
Product ID is an EM6400NG's (15511), and labels everything "simulated" when
the model register says so. Pointed at a real EM6400NG behind an RS-485 to
Ethernet converter, the same code runs with a different --host/--unit.

Each poll reads the meter clock, the INT64 energy registers (Wh, VARh, VAh;
1 Wh resolution) and the clock again; a poll whose two clock reads differ is
retried, so energy and time belong together. 15-minute intervals are the
differences of the energy registers at each quarter hour by the meter's
clock: near a boundary the gateway polls fast, so it reads the boundary
itself; if it misses one, the boundary value is interpolated between the two
polls around it (flagged), and if those are more than 5 minutes apart the
intervals touching it are left as gaps, never guessed.

With --publish-port it also serves Galai's outputs (outputs.py: next heat, demand alert, rupees at
risk, planned kVA) as a read-only Modbus TCP device, from plan.json and alert.json in --out and the
meter's clock; register list in docs/galai_registers.md.

Output (in --out): meter.csv (a MeterSeries in meter.py's CSV format,
interval end stamps), series.json and gateway.json (live readings, raw
registers of the last read, plan vs metered Rs so far priced with the real
tariff).
"""

import argparse
import datetime as dt
import json
import math
import sys
import time
from pathlib import Path

from .. import tariff as tariffs
from ..tariff import SLOT_H, SLOTS, zones
from . import outputs as go
from . import registers as rg
from .meter import LABEL, LABEL_RTU

INTERVAL = dt.timedelta(minutes=15)
MAX_BRIDGE = dt.timedelta(minutes=5)       # interpolate a boundary only between polls this close


METER_STEP_S = 60                          # the rig's meter updates its registers once per simulated minute


class IdentityError(RuntimeError):
    pass


class SpeedError(RuntimeError):
    pass


class Gateway:
    def __init__(self, host: str = "127.0.0.1", port: int = 5020, unit_id: int = 1, rtu: str | None = None,
                 baudrate: int = 19200, parity: str = "E", timeout: float = 1.0):
        self.host, self.port, self.unit_id, self.rtu = host, port, unit_id, rtu
        self.baudrate, self.parity, self.timeout = baudrate, parity, timeout
        self.client = None
        self.identity: dict = {}
        self.simulated = True
        self.last: dict = {}
        self.raw: list[dict] = []
        self.snaps: list[tuple[dt.datetime, int, int, int]] = []   # (meter clock, Wh, VARh, VAh)
        self.boundary: dict[dt.datetime, tuple[int, int, bool]] = {}  # quarter hour -> (Wh, VAh, exact)
        self.polls = self.errors = 0
        self.read_ms: list[float] = []
        self.snapshot_s = 0.0
        self._tariffs: dict = {}
        self.log: list[str] = []
        self.outputs: go.OutputServer | None = None    # Galai's outputs on Modbus TCP (--publish-port)

    # ---- Modbus
    def connect(self) -> dict:
        from pymodbus.client import ModbusSerialClient, ModbusTcpClient
        if self.rtu:
            self.client = ModbusSerialClient(self.rtu, baudrate=self.baudrate, parity=self.parity, bytesize=8,
                                             stopbits=1, timeout=self.timeout)
        else:
            self.client = ModbusTcpClient(self.host, port=self.port, timeout=self.timeout)
        if not self.client.connect():
            raise ConnectionError(f"no meter at {self.rtu or f'{self.host}:{self.port}'}")
        pid = self.read("identity")["product_id"]
        if pid != rg.EM6400NG_PRODUCT_ID:
            raise IdentityError(f"Product ID {pid}: not an EM6400NG register map (wants {rg.EM6400NG_PRODUCT_ID})")
        self.identity = {"product_id": pid, **self.read("model"), **self.read("maker"), **self.read("name")}
        self.simulated = self.identity["meter_model"].endswith("-SIM") or self.identity["manufacturer"] != "Schneider Electric"
        return self.identity

    @property
    def label(self) -> str:
        if not self.simulated:
            return f"EM6400NG, Modbus {'RTU' if self.rtu else 'TCP'}"
        return LABEL_RTU if self.rtu else LABEL

    def close(self) -> None:
        if self.client:
            self.client.close()

    def read(self, block: str, keep_raw: bool = False) -> dict:
        a, n = rg.block_span(block)
        t0 = time.perf_counter()
        r = self.client.read_holding_registers(a, count=n, device_id=self.unit_id)
        self.read_ms.append((time.perf_counter() - t0) * 1e3)
        if r.isError():
            raise IOError(f"read {block} at {a} x{n}: {r}")
        vals = rg.decode_block(block, r.registers)
        if keep_raw:
            i = 0
            for k in rg.BLOCKS[block]:
                reg = rg.BY_KEY[k]
                self.raw.append({"register": reg.register, "address": reg.address, "name": reg.name,
                                 "type": reg.dtype, "units": reg.units,
                                 "words": [f"0x{w:04X}" for w in r.registers[i:i + reg.size]], "value": vals[k]})
                i += reg.size
        return vals

    def _clock(self) -> dt.datetime:
        c = self.read("clock")
        return dt.datetime(c["year"], c["month"], c["day"], c["hour"], c["minute"], c["second"], c["msec"] * 1000)

    def poll(self) -> dt.datetime:
        """One consistent read of clock and energy, then the live values. Returns the meter clock."""
        for _ in range(5):
            c1 = self._clock()
            e = self.read("energy")
            if self._clock() == c1:
                break
        else:
            raise IOError("meter clock kept moving during the energy read")
        self.raw = []
        live = {**self.read("power", True), **self.read("voltage", True), **self.read("current", True),
                **self.read("hz", True)}
        self.last = {"clock": c1.isoformat(), **{k: live.get(k) for k in ("kw", "kva", "kvar", "pf", "v_ll", "i_avg", "hz")},
                     "wh": e["wh_del"], "vah": e["vah_del"], "varh": e["varh_del"]}
        self.polls += 1
        self._add(c1, e["wh_del"], e["varh_del"], e["vah_del"])
        return c1

    # ---- intervals
    def _add(self, t: dt.datetime, wh: int, varh: int, vah: int) -> None:
        if self.snaps and t <= self.snaps[-1][0]:
            return
        prev = self.snaps[-1] if self.snaps else None
        self.snaps = (self.snaps + [(t, wh, varh, vah)])[-2:]
        q = _floor_q(t)
        if prev is None:
            if t == q:
                self.boundary[q] = (wh, vah, True)
            return
        b = _floor_q(prev[0]) + INTERVAL
        while b <= t:
            if b == t:
                self.boundary[b] = (wh, vah, True)
            elif t - prev[0] <= MAX_BRIDGE:
                f = (b - prev[0]) / (t - prev[0])
                self.boundary[b] = (round(prev[1] + f * (wh - prev[1])), round(prev[3] + f * (vah - prev[3])), False)
            else:
                self.log.append(f"no reading near {b:%H:%M}: intervals around it left as gaps")
            b += INTERVAL

    def intervals(self) -> list[dict]:
        """Closed 15-min intervals: start, end, kWh, kVAh, exact (both ends read, not interpolated)."""
        out = []
        for b in sorted(self.boundary):
            a = b - INTERVAL
            if a in self.boundary:
                (w1, v1, x1), (w2, v2, x2) = self.boundary[a], self.boundary[b]
                out.append({"start": a, "end": b, "kwh": (w2 - w1) / 1e3, "kvah": (v2 - v1) / 1e3, "exact": x1 and x2})
        return out

    def series(self) -> dict:
        """A MeterSeries (meter.read_csv's dict): from midnight of the first interval's day, gaps as NaN."""
        iv = self.intervals()
        if not iv:
            return {"start": None, "interval_min": 15, "tz": "Asia/Kolkata", "kwh": [], "kvah": [], "warnings": [],
                    "synthetic": self.simulated}
        t0 = dt.datetime.combine(iv[0]["start"].date(), dt.time())
        n = int((iv[-1]["end"] - t0) / INTERVAL)
        kwh, kvah = [math.nan] * n, [math.nan] * n
        for r in iv:
            j = int((r["start"] - t0) / INTERVAL)
            kwh[j], kvah[j] = r["kwh"], r["kvah"]
        interp = sum(1 for r in iv if not r["exact"])
        warn = [f"{interp} of {len(iv)} intervals have an interpolated end"] if interp else []
        return {"start": t0.isoformat(timespec="minutes"), "interval_min": 15, "tz": "Asia/Kolkata",
                "kwh": kwh, "kvah": kvah, "warnings": warn + self.log[-5:], "synthetic": self.simulated,
                "source": self.label}

    def csv(self) -> str:
        """meter.py's CSV (timestamp = interval end, kWh, kVAh), measured intervals only."""
        rows = ["timestamp,kwh,kvah"] + [f"{r['end']:%Y-%m-%d %H:%M},{r['kwh']:.3f},{r['kvah']:.3f}"
                                          for r in self.intervals()]
        return "\n".join(rows) + "\n"

    # ---- plan vs metered, priced
    def prices(self, plan: dict) -> dict:
        """Rs so far for the metered day and for the plans over the same quarter hours, priced by
        the evaluator (evaluate.score_load: the tariff's per-unit lines and duty, ToD season of the
        plan's month). The metered side uses the PF the meter measured (kWh / kVAh so far). The
        demand charge is monthly and not split into days here; md_kva is the day's highest
        15-minute kVA so far, for the month's maximum demand."""
        from ..evaluate import score_load
        t = self._tariffs.get(plan["tariff_id"]) or self._tariffs.setdefault(plan["tariff_id"], tariffs.load(plan["tariff_id"]))
        month = plan["month"]
        z = zones(t, month)
        day0 = dt.datetime.combine(dt.date.fromisoformat(plan["date"]), dt.time())
        iv = [r for r in self.intervals() if r["start"] >= day0]
        kwh = sum(r["kwh"] for r in iv)
        kvah = sum(r["kvah"] for r in iv)
        pf_m = kwh / kvah if kvah > 0 else plan["pf"]
        done = [int((r["start"] - day0) / INTERVAL) % SLOTS for r in iv]
        metered = [0.0] * SLOTS
        for r, s in zip(iv, done):
            metered[s] = r["kwh"] / SLOT_H

        def rs(kw, pf):
            return score_load(kw, pf, t, 1.0, month).cost

        def masked(load, keep):
            return [load[s] if s in keep else 0.0 for s in range(SLOTS)]

        so_far, rest = set(done), set(range(SLOTS)) - set(done)
        actual = rs(metered, pf_m)
        out = {"label": self.label, "intervals": len(iv),
               "metered_kwh": kwh, "metered_kvah": kvah, "metered_pf": pf_m, "actual_rs": actual,
               "md_kva": max((r["kvah"] / SLOT_H for r in iv), default=0.0), "by_zone_kwh": {}}
        for r, s in zip(iv, done):
            out["by_zone_kwh"][z[s]] = out["by_zone_kwh"].get(z[s], 0.0) + r["kwh"]
        for name in ("original", "current"):
            load = plan[name]["load_kw"]
            out[f"{name}_plan_rs"] = rs(masked(load, so_far), plan["pf"])
            out[f"{name}_plan_kwh"] = sum(load[s] for s in so_far) * SLOT_H
            out[f"{name}_plan_day_rs"] = plan[name]["energy_rs"]
        out["projected_day_rs"] = actual + rs(masked(plan["current"]["load_kw"], rest), plan["pf"])
        return out

    def state(self, plan: dict | None = None) -> dict:
        iv = self.intervals()
        st = {"label": self.label, "simulated": self.simulated,
              "endpoint": self.rtu or f"{self.host}:{self.port}", "unit_id": self.unit_id, "identity": self.identity,
              "polls": self.polls, "errors": self.errors, "last": self.last, "raw": self.raw,
              "read_ms_p50": sorted(self.read_ms)[len(self.read_ms) // 2] if self.read_ms else None,
              "intervals": [{"end": r["end"].strftime("%H:%M"), "kwh": round(r["kwh"], 3), "kvah": round(r["kvah"], 3),
                             "exact": r["exact"]} for r in iv[-96:]],
              "log": self.log[-10:]}
        if plan:
            try:
                st["priced"] = self.prices(plan)
            except Exception as e:      # noqa: BLE001 - a bad plan file must not stop metering
                st["priced"] = {"error": str(e)}
        return st

    # ---- keeping up with a compressed clock
    def calibrate(self, n: int = 20) -> float:
        """Seconds one consistent snapshot (clock, energy, clock) takes on this link, p95."""
        xs = []
        for _ in range(n):
            t0 = time.perf_counter()
            self._clock()
            self.read("energy")
            self._clock()
            xs.append(time.perf_counter() - t0)
        self.snapshot_s = sorted(xs)[int(0.95 * (n - 1))]
        return self.snapshot_s

    def max_speed(self, step_s: float = METER_STEP_S) -> float:
        """The fastest clock compression at which every quarter hour is still read at the boundary
        itself: the meter holds each simulated minute for step_s / speed real seconds, and the
        gateway needs about three snapshot times inside it (see the clock move, read, check)."""
        return step_s / (3 * max(self.snapshot_s, 1e-4))

    def _wait_for(self, boundary: dt.datetime, speed: float, step_s: float, stop) -> None:
        """Sleep until just before the meter's clock reaches `boundary`, then watch the clock, so the
        next poll lands on the boundary itself. Bounded: gives up a little after it should have come."""
        c = self._clock()
        if c >= boundary:
            return
        tick = step_s / speed
        ahead = (boundary - c).total_seconds() / speed     # real seconds, from the last register update
        time.sleep(max(0.0, ahead - tick - 0.005))          # the meter may be up to one update ahead of c
        give_up = time.monotonic() + 2 * tick + 0.5
        while (stop is None or not stop.is_set()) and time.monotonic() < give_up:
            if self._clock() >= boundary:
                return

    # ---- the loop
    def publish(self, plan: dict | None, alert_path: Path, clock: dt.datetime) -> dict | None:
        """Set the output registers from the plan, alert.json and the meter clock (no-op without a server)."""
        if self.outputs is None:
            return None
        alert = None
        if alert_path.exists():
            try:
                alert = json.loads(alert_path.read_text()).get("alert")
            except json.JSONDecodeError:
                alert = None
        v = go.values(plan, alert, clock)
        self.outputs.update(v)
        return v

    def run(self, out: Path, speed: float, poll_s: float = 2.0, stop=None, plan_path: Path | None = None,
            step_s: float = METER_STEP_S) -> None:
        """Poll until stopped. The reads are scheduled on the meter's own clock: whenever the next
        quarter hour is due within one poll period, the gateway waits for it and reads the boundary
        itself, so every interval comes from two boundary readings at any speed the link keeps up
        with. A --speed faster than the link allows is refused at connect (SpeedError)."""
        out.mkdir(parents=True, exist_ok=True)
        plan_path = plan_path or out / "plan.json"
        plan, plan_mtime = None, None
        connected = False
        while stop is None or not stop.is_set():
            try:
                if not connected:
                    self.connect()
                    self.calibrate()
                    connected = True
                    if speed > self.max_speed(step_s):
                        msg = (f"--speed {speed:g} is faster than this link can read every quarter hour exactly "
                               f"(snapshot {self.snapshot_s * 1e3:.1f} ms, max {self.max_speed(step_s):,.0f}x)")
                        _write(out / "gateway.json", {**self.state(plan), "online": False, "error": msg})
                        raise SpeedError(msg)
                c = self.poll()
            except (ConnectionError, IOError, OSError) as e:
                self.errors += 1
                self.log.append(f"{dt.datetime.now():%H:%M:%S} meter offline: {str(e)[:80]}")
                self.close()
                connected = False
                _write(out / "gateway.json", {**self.state(plan), "online": False})
                time.sleep(2.0)
                continue
            if plan_path.exists() and plan_path.stat().st_mtime != plan_mtime:
                plan_mtime = plan_path.stat().st_mtime
                try:
                    plan = json.loads(plan_path.read_text())
                except json.JSONDecodeError:
                    pass
            self.publish(plan, out / "alert.json", c)
            _write(out / "gateway.json", {**self.state(plan), "online": True, "speed": speed,
                                          "snapshot_ms": self.snapshot_s * 1e3, "max_speed": self.max_speed(step_s)})
            (out / "meter.csv").write_text(self.csv())
            _write(out / "series.json", self.series())
            b = _floor_q(c) + INTERVAL
            if (b - c).total_seconds() / speed > poll_s:
                time.sleep(poll_s)
                continue
            try:
                self._wait_for(b, speed, step_s, stop)
            except (ConnectionError, IOError, OSError):
                pass                                       # the poll at the top of the loop reports it


def _floor_q(t: dt.datetime) -> dt.datetime:
    return t.replace(minute=t.minute - t.minute % 15, second=0, microsecond=0)


def _write(path: Path, obj) -> None:
    """Atomic JSON write; NaN gaps become null (strict JSON for the web)."""
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(_clean(obj), default=str, allow_nan=False))
    tmp.replace(path)


def _clean(o):
    if isinstance(o, float) and not math.isfinite(o):
        return None
    if isinstance(o, dict):
        return {k: _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    return o


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="galai-gateway", description="Poll an EM6400NG register map over Modbus")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5020)
    ap.add_argument("--unit", type=int, default=1, help="Modbus unit id (the meter's RTU address)")
    ap.add_argument("--rtu", help="serial port for Modbus RTU instead of TCP (19200 baud, 8 data bits, 1 stop bit)")
    ap.add_argument("--parity", default="E", choices=("E", "O", "N"), help="RTU parity (meter default E)")
    ap.add_argument("--baud", type=int, default=19200, help="RTU baud rate (meter: 4800-38400, default 19200)")
    ap.add_argument("--out", required=True)
    ap.add_argument("--speed", type=float, default=60.0, help="meter clock speed vs real time (60 in the rig)")
    ap.add_argument("--poll", type=float, default=2.0, help="seconds between polls")
    ap.add_argument("--publish-port", type=int, default=0,
                    help="also serve Galai's outputs as a read-only Modbus TCP device on this port (0: off)")
    ap.add_argument("--publish-host", default="127.0.0.1")
    a = ap.parse_args(argv)
    g = Gateway(a.host, a.port, a.unit, rtu=a.rtu, parity=a.parity, baudrate=a.baud)
    if a.publish_port:
        g.outputs = go.OutputServer()
        g.outputs.serve_tcp(a.publish_host, a.publish_port)
    try:
        g.run(Path(a.out), a.speed, a.poll)
    except KeyboardInterrupt:
        pass
    except SpeedError as e:
        print(f"gateway: {e}", file=sys.stderr)
        return 2
    finally:
        g.close()
        if g.outputs:
            g.outputs.stop()


if __name__ == "__main__":
    sys.exit(main())

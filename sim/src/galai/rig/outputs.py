"""Galai's outputs as a read-only Modbus TCP device: what the gateway publishes for a monitoring system.

The gateway (gateway.py) already reads the meter. With --publish-port it also serves Galai's own outputs
as holding registers, so any monitoring system that reads a generic Modbus device can show them beside
the meter: the next heat to switch on (furnace, time), the demand alert's state and the rupees at risk
this month, and the planned kVA. The register list is OUTPUTS below and docs/galai_registers.md, which
a test keeps equal to it.

Values come from the rig's files, never from a separate calculation: plan.json (the driver's current
plan, its heats and load_kw, which the evaluator priced) and alert.json (the driver's live demand alert,
planning.md_alert's own numbers). The clock is the meter's clock, as the gateway read it.

Conventions, the same as the EM6400NG register list the rig serves (registers.py): registers are
numbered from 1 in the document; the request address is register - 1; 32-bit values are big-endian,
most significant word first. Function 03 (read holding registers) only: any write answers exception 01
(illegal function), and an address outside the list answers exception 02 (illegal data address).
"""

import asyncio
import datetime as dt
import threading
from dataclasses import dataclass, field

NONE = 0xFFFF                                       # "no value" in a 16-bit time register
MAP_VERSION = 1


@dataclass(frozen=True)
class Out:
    register: int                                   # 1-based, as documented
    key: str
    name: str
    dtype: str                                      # INT16U or INT32U
    scale: str
    units: str
    note: str

    @property
    def address(self) -> int:
        return self.register - 1

    @property
    def size(self) -> int:
        return 2 if self.dtype == "INT32U" else 1


OUTPUTS = (
    Out(1, "map_version", "Register map version", "INT16U", "1", "", f"{MAP_VERSION} for this list"),
    Out(2, "plan_state", "Plan state", "INT16U", "1", "", "0 no plan yet, 1 a plan is loaded"),
    Out(3, "clock_min", "Clock of these values", "INT16U", "1", "min",
        "minutes since midnight on the meter's clock when the values were last set (0 to 1439)"),
    Out(4, "next_furnace", "Next heat: furnace", "INT16U", "1", "",
        "1 furnace A, 2 furnace B, and so on; 0 no heat left to switch on today"),
    Out(5, "next_start_min", "Next heat: switch-on time", "INT16U", "1", "min",
        f"minutes since midnight of the plan's day (may pass 1440 after midnight); {NONE} none"),
    Out(6, "next_heat", "Next heat: number", "INT16U", "1", "", "the plan's heat number (H4 reads 4); 0 none"),
    Out(7, "alert_state", "Demand alert", "INT16U", "1", "",
        "0 none; 1 alert, waiting avoids it (wait advised); 2 alert, no wait avoids it or waiting breaks a "
        "shop-floor rule"),
    Out(8, "alert_furnace", "Demand alert: furnace", "INT16U", "1", "", "the furnace whose start would lift the demand; 0 none"),
    Out(9, "alert_start_min", "Demand alert: start without the extra charge at", "INT16U", "1", "min",
        f"minutes since midnight of the plan's day; {NONE} none"),
    Out(10, "rs_at_risk", "Rupees at risk this month", "INT32U", "1", "Rs",
        "what starting now adds to this month's demand charge, duty included (planning.md_alert rs_month); "
        "0 when there is no alert"),
    Out(12, "planned_kva", "Planned kVA now", "INT16U", "1", "kVA",
        "the current plan's load for this quarter hour over the plan's power factor"),
    Out(13, "planned_peak_kva", "Planned peak kVA today", "INT16U", "1", "kVA", "the current plan's highest quarter-hour kVA"),
    Out(14, "replans", "Re-plans so far", "INT16U", "1", "", "how many times the day has been re-planned"),
)
BY_KEY = {o.key: o for o in OUTPUTS}
FIRST, LAST = OUTPUTS[0].address, OUTPUTS[-1].address + OUTPUTS[-1].size     # [FIRST, LAST)


def _min_of_day(t: dt.datetime, day0: dt.datetime) -> int:
    return int((t - day0).total_seconds() // 60)


def _furnace_no(f) -> int:
    """'A' -> 1, 'B' -> 2; an index (int) -> index + 1."""
    if isinstance(f, int):
        return f + 1
    s = str(f).strip().upper()
    return ord(s) - 64 if len(s) == 1 and "A" <= s <= "Z" else 0


def _heat_no(hid) -> int:
    digits = "".join(c for c in str(hid) if c.isdigit())
    return int(digits) if digits else 0


def values(plan: dict | None, alert: dict | None, clock: dt.datetime) -> dict:
    """The register values for a plan (plan.json), the live alert (alert.json's "alert", or None) and
    the meter clock. Pure: the same inputs give the same registers."""
    out = {o.key: 0 for o in OUTPUTS}
    out.update(map_version=MAP_VERSION, clock_min=clock.hour * 60 + clock.minute,
               next_start_min=NONE, alert_start_min=NONE)
    if not plan:
        return out
    cur = plan["current"]
    day0 = dt.datetime.combine(dt.date.fromisoformat(plan["date"]), dt.time())
    slot = _min_of_day(clock, day0) // 15
    out["plan_state"] = 1
    out["replans"] = int(plan.get("replans", 0))
    ahead = sorted((h for h in cur["heats"] if h.get("status") == "planned" and h["start_slot"] >= slot),
                   key=lambda h: (h["start_slot"], h["id"]))
    if ahead:
        h = ahead[0]
        out.update(next_furnace=_furnace_no(h["furnace"]), next_start_min=h["start_slot"] * 15, next_heat=_heat_no(h["id"]))
    load = cur["load_kw"]
    pf = plan["pf"]
    out["planned_kva"] = round(load[slot % len(load)] / pf) if load else 0
    out["planned_peak_kva"] = round(cur["peak_kva"])
    if alert:
        a = alert["alert"]
        can_wait = bool(a.get("wait_min")) and not a.get("wait_blocked")
        out["alert_state"] = 1 if can_wait else 2
        out["alert_furnace"] = _furnace_no(alert.get("furnace"))
        out["rs_at_risk"] = max(0, round(a["rs_month"]))
        if can_wait and alert.get("start_at_slot") is not None:
            out["alert_start_min"] = alert["start_at_slot"] * 15
    return out


def encode(values_: dict) -> dict[int, int]:
    """address -> 16-bit word, for every listed register."""
    img = {}
    for o in OUTPUTS:
        v = int(values_[o.key])
        if not 0 <= v < (1 << (16 * o.size)):
            raise ValueError(f"{o.key}={v} does not fit {o.dtype}")
        if o.size == 2:
            img[o.address], img[o.address + 1] = v >> 16, v & 0xFFFF
        else:
            img[o.address] = v
    return img


def decode(words: list[int], start: int = FIRST) -> dict:
    """The inverse of encode, for a read of the whole list from `start`."""
    out = {}
    for o in OUTPUTS:
        i = o.address - start
        out[o.key] = (words[i] << 16 | words[i + 1]) if o.size == 2 else words[i]
    return out


def table() -> list[dict]:
    return [{"register": o.register, "address": o.address, "name": o.name, "type": o.dtype, "scale": o.scale,
             "units": o.units, "note": o.note} for o in OUTPUTS]


@dataclass
class OutputServer:
    """Galai's outputs on Modbus TCP, read only. update() swaps the register image atomically."""
    unit_id: int = 1
    reads: int = 0
    refused_writes: int = 0
    _image: dict = field(default_factory=lambda: encode(values(None, None, dt.datetime(2000, 1, 1))))
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _server: tuple | None = None

    def update(self, values_: dict) -> None:
        img = encode(values_)
        with self._lock:
            self._image = img

    async def _action(self, function_code, start_address, address, count, current_registers, set_values):
        from pymodbus.constants import ExcCodes
        if set_values is not None:
            self.refused_writes += 1
            return ExcCodes.ILLEGAL_FUNCTION          # Galai advises; nothing writes back into it
        img = self._image
        if any(a not in img for a in range(address, address + count)):
            return ExcCodes.ILLEGAL_ADDRESS
        for i in range(count):
            current_registers[address - start_address + i] = img[address + i]
        self.reads += 1
        return None

    def serve_tcp(self, host: str = "127.0.0.1", port: int = 5021) -> None:
        from pymodbus.server import ModbusTcpServer
        from pymodbus.simulator import DataType, SimData, SimDevice
        ready, err, box = threading.Event(), [], {}

        async def main():
            box["stop"] = asyncio.Event()
            try:
                dev = SimDevice(id=self.unit_id, action=self._action,
                                simdata=[SimData(address=FIRST, count=LAST - FIRST, values=0, datatype=DataType.REGISTERS)])
                server = ModbusTcpServer(context=[dev], address=(host, port))
                await server.serve_forever(background=True)
            except Exception as e:                    # noqa: BLE001 - reported to the caller
                err.append(e)
                ready.set()
                return
            ready.set()
            await box["stop"].wait()
            await server.shutdown()

        def run():
            loop = asyncio.new_event_loop()
            box["loop"] = loop
            loop.run_until_complete(main())
            loop.close()

        th = threading.Thread(target=run, name="galai-outputs", daemon=True)
        th.start()
        ready.wait(10)
        if err:
            th.join(5)
            raise err[0]
        self._server = (box["loop"], box["stop"], th)

    def stop(self) -> None:
        if self._server:
            loop, stop, th = self._server
            loop.call_soon_threadsafe(stop.set)
            th.join(5)
            self._server = None

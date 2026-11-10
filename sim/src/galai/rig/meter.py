"""The virtual meter: an EM6400NG register map behind a Modbus server.

Simulated meter, real protocol and Schneider's published register map; a real
EM6400NG connects by changing the address. It is never a physical meter.

The driver tells the meter what the shop draws (`step`); the meter integrates
energy the way an energy register does and serves every register in
registers.MAP on Modbus TCP (as an RS-485 to Ethernet gateway exposes a field
meter) or, optionally, Modbus RTU on a serial port. Addresses outside the
map's listed registers answer with exception 02 (illegal data address), so a
gateway that reads a wrong block fails here as it could on the device.

Electrical side (ASSUMPTION, none of it moves a rupee: bills and the planner
use kWh, kVAh and kVA only): an HT unit metered on its 11 kV side (MSEDCL HT
industrial supply is at 11/22/33 kV), VT 11,000/110 V, CT primary sized to the
contract demand, three balanced phases, 50 Hz, PF the profile's PF (lagging).
During a power cut the meter stays on (auxiliary supply on a UPS) and reads
zero volts and zero power; frequency and PF read N/A.
"""

import asyncio
import datetime as dt
import math
import threading
from dataclasses import dataclass, field

from . import registers as rg

LABEL = "Simulated meter · EM6400NG register map · Modbus TCP"
LABEL_RTU = "Simulated meter · EM6400NG register map · Modbus RTU"


@dataclass
class MeterConfig:
    unit_id: int = 1                       # RTU address; the TCP unit id
    v_ll: float = 11_000.0                 # ASSUMPTION: 11 kV HT supply
    vt_primary: float = 11_000.0
    vt_secondary: int = 110                # list range: 100, 110, 115, 120
    ct_primary: int = 100                  # ASSUMPTION: set from the contract demand by for_profile()
    ct_secondary: int = 5
    hz: float = 50.0
    serial: int = 26111001                 # made up; the rig is not a device
    name: str = "Galai simulated meter"
    model: str = "EM6400NG-SIM"            # a real meter answers "EM6400NG"; the rig says it is simulated
    maker: str = "Galai simulation"        # never the vendor's name: this is not their device
    product_id: int = rg.EM6400NG_PRODUCT_ID   # the map it serves; tests set another to check the gateway refuses it

    @classmethod
    def for_contract_demand(cls, kva: float, **kw) -> "MeterConfig":
        """CT primary: the next standard rating above 1.2 x the contract demand's current."""
        amps = 1.2 * kva * 1e3 / (math.sqrt(3) * kw.get("v_ll", cls.v_ll))
        std = (50, 75, 100, 150, 200, 250, 300, 400, 500, 600, 800, 1000, 1200, 1500, 2000)
        return cls(ct_primary=next((s for s in std if s >= amps), 2000), **kw)


@dataclass
class Reading:
    """What the meter shows at one instant, in primary units."""
    clock: dt.datetime
    kw: float
    pf: float | None
    powered: bool
    wh: float                              # energy registers, exact (the INT64 registers floor these)
    varh: float
    vah: float

    def values(self, cfg: MeterConfig) -> dict:
        on = self.powered
        kw = self.kw if on else 0.0
        pf = self.pf if on and kw > 0 and self.pf else None
        kva = kw / pf if pf else 0.0
        kvar = math.sqrt(max(kva * kva - kw * kw, 0.0))
        v = cfg.v_ll if on else 0.0
        amps = kva * 1e3 / (math.sqrt(3) * cfg.v_ll) if on else 0.0
        c = self.clock
        out = {
            "meter_name": cfg.name, "meter_model": cfg.model, "manufacturer": cfg.maker,
            "product_id": cfg.product_id, "serial": cfg.serial,
            "year": c.year, "month": c.month, "day": c.day, "hour": c.hour, "minute": c.minute,
            "second": c.second, "msec": c.microsecond // 1000,
            "phases": 3, "wires": 4, "system": 11, "nominal_hz": int(cfg.hz),
            "vt_primary": cfg.vt_primary, "vt_secondary": cfg.vt_secondary,
            "ct_primary": cfg.ct_primary, "ct_secondary": cfg.ct_secondary,
            "i_a": amps, "i_b": amps, "i_c": amps, "i_n": 0.0, "i_g": None, "i_avg": amps,
            "v_ab": v, "v_bc": v, "v_ca": v, "v_ll": v,
            "v_an": v / math.sqrt(3), "v_bn": v / math.sqrt(3), "v_cn": v / math.sqrt(3), "v_ln": v / math.sqrt(3),
            "kw_a": kw / 3, "kw_b": kw / 3, "kw_c": kw / 3, "kw": kw,
            "kvar_a": kvar / 3, "kvar_b": kvar / 3, "kvar_c": kvar / 3, "kvar": kvar,
            "kva_a": kva / 3, "kva_b": kva / 3, "kva_c": kva / 3, "kva": kva,
            "pf_a": pf, "pf_b": pf, "pf_c": pf, "pf": pf, "dpf_a": pf, "dpf_b": pf, "dpf_c": pf, "dpf": pf,
            "hz": cfg.hz if on else None,
        }
        wh, varh, vah = math.floor(self.wh), math.floor(self.varh), math.floor(self.vah)
        for k, v_ in (("wh", wh), ("varh", varh), ("vah", vah)):
            out[f"{k}_del"], out[f"{k}_rec"], out[f"{k}_sum"], out[f"{k}_net"] = v_, 0, v_, v_
        for k, v_ in (("kwh", self.wh), ("kvarh", self.varh), ("kvah", self.vah)):
            out[f"{k}_del_f"], out[f"{k}_rec_f"], out[f"{k}_sum_f"], out[f"{k}_net_f"] = v_ / 1e3, 0.0, v_ / 1e3, v_ / 1e3
        return out


@dataclass
class VirtualMeter:
    cfg: MeterConfig = field(default_factory=MeterConfig)
    reading: Reading | None = None
    reads: int = 0                          # Modbus read requests served
    _image: dict = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _servers: list = field(default_factory=list)      # (loop, stop event, thread) per transport

    # ---- what the shop draws
    def start(self, clock: dt.datetime, kw: float, pf: float | None, powered: bool = True,
              wh: float = 0.0, varh: float = 0.0, vah: float = 0.0) -> None:
        self._set(Reading(clock, kw, pf, powered, wh, varh, vah))

    def step(self, clock: dt.datetime, kw: float, pf: float | None, powered: bool = True) -> None:
        """Move the meter's clock to `clock`: the power read last held until now
        (energy integrates it), and the new power is `kw`."""
        r = self.reading
        if r is None:
            return self.start(clock, kw, pf, powered)
        h = (clock - r.clock).total_seconds() / 3600
        if h < 0:
            raise ValueError("meter clock cannot run backwards")
        p = r.kw if r.powered else 0.0
        s = p / r.pf if p > 0 and r.pf else 0.0
        q = math.sqrt(max(s * s - p * p, 0.0))
        self._set(Reading(clock, kw, pf, powered, r.wh + p * 1e3 * h, r.varh + q * 1e3 * h, r.vah + s * 1e3 * h))

    def _set(self, r: Reading) -> None:
        img = rg.image(r.values(self.cfg))
        with self._lock:
            self.reading, self._image = r, img

    def values(self) -> dict:
        return self.reading.values(self.cfg) if self.reading else {}

    def words(self, address: int, count: int) -> list[int]:
        """The words a read of `count` registers from `address` returns (raises on an unlisted address)."""
        img = self._image
        missing = [a for a in range(address, address + count) if a not in img]
        if missing:
            raise KeyError(f"address {missing[0]} is not in the register list")
        return [img[a] for a in range(address, address + count)]

    # ---- Modbus
    async def _action(self, function_code, start_address, address, count, current_registers, set_values):
        from pymodbus.constants import ExcCodes
        if set_values is not None:
            return ExcCodes.ILLEGAL_FUNCTION          # read only: setup goes through the meter's own HMI
        img = self._image
        for i in range(count):
            current_registers[address - start_address + i] = img.get(address + i, 0)
        self.reads += 1
        return None

    def _device(self):
        from pymodbus.simulator import DataType, SimData, SimDevice
        blocks = [SimData(address=a, count=n, values=0, datatype=DataType.REGISTERS) for a, n in rg.spans()]
        return SimDevice(id=self.cfg.unit_id, simdata=blocks, action=self._action)

    def serve_tcp(self, host: str = "127.0.0.1", port: int = 5020) -> None:
        from pymodbus.server import ModbusTcpServer
        self._serve(lambda: ModbusTcpServer(context=[self._device()], address=(host, port)))

    def serve_rtu(self, port: str, baudrate: int = 19200, parity: str = "E") -> None:
        """RTU on a serial port (manual p.25 defaults: 19200 baud, even parity, 8 data bits, 1 stop bit).
        On a pty pair use parity "N": Linux ptys refuse the parity flag and carry bytes, not bit framing."""
        from pymodbus import FramerType
        from pymodbus.server import ModbusSerialServer
        self._serve(lambda: ModbusSerialServer(context=[self._device()], framer=FramerType.RTU, port=port,
                                               baudrate=baudrate, parity=parity, bytesize=8, stopbits=1))

    def _serve(self, make) -> None:
        ready, err, box = threading.Event(), [], {}

        async def main():
            box["stop"] = asyncio.Event()
            try:
                server = make()             # pymodbus wants a running loop to build a server
                await server.serve_forever(background=True)
            except Exception as e:          # noqa: BLE001 - reported to the caller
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

        th = threading.Thread(target=run, name="em6400ng-sim", daemon=True)
        th.start()
        ready.wait(10)
        if err:
            th.join(5)
            raise err[0]
        self._servers.append((box["loop"], box["stop"], th))

    def stop(self) -> None:
        for loop, stop, th in self._servers:
            loop.call_soon_threadsafe(stop.set)
            th.join(5)
        self._servers = []

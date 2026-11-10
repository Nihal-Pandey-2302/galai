"""`galai rig`: virtual meter + driver + gateway for the demo.

Starts, in one command:
  1. the virtual meter (EM6400NG register map) on Modbus TCP, optionally RTU too;
  2. the driver: the unit's plan for the day, run by the row 5 simulator at 60x
     (a 15-minute slot every 15 s), feeding the meter;
  3. the gateway as a separate process, polling the meter over Modbus;
  4. a small HTTP endpoint the web (rows 8-9) polls:
       GET  /state         driver state + the gateway's last output (JSON)
       GET  /registers     every served register: address, raw words, value
       GET  /meter.csv     the gateway's MeterSeries so far
       POST /fault         {"kind": "furnace_trip"|"power_cut"|"mould_line_stop",
                            "furnace": "A", "minutes": 30}  -> re-plan now
Faults can also be typed in the terminal: "trip A 30", "cut 20", "stop 30", "q".

`galai rig --check` runs a whole day headless (driver stepped as fast as it
goes, gateway polling over Modbus TCP in the same process) and compares every
15-minute interval the gateway read with the energy the meter integrated.
"""

import argparse
import datetime as dt
import json
import random
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import registers as rg
from .driver import FAULTS, Driver
from .gateway import Gateway
from .meter import LABEL, LABEL_RTU

SHORT = {"trip": "furnace_trip", "cut": "power_cut", "stop": "mould_line_stop"}


def _driver(a, out: Path | None) -> Driver:
    from ..fleet import unit
    u = unit(a.unit)
    return Driver(u["profile"], u["tariff_id"], a.date, unit=a.unit, policy=a.policy, disturb=a.disturb,
                  seed=a.seed, dist=u["disturbances"], standby_kw=u["standby_kw"], speed=a.speed, out_dir=out,
                  start=a.start)


def check(a) -> dict:
    """A whole day headless; returns the gateway-vs-meter comparison and the day's outcome."""
    d = _driver(a, None)
    d.meter.serve_tcp(a.host, a.port)
    g = Gateway(a.host, a.port, d.meter.cfg.unit_id)
    try:
        g.connect()
        rng = random.Random(a.seed)
        faults = [(d.o + 16, {"kind": "furnace_trip", "furnace": d.profile.furnaces[0].id, "minutes": 45}),
                  (d.o + 30, {"kind": "power_cut", "minutes": 30}), (d.o + 40, {"kind": "mould_line_stop", "minutes": 30})]
        injected = []
        while not d.done:
            d.tick()
            if rng.random() < 0.25 or d.T % 900 == 0:
                g.poll()
            while faults and d.slot >= faults[0][0] and d.T % 900 == 300:
                injected.append(d.inject(faults.pop(0)[1]))
        g.poll()
        truth = d.truth_series()
        day0 = dt.datetime.combine(d.date, dt.time())
        worst_kwh = worst_kvah = 0.0
        iv = g.intervals()
        for r in iv:
            k, v = truth[int((r["start"] - day0).total_seconds() // 900)]
            worst_kwh, worst_kvah = max(worst_kwh, abs(r["kwh"] - k)), max(worst_kvah, abs(r["kvah"] - v))
        res = d.result
        book = sum(res.kw[s % 96] * 0.25 for s in truth)
        return {"label": LABEL, "unit": a.unit, "intervals": len(iv), "exact": sum(r["exact"] for r in iv),
                "worst_interval_error_kwh": worst_kwh, "worst_interval_error_kvah": worst_kvah,
                "metered_kwh": sum(r["kwh"] for r in iv), "meter_truth_kwh": sum(k for k, _ in truth.values()),
                "simulator_book_kwh": book, "faults": injected,
                "heats": {"target": res.target, "tapped": res.tapped, "cut": res.cut},
                "replans": res.replans, "replan_failures": res.replan_failures, "polls": g.polls}
    finally:
        g.close()
        d.meter.stop()


class _Handler(BaseHTTPRequestHandler):
    rig = None                                  # set by serve()

    def _send(self, code: int, obj, ctype="application/json"):
        body = obj.encode() if isinstance(obj, str) else json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):                      # noqa: N802
        self._send(204, "")

    def do_GET(self):                          # noqa: N802
        d, out = self.rig
        if self.path == "/state":
            g = out / "gateway.json"
            st = d.state()
            st["gateway"] = json.loads(g.read_text()) if g.exists() else None
            return self._send(200, st)
        if self.path == "/registers":
            v = d.meter.values()
            rows = []
            for r in rg.table():
                w = d.meter.words(r["address"], r["size"])
                rows.append({**r, "words": [f"0x{x:04X}" for x in w], "value": v.get(r["key"])})
            return self._send(200, {"label": LABEL, "source": rg.LIST, "source_url": rg.LIST_URL, "registers": rows})
        if self.path == "/meter.csv":
            f = out / "meter.csv"
            return self._send(200, f.read_text() if f.exists() else "timestamp,kwh,kvah\n", "text/csv")
        self._send(404, {"error": "GET /state, /registers or /meter.csv; POST /fault"})

    def do_POST(self):                         # noqa: N802
        d, _ = self.rig
        if self.path != "/fault":
            return self._send(404, {"error": "POST /fault"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            self._send(200, d.inject(body))
        except (ValueError, RuntimeError, KeyError) as e:
            self._send(400, {"error": str(e)})

    def log_message(self, *args):
        pass


def _console(d: Driver, stop: threading.Event) -> None:
    for line in sys.stdin:
        w = line.split()
        if not w:
            continue
        if w[0] in ("q", "quit"):
            stop.set()
            return
        kind = SHORT.get(w[0], w[0])
        f = {"kind": kind}
        rest = w[1:]
        if kind == "furnace_trip" and rest and not rest[0].isdigit():
            f["furnace"] = rest.pop(0)
        if rest:
            f["minutes"] = float(rest[0])
        try:
            r = d.inject(f)
            print(f"  {r['clock']} {kind}: re-planned in {r['replan_wall_s']} s" if r["replanned"]
                  else f"  {r['clock']} {kind}: {r['error'] or 'no re-plan'}", flush=True)
        except (ValueError, RuntimeError) as e:
            print(f"  {e} (faults: {', '.join(FAULTS)}; short: trip A 30, cut 20, stop 30)", flush=True)


def run(a) -> None:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for f in ("gateway.json", "meter.csv", "series.json", "plan.json"):
        (out / f).unlink(missing_ok=True)
    d = _driver(a, out)
    d.meter.serve_tcp(a.host, a.port)
    pair, link = None, ["--host", a.host, "--port", str(a.port)]
    if a.rtu:                                   # same registers, second transport
        if a.rtu == "auto":                     # a virtual serial cable; the gateway reads over RTU
            from .ptypair import PtyPair
            pair = PtyPair()
            parity = a.parity or "N"
            d.meter.serve_rtu(pair.a, parity=parity)
            link = ["--rtu", pair.b, "--parity", parity]
        else:                                   # a serial port the user wired (socat pair, USB-RS485)
            d.meter.serve_rtu(a.rtu, parity=a.parity or "E")
    gw = subprocess.Popen([sys.executable, "-m", "galai.rig.gateway", *link,
                           "--unit", str(d.meter.cfg.unit_id), "--out", str(out), "--speed", str(a.speed)])
    _Handler.rig = (d, out)
    http = ThreadingHTTPServer((a.host, a.http), _Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    stop = threading.Event()
    threading.Thread(target=d.run, args=(stop,), daemon=True).start()
    threading.Thread(target=_console, args=(d, stop), daemon=True).start()
    print(f"{LABEL_RTU if pair else LABEL}\n  unit {a.unit}, {d.date}, tariff {d.tariff.get('id')}, {a.speed:g}x, policy {a.policy}\n"
          f"  meter   modbus tcp://{a.host}:{a.port} unit {d.meter.cfg.unit_id}"
          f"{f', rtu {pair.a} (gateway reads {pair.b})' if pair else (f', rtu {a.rtu}' if a.rtu else '')}\n"
          f"  gateway pid {gw.pid}, writing {out}\n  web     http://{a.host}:{a.http}/state  POST /fault\n"
          f"  type: trip A 30 | cut 20 | stop 30 | q", flush=True)
    last = None
    try:
        while not stop.is_set() and not d.done:
            time.sleep(0.5)
            if d.slot != last:
                last = d.slot
                st = d.state()
                g = out / "gateway.json"
                pr = (json.loads(g.read_text()).get("priced") or {}) if g.exists() else {}
                print(f"  {st['clock']} zone {st['zone']}  {st['meter']['kw'] or 0:7.0f} kW  "
                      f"metered Rs {pr.get('actual_rs', 0):9,.0f}  plan Rs {pr.get('original_plan_rs', 0):9,.0f}  "
                      f"re-plans {len(st['replans'])}", flush=True)
        time.sleep(max(2.0, 30 / a.speed))      # let the gateway read the last quarter hour
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        gw.terminate()
        gw.wait(5)
        http.shutdown()
        d.meter.stop()
        if pair:
            pair.close()
    if d.done:
        g = json.loads((out / "gateway.json").read_text()) if (out / "gateway.json").exists() else {}
        summary = {"label": LABEL, "state": d.state(), "gateway": g,
                   "simulator_book_kwh": sum(d.result.kw[s % 96] * 0.25 for s in d.truth_wh),
                   "meter_truth_kwh": sum(d.truth_wh.values()) / 1e3}
        (out / "summary.json").write_text(json.dumps(summary, default=str, indent=1))
        p = g.get("priced") or {}
        print(f"day done: metered {p.get('metered_kwh', 0):,.0f} kWh (meter {summary['meter_truth_kwh']:,.0f}), "
              f"Rs {p.get('actual_rs', 0):,.0f} vs plan Rs {p.get('original_plan_rs', 0):,.0f}; "
              f"{len(d.replans)} re-plans. {out / 'summary.json'}")


def add_parser(sub) -> None:
    from ..report import ROOT
    p = sub.add_parser("rig", help="software-in-the-loop rig: simulated EM6400NG meter, driver, Modbus gateway")
    p.add_argument("--unit", default="kolhapur_medium", help="fleet unit (galai.fleet.FORMS)")
    p.add_argument("--date", default=dt.date.today().isoformat())
    p.add_argument("--speed", type=float, default=60.0, help="simulated seconds per real second")
    p.add_argument("--policy", default="replan", choices=("replan", "plan", "usual"))
    p.add_argument("--disturb", default="spread", choices=("none", "spread", "all"),
                   help="none: heats as planned; spread: heat time varies; all: row 5's random faults too")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--start", help="clock time to start the day (default: 1 h before the shift)")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5020, help="Modbus TCP port")
    p.add_argument("--http", type=int, default=8765, help="state/fault HTTP port")
    p.add_argument("--rtu", help="also serve Modbus RTU: 'auto' joins two ptys and the gateway reads over RTU; "
                                 "or a serial port path (one end of a socat pair, a USB-RS485 adapter)")
    p.add_argument("--parity", choices=("E", "O", "N"), help="RTU parity (default E on a port, N on 'auto')")
    p.add_argument("--out", default=str(ROOT / "data" / "rig"))
    p.add_argument("--check", action="store_true", help="headless whole day; compare gateway reads with the meter")


def main(a) -> None:
    if a.check:
        r = check(a)
        print(json.dumps(r, indent=1, default=str))
        # Pass: every interval within the INT64 registers' 1 Wh rounding at each end, and every
        # fault answered by the re-planner inside the 3 s live budget. An infeasible re-plan is an
        # answer (the shop keeps its plan); it is listed, not hidden.
        ok = r["worst_interval_error_kwh"] <= 0.002 and all(f["replan_wall_s"] < 3 for f in r["faults"])
        for f in r["faults"]:
            if not f["replanned"]:
                print(f"note: {f['kind']} at {f['clock']}: {f['error']}")
        print("PASS" if ok else "FAIL")
        if not ok:
            sys.exit(1)
        return
    run(a)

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
goes, gateway polling over Modbus TCP, or RTU with --rtu auto, in the same
process) and compares every 15-minute interval the gateway read with the
energy the meter integrated.
"""

import argparse
import datetime as dt
import json
import random
import signal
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
    scen = getattr(a, "scenario", None)
    return Driver(u["profile"], u["tariff_id"], a.date, unit=a.unit, policy=a.policy, disturb=a.disturb,
                  seed=a.seed, dist=u["disturbances"], standby_kw=u["standby_kw"], speed=a.speed, out_dir=out,
                  start=a.start, scenario=scen, overrun_at=getattr(a, "overrun_at", None),
                  trip_at=None if getattr(a, "trip_at", "13:05") in (None, "none") else getattr(a, "trip_at", "13:05"),
                  md_response=getattr(a, "md_response", None))


def _scenario_line(d: Driver) -> str:
    s = d.scenario
    if not s:
        return ""
    o = s["overrun"]
    trip = f"; furnace trip {s['trip']['furnace']} at {s['trip']['at']} for {s['trip']['minutes']} min" if s["trip"] else ""
    return (f"  {s['label'].upper()}: heat {o['heat_id']} on {o['furnace']} runs {o['time_factor']:g}x long at full "
            f"power, so {o['beside']} on {o['beside_furnace']} falls due beside it at {o['due']}; the floor's "
            f"answer to the alert: {d.md_response}{trip}\n"
            f"  cue {o['due']}: {s['placement']['label']}\n")


PTY_BAUD = 38400        # the meter's top rate (manual p.73); a pty pair has no line, only frame timing


def _rtu_pair(d: Driver, parity: str | None):
    """A virtual serial cable with the meter on one end; returns (pair, parity)."""
    from .ptypair import PtyPair
    pair = PtyPair()
    parity = parity or "N"                      # Linux ptys refuse the parity flag
    d.meter.serve_rtu(pair.a, baudrate=PTY_BAUD, parity=parity)
    d.label = LABEL_RTU
    return pair, parity


def compare(d: Driver, intervals: list[tuple[dt.datetime, float]]) -> dict:
    """The gateway's 15-minute kWh (interval end, kWh) against the energy the meter integrated."""
    truth = d.truth_series()
    day0 = dt.datetime.combine(d.date, dt.time())
    worst, metered, true_same = 0.0, 0.0, 0.0
    for end, kwh in intervals:
        k = truth.get(int((end - day0).total_seconds() // 900) - 1, (0.0, 0.0))[0]
        worst = max(worst, abs(kwh - k))
        metered += kwh
        true_same += k
    first = min(truth) if truth else 0
    closed = [s for s in truth if (s + 1) * 900 <= d.T]          # quarter hours the meter has finished
    return {"expected": len(closed), "read": len(intervals), "missing": len(closed) - len(intervals),
            "worst_interval_error_kwh": worst, "metered_kwh": metered, "meter_kwh_same_intervals": true_same,
            "meter_kwh_total": sum(truth[s][0] for s in closed), "first_slot": first}


def check(a) -> dict:
    """A whole day headless; returns the gateway-vs-meter comparison and the day's outcome."""
    if a.rtu and a.rtu != "auto":
        raise SystemExit("--check --rtu takes 'auto' only: the check holds both ends of the virtual serial cable")
    d = _driver(a, None)
    d.meter.serve_tcp(a.host, a.port)
    pair = None
    if a.rtu:
        pair, parity = _rtu_pair(d, a.parity)
        g = Gateway(rtu=pair.b, parity=parity, baudrate=PTY_BAUD, unit_id=d.meter.cfg.unit_id)
    else:
        g = Gateway(a.host, a.port, d.meter.cfg.unit_id)
    try:
        g.connect()
        mode = a.faults or ("none" if getattr(a, "scenario", None) else "script")
        planned = d.schedule_faults(mode, a.seed)
        rng = random.Random(a.seed)
        g.poll()                                 # the first boundary, before the clock moves
        alerts = []
        while not d.done:
            d.tick()
            if d.T % 900 == 0 and d.alert and d.alert_slot == d.slot:
                alerts.append(d.alert)
            if rng.random() < 0.25 or d.T % 900 == 0:
                g.poll()
        g.poll()
        iv = g.intervals()
        cmp = compare(d, [(r["end"], r["kwh"]) for r in iv])
        worst_kvah = 0.0
        truth = d.truth_series()
        day0 = dt.datetime.combine(d.date, dt.time())
        for r in iv:
            worst_kvah = max(worst_kvah, abs(r["kvah"] - truth[int((r["start"] - day0).total_seconds() // 900)][1]))
        res = d.result
        return {"label": d.label, "unit": a.unit, "transport": "RTU" if pair else "TCP",
                "intervals": len(iv), "exact": sum(r["exact"] for r in iv), "missing": cmp["missing"],
                "worst_interval_error_kwh": cmp["worst_interval_error_kwh"], "worst_interval_error_kvah": worst_kvah,
                "metered_kwh": cmp["metered_kwh"], "meter_truth_kwh": cmp["meter_kwh_total"],
                "simulator_book_kwh": sum(res.kw[s % 96] * 0.25 for s in truth),
                "faults_mode": mode, "faults_planned": planned, "faults": list(d.faults),
                "disturb": a.disturb, "heats": {"target": res.target, "tapped": res.tapped, "cut": res.cut},
                "replans": res.replans, "replan_failures": res.replan_failures, "polls": g.polls,
                "scenario": d.scenario, "md_alerts": alerts, "md_events": d.md_events, "md_response": d.md_response}
    finally:
        g.close()
        d.meter.stop()
        if pair:
            pair.close()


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


def _gateway_json(out: Path) -> dict:
    f = out / "gateway.json"
    try:
        return json.loads(f.read_text()) if f.exists() else {}
    except json.JSONDecodeError:
        return {}


def _csv_intervals(out: Path) -> list[tuple[dt.datetime, float]]:
    f = out / "meter.csv"
    if not f.exists():
        return []
    rows = f.read_text().splitlines()[1:]
    return [(dt.datetime.strptime(r.split(",")[0], "%Y-%m-%d %H:%M"), float(r.split(",")[1])) for r in rows if r]


def run(a) -> None:
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    for f in ("gateway.json", "meter.csv", "series.json", "plan.json", "summary.json"):
        (out / f).unlink(missing_ok=True)
    d = _driver(a, out)
    d.meter.serve_tcp(a.host, a.port)
    pair, link = None, ["--host", a.host, "--port", str(a.port)]
    if a.rtu:                                   # same registers, second transport
        if a.rtu == "auto":                     # a virtual serial cable; the gateway reads over RTU
            pair, parity = _rtu_pair(d, a.parity)
            link = ["--rtu", pair.b, "--parity", parity, "--baud", str(PTY_BAUD)]
        else:                                   # a serial port the user wired (socat pair, USB-RS485)
            d.meter.serve_rtu(a.rtu, parity=a.parity or "E")
    planned = d.schedule_faults(a.faults or "none", a.seed)
    gw = subprocess.Popen([sys.executable, "-m", "galai.rig.gateway", *link,
                           "--unit", str(d.meter.cfg.unit_id), "--out", str(out), "--speed", str(a.speed),
                           *(["--publish-port", str(a.publish_port)] if a.publish_port else [])])
    _Handler.rig = (d, out)
    http = ThreadingHTTPServer((a.host, a.http), _Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    stop = threading.Event()
    print(f"{d.label}\n  unit {a.unit}, {d.date}, tariff {d.tariff.get('id')}, {a.speed:g}x, policy {a.policy}, "
          f"disturb {d.disturb}, faults {a.faults or 'none'} ({len(d.schedule)} scheduled)\n{_scenario_line(d)}"
          f"  meter   modbus tcp://{a.host}:{a.port} unit {d.meter.cfg.unit_id}"
          f"{f', rtu {pair.a} (gateway reads {pair.b})' if pair else (f', rtu {a.rtu}' if a.rtu else '')}\n"
          f"  gateway pid {gw.pid}, writing {out}\n  web     http://{a.host}:{a.http}/state  POST /fault\n"
          f"  type: trip A 30 | cut 20 | stop 30 | q", flush=True)
    code = 0
    try:
        # the clock starts once the gateway is reading, so the first quarter hour is metered too
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and gw.poll() is None and "online" not in _gateway_json(out):
            time.sleep(0.05)
        g = _gateway_json(out)
        if gw.poll() is not None or not g.get("online"):
            print(f"gateway did not come up: {g.get('error') or 'no answer'}", flush=True)
            code = 2
            return
        print(f"  gateway reading over {g.get('label', '').split(' · ')[-1]}: snapshot {g['snapshot_ms']:.1f} ms, "
              f"keeps every quarter hour exact up to {g['max_speed']:,.0f}x", flush=True)
        threading.Thread(target=d.run, args=(stop,), daemon=True).start()
        threading.Thread(target=_console, args=(d, stop), daemon=True).start()
        last, shown, told = None, None, set()
        while not stop.is_set() and not d.done:
            time.sleep(min(0.5, 225 / a.speed))
            for ev in d.state()["md_events"]:
                o = ev["outcome"]
                if o["final"] and ev["heat_id"] not in told:
                    told.add(ev["heat_id"])
                    how = (f"held {ev['wait_min']} min on the alert, started {ev['started_at']}" if ev["response"] == "waited"
                           else f"started {ev['started_at']} beside {', '.join(ev['beside']) or 'nothing'}"
                           + (f" ({ev['reason']})" if ev["reason"] else ""))
                    gain = (f"; Rs {o['avoided_rs_month']:,.0f} this month avoided against starting at once"
                            if ev["response"] == "waited" else "")
                    print(f"  {ev['clock']} {ev['heat_id']} on {ev['furnace']}: {how}; metered peak {o['md_kva']:,.0f} kVA, "
                          f"Rs {o['rs_month']:,.0f} added to this month's demand charge{gain}", flush=True)
            al = d.alert if d.alert_slot == d.slot else None
            if al and (al["heat_id"], al["now"]) != shown:
                shown = (al["heat_id"], al["now"])
                wait = (f"wait {al['wait_min']} min (start {al['start_at']}, Rs {al['wait_rs']:+,.0f} today)"
                        if al["wait_min"] else f"waiting breaks a rule ({al['wait_blocked']}): re-plan")
                print(f"  {al['now']} MD ALERT: starting {al['heat_id']} on {al['furnace']} now lifts billed demand "
                      f"to {al['start_now_kva']:,.0f} kVA (MD so far {al['md_so_far_kva']:,.0f}, floor "
                      f"{al['floor_kva']:,.0f}): Rs {al['rs_month']:,.0f} this month; {wait}", flush=True)
            if d.slot // 4 != last:              # one line per simulated hour
                last = d.slot // 4
                st = d.state()
                pr = _gateway_json(out).get("priced") or {}
                print(f"  {st['clock']} zone {st['zone']}  {st['meter']['kw'] or 0:7.0f} kW  "
                      f"metered Rs {pr.get('actual_rs', 0):9,.0f}  plan Rs {pr.get('original_plan_rs', 0):9,.0f}  "
                      f"re-plans {len(st['replans'])}", flush=True)
        # let the gateway read the last quarter hour the meter finished
        end = d.clock().strftime("%H:%M")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not any(r["end"] == end for r in _gateway_json(out).get("intervals", [])):
            time.sleep(0.05)
    except KeyboardInterrupt:
        pass
    finally:
        # a second Ctrl-C (or the one a wrapper passes on) must not cut the summary short
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        stop.set()
        gw.terminate()
        gw.wait(5)
        if code == 0:
            _summary(a, d, out)
        http.shutdown()
        d.meter.stop()
        if pair:
            pair.close()
        if code:
            sys.exit(code)


def _summary(a, d: Driver, out: Path) -> None:
    """Whatever the run reached (whole day or stopped early), every quarter hour the meter finished,
    against what the gateway read; written to summary.json and printed."""
    g = _gateway_json(out)
    cmp = compare(d, _csv_intervals(out))
    st = d.state()
    p = g.get("priced") or {}
    summary = {"label": d.label, "done": d.done, "speed": a.speed, "gateway": {k: g.get(k) for k in (
               "endpoint", "polls", "errors", "snapshot_ms", "max_speed", "log", "priced")},
               "intervals": cmp, "faults": st["faults"], "replans": st["replans"], "events": st["events"],
               "heats_actual": st["heats_actual"]}
    if d.done:
        summary["simulator_book_kwh"] = sum(d.result.kw[s % 96] * 0.25 for s in d.truth_wh)
    (out / "summary.json").write_text(json.dumps(summary, default=str, indent=1))
    print(f"{'day done' if d.done else 'stopped at ' + st['clock']}: gateway read {cmp['read']} of {cmp['expected']} "
          f"quarter hours, {cmp['metered_kwh']:,.1f} kWh (meter {cmp['meter_kwh_total']:,.1f}), worst interval "
          f"{cmp['worst_interval_error_kwh'] * 1e3:.1f} Wh off; Rs {p.get('actual_rs', 0):,.0f} metered vs plan "
          f"Rs {p.get('original_plan_rs', 0):,.0f}; {len(d.replans)} re-plans. {out / 'summary.json'}", flush=True)


def add_parser(sub) -> None:
    from ..report import ROOT
    p = sub.add_parser("rig", help="software-in-the-loop rig: simulated EM6400NG meter, driver, Modbus gateway")
    p.add_argument("--unit", default="kolhapur_medium", help="fleet unit (galai.fleet.FORMS)")
    p.add_argument("--date", default=dt.date.today().isoformat())
    p.add_argument("--speed", type=float, default=60.0, help="simulated seconds per real second")
    p.add_argument("--policy", default="replan", choices=("replan", "plan", "usual"))
    p.add_argument("--disturb", default="spread", choices=("none", "spread", "all"),
                   help="inside the simulator: none: heats as planned; spread: heat time varies; all: also row 5's "
                        "random outages, trips, relines and line stops, drawn with --seed and re-planned by the "
                        "simulator's own rule (not through /fault)")
    p.add_argument("--faults", choices=("script", "random", "none"),
                   help="faults injected live, as POST /fault does: script = a fixed day (trip on the first "
                        "furnace at shift + 4 h 05 for 45 min, power cut at + 7 h 35 for 30 min, line stop at "
                        "+ 10 h 05 for 30 min) whatever the seed; random = times and lengths drawn with --seed "
                        "from row 5's rates (often none on a day); none. Default: script with --check, none live")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--start", help="clock time to start the day (default: 1 h before the shift)")
    p.add_argument("--scenario", choices=("demo",),
                   help="demo: a scripted day for the video, labelled 'scripted demo scenario' in /state and "
                        "here: no random spread; one heat runs 30%% long at full power, so the next heat on the other "
                        "furnace falls due beside it (the MD alert fires); a furnace trip later")
    p.add_argument("--md-response", choices=("wait", "start"),
                   help="what the floor does on a demand alert: wait = hold the heat until the alert's start time "
                        "(the supervisor follows it; default with --scenario demo), start = start it at once "
                        "(default otherwise). A wait that would break a shop-floor rule is never applied")
    p.add_argument("--overrun-at", help="demo: when the next heat falls due beside the overrun (default: the first "
                        "overlap whose alert can wait, else the first whose alert fires; driver.demo_cue)")
    p.add_argument("--trip-at", default="13:05", help="demo: furnace trip time, or 'none'")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=5020, help="Modbus TCP port")
    p.add_argument("--http", type=int, default=8765, help="state/fault HTTP port")
    p.add_argument("--publish-port", type=int, default=0,
                   help="the gateway also serves Galai's outputs as a read-only Modbus TCP device here (0: off; "
                        "docs/galai_registers.md)")
    p.add_argument("--rtu", help="also serve Modbus RTU: 'auto' joins two ptys (38400 baud) and the gateway "
                                 "reads over RTU (with --check too); or a serial port path (one end of a socat "
                                 "pair, a USB-RS485 adapter), the gateway then still reads TCP")
    p.add_argument("--parity", choices=("E", "O", "N"), help="RTU parity (default E on a port, N on 'auto')")
    p.add_argument("--out", default=str(ROOT / "data" / "rig"))
    p.add_argument("--check", action="store_true", help="headless whole day; compare gateway reads with the meter")


def main(a) -> None:
    if a.check:
        r = check(a)
        print(json.dumps(r, indent=1, default=str))
        print(f"faults: {r['faults_mode']} ({len(r['faults_planned'])} injected live); disturb: {r['disturb']}; "
              f"read over {r['transport']}")
        if r["scenario"]:
            print(f"{r['scenario']['label']}: {len(r['md_alerts'])} MD alert(s) at "
                  f"{', '.join(x['now'] + ' ' + x['heat_id'] for x in r['md_alerts']) or 'none'}; floor answer "
                  f"{r['md_response']}: " + "; ".join(f"{e['heat_id']} {e['response']} {e['wait_min']} min, metered "
                  f"{e['outcome']['md_kva'] or 0:,.0f} kVA" for e in r["md_events"]))
        # Pass: every interval within the INT64 registers' 1 Wh rounding at each end, and every
        # fault answered by the re-planner inside the 3 s live budget. An infeasible re-plan is an
        # answer (the shop keeps its plan); it is listed, not hidden.
        ok = (r["worst_interval_error_kwh"] <= 0.002 and r["missing"] == 0
              and all(f["replan_wall_s"] < 3 for f in r["faults"]))
        for f in r["faults"]:
            if not f["replanned"]:
                print(f"note: {f['kind']} at {f['clock']}: {f['error']}")
        print("PASS" if ok else "FAIL")
        if not ok:
            sys.exit(1)
        return
    run(a)

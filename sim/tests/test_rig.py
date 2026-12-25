"""Row 5b: software-in-the-loop rig (docs/PRODUCT.md 7.5).

Register encode/decode against the published list's types, the meter over
real Modbus TCP, the gateway's 15-minute intervals against the energy the
meter integrated, the live day against the simulator's own day, and a fault
re-planning inside the 3 s live budget.
"""

import datetime as dt
import json
import math
import random
import socket
import struct
import threading
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

from galai import meter as meter_csv
from galai.evaluate import score_load
from galai.fleet import unit
from galai.rig import registers as rg
from galai.rig.cli import _Handler
from galai.rig.driver import Driver, LiveDay, _draw
from galai.rig.gateway import Gateway, IdentityError
from galai.rig.meter import LABEL, LABEL_RTU, MeterConfig, VirtualMeter
from galai.shop import from_profile, window_of
from galai.simulator import _pending_from_plan, run_day
from galai.tariff import load as _load
from galai import tariff as tariffs

DATE = "2026-11-10"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def km():
    return unit("kolhapur_medium")


# ---------------------------------------------------------------- the register map
def test_map_follows_the_list():
    sizes = {"FLOAT32": 2, "4Q_FP_PF": 2, "INT64": 4, "INT32U": 2, "INT16U": 1}
    seen = set()
    for r in rg.MAP:
        assert r.address == r.register - 1
        assert r.v1050_row > 0 and r.name
        if r.dtype in sizes:
            assert r.size == sizes[r.dtype], r
        for a in range(r.address, r.address + r.size):
            assert a not in seen, f"overlap at {a}"
            seen.add(a)
    for name in rg.BLOCKS:
        a, n = rg.block_span(name)          # raises on a gap
        assert n <= 125                     # one Modbus read
    # the registers the brief names: V, I, kW, kVA, PF, kWh, kVAh, Hz
    for k, reg in {"v_ll": 3026, "i_avg": 3010, "kw": 3060, "kva": 3076, "pf": 3084, "wh_del": 3204,
                   "vah_del": 3236, "hz": 3110, "kwh_del_f": 2700, "kvah_del_f": 2716}.items():
        assert rg.BY_KEY[k].register == reg


def test_encode_decode_round_trip():
    kw = rg.BY_KEY["kw"]
    assert rg.encode(kw, 838.0) == [0x4451, 0x8000]          # IEEE 754 0x44518000, high word first
    assert rg.decode(kw, [0x4451, 0x8000]) == 838.0
    assert rg.encode(kw, None) == [0xFFC0, 0x0000]           # the list's FLOAT32 N/A value
    assert rg.decode(kw, [0xFFC0, 0x0000]) is None
    wh = rg.BY_KEY["wh_del"]
    for v in (0, 1, 726_199, 2**40 + 12345, 9_876_543_210_123):
        w = rg.encode(wh, v)
        assert len(w) == 4 and rg.decode(wh, w) == v
        assert struct.unpack(">q", struct.pack(">HHHH", *w))[0] == v
    assert rg.encode(rg.BY_KEY["product_id"], 15511) == [0x3C97]
    for s in ("EM6400NG-SIM", "Galai simulation", ""):
        assert rg.decode(rg.BY_KEY["meter_model"], rg.encode(rg.BY_KEY["meter_model"], s)) == s
    for k in ("v_ll", "i_avg", "kva", "hz", "kwh_del_f"):
        for v in (0.0, 49.98, 11_000.0, 1_618.9473):
            got = rg.decode(rg.BY_KEY[k], rg.encode(rg.BY_KEY[k], v))
            assert got == pytest.approx(v, rel=1e-7)         # float32: 24-bit mantissa


def test_power_factor_quadrants():
    pf = rg.BY_KEY["pf"]
    # Q1 (import, lagging): register = PF; a foundry's case
    assert rg.decode(pf, rg.encode(pf, 0.95)) == pytest.approx(0.95, rel=1e-7)
    assert rg.pf_from_register(0.95)[1] == "lagging"
    # Q4 (import, leading): register = 2 - PF (both the list and the manual p.63)
    assert rg.pf_to_register(0.9, leading=True) == pytest.approx(1.1)
    assert rg.pf_from_register(1.1) == (pytest.approx(0.9), "leading")
    assert rg.pf_from_register(1.0)[1] == "unity"


# ---------------------------------------------------------------- the meter
def test_meter_integrates_energy():
    m = VirtualMeter()
    t = dt.datetime(2026, 11, 10, 7)
    m.start(t, 1200.0, 0.95)
    m.step(t + dt.timedelta(minutes=15), 300.0, 0.95)
    m.step(t + dt.timedelta(minutes=30), 300.0, 0.95)
    v = m.values()
    assert v["wh_del"] == 300_000 + 75_000
    assert v["vah_del"] == math.floor(375_000 / 0.95)
    assert v["kw"] == 300.0 and v["kva"] == pytest.approx(300 / 0.95)
    assert v["i_avg"] == pytest.approx(300 / 0.95 * 1e3 / (math.sqrt(3) * 11_000))
    m.step(t + dt.timedelta(minutes=45), 0.0, 0.95, powered=False)      # power cut: V = 0, Hz and PF N/A
    v = m.values()
    assert v["v_ll"] == 0 and v["hz"] is None and v["pf"] is None and v["wh_del"] == 450_000
    with pytest.raises(ValueError):
        m.step(t, 1.0, 0.95)


def test_meter_over_modbus_tcp():
    from pymodbus.client import ModbusTcpClient
    port = free_port()
    m = VirtualMeter(MeterConfig.for_contract_demand(1500))
    m.start(dt.datetime(2026, 11, 10, 9, 15), 838.0, 0.95)
    m.serve_tcp(port=port)
    c = ModbusTcpClient("127.0.0.1", port=port)
    try:
        assert c.connect()
        for name in rg.BLOCKS:
            a, n = rg.block_span(name)
            r = c.read_holding_registers(a, count=n, device_id=1)
            assert not r.isError(), name
            assert r.registers == m.words(a, n)
        r = c.read_holding_registers(3033, count=2, device_id=1)          # register 3034 is not in the list
        assert r.isError() and r.exception_code == 2
        r = c.write_register(3059, 1, device_id=1)                       # read only
        assert r.isError() and r.exception_code == 1
        a, n = rg.block_span("power")
        assert rg.decode_block("power", c.read_holding_registers(a, count=n, device_id=1).registers)["kw"] == 838.0
    finally:
        c.close()
        m.stop()


def test_gateway_refuses_another_map():
    port = free_port()
    m = VirtualMeter(MeterConfig(product_id=15520))                       # a PM2210's id
    m.start(dt.datetime(2026, 11, 10, 9), 100.0, 0.95)
    m.serve_tcp(port=port)
    g = Gateway(port=port)
    try:
        with pytest.raises(IdentityError):
            g.connect()
    finally:
        g.close()
        m.stop()


# ---------------------------------------------------------------- the live day
def test_live_day_is_the_simulators_day(km):
    """Stepped slot by slot with no faults, the live day is run_day's day, kW for kW."""
    p, tid = km["profile"], km["tariff_id"]
    t = tariffs.load(tid)
    d = Driver(p, t, DATE, disturb="spread", seed=3)
    d.advance(10**7)
    shop = from_profile(p)
    window = [tuple(w) for w in window_of(p.shifts)]
    ref = run_day(p, t, "replan", _draw(shop, window, d.dist, "spread", 3, d.date), d.dist, month=d.month, plan=d.plan0)
    assert d.result.tapped == ref.tapped and d.result.cold_starts == ref.cold_starts
    assert d.result.kw == pytest.approx(ref.kw)
    # what the meter integrated is the simulator's book, slot for slot (no mid-slot faults)
    for s, (kwh, _kvah) in d.truth_series().items():
        assert kwh == pytest.approx(d.result.kw[s % 96] * 0.25, abs=1e-9)


@pytest.mark.parametrize("key", ["kolhapur_medium", "agra_night"])
def test_gateway_reads_equal_simulator_truth(key):
    """Every 15-minute interval the gateway reads over Modbus equals the energy the meter
    integrated, within the INT64 registers' 1 Wh at each end; the series reads back through
    meter.py's CSV importer unchanged."""
    u = unit(key)
    port = free_port()
    d = Driver(u["profile"], u["tariff_id"], DATE, disturb="spread", seed=1, standby_kw=u["standby_kw"])
    d.meter.serve_tcp(port=port)
    g = Gateway(port=port)
    rng = random.Random(7)
    try:
        g.connect()
        while not d.done:
            d.tick()
            if rng.random() < 0.3 or d.T % 900 == 0:
                g.poll()
            if d.slot == d.o + 20 and d.T % 900 == 420:
                assert d.inject({"kind": "power_cut", "minutes": 20})["replan_wall_s"] < 3
        g.poll()
    finally:
        g.close()
        d.meter.stop()
    truth = d.truth_series()
    day0 = dt.datetime.fromisoformat(DATE)
    iv = g.intervals()
    assert len(iv) == len(truth) - 1                  # every quarter hour after the first boundary
    for r in iv:
        kwh, kvah = truth[int((r["start"] - day0).total_seconds() // 900)]
        assert r["exact"]
        assert abs(r["kwh"] - kwh) <= 0.002 and abs(r["kvah"] - kvah) <= 0.002
    back = meter_csv.read_csv(_tmp_csv(g.csv()))
    got = [x for x in back["kwh"] if not math.isnan(x)]
    assert got == pytest.approx([round(r["kwh"], 3) for r in iv], abs=1e-9)
    s = g.series()
    assert s["synthetic"] and s["source"] == LABEL and s["interval_min"] == 15
    # the run is at most 24 h, and pricing keeps every interval after midnight (agra_night crosses it)
    assert d.end_slot - d.T // 900 <= 0 and len(truth) <= 96
    p = g.prices(_plan(d, u["tariff_id"]))
    assert p["intervals"] == len(iv) and p["metered_kwh"] == pytest.approx(sum(r["kwh"] for r in iv), abs=1e-9)
    if key == "agra_night":
        assert any(r["start"].date() > d.date for r in iv)


def _plan(d, tariff_id):
    return {"tariff_id": tariff_id, "month": d.month, "date": d.date.isoformat(), "pf": d.pf,
            "original": {"load_kw": d.plan0["numbers"]["load_kw"], "energy_rs": d.plan0["numbers"]["energy_rs"]},
            "current": {"load_kw": d.day.plan["numbers"]["load_kw"], "energy_rs": d.day.plan["numbers"]["energy_rs"]}}


def _tmp_csv(text):
    import tempfile
    f = tempfile.NamedTemporaryFile("w", suffix=".csv", delete=False)
    f.write(text)
    f.close()
    return f.name


def test_gateway_interval_rules():
    """A boundary read exactly is exact; one between polls <= 5 min apart is interpolated and
    flagged; one with no poll near it leaves its intervals as gaps."""
    g = Gateway()
    t = dt.datetime(2026, 11, 10, 9, 0)
    m = lambda x: t + dt.timedelta(minutes=x)     # noqa: E731
    g._add(m(0), 0, 0, 0)
    g._add(m(15), 100_000, 0, 105_000)            # exact
    g._add(m(28), 230_000, 0, 240_000)
    g._add(m(32), 270_000, 0, 280_000)            # 09:30 between 09:28 and 09:32: interpolated
    g._add(m(50), 450_000, 0, 470_000)            # 09:45 bridged over 18 min: gap
    g._add(m(60), 550_000, 0, 570_000)            # 10:00 exact
    iv = {r["end"].strftime("%H:%M"): r for r in g.intervals()}
    assert iv["09:15"]["kwh"] == 100.0 and iv["09:15"]["exact"]
    assert iv["09:30"]["kwh"] == pytest.approx(150.0) and not iv["09:30"]["exact"]
    assert "09:45" not in iv and "10:00" not in iv
    s = g.series()
    assert sum(1 for x in s["kwh"] if not math.isnan(x)) == 2


def test_metered_day_priced_by_the_evaluator(km):
    """Plan vs metered Rs: a day run exactly as planned (no disturbance) meters the plan's
    energy and costs what the evaluator says the plan costs."""
    port = free_port()
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none")
    d.meter.serve_tcp(port=port)
    g = Gateway(port=port)
    try:
        g.connect()
        while not d.done:
            d.tick()
            if d.T % 900 == 0:
                g.poll()
    finally:
        g.close()
        d.meter.stop()
    plan = {"tariff_id": km["tariff_id"], "month": d.month, "date": DATE, "pf": d.pf,
            "original": {"load_kw": d.plan0["numbers"]["load_kw"], "energy_rs": d.plan0["numbers"]["energy_rs"]},
            "current": {"load_kw": d.day.plan["numbers"]["load_kw"], "energy_rs": d.day.plan["numbers"]["energy_rs"]}}
    p = g.prices(plan)
    kw = [0.0] * 96
    for s, (kwh, _) in d.truth_series().items():
        if s >= d.o - 3:                           # the gateway's first interval starts one slot after the meter
            kw[s % 96] = kwh / 0.25
    assert p["actual_rs"] == pytest.approx(score_load(kw, d.pf, tariffs.load(km["tariff_id"]), 1.0, d.month).cost, rel=1e-6)
    # the standing plan, run undisturbed: metered = planned over the shift (the plan's energy_rs
    # also counts the hour of standby before the shift, which this run does not meter)
    assert p["metered_kwh"] == pytest.approx(p["original_plan_kwh"], rel=1e-6)
    assert p["actual_rs"] == pytest.approx(p["original_plan_rs"], rel=1e-6)


# ---------------------------------------------------------------- faults
def test_fault_replans_within_3s(km):
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none")
    d.advance((d.o + 16) * 900 + 300)             # 11:05
    fid = km["profile"].furnaces[0].id
    r = d.inject({"kind": "furnace_trip", "furnace": fid, "minutes": 45})
    assert r["replanned"] and r["replan_wall_s"] < 3 and r["error"] is None
    t, n = r["slot"], 3
    cur = d.state()["plan_current"]
    assert not [h for h in cur["heats"] if h["furnace"] == fid and h["status"] == "planned" and h["first_slot"] < t + n]
    assert d.state()["furnaces"][0]["down"]
    d.advance((d.o + 30) * 900)
    r = d.inject({"kind": "power_cut", "minutes": 30})
    assert r["replanned"] and r["replan_wall_s"] < 3
    assert d.kw_now == 0.0 and d.meter.values()["v_ll"] == 0.0
    d.advance((d.o + 40) * 900)
    r = d.inject({"kind": "mould_line_stop", "minutes": 30})
    assert r["replan_wall_s"] < 3                 # answered; may be infeasible until row 3b credits moulds made
    assert len(d.state()["faults"]) == 3
    with pytest.raises(ValueError):
        d.inject({"kind": "furnace_trip", "furnace": "Z"})
    with pytest.raises(ValueError):
        d.inject({"kind": "earthquake"})
    d.advance(10**7)
    assert d.result.tapped >= d.result.target - 1


def test_http_state_and_fault(km):
    import tempfile
    from pathlib import Path
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none")
    d.advance((d.o + 10) * 900)
    _Handler.rig = (d, Path(tempfile.mkdtemp()))
    port = free_port()
    http = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    try:
        st = json.load(urllib.request.urlopen(f"{base}/state"))
        assert st["label"] == LABEL and st["synthetic"] and st["gateway"] is None
        req = urllib.request.Request(f"{base}/fault", data=json.dumps({"kind": "power_cut", "minutes": 15}).encode(),
                                     method="POST", headers={"Content-Type": "application/json"})
        r = json.load(urllib.request.urlopen(req))
        assert r["replanned"] and r["replan_wall_s"] < 3
        regs = json.load(urllib.request.urlopen(f"{base}/registers"))
        row = next(x for x in regs["registers"] if x["register"] == 3060)
        assert row["address"] == 3059 and row["value"] == 0.0 and row["words"] == ["0x0000", "0x0000"]
        assert "v1040" in regs["source"] and regs["source_url"].startswith("http://web.archive.org/")
    finally:
        http.shutdown()


def test_rtu_over_a_virtual_serial_cable():
    """The same registers over Modbus RTU, through two joined ptys (what socat would make).
    Parity N: Linux ptys refuse the parity flag; a real RS-485 line uses the meter's 8E1."""
    from galai.rig.ptypair import PtyPair
    pair = PtyPair()
    m = VirtualMeter()
    t = dt.datetime(2026, 11, 10, 9)
    m.start(t, 838.0, 0.95)
    m.step(t + dt.timedelta(minutes=15), 838.0, 0.95)
    m.serve_rtu(pair.a, parity="N")
    g = Gateway(rtu=pair.b, parity="N")
    try:
        assert g.connect()["product_id"] == 15511
        assert g.poll() == t + dt.timedelta(minutes=15)
        assert g.last["kw"] == 838.0 and g.last["wh"] == 209_500
        assert g.label.endswith("Modbus RTU")
    finally:
        g.close()
        m.stop()
        pair.close()


def test_gateway_process_in_real_time(km, tmp_path):
    """The deployment path: driver ticking in real time (120x here, 60x in the demo) and the
    gateway as its own process, reading over Modbus TCP and writing its files."""
    import subprocess
    import sys
    import time
    port = free_port()
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none", speed=120, start="09:00", out_dir=tmp_path)
    d.meter.serve_tcp(port=port)
    gw = subprocess.Popen([sys.executable, "-m", "galai.rig.gateway", "--port", str(port), "--out", str(tmp_path),
                           "--speed", "120"])
    stop = threading.Event()
    th = threading.Thread(target=d.run, args=(stop,), daemon=True)
    try:
        time.sleep(1.0)                            # the gateway connects before the first boundary
        th.start()
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline and d.T < 9 * 3600 + 3 * 900 + 120:
            time.sleep(0.5)
        time.sleep(1.5)
    finally:
        stop.set()
        th.join(5)
        gw.terminate()
        gw.wait(5)
        d.meter.stop()
    st = json.loads((tmp_path / "gateway.json").read_text())
    assert st["online"] and st["identity"]["product_id"] == 15511 and st["label"] == LABEL
    assert st["priced"]["intervals"] >= 2 and "error" not in st["priced"]
    truth = d.truth_series()
    for r in st["intervals"]:
        h, m = map(int, r["end"].split(":"))
        kwh, _ = truth[(h * 60 + m) // 15 - 1]
        assert abs(r["kwh"] - kwh) <= (0.002 if r["exact"] else 0.05 * kwh)
    assert sum(r["exact"] for r in st["intervals"]) >= 1
    rows = meter_csv.read_csv(str(tmp_path / "meter.csv"))
    assert sum(1 for x in rows["kwh"] if not math.isnan(x)) == len(st["intervals"])


def test_usual_policy_runs_the_usual_day(km):
    """--policy usual: the shop's usual day (B2), the same as the simulator's usual day."""
    p, t = km["profile"], tariffs.load(km["tariff_id"])
    d = Driver(p, t, DATE, policy="usual", disturb="spread", seed=2)
    d.advance(10**7)
    shop = from_profile(p)
    window = [tuple(w) for w in window_of(p.shifts)]
    ref = run_day(p, t, "usual", _draw(shop, window, d.dist, "spread", 2, d.date), d.dist, month=d.month)
    assert d.result.tapped == ref.tapped and d.result.kw == pytest.approx(ref.kw)
    assert not d.replans                       # nobody re-plans the usual day


# ---------------------------------------------------------------- row 5c: speed, transport, faults
@pytest.mark.parametrize("speed,rtu", [(1800, False), (600, True)])
def test_gateway_keeps_every_quarter_hour_at_speed(km, tmp_path, speed, rtu):
    """The gateway process, scheduling its reads on the meter's clock, reads every quarter hour at
    the boundary itself: TCP at 1800x (a quarter hour every 0.5 s), RTU at 600x. RTU at 1800x works
    on a quiet machine (snapshot ~7 ms) but under test load its snapshot reaches ~13 ms and the
    gateway then refuses 1800x by design (test_gateway_refuses_a_speed_it_cannot_keep)."""
    import subprocess
    import sys
    import time
    from galai.rig.cli import PTY_BAUD, _csv_intervals, _gateway_json, _rtu_pair, compare
    port = free_port()
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="spread", speed=speed, start="10:00", out_dir=tmp_path)
    d.meter.serve_tcp(port=port)
    pair, link = None, ["--port", str(port)]
    if rtu:
        pair, parity = _rtu_pair(d, None)
        link = ["--rtu", pair.b, "--parity", parity, "--baud", str(PTY_BAUD)]
    gw = subprocess.Popen([sys.executable, "-m", "galai.rig.gateway", *link, "--out", str(tmp_path),
                           "--speed", str(speed)])
    stop = threading.Event()
    try:
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline and "online" not in _gateway_json(tmp_path):
            time.sleep(0.05)
        assert _gateway_json(tmp_path).get("online"), _gateway_json(tmp_path).get("error")
        th = threading.Thread(target=d.run, args=(stop,), daemon=True)
        th.start()
        while d.T < (40 + 12) * 900:            # three simulated hours: 6 s at 1800x, 18 s at 600x
            time.sleep(0.05)
        stop.set()
        th.join(5)
        end = d.clock().strftime("%H:%M")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not any(r["end"] == end for r in _gateway_json(tmp_path)["intervals"]):
            time.sleep(0.05)
    finally:
        stop.set()
        gw.terminate()
        gw.wait(5)
        d.meter.stop()
        if pair:
            pair.close()
    g = _gateway_json(tmp_path)
    assert g["label"] == (LABEL_RTU if rtu else LABEL) and g["max_speed"] >= speed
    cmp = compare(d, _csv_intervals(tmp_path))
    assert cmp["expected"] >= 12 and cmp["missing"] == 0, g["log"]
    assert cmp["worst_interval_error_kwh"] <= 0.002
    assert all(r["exact"] for r in g["intervals"])
    assert cmp["metered_kwh"] == pytest.approx(cmp["meter_kwh_total"], abs=0.002 * cmp["read"])


def test_gateway_refuses_a_speed_it_cannot_keep(tmp_path):
    from galai.rig.gateway import SpeedError
    port = free_port()
    m = VirtualMeter()
    m.start(dt.datetime(2026, 11, 10, 9), 100.0, 0.95)
    m.serve_tcp(port=port)
    g = Gateway(port=port)
    try:
        with pytest.raises(SpeedError):
            g.run(tmp_path, speed=1e9)
        assert "faster than this link" in json.loads((tmp_path / "gateway.json").read_text())["error"]
        assert 0 < g.snapshot_s < 1 and g.max_speed() == pytest.approx(60 / (3 * g.snapshot_s))
    finally:
        g.close()
        m.stop()


def test_check_reads_over_rtu_when_asked():
    import argparse
    from galai.rig.cli import check
    a = argparse.Namespace(unit="kolhapur_small", date=DATE, policy="replan", disturb="spread", seed=0, speed=60.0,
                           start=None, host="127.0.0.1", port=free_port(), rtu="auto", parity=None, faults="none")
    r = check(a)
    assert r["transport"] == "RTU" and r["label"] == LABEL_RTU
    assert r["missing"] == 0 and r["intervals"] == r["exact"] and r["worst_interval_error_kwh"] <= 0.002
    a.rtu = "/dev/ttyUSB9"
    with pytest.raises(SystemExit):
        check(a)


def test_fault_schedules(km):
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none")
    script = d.schedule_faults("script", seed=1)
    assert [(f["clock"], f["kind"]) for f in script] == [("11:05", "furnace_trip"), ("14:35", "power_cut"),
                                                         ("17:05", "mould_line_stop")]
    d.schedule = []
    assert d.schedule_faults("script", seed=99) == script          # the script ignores the seed
    d.schedule = []
    draws = {}
    for seed in range(12):
        d.schedule = []
        draws[seed] = d.schedule_faults("random", seed=seed)
        d.schedule = []
        assert d.schedule_faults("random", seed=seed) == draws[seed]   # reproducible
        for f in draws[seed]:
            assert f["kind"] in ("furnace_trip", "power_cut", "mould_line_stop") and f["minutes"] >= 15
    assert len({json.dumps(v) for v in draws.values()}) > 1           # and it depends on the seed
    assert d.schedule_faults("none") == []
    # scheduled faults go through inject, the same path as POST /fault
    d.schedule = []
    d.schedule_faults("script")
    d.advance(10**7)
    assert [f["kind"] for f in d.faults] == ["furnace_trip", "power_cut", "mould_line_stop"]
    assert all(f["replan_wall_s"] < 3 for f in d.faults)


def test_state_label_follows_the_transport(km):
    from galai.rig.cli import _rtu_pair
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none")
    assert d.state()["label"] == LABEL
    pair, _ = _rtu_pair(d, None)
    try:
        assert d.state()["label"] == LABEL_RTU
    finally:
        d.meter.stop()
        pair.close()


def _alerts(d):
    out = []
    while not d.done:
        d.tick()
        if d.T % 900 == 0 and not d.done:
            a = d.state()["md_alert"]
            if a:
                out.append((a, [r for r in d.state()["heats_actual"] if r["status"] in ("running", "tapped")]))
    return out


def test_md_alert_when_a_heat_overruns_beside_the_other_crucible(km):
    """/state carries planning.md_alert (shape agreed with row 8). A day run as planned raises none.
    When furnace A's heats overrun at full power (here: 30% longer, energy up in proportion, a stress
    setting; row 5's elasticity is 0.27), B's heat falls due while A still draws, and starting it then
    would lift the billed demand: the alert names B's heat, prices it and says how long to wait."""
    from galai.simulator import Disturbances
    calm = Driver(km["profile"], km["tariff_id"], DATE, disturb="none", policy="plan")
    assert _alerts(calm) == [] and calm.md_events == []
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none", policy="plan", md_response="wait",
               dist=Disturbances(heat_energy_elasticity=1.0))
    a_id, b_id = (f.id for f in km["profile"].furnaces)
    d.day.draw.factors[0] = [1.3] * 64          # furnace A's heats run 30% long
    alerts = _alerts(d)
    assert alerts
    first, _ = alerts[0]
    for k in ("heat_id", "furnace", "planned_start", "now_kva", "md_so_far_kva", "floor_kva", "start_now_kva",
              "rs_month", "wait_min", "start_at", "wait_rs", "wait_blocked"):
        assert k in first
    assert first["furnace"] == b_id and first["planned_start"] == first["now"]
    assert first["now_kva"] == pytest.approx((d.day.base + km["profile"].furnaces[0].rated_kw) / d.pf, rel=0.02)
    assert first["start_now_kva"] > max(first["md_so_far_kva"], first["floor_kva"]) and first["rs_month"] > 0
    assert first["wait_min"] or first["wait_blocked"]
    # once the day's metered MD has reached the overlap's peak, later overlaps lift nothing
    assert all(a["start_now_kva"] > a["md_so_far_kva"] for a, _ in alerts)
    assert len(alerts) < sum(1 for h in d.plan0["heats"] if h["furnace"] == b_id)


def test_demo_scenario_alert_on_cue(km):
    """--scenario demo: the same scripted day whatever the seed, labelled as such in /state; the MD
    alert fires at the set time for the heat due beside the overrun, and the scripted trip re-plans."""
    runs = []
    for seed in (0, 7):
        d = Driver(km["profile"], km["tariff_id"], DATE, seed=seed, scenario="demo")
        st = d.state()
        assert st["scenario"]["label"] == "scripted demo scenario" and st["disturb"] == "none"
        alerts = [a for a, _ in _alerts(d)]
        runs.append(([(a["now"], a["heat_id"], round(a["start_now_kva"], 3)) for a in alerts],
                     [(f["clock"], f["kind"], f["replanned"]) for f in d.faults], d.result.kw))
    assert runs[0] == runs[1]
    alerts, faults, _ = runs[0]
    o = d.scenario["overrun"]
    assert alerts[0][0] == o["due"] == d.scenario["placement"]["due"] and alerts[0][1] == o["beside"]
    assert faults == [(d.scenario["trip"]["at"], "furnace_trip", True)]
    with pytest.raises(ValueError):
        Driver(km["profile"], km["tariff_id"], DATE, scenario="demo", overrun_at="03:00")


def test_demo_cue_is_one_rule_for_the_rig_and_the_static_demo(km):
    """driver.demo_cue places the overrun: the first overlap whose alert can wait, else the first whose
    alert fires, labelled with why; the rig's default and demo_data's rig day use it alike."""
    from galai.rig.driver import DEMO_NO_WAIT_LABEL, DEMO_WAIT_LABEL, demo_cue
    d = Driver(km["profile"], km["tariff_id"], DATE, scenario="demo", trip_at=None)
    cue = d.scenario["placement"]
    assert cue == demo_cue(km["profile"], km["tariff_id"], DATE, d.plan0)
    assert d.scenario["overrun"]["due"] == cue["due"]
    d.advance(10**7)
    ev = next(e for e in d.md_events if e["heat_id"] == cue["heat_id"])
    if cue["wait_possible"]:
        assert cue["label"] == DEMO_WAIT_LABEL and ev["response"] == "waited"
        assert all(t["response"] != "waited" for t in cue["tried"][:-1])
    else:
        assert cue["label"] == DEMO_NO_WAIT_LABEL or cue["label"].startswith("no overlap today")
        assert ev["response"] == "started" and ev["reason"]
    from galai.rig.driver import demo_trip
    assert demo_trip("09:45", "13:05") == "13:05" and demo_trip("13:15", "13:05") == "14:20"
    assert demo_trip("12:30", "13:05") == "13:35" and demo_trip("13:15", None) is None
    hand = Driver(km["profile"], km["tariff_id"], DATE, scenario="demo", overrun_at=cue["tried"][0]["due"], trip_at=None)
    assert hand.scenario["placement"]["label"] == "placed by hand (--overrun-at)"


def test_fault_record_carries_the_replan_result(km):
    """For the supervisor's fault buttons: proven, gap and the plan's whole-day Rs before and after
    (evaluator prices), with the change worked out here so the UI never subtracts."""
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none")
    d.advance((d.o + 16) * 900 + 300)
    before = d.day.plan["numbers"]["energy_rs"]
    r = d.inject({"kind": "furnace_trip", "furnace": km["profile"].furnaces[0].id, "minutes": 45})
    assert r["replanned"] and isinstance(r["proven"], bool)
    assert r["proven"] == d.replans[-1]["proven"] and r["gap"] == d.replans[-1]["gap"]
    assert r["plan_day_rs_before"] == before and r["plan_day_rs_after"] == d.day.plan["numbers"]["energy_rs"]
    assert r["change_rs"] == pytest.approx(r["plan_day_rs_after"] - r["plan_day_rs_before"])
    p = Driver(km["profile"], km["tariff_id"], DATE, disturb="none", policy="plan")
    p.advance((p.o + 16) * 900)
    r = p.inject({"kind": "power_cut", "minutes": 15})
    assert not r["replanned"] and "change_rs" not in r



# ---------------------------------------------------------------- row 5d: the alert's lifecycle
def _plus(hhmm: str, minutes: int) -> str:
    m = int(hhmm[:2]) * 60 + int(hhmm[3:]) + minutes
    return f"{m // 60 % 24:02d}:{m % 60:02d}"


def _live_alerts(d):
    """(clock, md_alert or None, meter kVA) at every quarter hour of the run."""
    out = []
    while not d.done:
        d.tick()
        if d.T % 900 == 0 and not d.done:
            st = d.state()
            out.append((st["clock"], st["md_alert"], st["meter"]["kva"]))
    return out


def test_md_alert_wait_holds_the_heat_and_becomes_an_event(km):
    """--scenario demo answers the alert with "wait": the alert is live for its quarter hour only,
    with the overrunning furnace alone on the meter; the heat starts at the alert's start_at; then
    md_alert is null and md_events says what happened, with the metered outcome and the month's
    demand charge avoided against starting at once."""
    d = Driver(km["profile"], km["tariff_id"], DATE, scenario="demo", trip_at=None)
    assert d.md_response == "wait" and d.scenario["placement"]["wait_possible"]
    cue = d.scenario["overrun"]["due"]
    seen = _live_alerts(d)
    live = [(c, a, kva) for c, a, kva in seen if a]
    assert [(c, a["heat_id"]) for c, a, _ in live] == [(cue, d.scenario["overrun"]["beside"])]
    _c, a, kva = live[0]
    assert kva < a["threshold_kva"] < a["start_now_kva"]          # the meter does not yet show the rise
    assert next(x for c, x, _ in seen if c == a["start_at"]) is None    # gone once the heat starts
    (ev,) = d.md_events
    assert ev["response"] == "waited" and ev["reason"] is None
    assert ev["heat_id"] == a["heat_id"] and ev["beside"] == [d.scenario["overrun"]["furnace"]]
    assert ev["started_at"] == a["start_at"] == _plus(cue, 15) and ev["wait_min"] == 15
    o = ev["outcome"]
    assert o["final"] and o["md_kva"] <= ev["alert"]["threshold_kva"] + 1e-6 and o["rs_month"] == 0
    assert o["avoided_rs_month"] == pytest.approx(ev["alert"]["rs_month"]) and o["avoided_rs_month"] > 0
    assert d.metered_md_kva() < ev["alert"]["start_now_kva"]
    assert d.result.tapped == d.result.target


def test_md_alert_start_goes_straight_to_an_event(km):
    """--md-response start (the floor as before): the floor starts the heat as soon as it can, so no alert is
    ever live; the event records it started beside the other furnace. The floor keeps the moulding line: on the
    demo day the overrunning heat pours late, the line cannot have moulds for both taps that close together, so
    the floor itself holds the due heat until its moulds will be ready and the metered MD stays below the alert's
    start-now reading (which does not ask the moulding line)."""
    d = Driver(km["profile"], km["tariff_id"], DATE, scenario="demo", trip_at=None, md_response="start")
    assert all(a is None for _c, a, _k in _live_alerts(d))
    ev = d.md_events[0]
    assert ev["response"] == "started" and ev["reason"] is None
    assert ev["clock"] == d.scenario["overrun"]["due"] and ev["started_at"] >= ev["clock"]
    assert ev["beside"] == [d.scenario["overrun"]["furnace"]]
    o = ev["outcome"]
    assert o["final"] and o["avoided_rs_month"] is None
    if ev["wait_min"] == 0:
        assert o["md_kva"] == pytest.approx(ev["alert"]["start_now_kva"], rel=0.03)
    else:                                        # held by the moulding line, not by the alert
        r = next(r for r in d.day.ran if r.id == ev["heat_id"])
        assert r.first > ev["slot"] and o["md_kva"] < ev["alert"]["start_now_kva"]
    assert d.metered_md_kva() >= o["md_kva"] - 1e-6


def test_md_alert_wait_blocked_starts_and_says_why(km):
    """With "wait", an alert whose wait would break a shop-floor rule is not applied: the heat starts,
    the alert is never live, and the event names the rule."""
    from galai.simulator import Disturbances
    d = Driver(km["profile"], km["tariff_id"], DATE, disturb="none", policy="plan", md_response="wait",
               dist=Disturbances(heat_energy_elasticity=1.0))
    d.day.draw.factors[0] = [1.3] * 64          # furnace A's heats run 30% long
    d.day.draw.factors[1] = [1.1] * 64          # and B's 10% (on the guarded plan A alone blocks no wait)
    seen = _live_alerts(d)
    blocked = [e for e in d.md_events if e["reason"]]
    assert blocked, d.md_events
    ev = blocked[0]
    assert ev["response"] == "started" and ev["reason"] == f"wait_blocked:{ev['alert']['wait_blocked']}"
    assert ev["alert"]["wait_blocked"] in ("moulds", "furnace_busy", "supply", "outside_shift", "cd_headroom")
    assert ev["started_at"] == ev["clock"] and ev["wait_min"] == 0
    assert all(a is None or a["heat_id"] != ev["heat_id"] for _c, a, _k in seen)
    waited = [e for e in d.md_events if e["response"] == "waited"]
    assert waited and all(e["started_at"] and e["wait_min"] > 0 for e in waited)
    with pytest.raises(ValueError):
        Driver(km["profile"], km["tariff_id"], DATE, md_response="later")



def test_md_alert_wait_covers_the_whole_overrun(km):
    """planning.md_alert(running_kw=...): a heat running long keeps drawing past this quarter hour,
    and the advice has to cover the whole overrun. At 1.5x the old reading (the excess lasts one
    quarter hour) still says "wait 15 min", though the overrunning furnace is at full power then too;
    the new reading sees that no wait clears it within the shop-floor rules, so the heat starts and the
    event says why. At 1.3x both agree on 15 min and the floor that waits meters no rise."""
    from galai.planning import md_alert
    cue = Driver(km["profile"], km["tariff_id"], DATE, scenario="demo", trip_at=None).scenario["overrun"]["due"]
    for factor in (1.5, 1.3):                    # the same cue for both (the 1.3x demo's)
        d = Driver(km["profile"], km["tariff_id"], DATE, scenario="demo", overrun_at=cue, trip_at=None,
                   overrun_factor=factor)
        due = d.scenario["overrun"]["due"]
        t = int(due[:2]) * 4 + int(due[3:]) // 15    # the cue, when the beside heat falls due
        d.advance(t * 900 - 60)                      # 09:44: the overrunning heat is running
        hid = d.scenario["overrun"]["beside"]
        running = [r for r in d.day.ran if r.cut is None and r.first < t and max(r.kw, default=-1) >= t]
        ahead = {s: sum(r.kw.get(s, 0.0) for r in running) for s in range(t, t + 24)}
        common = dict(meter_kva=d.kw_at(t) / d.pf, md_so_far_kva=d.metered_md_kva(), profile=d.profile,
                      tariff=d.tariff, heat_id=hid)
        old = md_alert(d.day.plan, t, **common)
        new = md_alert(d.day.plan, t, running_kw=ahead, **common)
        assert old["wait_min"] == 15
        d.advance(10**7)
        (ev,) = [e for e in d.md_events if e["heat_id"] == hid]
        if factor == 1.5:
            rated = km["profile"].furnaces[0].rated_kw
            assert ahead[t + 1] >= 0.9 * rated            # still at full power when the old advice said start
            assert new["wait_min"] is None and new["wait_blocked"] in ("moulds", "cd_headroom")
            assert ev["response"] == "started" and ev["reason"] == f"wait_blocked:{new['wait_blocked']}"
            # the floor starts it as soon as its moulds will be ready (the moulding line), so the metered MD
            # reaches the alert's start-now reading only if that is at once
            assert ev["outcome"]["md_kva"] <= ev["alert"]["start_now_kva"] * 1.03
            if ev["wait_min"] == 0:
                assert ev["outcome"]["md_kva"] == pytest.approx(ev["alert"]["start_now_kva"], rel=0.03)
        else:
            assert new["wait_min"] == 15 and ev["response"] == "waited"
            assert ev["outcome"]["md_kva"] <= ev["alert"]["threshold_kva"] + 1e-6 and ev["outcome"]["rs_month"] == 0


def test_rig_moves_a_late_heat_off_a_downed_furnace_under_replan(km):
    """As the shop simulator (simulator._Day): under re-planning a heat melted late (a re-melt or one the
    re-plan could not fit) whose furnace is down starts on another furnace that can take it."""
    from galai.planning import plan_day
    from galai.simulator import DayDraw, Disturbances, Pending
    p = km["profile"]
    shop = from_profile(p)
    win = [tuple(w) for w in window_of(p.shifts)]
    plan = plan_day(p, km["tariff_id"], DATE, {}, why=False)
    draw = DayDraw([[1.0] * 64 for _ in range(shop.n_furnaces)], [], [], [], [])
    d = LiveDay(p, shop, win, _load(km["tariff_id"]), 11, draw, Disturbances(), "replan", plan=plan)
    d.begin([])
    t = win[0][0] + 4
    d.off[1].update(range(t, d.horizon))                     # furnace B down for the rest of the day
    d.pending = [Pending("R1", 1, 0, 0, t, t, remelt=True)]
    d.start_ready(t)
    assert not d.pending and d.ran[-1].furnace == 0


def _noop_replan(d: Driver, t: int) -> dict:
    """The re-plan the live day would make at slot t with nothing new (the simulator's _replan, same
    changes and inputs), without replacing the day's plan."""
    from galai.planning import replan
    day, prof = d.day, d.day.profile
    extra = [{"kind": "furnace_down", "furnace": prof.furnaces[r.furnace].id, "from": r.nominal_free, "until": r.free}
             for r in day.ran if r.cut is None and r.free > r.nominal_free]
    actual = {"kind": "actual", "heats": [
        {"id": r.id, "furnace": prof.furnaces[r.furnace].id, "start": r.start, "grade": prof.grades[r.grade].name,
         "hold_min": r.hold * 15, "cut": r.cut} for r in day.ran]}
    return replan(day.plan, t, extra + [actual], profile=prof, tariff=day.tariff, time_limit=day.live_limit, why=False,
                  md_so_far_kva=day.md_so_far(t), node_limit=day.node_limit)


def test_a_replan_with_nothing_changed_keeps_the_mornings_cost():
    """With no count from the supervisor, a re-plan estimates the moulds waiting. It used to round the
    estimate up to what the heats still melting need, crediting moulds the line had not yet made (up to
    2 t on this day), so a re-plan with nothing changed priced the day up to Rs 1,314 below the plan it
    replaced (28 of the 61 presses below, 08:07 to 16:22). Now it credits only what keeps those heats'
    taps reachable. Kolhapur medium's demo day, every 15 min from 07:07 to 22:07."""
    u = unit("kolhapur_medium")
    d = Driver(u["profile"], u["tariff_id"], "2026-11-12", unit="kolhapur_medium", disturb="none", dist=u["disturbances"],
               standby_kw=u["standby_kw"], start="06:00", scenario="demo", trip_at=None, md_response="wait")
    morning = d.day.plan
    rows = []
    for m in range(7 * 60 + 7, 22 * 60 + 8, 15):
        d.advance(m * 60)
        new = _noop_replan(d, d.slot + 1)
        rows.append((f"{m // 60:02d}:{m % 60:02d}", round(new["numbers"]["energy_rs"] - morning["numbers"]["energy_rs"], 2),
                     len(new["heats"]), new["shortfall"]))
    assert d.day.result.replans == 0                          # nothing re-planned the live day itself
    assert len(rows) == 61
    assert all(abs(c) < 1.0 and n == len(morning["heats"]) and s == 0 for _, c, n, s in rows), rows


def test_a_proven_replan_with_nothing_changed_is_never_cheaper_than_the_morning():
    """A re-plan keeps the morning plan's slack for the heats still to come, so with nothing changed it
    cannot price the day below the proven morning plan. Each re-plan here is solved to proof, so the
    check does not depend on how far a 3 s solve gets on a given CPU: at 08:07, just after furnace A's
    first heat tapped, a re-plan that dropped that heat's slack started A's next heat a slot sooner and
    came out Rs 286.52 cheaper, but a slow core never found that plan inside the live budget."""
    u = unit("kolhapur_medium")
    d = Driver(u["profile"], u["tariff_id"], "2026-11-12", unit="kolhapur_medium", disturb="none", dist=u["disturbances"],
               standby_kw=u["standby_kw"], start="06:00", scenario="demo", trip_at=None, md_response="wait",
               live_limit=120.0)
    morning = d.day.plan
    assert morning["solver"]["proven_optimal"]
    rows = []
    for hhmm in ("07:07", "07:37", "08:07", "09:22", "12:07", "16:22"):
        h, m = map(int, hhmm.split(":"))
        d.advance((h * 60 + m) * 60)
        new = _noop_replan(d, d.slot + 1)
        rows.append((hhmm, new["solver"]["proven_optimal"],
                     round(new["numbers"]["energy_rs"] - morning["numbers"]["energy_rs"], 2)))
    assert all(p for _, p, _ in rows), rows
    assert all(c > -1.0 for _, _, c in rows), rows

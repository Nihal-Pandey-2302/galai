"""The gateway's Modbus outputs (rig/outputs.py, docs/galai_registers.md): a generic Modbus client reads
the planned values from the registers, and the device refuses writes."""

import datetime as dt
import json
import re
import socket
from pathlib import Path

import pytest

from galai.fleet import unit
from galai.rig import outputs as go
from galai.rig.driver import Driver
from galai.rig.gateway import Gateway

DATE = "2026-11-10"
DOC = Path(__file__).resolve().parents[2] / "docs" / "galai_registers.md"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def alert_moment(tmp_path_factory):
    """The scripted demo day run until its demand alert is live: the driver, its out dir, the meter clock."""
    km = unit("kolhapur_medium")
    out = tmp_path_factory.mktemp("rig")
    d = Driver(km["profile"], km["tariff_id"], DATE, scenario="demo", trip_at=None, out_dir=out)
    while not d.done:
        d.tick()
        a = json.loads((out / "alert.json").read_text())["alert"] if (out / "alert.json").exists() else None
        if a and a["start_at_slot"] is not None:
            return d, out, d.clock()
    pytest.fail("the demo day's alert never went live")


def test_values_are_the_plan_and_the_alert(alert_moment):
    d, out, clock = alert_moment
    plan = json.loads((out / "plan.json").read_text())
    alert = json.loads((out / "alert.json").read_text())["alert"]
    v = go.values(plan, alert, clock)
    ev = d.md_events[-1]
    assert alert["heat_id"] == ev["heat_id"] and ev["response"] == "waited"
    assert v["plan_state"] == 1 and v["map_version"] == go.MAP_VERSION
    assert v["clock_min"] == clock.hour * 60 + clock.minute
    assert v["alert_state"] == 1
    assert v["rs_at_risk"] == round(ev["alert"]["rs_month"]) > 0
    assert v["alert_furnace"] == ord(alert["furnace"]) - 64
    h, m = map(int, ev["alert"]["start_at"].split(":"))
    assert v["alert_start_min"] == h * 60 + m
    slot = (clock.hour * 60 + clock.minute) // 15
    cur = plan["current"]
    nxt = min((x for x in cur["heats"] if x["status"] == "planned" and x["start_slot"] >= slot),
              key=lambda x: (x["start_slot"], x["id"]))
    assert v["next_start_min"] == nxt["start_slot"] * 15
    assert v["next_furnace"] == ord(nxt["furnace"]) - 64 and v["next_heat"] == int(nxt["id"].lstrip("H"))
    assert v["planned_kva"] == round(cur["load_kw"][slot] / plan["pf"])
    assert v["planned_peak_kva"] == round(cur["peak_kva"])


def test_no_plan_no_alert():
    v = go.values(None, None, dt.datetime(2026, 11, 10, 9, 45))
    assert v["plan_state"] == 0 and v["alert_state"] == 0 and v["rs_at_risk"] == 0
    assert v["next_start_min"] == go.NONE and v["alert_start_min"] == go.NONE and v["clock_min"] == 585


def test_a_modbus_client_reads_the_planned_values_and_cannot_write(alert_moment):
    from pymodbus.client import ModbusTcpClient
    _d, out, clock = alert_moment
    port = free_port()
    g = Gateway()
    g.outputs = go.OutputServer()
    g.outputs.serve_tcp(port=port)
    c = ModbusTcpClient("127.0.0.1", port=port, timeout=2)
    try:
        want = g.publish(json.loads((out / "plan.json").read_text()), out / "alert.json", clock)
        assert c.connect()
        r = c.read_holding_registers(go.FIRST, count=go.LAST - go.FIRST, device_id=1)
        assert not r.isError()
        assert go.decode(r.registers) == want
        for o in go.OUTPUTS:                                   # each register on its own, as a monitor reads it
            r = c.read_holding_registers(o.address, count=o.size, device_id=1)
            got = (r.registers[0] << 16 | r.registers[1]) if o.size == 2 else r.registers[0]
            assert got == want[o.key], o.key
        w = c.write_register(go.BY_KEY["alert_state"].address, 0, device_id=1)
        assert w.isError() and w.exception_code == 1           # illegal function: read only
        w = c.write_registers(go.FIRST, [0, 0], device_id=1)
        assert w.isError() and w.exception_code == 1
        assert g.outputs.refused_writes == 2
        r = c.read_holding_registers(go.FIRST, count=go.LAST - go.FIRST, device_id=1)
        assert go.decode(r.registers) == want                  # nothing changed
        r = c.read_holding_registers(go.LAST, count=1, device_id=1)
        assert r.isError()                                     # outside the list
    finally:
        c.close()
        g.outputs.stop()


def test_the_document_lists_every_register():
    text = DOC.read_text()
    rows = [ln for ln in text.splitlines() if re.match(r"\| \d+ \|", ln)]
    assert len(rows) == len(go.OUTPUTS)
    for ln, o in zip(rows, go.OUTPUTS):
        cells = [c.strip() for c in ln.strip("|").split("|")]
        assert cells[:6] == [str(o.register), str(o.address), o.name, o.dtype, o.scale, o.units or "-"], ln
    assert text.count("untested with Power Monitoring Expert") == 1

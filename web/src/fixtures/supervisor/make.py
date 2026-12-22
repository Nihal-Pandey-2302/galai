"""Fixtures for the supervisor views (row 8), until the API (row 6) serves them.

Every plan is planning.plan_day / replan output, unchanged (why_this_time is
inside each heat as "why"). Run from sim/:

    uv run python ../web/src/fixtures/supervisor/make.py
    uv run python ../web/src/fixtures/supervisor/make.py --md-only
    uv run python ../web/src/fixtures/supervisor/make.py --pv-only
    uv run python ../web/src/fixtures/supervisor/make.py --usual-only

Generated with row 3b's planning (s3b-month @ 37206e0, run through PYTHONPATH
until it merges): numbers carry energy_rs_t and demand_rs_t.

The rig-*.json files are captured from a live `galai rig` run (spare ports
15020/18765, --speed 600, --seed 3): GET /state mid-afternoon, GET /state after
POST /fault furnace_trip A 30 min, and GET /registers.
"""

import json
import sys
import time
from pathlib import Path

from galai import fleet
from galai import tariff as tariffs
from galai.planning import plan_day, replan

OUT = Path(__file__).resolve().parent
TODAY, TOMORROW, NOW = "2026-11-11", "2026-11-12", "11:00"


def unit_meta(u: dict) -> dict:
    return {"key": u["key"], "name": u["profile"].name, "cluster": u["cluster"], "tariff_id": u["tariff_id"],
            "synthetic": u["synthetic"], "furnaces": [f.id for f in u["profile"].furnaces]}


def tod(tariff_id: str, month: int) -> dict:
    """The month's ToD bands for the timeline background: what each band adds
    to (or takes off) the energy charge, per billed unit, and whether that is
    cheap, normal or dear. The API (row 6) is asked to serve the same block."""
    t = tariffs.load(tariff_id)
    ec = t["energy_charge"]
    bands = []
    for b in tariffs.season(t, month)["bands"]:
        add = tariffs.tod_adder(t, b, ec)
        bands.append({"zone": b["zone"], "start_h": b["start_h"], "end_h": b["end_h"], "value": b["value"],
                      "adder_rs": round(add, 4), "kind": "cheap" if add < 0 else "dear" if add > 0 else "normal"})
    return {"tariff_id": tariff_id, "name": t["name"], "month": month, "tod_kind": t["tod"]["kind"],
            "energy_charge": ec, "billing_unit": t["billing_unit"], "bands": bands}


def write(name: str, obj: dict) -> None:
    (OUT / f"{name}.json").write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    print(f"{name}.json  {len(json.dumps(obj)) // 1024} kB", flush=True)


def main(keys) -> None:
    index = {}
    for key in keys:
        u = fleet.unit(key)
        meta = unit_meta(u)
        t0 = time.perf_counter()
        day = plan_day(u["profile"], u["tariff_id"], TODAY)
        today = replan(day, NOW, [])                 # the tap log so far: heats begun before 11:00 are fixed
        tomorrow = plan_day(u["profile"], u["tariff_id"], TOMORROW)
        bands = tod(u["tariff_id"], 11)
        write(f"{key}.today", {"unit": meta, "day": "today", "tod": bands, "plan": today})
        write(f"{key}.tomorrow", {"unit": meta, "day": "tomorrow", "tod": bands, "plan": tomorrow})
        files = {"today": f"{key}.today.json", "tomorrow": f"{key}.tomorrow.json", "changed": {}}
        f2 = meta["furnaces"][-1]
        changes = {
            "furnace_down": {"kind": "furnace_down", "furnace": f2, "until": "14:00"},
            "power_cut": {"kind": "power_cut", "from": "12:00", "until": "13:30"},
            "mould_line_stop": {"kind": "mould_line_stop", "from": "12:00", "until": "12:45"},
            "extra_heats": {"kind": "extra_heats", "n": 2},
        }
        for kind, ch in changes.items():
            try:
                r = replan(today, "11:20", ch)
            except RuntimeError as e:
                print(f"  {key} {kind}: {e}")
                continue
            write(f"{key}.changed.{kind}", {"unit": meta, "day": "today", "tod": bands, "change": ch, "plan": r})
            files["changed"][kind] = f"{key}.changed.{kind}.json"
        index[key] = {"unit": meta, "files": files}
        print(f"  {key}: {time.perf_counter() - t0:.1f} s", flush=True)
    (OUT / "index.json").write_text(json.dumps(index, indent=1, ensure_ascii=False))


def md_samples() -> None:
    """Two "demand alert" samples from planning.md_alert (row 3b), Kolhapur medium:
    a heat running long when the next one is due, once where waiting would break
    the moulding rule (11:30) and once where a 15 min wait avoids the new MD (16:00)."""
    from galai import planning
    today = json.loads((OUT / "kolhapur_medium.today.json").read_text())
    out = {}
    # meter: furnace A's heat still at full power (882 kVA = (700 + 138) / 0.95), or a little more
    for name, now, kva in (("blocked", "11:30", 882.1), ("wait", "16:00", 900.0)):
        a = planning.md_alert(today["plan"], now, meter_kva=kva)
        out[name] = {**a, "sample": True, "meter_kva": kva} if a else None
    write("kolhapur_medium.md_alert", {"unit": today["unit"], "source": "planning.md_alert (row 3b)", **out})


def pv_sample() -> None:
    """Kolhapur medium with rooftop PV (P7): the roof's size (solar.roof_kwp), behind the meter, zero
    export. A sample: no demo unit carries PV. Today's plan as the other fixtures make it (11:00)."""
    from dataclasses import replace as dc_replace

    from galai import solar
    from galai.profile import Solar
    u = fleet.unit("kolhapur_medium")
    prof = u["profile"]
    kwp = round(solar.roof_kwp(prof))
    prof = dc_replace(prof, solar=Solar(kwp=kwp, arrangement="btm_zero_export", site="kolhapur"))
    today = replan(plan_day(prof, u["tariff_id"], TODAY), NOW, [])
    write("kolhapur_medium.pv", {"unit": unit_meta(u), "day": "today", "tod": tod(u["tariff_id"], 11),
                                 "source": f"planning.plan_day, Kolhapur medium + {kwp} kWp rooftop PV (P7), sample",
                                 "plan": today})


def usual_sample() -> None:
    """Kolhapur medium's plan for tomorrow with the usual day's heats (plan_day's usual_heats, the day
    vs_usual prices), for the chart's faint usual-day lane until the demo data is regenerated."""
    u = fleet.unit("kolhapur_medium")
    write("kolhapur_medium.usual", {"unit": unit_meta(u), "day": "tomorrow", "tod": tod(u["tariff_id"], 11),
                                    "source": "planning.plan_day with usual_heats",
                                    "plan": plan_day(u["profile"], u["tariff_id"], TOMORROW)})


if __name__ == "__main__":
    if sys.argv[1:] == ["--md-only"]:
        md_samples()
    elif sys.argv[1:] == ["--pv-only"]:
        pv_sample()
    elif sys.argv[1:] == ["--usual-only"]:
        usual_sample()
    else:
        main(sys.argv[1:] or list(fleet.FORMS))

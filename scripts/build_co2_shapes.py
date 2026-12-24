"""Builds sim/src/galai/co2_shapes.json, the three hourly grid CO2 shapes the CO2 sweep uses, from the public raw files.

    uv run --with xlrd python scripts/build_co2_shapes.py --raw DIR [--check]

DIR holds the raw files and their manifest, kept out of git (about 29 MB of statutory operational reports):
    DIR/manifest.json        one entry per file: file, url, downloaded, sha256, bytes
    DIR/grid_india/*.xls     Grid-India (NLDC) Daily PSP Report, sheet "TimeSeries" (15-minute SCADA MW by source)
    DIR/msldc/*.pdf          MSLDC (Maharashtra SLDC, MSETCL) Daily System Report, Annexure-2 "Hourly Load Data"
Needs pdftotext (poppler-utils). --check rebuilds in memory and fails if the committed file differs.

Each file's SHA-256 is checked against the manifest before it is read, and is written into the output, so the
output names exactly the files it came from. The intensity of an hour is the fossil generation times CEA v22's fuel
factors over all generation (renewables, nuclear, storage discharge and "others" at zero); a shape is that intensity
at each hh:00, averaged over the month's weekdays. Only the shape is used by the model: evaluate.hourly_ci rescales
it so its demand-weighted mean equals CEA v22's 0.675 t/MWh.
"""

import argparse
import collections
import glob
import hashlib
import json
import os
import re
import statistics as st
import subprocess
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "sim" / "src" / "galai" / "co2_shapes.json"

# CEA CO2 Baseline Database v22.0, Data sheet, FY2025-26 net generation and absolute emissions summed over station rows
# by TYPE and FUEL 1: coal 0.974 and lignite 1.348 all-India, weighted by generation, give thermal 0.982.
EF = {"thermal_all_india": 0.982, "gas_all_india": 0.47, "coal_maharashtra": 0.981, "gas_maharashtra": 0.45}
CEA = ("CEA CO2 Baseline Database v22.0 (Aug 2026), Data sheet, FY2025-26 net generation and absolute emissions summed "
       "by TYPE and FUEL 1 over station rows; thermal = coal 0.974 and lignite 1.348 weighted by generation")
GI = ("Grid-India (NLDC), Daily PSP Report, sheet TimeSeries: 15-minute instantaneous SCADA MW, all-India, by source, "
      "and demand met. Listing https://grid-india.in/en/reports/daily-psp-report; files served from "
      "https://webcdn.grid-india.in/files/grdw/")
MS = ("MSLDC (Maharashtra State Load Despatch Centre, MSETCL), Daily System Report, Annexure-2 Hourly Load Data: "
      "hourly MW by source and MSEDCL demand met. https://mahasldc.in/assets/shared/reports/WEBSITE<DD><Mon><YYYY>.pdf")
SHAPES = {
    "A": dict(kind="grid_india", month="2026-11",
              label="All-India, Grid-India, November 2026 weekdays",
              assumption="ASSUMPTION: the all-India average-mix intensity by hour stands for the grid a Maharashtra "
                         "foundry draws from; one month's weekdays stand for the year. The deep end of the range."),
    "B": dict(kind="msldc", month="2026-11",
              label="Maharashtra, MSEDCL supply area, MSLDC, November 2026 weekdays",
              assumption="ASSUMPTION: the MSEDCL-area supply mix by hour, with the central-sector receipt (29 to 38% "
                         "of supply) at the all-India intensity of the same hour and month; November stands for "
                         "October to March."),
    "C": dict(kind="msldc", month="2026-05",
              label="Maharashtra, MSEDCL supply area, MSLDC, May 2026 weekdays",
              assumption="ASSUMPTION: as B, for May 2026, standing for April to September. The shallow end of the "
                         "range."),
}


def sha(p: str) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def checked(raw: str, sub: str, month: str, ext: str, manifest: dict) -> list[str]:
    files = sorted(glob.glob(f"{raw}/{sub}/{month}-*.{ext}"))
    for p in files:
        rel = os.path.relpath(p, raw)
        if rel not in manifest or manifest[rel]["sha256"] != sha(p):
            sys.exit(f"{rel}: missing from the manifest or its SHA-256 differs")
    return files


def gi_day(path: str):
    import xlrd
    wb = xlrd.open_workbook(path)
    sh = wb.sheet_by_name([n for n in wb.sheet_names() if "time" in n.lower()][0])
    hdr = None
    for r in range(sh.nrows):
        v = sh.row_values(r)
        if str(v[0]).strip().upper() == "TIME":
            hdr = [str(x).upper().replace("\n", " ") for x in v]
            continue
        if hdr and re.match(r"^\d{1,2}:\d\d$", str(v[0]).strip()):
            row = {}
            for k, name in [("dem", "DEMAND MET"), ("nuc", "NUCLEAR"), ("wind", "WIND"), ("sol", "SOLAR"),
                            ("hyd", "HYDRO"), ("gas", "GAS"), ("th", "THERMAL"), ("oth", "OTHERS")]:
                row[k] = float(v[next(j for j, h in enumerate(hdr) if h.startswith(name))] or 0)
            sto = [j for j, h in enumerate(hdr) if h.startswith("STORAGE (PSP&BESS)")]
            row["sto"] = float(v[sto[0]] or 0) if sto else 0.0
            hh, mm = map(int, str(v[0]).split(":"))
            row["t"] = hh * 60 + mm
            yield row


def gi_month(files: list[str]) -> tuple[list[str], dict]:
    """Grid-India: {minute of day: (intensity t/MWh, demand MW)}, the weekday mean of each 15-minute instant."""
    acc, used = collections.defaultdict(list), []
    for p in files:
        rows = list(gi_day(p))
        if len(rows) != 96:
            print("skip", p, len(rows))
            continue
        used.append(p)
        for r in rows:
            gen = r["nuc"] + r["wind"] + r["sol"] + r["hyd"] + r["gas"] + r["th"] + r["oth"] + r["sto"]
            acc[r["t"]].append(((r["th"] * EF["thermal_all_india"] + r["gas"] * EF["gas_all_india"]) / gen, r["dem"]))
    return used, {t: (st.mean(x[0] for x in v), st.mean(x[1] for x in v)) for t, v in sorted(acc.items())}


def msldc_day(path: str) -> dict:
    txt = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, check=True).stdout
    rows = {}
    for line in txt[txt.find("Hourly Load Data"):].split("\n"):
        tok = line.split()
        if len(tok) == 20 and tok[0].isdigit() and 1 <= int(tok[0]) <= 24:
            try:
                rows[int(tok[0])] = [float(x) for x in tok]
            except ValueError:
                continue
        if "NOTE" in line:
            break
    return rows


def msldc_month(files: list[str], gi: dict) -> tuple[list[str], dict]:
    """MSLDC: {hour: (intensity t/MWh, MSEDCL demand MW)}, the weekday mean of each hourly row (row 24 is 00:00)."""
    acc, used = collections.defaultdict(list), []
    for p in files:
        rows = msldc_day(p)
        if len(rows) != 24:
            print("skip", os.path.basename(p), len(rows))
            continue
        used.append(p)
        for h, n in rows.items():
            _, thm, _hy, gas, tot, wind, cthm, cgas, sol, _csshare, csr, _mum, dem = n[:13]
            supply = tot + wind + cthm + cgas + sol + csr
            co2 = ((thm + cthm) * EF["coal_maharashtra"] + (gas + cgas) * EF["gas_maharashtra"]
                   + csr * gi[(h % 24) * 60][0])          # ASSUMPTION: central-sector receipt at the all-India intensity
            acc[h % 24].append((co2 / supply, dem))
    return used, {h: (st.mean(x[0] for x in v), st.mean(x[1] for x in v)) for h, v in sorted(acc.items())}


def build(raw: str) -> dict:
    manifest = {e["file"]: e for e in json.loads(Path(raw, "manifest.json").read_text())}
    entry = lambda p: {k: manifest[os.path.relpath(p, raw)][k] for k in ("file", "url", "sha256")}  # noqa: E731
    out = {
        "what": "Hourly grid CO2 intensity shapes for the timing-only CO2 sweep (galai co2-hourly). Each is an "
                "ASSUMPTION; only the shape is used: evaluate.hourly_ci rescales it so its demand-weighted mean is "
                "CEA v22's 0.675 t/MWh. Average intensities by hour, not marginal factors.",
        "attribution": "Derived from Grid-India (NLDC) Daily PSP Reports and MSLDC (Maharashtra SLDC, MSETCL) Daily "
                       "System Reports, statutory operational reports published by the load despatch centres; fuel "
                       "factors from CEA's CO2 Baseline Database v22.0. The raw files are not redistributed.",
        "builder": "scripts/build_co2_shapes.py (needs the raw files named below, kept out of git, and pdftotext)",
        "factors_tco2_mwh": {**EF, "source": CEA},
        "shapes": {},
    }
    for key, s in SHAPES.items():
        gfiles = checked(raw, "grid_india", s["month"], "xls", manifest)
        gused, g = gi_month(gfiles)
        if s["kind"] == "grid_india":
            used, hourly = gused, {t // 60: v for t, v in g.items() if t % 60 == 0}
            src, demand = GI, "all-India demand met"
        else:
            mused, hourly = msldc_month(checked(raw, "msldc", s["month"], "pdf", manifest), g)
            used, src, demand = mused + gused, MS + "; central-sector receipt at the all-India intensity from " + GI, \
                "MSEDCL demand met"
        dates = sorted({os.path.basename(p)[:10] for p in (gused if s["kind"] == "grid_india" else mused)})
        out["shapes"][key] = {
            "label": s["label"], "assumption": s["assumption"], "source": src, "days": dates,
            "weights": demand, "hours": list(range(24)),
            "g_per_kwh": [round(hourly[h][0] * 1000, 1) for h in range(24)],
            "demand_mw": [round(hourly[h][1]) for h in range(24)],
            "files": [entry(p) for p in sorted(used)],
        }
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--raw", required=True, help="the directory with manifest.json, grid_india/ and msldc/")
    ap.add_argument("--check", action="store_true", help="fail if the committed file differs from a rebuild")
    a = ap.parse_args()
    text = json.dumps(build(a.raw), indent=1, ensure_ascii=False) + "\n"
    if a.check:
        sys.exit(0 if OUT.read_text() == text else f"{OUT} differs from a rebuild")
    OUT.write_text(text)
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()

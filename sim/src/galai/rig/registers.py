"""EM6400NG register map: the registers the rig serves and the gateway reads.

Source (VERIFIED, every register below): Schneider Electric's register list
for PM2100, PM2200 and EM6400NG, `Public_EM6400_PM2xxx PMC Register
List_v1040.xls`, as served by download.schneider-electric.com
(files?p_enDocType=Firmware&p_File_Name=Public_EM6400_PM2xxx+PMC+Register+List_v1040.xls
&p_Doc_Ref=PM2100_PM2200_Register_List), Internet Archive capture of
2021-04-16 (web.archive.org/web/20210416082256/ + that URL; sha256
39ccc37c...dc1f336e). Every register in MAP is in it with the same number,
description, units, size and data type, and "EM6400 NG = Y"; data types
(FLOAT32 N/A, 4Q_FP_PF) are from its "Data Types" sheet. Cite register + v1040.
SECONDARY: the later v1050_6 (firmware v1050_06, 30 Aug 2024, attached to
se.com FAQ FA349907), read from a GitHub copy (BradleyFord/
Schneider-PM2100-PM2200-PM2230-esphome, commit f25bfd12af) because se.com
refuses scripted downloads; it agrees on every register here. `v1050_row` is
the row on that copy's "Register List" sheet (row numbers differ by version).
Device facts from the Conzerv EM6400NG User Manual NHA2768503-01 (04/2018):
the meter itself speaks Modbus RTU over RS-485 only (p.10, p.73: 4800 to
38400 baud; defaults 19200, even parity, p.25), so a field gateway reaches
it through an RS-485 to Ethernet converter. That is the path the rig's
Modbus TCP server stands in for; the unit id is the meter's RTU address.

Two conventions neither Schneider document states, so both are SECONDARY:
  - addressing: the list numbers registers from 1; the request address (PDU,
    0-based) is register - 1. Seen in AGG Software's EM6400NG/PM2xxx map
    (offset 3059 for Active Power Total) and in a working ESPHome PM2230
    config (address 3059, FP32).
  - word order: multi-register values are big-endian, most significant word
    first (AGG Software: "byte order big-endian"; ESPHome FP32 is high word
    first). A real meter read at the wrong offset or word order fails the
    gateway's identity check (Product ID register 90 = 15511 for EM6400NG),
    so a wrong guess shows up at once, not as bad numbers.
"""

import math
import struct
from dataclasses import dataclass

LIST = ("Public_EM6400_PM2xxx PMC Register List_v1040 (Schneider Electric, download.schneider-electric.com, "
        "Internet Archive 2021-04-16); v1050_6 (FAQ FA349907) agrees")
LIST_URL = ("http://web.archive.org/web/20210416082256/https://download.schneider-electric.com/files?"
            "p_enDocType=Firmware&p_File_Name=Public_EM6400_PM2xxx+PMC+Register+List_v1040.xls"
            "&p_Doc_Ref=PM2100_PM2200_Register_List")
MANUAL = "Conzerv EM6400NG User Manual NHA2768503-01 (04/2018)"
EM6400NG_PRODUCT_ID = 15511          # register 90, v1040: "EM6400 NG = 15511"
NA_FLOAT32 = (0xFFC0, 0x0000)        # v1040 Data Types sheet: FLOAT32 N/A value 0xFFC00000


@dataclass(frozen=True)
class Reg:
    register: int                    # as printed in the list (1-based)
    key: str
    name: str                        # description, as printed
    dtype: str                       # FLOAT32, INT64, INT16U, INT32U, UTF8, 4Q_FP_PF
    size: int                        # 16-bit registers
    units: str
    v1050_row: int                   # row in the v1050_6 copy (SECONDARY); the citation is register + v1040

    @property
    def address(self) -> int:
        """Request (PDU) address: register - 1 (SECONDARY, see module docstring)."""
        return self.register - 1


R = Reg
MAP: tuple[Reg, ...] = (
    # identity (System Setup & Status / Product & Features, Manufacturing Data)
    R(30, "meter_name", "Meter Name", "UTF8", 20, "", 4),
    R(50, "meter_model", "Meter Model", "UTF8", 20, "", 5),
    R(70, "manufacturer", "Manufacturer", "UTF8", 20, "", 6),
    R(90, "product_id", "Product ID Number", "INT16U", 1, "", 7),
    # Serial Number is left out: v1050_6 has it at 130, v1040 at 403 with the EM6400 NG column blank
    # clock (Timekeeping / Present Date & Time, 7 register format)
    R(1837, "year", "Year", "INT16U", 1, "year", 104),
    R(1838, "month", "Month", "INT16U", 1, "month", 105),
    R(1839, "day", "Day", "INT16U", 1, "days", 106),
    R(1840, "hour", "Hour", "INT16U", 1, "hours", 107),
    R(1841, "minute", "Minute", "INT16U", 1, "minutes", 108),
    R(1842, "second", "Second", "INT16U", 1, "seconds", 109),
    R(1843, "msec", "Millisecond", "INT16U", 1, "msec", 110),
    # setup (Metering Setup / Power System, Instrument Transformers 1)
    R(2014, "phases", "Number of Phases", "INT16U", 1, "", 131),
    R(2015, "wires", "Number of Wires", "INT16U", 1, "", 132),
    R(2016, "system", "Power System Configuration", "INT16U", 1, "", 133),
    R(2017, "nominal_hz", "Nominal Frequency", "INT16U", 1, "Hz", 134),
    R(2026, "vt_primary", "VT Primary", "FLOAT32", 2, "V", 141),
    R(2028, "vt_secondary", "VT Secondary", "INT16U", 1, "V", 142),
    R(2030, "ct_primary", "CT Primary", "INT16U", 1, "A", 144),
    R(2031, "ct_secondary", "CT Secondary", "INT16U", 1, "A", 145),
    # energy, 32-bit float (Meter Data (Basic) / Accumulated Energy - 32 bit floating point values)
    R(2700, "kwh_del_f", "Active Energy Delivered (Into Load)", "FLOAT32", 2, "kWh", 227),
    R(2702, "kwh_rec_f", "Active Energy Received (Out of Load)", "FLOAT32", 2, "kWh", 228),
    R(2704, "kwh_sum_f", "Active Energy Delivered + Received", "FLOAT32", 2, "kWh", 229),
    R(2706, "kwh_net_f", "Active Energy Delivered- Received", "FLOAT32", 2, "kWh", 230),
    R(2708, "kvarh_del_f", "Reactive Energy Delivered", "FLOAT32", 2, "kVARh", 231),
    R(2710, "kvarh_rec_f", "Reactive Energy Received", "FLOAT32", 2, "kVARh", 232),
    R(2712, "kvarh_sum_f", "Reactive Energy Delivered + Received", "FLOAT32", 2, "kVARh", 233),
    R(2714, "kvarh_net_f", "Reactive Energy Delivered - Received", "FLOAT32", 2, "kVARh", 234),
    R(2716, "kvah_del_f", "Apparent Energy Delivered", "FLOAT32", 2, "kVAh", 235),
    R(2718, "kvah_rec_f", "Apparent Energy Received", "FLOAT32", 2, "kVAh", 236),
    R(2720, "kvah_sum_f", "Apparent Energy Delivered + Received", "FLOAT32", 2, "kVAh", 237),
    R(2722, "kvah_net_f", "Apparent Energy Delivered - Received", "FLOAT32", 2, "kVAh", 238),
    # 1 s metering (Meter Data (Basic) / 1s Metering (50/60 Cycles))
    R(3000, "i_a", "Current A", "FLOAT32", 2, "A", 261),
    R(3002, "i_b", "Current B", "FLOAT32", 2, "A", 262),
    R(3004, "i_c", "Current C", "FLOAT32", 2, "A", 263),
    R(3006, "i_n", "Current N", "FLOAT32", 2, "A", 264),
    R(3008, "i_g", "Current G", "FLOAT32", 2, "A", 265),
    R(3010, "i_avg", "Current Avg", "FLOAT32", 2, "A", 266),
    R(3020, "v_ab", "Voltage A-B", "FLOAT32", 2, "V", 273),
    R(3022, "v_bc", "Voltage B-C", "FLOAT32", 2, "V", 274),
    R(3024, "v_ca", "Voltage C-A", "FLOAT32", 2, "V", 275),
    R(3026, "v_ll", "Voltage L-L Avg", "FLOAT32", 2, "V", 276),
    R(3028, "v_an", "Voltage A-N", "FLOAT32", 2, "V", 277),
    R(3030, "v_bn", "Voltage B-N", "FLOAT32", 2, "V", 278),
    R(3032, "v_cn", "Voltage C-N", "FLOAT32", 2, "V", 279),
    R(3036, "v_ln", "Voltage L-N Avg", "FLOAT32", 2, "V", 280),
    R(3054, "kw_a", "Active Power A", "FLOAT32", 2, "kW", 291),
    R(3056, "kw_b", "Active Power B", "FLOAT32", 2, "kW", 292),
    R(3058, "kw_c", "Active Power C", "FLOAT32", 2, "kW", 293),
    R(3060, "kw", "Active Power Total", "FLOAT32", 2, "kW", 294),
    R(3062, "kvar_a", "Reactive Power A", "FLOAT32", 2, "kVAR", 295),
    R(3064, "kvar_b", "Reactive Power B", "FLOAT32", 2, "kVAR", 296),
    R(3066, "kvar_c", "Reactive Power C", "FLOAT32", 2, "kVAR", 297),
    R(3068, "kvar", "Reactive Power Total", "FLOAT32", 2, "kVAR", 298),
    R(3070, "kva_a", "Apparent Power A", "FLOAT32", 2, "kVA", 299),
    R(3072, "kva_b", "Apparent Power B", "FLOAT32", 2, "kVA", 300),
    R(3074, "kva_c", "Apparent Power C", "FLOAT32", 2, "kVA", 301),
    R(3076, "kva", "Apparent Power Total", "FLOAT32", 2, "kVA", 302),
    R(3078, "pf_a", "Power Factor A", "4Q_FP_PF", 2, "", 304),
    R(3080, "pf_b", "Power Factor B", "4Q_FP_PF", 2, "", 305),
    R(3082, "pf_c", "Power Factor C", "4Q_FP_PF", 2, "", 306),
    R(3084, "pf", "Power Factor Total", "4Q_FP_PF", 2, "", 307),
    R(3086, "dpf_a", "Displacement Power Factor A", "4Q_FP_PF", 2, "", 308),
    R(3088, "dpf_b", "Displacement Power Factor B", "4Q_FP_PF", 2, "", 309),
    R(3090, "dpf_c", "Displacement Power Factor C", "4Q_FP_PF", 2, "", 310),
    R(3092, "dpf", "Displacement Power Factor Total", "4Q_FP_PF", 2, "", 311),
    R(3110, "hz", "Frequency", "FLOAT32", 2, "Hz", 313),
    # energy, 64-bit integer (Meter Data (Basic) / Energy / Accumulated Energy)
    R(3204, "wh_del", "Active Energy Delivered (Into Load)", "INT64", 4, "Wh", 322),
    R(3208, "wh_rec", "Active Energy Received (Out of Load)", "INT64", 4, "Wh", 323),
    R(3212, "wh_sum", "Active Energy Delivered + Received", "INT64", 4, "Wh", 324),
    R(3216, "wh_net", "Active Energy Delivered- Received", "INT64", 4, "Wh", 325),
    R(3220, "varh_del", "Reactive Energy Delivered", "INT64", 4, "VARh", 326),
    R(3224, "varh_rec", "Reactive Energy Received", "INT64", 4, "VARh", 327),
    R(3228, "varh_sum", "Reactive Energy Delivered + Received", "INT64", 4, "VARh", 328),
    R(3232, "varh_net", "Reactive Energy Delivered - Received", "INT64", 4, "VARh", 329),
    R(3236, "vah_del", "Apparent Energy Delivered", "INT64", 4, "VAh", 330),
    R(3240, "vah_rec", "Apparent Energy Received", "INT64", 4, "VAh", 331),
    R(3244, "vah_sum", "Apparent Energy Delivered + Received", "INT64", 4, "VAh", 332),
    R(3248, "vah_net", "Apparent Energy Delivered - Received", "INT64", 4, "VAh", 333),
)
BY_KEY = {r.key: r for r in MAP}

# The blocks a gateway reads in one request each. Every register inside a block
# is a listed register (no gaps), so the same reads are valid on a real meter.
BLOCKS = {
    "identity": ("product_id",),
    "model": ("meter_model",),
    "maker": ("manufacturer",),
    "name": ("meter_name",),
    "clock": ("year", "month", "day", "hour", "minute", "second", "msec"),
    "current": ("i_a", "i_b", "i_c", "i_n", "i_g", "i_avg"),
    "voltage": ("v_ab", "v_bc", "v_ca", "v_ll", "v_an", "v_bn", "v_cn"),
    "power": ("kw_a", "kw_b", "kw_c", "kw", "kvar_a", "kvar_b", "kvar_c", "kvar",
              "kva_a", "kva_b", "kva_c", "kva", "pf_a", "pf_b", "pf_c", "pf", "dpf_a", "dpf_b", "dpf_c", "dpf"),
    "hz": ("hz",),
    "energy": ("wh_del", "wh_rec", "wh_sum", "wh_net", "varh_del", "varh_rec", "varh_sum", "varh_net",
               "vah_del", "vah_rec", "vah_sum", "vah_net"),
    "energy_f": ("kwh_del_f", "kwh_rec_f", "kwh_sum_f", "kwh_net_f", "kvarh_del_f", "kvarh_rec_f", "kvarh_sum_f",
                 "kvarh_net_f", "kvah_del_f", "kvah_rec_f", "kvah_sum_f", "kvah_net_f"),
    "setup": ("phases", "wires", "system", "nominal_hz"),
}


def block_span(name: str) -> tuple[int, int]:
    """(first address, register count) of a block; checks it has no gaps."""
    regs = [BY_KEY[k] for k in BLOCKS[name]]
    a = regs[0].address
    n = 0
    for r in regs:
        if r.address != a + n:
            raise ValueError(f"block {name} has a gap before register {r.register}")
        n += r.size
    return a, n


def spans() -> list[tuple[int, int]]:
    """Contiguous (first address, count) runs of the map: the addresses a meter answers."""
    out: list[list[int]] = []
    for r in sorted(MAP, key=lambda r: r.address):
        if out and r.address == out[-1][0] + out[-1][1]:
            out[-1][1] += r.size
        else:
            out.append([r.address, r.size])
    return [tuple(x) for x in out]


# ---------------------------------------------------------------- encoding
def pf_to_register(pf: float, leading: bool = False) -> float:
    """4Q_FP_PF for a load drawing power. Data Types sheet: the register holds
    the angle of complex power (0 deg = 1, 90 = 0, 180 = -1, 270 = 2); Q1
    (lagging) register = PF in 0..1; Q4 (leading) register in 1..2, PF = 2 -
    register. The manual (p.62-63) agrees on Q1 and Q4; for the export quadrants
    it swaps Q2 and Q3 against the list, so the rig never encodes those."""
    pf = abs(pf)
    return 2.0 - pf if leading and pf < 1 else pf


def pf_from_register(x: float) -> tuple[float, str]:
    """(PF value, "lagging" | "leading" | "unity"), the list's pseudo code."""
    if x > 1:
        return 2.0 - x, "leading"
    if x < -1:
        return -2.0 - x, "leading"
    if abs(x) == 1:
        return x, "unity"
    return x, "lagging"


def encode(reg: Reg, value) -> list[int]:
    """Value -> the reg.size 16-bit words a meter returns, most significant word first."""
    t = reg.dtype
    if t in ("FLOAT32", "4Q_FP_PF"):
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return list(NA_FLOAT32)
        v = pf_to_register(value) if t == "4Q_FP_PF" else float(value)
        hi, lo = struct.unpack(">HH", struct.pack(">f", v))
        return [hi, lo]
    if t == "INT64":
        return list(struct.unpack(">HHHH", struct.pack(">q", int(value))))
    if t == "INT32U":
        return list(struct.unpack(">HH", struct.pack(">I", int(value))))
    if t == "INT16U":
        return [int(value) & 0xFFFF]
    if t == "UTF8":
        b = str(value).encode("utf-8")[: 2 * reg.size].ljust(2 * reg.size, b"\0")
        return list(struct.unpack(f">{reg.size}H", b))
    raise ValueError(f"no encoder for {t}")


def decode(reg: Reg, words: list[int]):
    """Words -> value; FLOAT32 N/A -> None; 4Q_FP_PF -> the PF value (lagging in Q1)."""
    if len(words) != reg.size:
        raise ValueError(f"{reg.key}: {len(words)} words, wants {reg.size}")
    t = reg.dtype
    if t in ("FLOAT32", "4Q_FP_PF"):
        if tuple(words) == NA_FLOAT32:
            return None
        v = struct.unpack(">f", struct.pack(">HH", *words))[0]
        return pf_from_register(v)[0] if t == "4Q_FP_PF" else v
    if t == "INT64":
        return struct.unpack(">q", struct.pack(">HHHH", *words))[0]
    if t == "INT32U":
        return struct.unpack(">I", struct.pack(">HH", *words))[0]
    if t == "INT16U":
        return words[0]
    if t == "UTF8":
        return struct.pack(f">{reg.size}H", *words).rstrip(b"\0").decode("utf-8", "replace")
    raise ValueError(f"no decoder for {t}")


def decode_block(name: str, words: list[int]) -> dict:
    """A block read (BLOCKS[name]) -> {key: value}."""
    out, i = {}, 0
    for k in BLOCKS[name]:
        r = BY_KEY[k]
        out[k] = decode(r, words[i:i + r.size])
        i += r.size
    return out


def image(values: dict) -> dict[int, int]:
    """{key: value} -> {address: word} for every register in the map (missing keys: N/A or 0)."""
    out: dict[int, int] = {}
    for r in MAP:
        v = values.get(r.key)
        if v is None and r.dtype not in ("FLOAT32", "4Q_FP_PF"):
            v = "" if r.dtype == "UTF8" else 0
        for i, w in enumerate(encode(r, v)):
            out[r.address + i] = w
    return out


def table() -> list[dict]:
    """The map as rows for the dashboard's "Raw registers" view and the docs."""
    return [{"register": r.register, "address": r.address, "key": r.key, "name": r.name, "type": r.dtype,
             "size": r.size, "units": r.units, "v1050_row": r.v1050_row} for r in MAP]

"""Turn a tariff order from params.py into a 96-slot price vector.

One slot is 15 minutes. Prices are Rs per billed unit (kVAh for MSEDCL HT,
kWh for TNERC). Seasonal ToD bands are averaged by `season_split`, so one
modelled day stands for the year.
"""

SLOTS = 96
SLOT_H = 0.25


def slot_hour(i: int) -> float:
    return (i % SLOTS) * SLOT_H


def _band_fraction(bands, h: float, season_split: float) -> float:
    for start, end, summer, winter in bands:
        if start <= h < end:
            return season_split * summer + (1 - season_split) * winter
    raise ValueError(f"no ToD band covers hour {h}")


def _band_adder(adders, h: float) -> float:
    for start, end, rs in adders:
        if start <= h < end:
            return rs
    raise ValueError(f"no ToD adder covers hour {h}")


def price_vector(tariff: dict, energy_charge: float | None = None) -> list[float]:
    """Rs per billed unit for each of the 96 slots.

    Percentage bands (new MSEDCL, TNERC) scale the energy charge only;
    wheeling is flat. Legacy MSEDCL uses fixed Rs/kWh adders.
    """
    ec = tariff["energy_charge_rs_kwh"] if energy_charge is None else energy_charge
    wheel = tariff.get("wheeling_rs_kwh", 0.0)
    duty = 1 + tariff.get("duty_fac_pct", 0.0) / 100
    out = []
    for i in range(SLOTS):
        h = slot_hour(i)
        if "tod_bands" in tariff:
            frac = _band_fraction(tariff["tod_bands"], h, tariff.get("season_split", 0.5))
            out.append((ec * (1 + frac) + wheel) * duty)
        else:
            out.append((ec + _band_adder(tariff["tod_rs_kwh"], h) + wheel) * duty)
    return out


def bills_kvah(tariff: dict) -> bool:
    """MSEDCL HT bills kVAh; TNERC bills kWh with a separate PF penalty."""
    return "TANGEDCO" not in tariff["name"]

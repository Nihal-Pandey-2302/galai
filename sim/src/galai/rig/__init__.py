"""Software-in-the-loop rig (docs/PRODUCT.md 7.5, plan row 5b).

Simulated meter, real protocol and Schneider's published register map; a real
EM6400NG connects by changing the address. No physical meter is involved.

    registers  the EM6400NG registers served and read, cited row by row to
               Schneider's register list; encode/decode
    meter      the virtual meter: integrates energy, serves Modbus TCP (and RTU)
    driver     the row 5 shop simulator stepped live at 60x; faults re-plan at once
    gateway    a separate process that polls the meter over Modbus, writes the
               MeterSeries and prices plan vs metered with the evaluator
    cli        `galai rig` (and `galai rig --check`)
"""

from .meter import LABEL

__all__ = ["LABEL"]

# Galai's outputs as Modbus registers

The rig's gateway reads the meter over Modbus. Started with `--publish-port` (or `galai rig --publish-port 5021`),
it also serves Galai's own outputs as a read-only Modbus TCP device, so a monitoring system that reads a generic
Modbus device can show them next to the meter: the next heat to switch on, the demand alert and the rupees at
risk this month, and the planned kVA.

- Code: `sim/src/galai/rig/outputs.py` (the list below is its `OUTPUTS`; `sim/tests/test_rig_outputs.py` keeps
  this page equal to it and reads every register over Modbus TCP).
- Values come from the rig's own files: `plan.json` (the current plan, priced by the evaluator) and `alert.json`
  (the live demand alert, `planning.md_alert`'s numbers). The clock is the meter's clock as the gateway read it.
- In the demo the meter is simulated and so is the shop: these registers carry the synthetic unit's plan.

## Conventions

The same as the EM6400NG register list the rig serves (`sim/src/galai/rig/registers.py`):

- Function 03, read holding registers. Unit id 1.
- Registers are numbered from 1; the request address is register minus 1.
- INT32U is two registers, big-endian, most significant word first.
- Read only: any write (functions 06 and 16) answers exception 01, illegal function. An address outside the list
  answers exception 02, illegal data address.
- Times are minutes since midnight of the plan's day. 65535 means none.

## Register list

| Register | Address | Name | Type | Scale | Unit | Meaning |
|---|---|---|---|---|---|---|
| 1 | 0 | Register map version | INT16U | 1 | - | 1 for this list |
| 2 | 1 | Plan state | INT16U | 1 | - | 0 no plan yet, 1 a plan is loaded |
| 3 | 2 | Clock of these values | INT16U | 1 | min | minutes since midnight on the meter's clock when the values were last set (0 to 1439) |
| 4 | 3 | Next heat: furnace | INT16U | 1 | - | 1 furnace A, 2 furnace B, and so on; 0 no heat left to switch on today |
| 5 | 4 | Next heat: switch-on time | INT16U | 1 | min | minutes since midnight of the plan's day (may pass 1440 after midnight); 65535 none |
| 6 | 5 | Next heat: number | INT16U | 1 | - | the plan's heat number (H4 reads 4); 0 none |
| 7 | 6 | Demand alert | INT16U | 1 | - | 0 none; 1 alert, waiting avoids it (wait advised); 2 alert, no wait avoids it or waiting breaks a shop-floor rule |
| 8 | 7 | Demand alert: furnace | INT16U | 1 | - | the furnace whose start would lift the demand; 0 none |
| 9 | 8 | Demand alert: start without the extra charge at | INT16U | 1 | min | minutes since midnight of the plan's day; 65535 none |
| 10 | 9 | Rupees at risk this month | INT32U | 1 | Rs | what starting now adds to this month's demand charge, duty included (planning.md_alert rs_month); 0 when there is no alert |
| 12 | 11 | Planned kVA now | INT16U | 1 | kVA | the current plan's load for this quarter hour over the plan's power factor |
| 13 | 12 | Planned peak kVA today | INT16U | 1 | kVA | the current plan's highest quarter-hour kVA |
| 14 | 13 | Re-plans so far | INT16U | 1 | - | how many times the day has been re-planned |

An alert at state 1 stays up until the heat may start; an alert at state 2 (the heat starts at once) shows for
the quarter hour it fired in.

## Adding it to a monitoring system

Galai is a generic Modbus TCP device: any system that lets you enter a register map by hand can read it.
Galai is untested with Power Monitoring Expert; PME's Device Type Editor adds generic Modbus devices
(Schneider Electric FAQ000280753, "Installing New Device Types into Power Monitoring Expert",
https://www.se.com/us/en/faqs/FAQ000280753/, read 25 Dec 2026, and the PME help page it links,
"Creating a Modbus Device Type",
https://product-help.schneider-electric.com/EcoStruxure/Power-Monitoring-Expert-2024/content/4_configuring/engineeringapps/dte/dte_creatingmodbusdevicetype.htm).

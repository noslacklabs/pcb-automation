# Acceptance: three boards the engine had never seen

Phase 5 asks whether the engine is general or only fits the two boards it grew up with. Three boards of different kinds
were designed from a short request each, by an agent that had the skill and the repository and nothing else, on an engine
frozen at one commit. Then every finding was fixed and every board was built again.

**Result: all three passed every gate on the frozen engine, without a change to it, and pass again on version 0.5.0.**
What they found wrong on the way was worth 21 changes to the engine and a rewrite of parts of the skill.

What a pass means: KiCad finds no error, the board is the one that was declared, the fab pack is complete and the board
fits its box. It does not mean that the circuit works. On 2026-12-28 the circuits were compared with the datasheets: two of the
three had a part that was wrong for its job, and both are corrected ([datasheets.md](datasheets.md)). See "What nobody has
checked" below before ordering one.

[gallery.md](gallery.md) shows their schematics, copper, 3D views and enclosures.

## The requests

As given, written before any of the boards existed:

- **motor_driver**: Design a motor driver board. 12 V comes in on a screw terminal, one brushed DC motor of up to 3 A goes
  out on another. An H-bridge drives it in both directions with PWM. Measure the motor current with a low-value shunt and
  an amplifier. A pin header brings the control signals, the current reading and 3.3 V for the logic from a controller
  board. Two layers, assembled by JLCPCB, in a small box with openings for the terminals and the header.
- **sensor_node**: Design a battery-powered sensor node: a temperature and humidity sensor, a small low-power
  microcontroller, one LED and a programming header on the front, a CR2032 holder on the back. The board is not a plain
  rectangle: cut two corners so that it fits a box with screw posts there. Two layers, assembled by PCBWay, in a box with
  a vent over the sensor and room for the battery underneath.
- **rp2040_board**: Design an RP2040 board: USB-C for power and data, a 3.3 V regulator, QSPI flash, a 12 MHz crystal,
  BOOTSEL and reset buttons, one LED, an SWD header, and the GPIOs on two pin headers along the long edges. Four layers
  with a ground plane and a 3.3 V plane, assembled by JLCPCB, in a box with an opening for the USB connector.

## The boards on version 0.5.0

`pcba build boards/<name>/board.py`, KiCad 10.0.3, Copper 1.1.0. Every row: ERC 0 errors and 0 warnings, 0 differences from
the schematic, 0 DRC errors, 0 open connections, hand-laid copper unchanged, no via in a solder pad, 0 overlaps.

| | motor_driver | sensor_node | rp2040_board |
|---|---|---|---|
| Fab, layers | JLCPCB, 2 | PCBWay, 2 | JLCPCB, 4 (ground and 3.3 V planes) |
| Parts, nets | 34, 26 | 15, 11 | 37, 54 |
| Track, vias | 473 mm, 100 | 216 mm, 36 | 971 mm, 121 |
| Hand-laid tracks and vias, locked | 126 | 5 | 252 |
| DRC warnings (silkscreen at a connector on the edge) | 2 | 0 | 2 |
| Placed by the fab | 34 | 14 (the header is only in the BOM, as PCBWay asks) | 34 |
| Solids in the enclosure check | 46 | 20 | 41 |
| Minutes, five boards building at once | 2.0 | 1.8 | 2.5 |

The numbers of sensor_node and rp2040_board are the same as on the frozen engine: the routes did not change. They did not change on
2026-12-28 either, with the parts replaced and on KiCad 10.0.4 under Linux: the new parts have the old footprints and places.
motor_driver's are of 2026-12-29, on KiCad 10.0.4: it got a soft start and a resistor ([datasheets.md](datasheets.md)), and its
input side was laid again. Before: 31 parts, 24 nets, 442 mm and 97 vias.

## How the agents got there

| | sensor_node | motor_driver | rp2040_board |
|---|---|---|---|
| Builds until the last pass | 4 | 6 | 7 |
| Gates that failed on the way | route | layout twice, interference | layout |
| Findings written down | 14 | 12 | 12 |
| Engine changes needed to pass | 0 | 0 | 0 |
| Engine changes made afterwards because of it | 7 | 7 | 7 |

The three worked at the same time on the same frozen commit (`1142243`), so there is no "last board" that profited from
the others' findings, as the plan had it. The plan's target for the last board, no engine change, is met by all three in
the sense that they passed without one. That the skill now saves a fresh session those findings has not been tried.

The agents were subagents with a fresh context, not separately started `claude` processes.

### What the findings changed

| Found by | Finding | Now |
|---|---|---|
| sensor_node | closing a gap laid a front track to a pad on the back, and crossed a footprint's own keep-out | the finish works on both sides and respects every keep-out |
| | stitching put vias where the constraints forbid them | it reads the keep-outs |
| | cut corners were not compared, only the bounding box | the outline's corners are |
| | the schematic lost the declared title | it has it |
| | the report counted unverified parts without naming them | it names them |
| | no way to write a note to the assembler | the `Notes` field, in PCBWay's BOM column |
| | no call for silkscreen text | `board.text` |
| motor_driver | the finish put 11 ground vias on solder pads and did not say so | they keep off pads; one that has no other place is reported |
| | the BOM dropped the manufacturer's number of a part without an LCSC number | it is in the comment column |
| | `RecipeError` did not say what was in the way | it names the pad, track or via, and the place |
| | a missing 3D model surfaced in the last stage | `pcba part` says so, and `check` when the enclosure does not name the part |
| | the report gave counts, not names | names, with the MPN |
| | `pcba parts "screw terminal 5.08"` answered with 5.1 ohm resistors | a result has to contain a word it was asked for |
| | `copper_zone` made a new, unconnected net from a short net name | short names work, unknown ones are refused |
| rp2040_board | a declared plane that is not poured failed after routing, without a reason | the layout stage fails and says what is missing |
| | DRC warnings were counted, never named | named in the report and by `pcba drc` |
| | `pcba parts C2040` found nothing | numbers are looked up |
| | `gnd_fanout` did not look at hand-laid tracks | it does |
| | pad positions had to be read with a script | `pcba part --footprint` prints them |
| | no command to look at a board | `pcba render` |
| | 0.4 mm pitch was listed as unproven | proven by this board |

The other findings were gaps in the skill: planes, fine pitch, amperes, the shunt's sense pair, which way a header and a
screw terminal face, what `consign` means, and that a missing opening overlaps with nothing. The example's own USB opening
was one of those: it let the plug's metal shell through and stopped its moulding at the wall.

One defect came in with these fixes and none of the three boards showed it: the reworked finish crashed when it had to
close several gaps in one round. The ic-tester board did, and a small test board does now.

## One deliberate fault each

`tests/test_acceptance.py` puts it into a copy of the board and builds that.

| Board | Fault | Stopped by |
|---|---|---|
| motor_driver | the 10k resistors carry the part number of a 1k one | schematic gate: the number's value differs |
| rp2040_board | the 3.3 V plane is reserved and not poured | layout gate |
| sensor_node | the corners are not cut; the bounding box is the same | interference gate: the board meets the lid's screw posts |

## What nobody has checked

No board has been ordered, assembled or powered.

- **The circuits were read, not measured.** They agree with the datasheets and their drawings now
  ([datasheets.md](datasheets.md)). Whether the boards work is still open.
- **Part numbers.** The offline table does not have motor_driver's C1, C2, F1, R1, U1 and U2, sensor_node's BT1, U1, U2 and J1,
  and rp2040_board's U3 and Y1. Their numbers come from LCSC's pages, those of sensor_node from the makers. Stock and price were
  not looked up for any part.
- **Heat** on motor_driver. The copper is wide enough for 3 A and 10 degrees more, which the route stage now measures; how warm
  the bridge, Q1 and Q2 get is not known.
- **The crystal circuit** of rp2040_board is Raspberry Pi's own now, and has not been tried on this layout.
- **The 5V pin of rp2040_board** is the USB supply itself. Feeding it while USB is plugged in puts the two supplies against
  each other.
- **Bodies KiCad has no model for** are boxes of typical size: J1, J2, R1, F1 (motor_driver), U2 (sensor_node), J1, SW1,
  SW2 (rp2040_board).
- **Rotations in the placement files**: the fab's preview decides.

# Phase 5 status: the engine for boards it has not seen

Done 2026-12-23, version 0.5.0. The plan is [plan-phase5.md](plan-phase5.md). Three boards of different kinds, designed by
fresh agents from a short request with the skill alone, pass every gate, and so do the example, the skill's template and
the 436-part ic-tester board, all on the same engine. The numbers, the findings and what nobody has checked are in
[acceptance.md](acceptance.md), pictures of the boards in [gallery.md](gallery.md). The full test suite passes (372).

## What is new

| Item | State |
|---|---|
| Both sides of the board | Placement, the finish, silkscreen references and the interference check know the back. Of two parts back to back, each keeps its own 3D body. |
| `fabs` | The board houses as data (`data/fabs.json`): JLCPCB, PCBWay, OSH Park, or a JSON file of your own. The fab gives the default rules, KiCad rules from its published limits (with page and date), the BOM and placement columns, the part number it orders by and the drill files. `--fab` builds the same board for another one. JLCPCB's placement file has Copper's rotation corrections. |
| `scope` | A first stage, `check`, reads the script in seconds: unknown keys and names, parts and nets that do not exist, features the engine does not have, sizes the fab does not make, footprints KiCad does not have. It refuses, or lists what is unproven; [supported-boards.md](supported-boards.md) is the list. |
| Board scripts | Their own table in `local.toml` (`[boards.<name>]`). No board's name is left in the engine, and a test keeps it so. |
| The finish | It closes gaps on both sides, respects every keep-out, and keeps its vias off solder pads. |
| Recipes | An error names the pad, track or via that is in the way. `gnd_fanout` looks at the tracks already laid. |
| The report | It names what a person has to look at: unverified numbers, parts without one, stand-in bodies, KiCad's warnings, turned parts, vias in pads. |
| Look-ups | `pcba parts` finds LCSC numbers and does not answer with parts that share no word with the question. `pcba part --footprint` prints every pad's place. `pcba render` makes a picture of each side. |
| Skill | Planes, fine pitch, amperes, shunts, connector directions, `consign`, what to put into the enclosure model, looking at the result. |
| Boards | `boards/motor_driver`, `boards/sensor_node`, `boards/rp2040_board`. |

## Every board at version 0.5.0

| Board | Parts | Layers | Result | Minutes |
|---|---|---|---|---|
| template | 4 | 2 | pass | 1.5 |
| usb_led (the example) | 18 | 2 | pass; 25 solids, the USB plug is now one | 1.9 |
| sensor_node | 15 | 2 | pass, for PCBWay | 1.8 |
| motor_driver | 31 | 2 | pass | 2.0 |
| rp2040_board | 37 | 4 | pass | 2.5 |
| ic-tester | 436 | 4 | pass; 442 solids | 51.1 |

The first five were built at the same time, beside the ic-tester build, so each takes less on an idle machine.

ic-tester, from nothing with one command: ERC 0 errors and 0 warnings, 0 differences from the schematic, 0 DRC errors, 0 open
connections, 24 silkscreen warnings; 28.0 m of track, 1,566 vias, none in a solder pad; 479 locked items unchanged. Freerouting
ran 36 minutes and left one connection, which Copper's router closed; the first attempt passed.

## Checks shown to fail on a broken input (new in this phase)

| Broken input | Caught by |
|---|---|
| A misspelt key in `ROUTE` or `SETUP`, a net or part that does not exist, a cut-out, a blind via, a size the fab does not make | check, in seconds |
| A footprint KiCad does not have | check, with the nearest name |
| A 10k resistor with a 1k part number | schematic gate |
| A plane that is declared and not poured | layout gate |
| A track of the finish across a footprint's keep-out, or to a pad on the other side | KiCad's DRC in the finish's tests |
| Several open connections in one round | the finish's tests: it used to crash |
| A board without its cut corners, with the same bounding box | fab gate (corners) and interference gate |
| A USB opening the plug's moulding does not fit through | interference gate |

## Decisions taken without you, easy to change

- **The three designs are kept as the agents left them**, with workarounds the engine no longer needs (hand-laid ground at
  the sensor, a locked via beside each ground pad of the motor driver). They are the evidence, and they pass.
- **A part without the fab's number keeps `consign`** and carries its MPN in the BOM. There is no third state for "the fab
  probably stocks it".
- **A via in a solder pad is reported, not refused**, when a net has no other place for one.
- **0.4 mm lead pitch counts as supported** on the strength of one board.

## Not done, or not as hoped

- **No separately started `claude` sessions.** The three boards were designed by subagents with a fresh context.
- **The boards were designed side by side**, not one after the other, so it is not shown that a later board needs fewer
  changes. The skill as it is now has not been given to a fresh session.
- **Nobody has built any of these boards.** The circuits were checked against the datasheets on 2026-12-28, after this phase:
  [datasheets.md](datasheets.md).
- **Heat, impedance and whether the circuit works** stay outside of what the engine checks. Copper width against a declared
  current, and the ratings of parts, are checked since 2026-12-28.
- **The parts table is offline and JLCPCB's.** For another fab most special parts cannot be verified.
- **PCBWay's rotation convention** is not published; the report says to confirm it with them.

## Open, still yours to decide

1. The license: the repository on GitHub is public and has none.
2. Reporting the two Copper bugs upstream (F1, F6).
3. KiCad: stay on 10.0.3 or update. The three acceptance boards also pass every gate on 10.0.4 (Linux, 2026-12-28).
4. Whether the parts check may go online. It would verify the parts the offline table does not have.

# What the engine supports

A board that stays inside this list needs only its own files. The `check` stage reads the board script and applies
the list in seconds, before KiCad starts (`pcba check <board.py>` runs it alone). It has three answers:

- **Supported**: a board that goes through every gate shows it. The board is named here.
- **Unproven**: the engine may do it, but no board has shown it. The build runs, and the report lists it.
- **Refused**: the engine cannot do it. The build stops with the reason.

`two_side`, `quad`, `planes4`, `planes6`, `grounds`, `shaped` and `round` are small boards in `tests/boards/`. motor_driver, sensor_node and rp2040_board are the
acceptance boards in `boards/` ([acceptance.md](acceptance.md)). The test suite builds all of them.

## Supported

| Feature | Limits | Shown by |
|---|---|---|
| Copper layers | 2, 4 or 6 | example, motor_driver, ic-tester, rp2040_board, `planes6` |
| Planes on inner layers | any number of them, one net each, solid over the board | ic-tester (one), rp2040_board (ground and supply) |
| Ground pours on the outer layers | stitched and with stray pieces tied down; a second ground net has its own part of the board and meets the first in a net tie, a resistor or a ferrite bead | example, ic-tester, `grounds` |
| Parts on the front and on the back | through-hole parts count on both sides | sensor_node, `two_side` |
| Symbols of several units | | `quad` (LM324) |
| Schematics over several sheets | nets join by name, as global labels or power symbols | example, ic-tester |
| Outline | one closed line with edges at any angle, corners rounded or not, or a circle | `shaped`, `round`, sensor_node (two cut corners), example |
| Cut-outs | slots, rounded rectangles, circles, polygons; inside the outline, with round corners, as wide as the fab mills | `shaped`, `round` |
| Lead pitch | 0.4 mm and wider | rp2040_board (QFN-56), ic-tester (0.5 mm) |
| Vias | through vias | all |
| Mechanics | mounting holes, parts fixed by the enclosure, keep-outs, all in the enclosure's frame | example, ic-tester |
| Hand-laid copper | locked before routing and proved unchanged after it; USB 2.0 full speed at a 16-pin receptacle, copper areas and wide tracks, the sense pair of a shunt | example, motor_driver, rp2040_board, ic-tester |
| Copper width against current | the paths a script declares in `CURRENTS`; IPC-2221, through pours and vias | motor_driver, rp2040_board |
| Ratings of parts | voltage and power between nets with a declared voltage; ripple, ESR, voltage and power a script asks for | motor_driver, rp2040_board, sensor_node |
| Size | up to 436 parts | ic-tester |
| Fabs | JLCPCB and PCBWay with assembly, OSH Park as bare boards, or a JSON file of your own | sensor_node (PCBWay), `two_side` for all three |

## Unproven

The report lists these; the gates still judge the result.

- Lead pitch under 0.4 mm.
- Ball-grid parts. There is no fan-out recipe for them.
- A second ground net that `ROUTE` gives no area, and a second ground on an inner plane.

## Refused

- Plated slots and plated edges as part of the outline (a part's own plated slots are fine), and tabs or V-cuts between boards.
- Cut-outs with square corners: a milling cutter leaves them round.
- Blind, buried and micro vias.
- One layer, an odd number of layers, or more than 6.
- Sizes below what the chosen fab publishes (`src/pcb_automation/data/fabs.json`, with the page and the date).

## Not checked

The engine does not know that a board needs these, so it cannot refuse them. KiCad's DRC passing says nothing about
them either.

- Controlled impedance, length matching, and pairs faster than USB full speed.
- RF, and antennas other than a module's own.
- Currents and ratings the script does not declare, whether a part gets too hot, and creepage at mains voltage.
- Whether the circuit does what it should. ERC and the netlist comparison check that the schematic is the one that was
  declared, not that the design is right.

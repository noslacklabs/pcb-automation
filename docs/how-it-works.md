# How it works

The design is declared in Python: every part and the net of every pin. From that one declaration come the schematic (written
through [Copper](https://github.com/claynicholson/copper-kicad-mcp) ops) and the expected netlist. KiCad's own netlist export is
then compared with the expected one, pin for pin. The board is laid out from the schematic and from what the enclosure fixes, the
copper that must not be left to a router is laid by code and locked, and a router finishes the rest. KiCad's DRC with schematic
parity judges the result. The fab pack and the board STEP come out in the enclosure's frame, and the STEP goes back into the
enclosure's CAD model for an interference check.

```
design intent (Python) ──► ops ──► Copper apply_ops ──► .kicad_sch
        │                                                   │
        └── expected netlist ──► parity gate ◄── kicad-cli netlist export
                                                            │
mech constraints (from the CAD model) ──► outline, holes, fixed parts ──► placement ──► hand-laid recipes (locked)
                                                                                              │
                          DRC + schematic parity + locked copper unchanged ◄── finish ◄── router (Copper v2 | Freerouting)
                                                            │
                          fab pack + board STEP (enclosure frame) ──► interference gate (build123d model)
```

## The modules

| Module | What it does | State |
|---|---|---|
| `config` | machine paths from environment variables or `local.toml` | working |
| `kicad` | ERC, DRC (with schematic parity) and netlist from `kicad-cli`; `pcba drc`, `pcba render` (a picture of each side) | working |
| `intent` | parts and pin-to-net connections, sheets, repeated blocks; emits ops per sheet and the expected netlist | working |
| `parity` | KiCad's netlist against the expected one, as a library and as `pcba parity` | working |
| `scope` | the `check` stage: what a board script asks for against what the engine supports ([supported-boards.md](supported-boards.md)) | working |
| `fabs` | the board houses as data: JLCPCB, PCBWay, OSH Park or a JSON file of your own; limits as KiCad rules | working |
| `parts` | every assembled part has the number its fab orders by; LCSC numbers checked against a JLCPCB table | working, offline table only |
| `copper` | the one adapter around the pinned Copper release | project creation, `apply_ops`, `sch_tidy`, the parts table, the router |
| `schematic` | write the sheet hierarchy, fill it through Copper, redraw it, then ERC, parity and parts | working |
| `worker` | run a function in KiCad's Python (pcbnew) as a separate process, with a time limit and a log | working |
| `board` | a board under construction: footprints linked to their symbols, frame, rules, placement, packer, zones | working |
| `mech` | outline, holes, fixed parts and keep-outs from a CAD constraints file; drill origin in the CAD frame | working |
| `recipes` | hand-laid copper as code, locked: USB-C crossover, Kelvin pair, ground fan-out, stub vias | working |
| `ratings` | parts against what the circuit asks of them: voltage, power, ripple, ESR | working |
| `layout` | schematic + constraints + a board's layout script → unrouted board, judged by KiCad | working |
| `route` | one interface over Copper's router and Freerouting (or both in turn), the same finish, the same judge | working |
| `ampacity` | the finished copper against the amperes a script declares (IPC-2221), through pours and vias | working |
| `cleanup` | the finish after any router: ground pours and stitching, shorts, gap closing, silkscreen references | working |
| `fab` | gerbers, drill, BOM and placement file as the fab wants them, board STEP, all from the drill origin; the pack's own gate | working |
| `interference` | the board STEP inside the enclosure's build123d model: overlaps, board position, parts without a body | working |
| `pipeline` | `pcba build <board.py>`: the check and the five stages in order, stopping at the first failed gate; `report.md` | working |
| `bench` | `pcba bench`: every routing engine on the same unrouted boards, the same finish and judge | working |
| `library` | `pcba part` (a symbol's pins against a footprint's pads, and where they are), `pcba parts` (the offline JLCPCB table, by words or number), `pcba find` (KiCad's own symbols and footprints, by words) | working |
| `start` | `pcba new`: a board from a template that passes every gate | working |
| `guard` | the rules KiCad judges by, compared with the ones written here; what a script leaves out of the checks, for the report | working |
| `doctor` | `pcba doctor`: what is missing for a build, and how to get it | working |
| `mcp` | `pcba mcp`: the commands for an agent without a shell | working |
| `guide/`, `templates/` | the guide every agent reads (`pcba guide`), and the boards `pcba new` starts from | working |

## The example board

[examples/usb_led/board.py](../examples/usb_led/board.py): USB-C, a 3.3 V LDO, an STM32F042 and three LEDs, on
two sheets; 18 parts, 17 nets; a two-layer board of 33 × 41 mm in a small enclosure. Its declared netlist
is committed as `examples/usb_led/expected_nets.json`, its mechanical constraints as
`examples/usb_led/constraints.json` (written by [enclosure.py](../examples/usb_led/enclosure.py)).

```
./pcba build examples/usb_led/board.py
```

writes the KiCad project to `.scratch/examples/usb_led/`, with
`report.md` and `pipeline.json` beside it (about a minute). First the script is **checked**, in seconds
and without KiCad: unknown keys, nets and parts that do not exist, features the engine does not have, sizes the fab does
not make (`pcba check <board.py>` does only this). Then the stages:

1. **schematic**: the root sheet gets one sheet symbol per declared sheet, and Copper fills each sheet from one
   batch of ops; Copper's `sch_tidy` redraws each sheet, with KiCad's netlist of the whole project exported
   before and after (if anything differs, the sheet is put back and the build fails). Gate: KiCad's ERC, the
   parity check, the part numbers and the ratings of the parts;
2. **layout**: one footprint per schematic part, linked to its symbol; the outline, the screw holes, the
   receptacle, the SWD header and the LEDs where the enclosure puts them (and locked); the rest placed by
   `layout()`; the USB pair laid by hand and locked. Gate: everything placed, no DRC error, no difference
   from the schematic;
3. **route**: Copper's router (`--engine freerouting` for the other one), ground pours on both layers, then
   KiCad's DRC once more. Gate: no error, no open connection, no difference from the schematic, the
   hand-laid copper unchanged, and copper wide enough for the currents the script declares (`CURRENTS`);
4. **fab**: gerbers and drill files (zipped), BOM and placement file in the fab's columns, KiCad's own placement file and the
   board STEP, all from the drill origin, which is the enclosure's corner. Gate: a complete, consistent pack;
5. **interference**: the board STEP inside the enclosure's build123d model (`enclosure.py`: base with standoffs,
   lid with three light pipes and a boss, the USB-C opening). Gate: no overlap, the board where the outline
   says, a body for every part (KiCad 10 has no model for the receptacle, so the model adds its shell).

The command exits non-zero if a gate fails. Generated KiCad files are output and are not committed.

```
./pcba drc .scratch/examples/usb_led/usb_led.kicad_pcb
```

asks KiCad's DRC about any board and lists what fails.

### The fab

`FAB = 'jlcpcb'` in the script (the default), `'pcbway'`, `'oshpark'` or a JSON file next to it; `--fab` overrides it for
one build. The fab gives the design rules a script does not set, and a script may be stricter but not looser. Its published
minimums, each with the page and date it was read ([data/fabs.json](../src/pcb_automation/data/fabs.json)), go into the board as KiCad rules.
It also decides the BOM and placement columns, the part number that is needed (`LCSC` for JLCPCB, `MPN` for PCBWay, none for
OSH Park, which sends bare boards) and the drill files. File formats and JLCPCB's rotation corrections come from
Copper's profiles. The corrections are a community table: look at the fab's placement preview before paying.

How a design is declared:

- A net name means one net in the whole design. A net on one sheet is drawn with local labels, a net on
  several sheets with global labels, a rail (`d.rail('GND', '+3V3')`) with power symbols.
- A repeated circuit is a function, called once per instance: `sheet.block('LED2', led, drive='LED2')`.
  Inside, `b.net('A')` is a net of that instance (`LED2_A`) and `b.ref('R')` the next free reference.
- Every part carries the field its fab orders by (`LCSC`, or `MPN` for PCBWay), or is named in `d.not_assembled(...)` (nobody fits it at the fab: DNP on
  the schematic, so it is left out of the BOM and CPL) or `d.consign(...)` (fitted, but without a number of the fab: the
  BOM names its MPN, and whoever orders picks it by hand or sends it).

How a board is laid out:

- The enclosure's CAD script writes the constraints file (`mech`): the frame (its origin on the KiCad page,
  Y up for a CAD model), the outline, holes, fixed parts with a pad to cross-check, keep-outs. Positions in
  the layout code are in that frame, and the frame's origin becomes the drill origin, so the fab files and
  the board STEP come out in the enclosure's coordinates.
- A part the constraints fix is locked, and the layout code cannot move it.
- The board's own `layout(board)` places the rest (`board.put`, `board.place_near`) and lays the copper that
  must not be left to a router with `recipes`. Hand-laid copper is locked and is only added where it clears
  every other net.

## The ic-tester board

[boards/ic_tester/board.py](../boards/ic_tester/board.py) builds the 436-part ic-tester board with this code,
from an ic-tester checkout named in `local.toml` (`[boards.ic_tester] repo`). Nothing of that design is copied here
and nothing is written to the checkout: its description, enclosure constants, placement and footprints
are read from there.

```
./pcba build boards/ic_tester/board.py
```

runs every stage into `.scratch/boards/ic-tester/` (about an hour; `./pcba build boards/ic_tester/board.py --stage route`
runs one stage on what the earlier ones left). Routing is Freerouting followed by Copper's router on
whatever Freerouting left open. Freerouting's result varies from run to run, so the route stage makes a
second attempt from the unrouted board when connections are still open. The interference stage runs
ic-tester's own enclosure model (`cad/ic_tester_model.py`, loaded from the checkout) around this build's STEP.

## The bench

```
./pcba bench examples/usb_led/board.py boards/ic_tester/board.py
```

routes copies of each board's unrouted board with every engine (`copper`, `freerouting`,
`freerouting+copper`), with the same finish and the same judge, and writes `bench.md`: router and finish time,
connections the router left, DRC errors, open connections and parity differences after the finish, vias,
track length, locked copper before and after, tracks on plane layers. The last results are in
[bench.md](bench.md).

## The parity check on its own

```
./pcba parity .scratch/examples/usb_led/usb_led.kicad_sch --mutation
```

compares KiCad's netlist of any schematic with an `expected_nets.json` (by default the one next to it) and
lists every pin that differs. With `--mutation` it also renames one net label in a temporary copy and
requires the check to fail on that copy, which shows that the check can fail on this schematic.

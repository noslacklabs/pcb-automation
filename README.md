# pcb-automation

Take a PCB from a written design intent to a verified, orderable, mechanically checked board, reproducibly.
An AI agent (Claude Code) does most of the work; **KiCad 10 is the only judge of correctness**.

The design is declared in Python: every part and the net of every pin. From that one declaration come the
schematic (written through [Copper](https://github.com/claynicholson/copper-kicad-mcp) ops) and the expected
netlist. KiCad's own netlist export is then compared with the expected one, pin for pin. The board is laid
out from the schematic and from a constraints file that the enclosure's CAD script writes, the copper that
must not be left to a router is laid by code and locked, and a router finishes the rest. KiCad's DRC with
schematic parity judges the result. The fab pack and the board STEP come out in the enclosure's frame, and
the STEP goes back into the enclosure's CAD model for an interference check.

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

One command runs it all and stops at the first failed gate:

```
.venv/Scripts/python -m pcb_automation build examples/usb_led/board.py
```

## What comes out

Three boards that agents designed from a short request, built with one command each. They pass every gate; none has been
manufactured yet, so these are KiCad's 3D views and not photographs.

| Motor driver | RP2040 board | Sensor node, back |
|---|---|---|
| ![Motor driver](docs/images/motor_driver-3d.png) | ![RP2040 board](docs/images/rp2040_board-3d.png) | ![Sensor node with its coin cell holder](docs/images/sensor_node-3d-back.png) |

The motor driver on its way through the stages: the schematic, the routed copper, and the board in its enclosure with
the wires that have to fit through the openings.

![The motor driver's schematic in KiCad](docs/images/kicad-schematic-editor.png)

| Routed copper | Enclosure check |
|---|---|
| ![Copper of the motor driver](docs/images/motor_driver-copper.png) | ![The motor driver in its opened enclosure](docs/images/motor_driver-enclosure.png) |

All the schematics, boards and enclosures, and KiCad and Freerouting at work: [docs/gallery.md](docs/gallery.md).

## Status

Phase 5 is done (version 0.5.0): one command builds a board from its script through five gates (ERC and parity, DRC
after layout, DRC with parity after routing, the fab pack, the interference check), and a Claude Code skill
(`.claude/skills/pcb-design/`) teaches the flow. Three boards of different kinds, designed by fresh agents from a
short request, pass it: a motor driver, a two-sided sensor node and an RP2040 board
([docs/acceptance.md](docs/acceptance.md)). Their circuits have been compared with the datasheets, which found two wrong
parts, both corrected ([docs/datasheets.md](docs/datasheets.md)). None of them has been manufactured.
[docs/supported-boards.md](docs/supported-boards.md) says what the engine can and cannot do.
See [docs/status-phase5.md](docs/status-phase5.md) and [docs/bench.md](docs/bench.md) (and phases
[4](docs/status-phase4.md), [3](docs/status-phase3.md), [2](docs/status-phase2.md), [1](docs/status-phase1.md)), and
[docs/evaluation.md](docs/evaluation.md) for the phase 0 evaluation of Copper that the plan rests on.

| Module | What it does | State |
|---|---|---|
| `config` | machine paths from environment variables or `local.toml` | working |
| `kicad` | ERC, DRC (with schematic parity) and netlist from `kicad-cli`; `pcba drc`, `pcba render` (a picture of each side) | working |
| `intent` | parts and pin-to-net connections, sheets, repeated blocks; emits ops per sheet and the expected netlist | working |
| `parity` | KiCad's netlist against the expected one, as a library and as `pcba parity` | working |
| `scope` | the `check` stage: what a board script asks for against what the engine supports ([docs/supported-boards.md](docs/supported-boards.md)) | working |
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
| `library` | `pcba part` (a symbol's pins against a footprint's pads, and where they are), `pcba parts` (the offline JLCPCB table, by words or number) | working |
| agent skill | `.claude/skills/pcb-design/`: the flow, the board-script contract, a template board | working |

## Setup

Needs KiCad 10 and [uv](https://docs.astral.sh/uv/). The environment is built on KiCad's own Python, so that
`pcbnew` and Pillow come from KiCad.

1. Copy `local.example.toml` to `local.toml` and set the KiCad folder. `local.toml` is git-ignored; every key
   can also be an environment variable.
2. Create the environment (Windows paths shown; use your KiCad folder):

   ```
   uv venv .venv --python "C:/Program Files/KiCad/10.0/bin/python.exe" --system-site-packages
   uv pip install --python .venv/Scripts/python.exe --no-deps "copper-kicad @ https://github.com/claynicholson/copper-kicad-mcp/releases/download/v1.1.0/copper_kicad-1.1.0-py3-none-any.whl#sha256=669b380e0923d0d5090a2a10b3fd530f93b57cedee29c97c98b230eb1485b79f"
   uv pip install --python .venv/Scripts/python.exe -e ".[dev,cad]"
   ```

3. Check it: `.venv/Scripts/python -m pcb_automation doctor`

The `cad` extra is build123d (with its CAD kernel, about 300 MB) for the interference stage. It can also live
in another environment: set `[cad] python` in `local.toml`.

**Linux** works too: tried on 2026-12-28 in the image `kicad/kicad:10.0.4-full`, whose system Python has `pcbnew`. Make the
environment with `uv venv .venv --python /usr/bin/python3 --system-site-packages`, use `.venv/bin/python` in the commands, and
leave `[kicad] bin` out. In an image where KiCad has never been opened, copy `/usr/share/kicad/template/fp-lib-table` and
`sym-lib-table` to `~/.config/kicad/10.0/` first, or every part gets a warning about its library. All tests passed there except those
that need Freerouting or an ic-tester checkout, which were skipped.

The routing stage can also use Freerouting 1.9 (Java 17 or newer): set `[freerouting] jar` and `java` in
`local.toml`. It is optional; Copper's router is the default engine. On Windows Freerouting is started on a
desktop of its own, because a click into its window stops the router and leaves an incomplete result.

Copper is pinned to release 1.1.0 by hash and is only ever called through `src/pcb_automation/copper.py`.
It runs offline (`COPPER_OFFLINE=1`) and keeps its state in the scratch folder, not in your home folder.

## Tests

```
.venv/Scripts/python -m pytest
```

Four kinds of test:

- plain tests need only Python. CI runs these (`pytest -m "not kicad and not copper and not cad"`).
- `cad` tests need build123d (the `cad` extra).
- `kicad` tests run `kicad-cli` and read KiCad's stock libraries. Skipped when KiCad is not configured.
- `copper` tests build the example and the skill's template through every stage of the pipeline and let KiCad
  (and the CAD kernel) judge each one. Skipped without KiCad or Copper. They take about six minutes; the Freerouting test is skipped when
  Freerouting is not configured.
- `test_ic_tester.py` reads an ic-tester checkout (`[boards.ic_tester] repo`) and is skipped without one. It never
  writes there.

## The example board

[examples/usb_led/board.py](examples/usb_led/board.py): USB-C, a 3.3 V LDO, an STM32F042 and three LEDs, on
two sheets; 18 parts, 17 nets; a two-layer board of 33 × 41 mm in a small enclosure. Its declared netlist
is committed as `examples/usb_led/expected_nets.json`, its mechanical constraints as
`examples/usb_led/constraints.json` (written by [enclosure.py](examples/usb_led/enclosure.py)).

```
.venv/Scripts/python -m pcb_automation build examples/usb_led/board.py
```

(or `python examples/usb_led/board.py`) writes the KiCad project to `.scratch/examples/usb_led/`, with
`report.md` and `pipeline.json` beside it (about a minute and a half). First the script is **checked**, in seconds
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
.venv/Scripts/python -m pcb_automation drc .scratch/examples/usb_led/usb_led.kicad_pcb
```

asks KiCad's DRC about any board and lists what fails.

### The fab

`FAB = 'jlcpcb'` in the script (the default), `'pcbway'`, `'oshpark'` or a JSON file next to it; `--fab` overrides it for
one build. The fab gives the design rules a script does not set, and a script may be stricter but not looser. Its published
minimums, each with the page and date it was read ([data/fabs.json](src/pcb_automation/data/fabs.json)), go into the board as KiCad rules.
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

[boards/ic_tester/board.py](boards/ic_tester/board.py) builds the 436-part ic-tester board with this code,
from an ic-tester checkout named in `local.toml` (`[boards.ic_tester] repo`). Nothing of that design is copied here
and nothing is written to the checkout: its description, enclosure constants, placement and footprints
are read from there.

```
.venv/Scripts/python -m pcb_automation build boards/ic_tester/board.py
```

runs every stage into `.scratch/boards/ic-tester/` (about an hour; `python boards/ic_tester/board.py <stage>`
runs one stage on what the earlier ones left). Routing is Freerouting followed by Copper's router on
whatever Freerouting left open. Freerouting's result varies from run to run, so the route stage makes a
second attempt from the unrouted board when connections are still open. The interference stage runs
ic-tester's own enclosure model (`cad/ic_tester_model.py`, loaded from the checkout) around this build's STEP.

## The bench

```
.venv/Scripts/python -m pcb_automation bench examples/usb_led/board.py boards/ic_tester/board.py
```

routes copies of each board's unrouted board with every engine (`copper`, `freerouting`,
`freerouting+copper`), with the same finish and the same judge, and writes `bench.md`: router and finish time,
connections the router left, DRC errors, open connections and parity differences after the finish, vias,
track length, locked copper before and after, tracks on plane layers. The last results are in
[docs/bench.md](docs/bench.md).

## The agent skill

`.claude/skills/pcb-design/SKILL.md` is a Claude Code skill: a session in this repository that is asked to
design a board follows it from a one-line request to a passing `report.md`. It carries the board-script
contract, the stage gates and what to do when each fails, an API reference, and a template board (a header
powering an LED in a box) that passes every gate. `pcba part` and `pcba parts` are the look-ups it uses for
pin numbers and part numbers.

## The parity check on its own

```
.venv/Scripts/python -m pcb_automation parity .scratch/examples/usb_led/usb_led.kicad_sch --mutation
```

compares KiCad's netlist of any schematic with an `expected_nets.json` (by default the one next to it) and
lists every pin that differs. With `--mutation` it also renames one net label in a temporary copy and
requires the check to fail on that copy, which shows that the check can fail on this schematic.

## Rules of the project

- KiCad 10 decides: ERC, DRC and the netlist are read from `kicad-cli`, not from any other tool's report.
- Every check is shown to fail on a broken input at least once (the mutation tests).
- Scripts are the source of truth. Anything decided in a GUI session is written back into code or data.
- No machine paths, credentials or personal data in committed files.

## Layout

```
src/pcb_automation/   the package
examples/usb_led/     the example board (intent, enclosure model, constraints, expected netlist, layout)
.claude/skills/       the Claude Code skill (pcb-design) and its template board
boards/               the three acceptance boards, and ic_tester/, built from an ic-tester checkout
tests/                pytest
eval/phase0/          the phase 0 experiment scripts (kept as a record; not part of the package)
docs/                 evaluation and status notes
```

## License

Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)), copyright 2026 NoSlack Labs. It covers the code, the example boards
and the docs. KiCad and its libraries, Copper, Freerouting and build123d are not in this repository and keep their own
licences.

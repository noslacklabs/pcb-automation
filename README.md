# pcb-automation

Take a PCB from a written design intent to a verified, orderable, mechanically checked board, reproducibly.
An AI agent (Claude Code) does most of the work; **KiCad 10 is the only judge of correctness**.

The design is declared in Python: every part and the net of every pin. From that one declaration come the
schematic (written through [Copper](https://github.com/claynicholson/copper-kicad-mcp) ops) and the expected
netlist. KiCad's own netlist export is then compared with the expected one, pin for pin. The board is laid
out from the schematic and from a constraints file that the enclosure's CAD script writes, the copper that
must not be left to a router is laid by code and locked, and a router finishes the rest. KiCad's DRC with
schematic parity judges the result.

```
design intent (Python) ──► ops ──► Copper apply_ops ──► .kicad_sch
        │                                                   │
        └── expected netlist ──► parity gate ◄── kicad-cli netlist export
                                                            │
mech constraints (from the CAD model) ──► outline, holes, fixed parts ──► placement ──► hand-laid recipes (locked)
                                                                                              │
                          DRC + schematic parity + locked copper unchanged ◄── finish ◄── router (Copper v2 | Freerouting)
```

## Status

Phase 3 of 4: the example board goes from its declaration to a routed board that KiCad passes; the
ic-tester board is generated from its own description by the same code. See
[docs/status-phase3.md](docs/status-phase3.md) (and [phase 2](docs/status-phase2.md),
[phase 1](docs/status-phase1.md)), and [docs/evaluation.md](docs/evaluation.md) for the phase 0 evaluation of
Copper that the plan rests on.

| Module | What it does | State |
|---|---|---|
| `config` | machine paths from environment variables or `local.toml` | working |
| `kicad` | ERC, DRC (with schematic parity) and netlist from `kicad-cli`; `pcba drc` | working |
| `intent` | parts and pin-to-net connections, sheets, repeated blocks; emits ops per sheet and the expected netlist | working |
| `parity` | KiCad's netlist against the expected one, as a library and as `pcba parity` | working |
| `parts` | every assembled part has an LCSC number; numbers checked against a JLCPCB table | working, offline table only |
| `copper` | the one adapter around the pinned Copper release | project creation, `apply_ops`, `sch_tidy`, the parts table, the router |
| `schematic` | write the sheet hierarchy, fill it through Copper, redraw it, then ERC, parity and parts | working |
| `worker` | run a function in KiCad's Python (pcbnew) as a separate process, with a time limit and a log | working |
| `board` | a board under construction: footprints linked to their symbols, frame, rules, placement, packer, zones | working |
| `mech` | outline, holes, fixed parts and keep-outs from a CAD constraints file; drill origin in the CAD frame | working |
| `recipes` | hand-laid copper as code, locked: USB-C crossover, Kelvin pair, ground fan-out, stub vias | working |
| `layout` | schematic + constraints + a board's layout script → unrouted board, judged by KiCad | working |
| `route` | one interface over Copper's router and Freerouting (or both in turn), the same finish, the same judge | working |
| `cleanup` | the finish after any router: ground pours and stitching, shorts, gap closing, silkscreen references | working |
| `bench`, `pipeline`, agent skill | engine comparison, one build command, `SKILL.md` | phase 4 |

## Setup

Needs KiCad 10 and [uv](https://docs.astral.sh/uv/). The environment is built on KiCad's own Python, so that
`pcbnew` and Pillow come from KiCad.

1. Copy `local.example.toml` to `local.toml` and set the KiCad folder. `local.toml` is git-ignored; every key
   can also be an environment variable.
2. Create the environment (Windows paths shown; use your KiCad folder):

   ```
   uv venv .venv --python "C:/Program Files/KiCad/10.0/bin/python.exe" --system-site-packages
   uv pip install --python .venv/Scripts/python.exe --no-deps "copper-kicad @ https://github.com/claynicholson/copper-kicad-mcp/releases/download/v1.1.0/copper_kicad-1.1.0-py3-none-any.whl#sha256=669b380e0923d0d5090a2a10b3fd530f93b57cedee29c97c98b230eb1485b79f"
   uv pip install --python .venv/Scripts/python.exe -e ".[dev]"
   ```

3. Check it: `.venv/Scripts/python -m pcb_automation doctor`

The routing stage can also use Freerouting 1.9 (Java 17 or newer): set `[freerouting] jar` and `java` in
`local.toml`. It is optional; Copper's router is the default engine. On Windows Freerouting is started on a
desktop of its own, because a click into its window stops the router and leaves an incomplete result.

Copper is pinned to release 1.1.0 by hash and is only ever called through `src/pcb_automation/copper.py`.
It runs offline (`COPPER_OFFLINE=1`) and keeps its state in the scratch folder, not in your home folder.

## Tests

```
.venv/Scripts/python -m pytest
```

Three kinds of test:

- plain tests need only Python. CI runs these (`pytest -m "not kicad and not copper"`).
- `kicad` tests run `kicad-cli` and read KiCad's stock libraries. Skipped when KiCad is not configured.
- `copper` tests build the example through Copper, lay it out, route it, and let KiCad judge every stage.
  Skipped without KiCad or Copper. They take about four minutes; the Freerouting test is skipped when
  Freerouting is not configured.
- `test_ic_tester.py` reads an ic-tester checkout (`[ic_tester] repo`) and is skipped without one. It never
  writes there.

## The example board

[examples/usb_led/board.py](examples/usb_led/board.py): USB-C, a 3.3 V LDO, an STM32F042 and three LEDs, on
two sheets; 18 parts, 17 nets; a two-layer board of 33 × 41 mm in a small enclosure. Its declared netlist
is committed as `examples/usb_led/expected_nets.json`, its mechanical constraints as
`examples/usb_led/constraints.json` (written by [enclosure.py](examples/usb_led/enclosure.py)).

```
.venv/Scripts/python examples/usb_led/board.py
```

writes the KiCad project to `.scratch/examples/usb_led/` and prints a report (about a minute). The steps:

1. the root sheet gets one sheet symbol per declared sheet, and Copper fills each sheet from one batch of ops;
2. Copper's `sch_tidy` redraws each sheet. KiCad's netlist of the whole project is exported before and after;
   if anything differs, the sheet is put back and the build fails;
3. KiCad's ERC, the parity check, and the LCSC check;
4. the board: one footprint per schematic part, linked to its symbol; the outline, the screw holes, the
   receptacle, the SWD header and the LEDs where the enclosure puts them (and locked); the rest placed by
   `layout()`; the USB pair laid by hand and locked. Gate: everything placed, no DRC error, no difference
   from the schematic;
5. routing (Copper's router; `--engine freerouting` for the other one), ground pours on both layers, then
   KiCad's DRC once more. Gate: no error, no open connection, no difference from the schematic, and the
   hand-laid copper unchanged.

The command exits non-zero if a gate fails. Generated KiCad files are output and are not committed.

```
.venv/Scripts/python -m pcb_automation drc .scratch/examples/usb_led/usb_led.kicad_pcb
```

asks KiCad's DRC about any board and lists what fails.

How a design is declared:

- A net name means one net in the whole design. A net on one sheet is drawn with local labels, a net on
  several sheets with global labels, a rail (`d.rail('GND', '+3V3')`) with power symbols.
- A repeated circuit is a function, called once per instance: `sheet.block('LED2', led, drive='LED2')`.
  Inside, `b.net('A')` is a net of that instance (`LED2_A`) and `b.ref('R')` the next free reference.
- Every part carries an `LCSC` field, or is named in `d.not_assembled(...)`.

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
from an ic-tester checkout named in `local.toml` (`[ic_tester] repo`). Nothing of that design is copied here
and nothing is written to the checkout: its description, enclosure constants, placement and footprints
are read from there.

```
.venv/Scripts/python boards/ic_tester/board.py all
```

runs the schematic, layout and routing stages into `.scratch/boards/ic-tester/` (about an hour; see
`python boards/ic_tester/board.py` without arguments for the single stages). Routing is Freerouting
followed by Copper's router on whatever Freerouting left open. Freerouting's result varies from run to
run, and one run in three here ended one connection short; `python boards/ic_tester/board.py route`
routes again from the unrouted board.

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
examples/usb_led/     the example board (intent, enclosure, constraints, expected netlist, layout)
boards/ic_tester/     the ic-tester board, built from an ic-tester checkout
tests/                pytest
eval/phase0/          the phase 0 experiment scripts (kept as a record; not part of the package)
docs/                 evaluation and status notes
```

## License

Not chosen yet.

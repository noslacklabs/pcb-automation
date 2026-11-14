# pcb-automation

Take a PCB from a written design intent to a verified, orderable, mechanically checked board, reproducibly.
An AI agent (Claude Code) does most of the work; **KiCad 10 is the only judge of correctness**.

The design is declared in Python: every part and the net of every pin. From that one declaration come the
schematic (written through [Copper](https://github.com/claynicholson/copper-kicad-mcp) ops) and the expected
netlist. KiCad's own netlist export is then compared with the expected one, pin for pin.

```
design intent (Python) ──► ops ──► Copper apply_ops ──► .kicad_sch
        │                                                   │
        └── expected netlist ──► parity gate ◄── kicad-cli netlist export
```

## Status

Phase 2 of 4: the schematic side works end to end on the example board. See
[docs/status-phase2.md](docs/status-phase2.md) (and [phase 1](docs/status-phase1.md)), and
[docs/evaluation.md](docs/evaluation.md) for the phase 0 evaluation of Copper that the plan rests on.

| Module | What it does | State |
|---|---|---|
| `config` | machine paths from environment variables or `local.toml` | working |
| `kicad` | ERC and netlist from `kicad-cli` | working; DRC comes with the first board (phase 3) |
| `intent` | parts and pin-to-net connections, sheets, repeated blocks; emits ops per sheet and the expected netlist | working |
| `parity` | KiCad's netlist against the expected one, as a library and as `pcba parity` | working |
| `parts` | every assembled part has an LCSC number; numbers checked against a JLCPCB table | working, offline table only |
| `copper` | the one adapter around the pinned Copper release | project creation, `apply_ops`, `sch_tidy`, the parts table |
| `schematic` | write the sheet hierarchy, fill it through Copper, redraw it, then ERC, parity and parts | working |
| `mech` | outline, holes and fixed connectors from a CAD constraints file | phase 3 |
| `recipes` | hand-laid layout blocks, locked before routing | phase 3 |
| `route` | one interface over Freerouting and Copper's router | phase 3 |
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

Copper is pinned to release 1.1.0 by hash and is only ever called through `src/pcb_automation/copper.py`.
It runs offline (`COPPER_OFFLINE=1`) and keeps its state in the scratch folder, not in your home folder.

## Tests

```
.venv/Scripts/python -m pytest
```

Three kinds of test:

- plain tests need only Python. CI runs these (`pytest -m "not kicad and not copper"`).
- `kicad` tests run `kicad-cli` and read KiCad's stock libraries. Skipped when KiCad is not configured.
- `copper` tests build the example through Copper and let KiCad judge it. Skipped without KiCad or Copper.
  They take about two minutes.

## The example board

[examples/usb_led/board.py](examples/usb_led/board.py): USB-C, a 3.3 V LDO, an STM32F042 and three LEDs, on
two sheets; 18 parts, 17 nets. Its declared netlist is committed as `examples/usb_led/expected_nets.json`.

```
.venv/Scripts/python examples/usb_led/board.py
```

writes the KiCad project to `.scratch/examples/usb_led/` and prints a report. The steps:

1. the root sheet gets one sheet symbol per declared sheet, and Copper fills each sheet from one batch of ops;
2. Copper's `sch_tidy` redraws each sheet. KiCad's netlist of the whole project is exported before and after;
   if anything differs, the sheet is put back and the build fails;
3. KiCad's ERC, the parity check, and the LCSC check.

The command exits non-zero if a gate fails. Generated KiCad files are output and are not committed.

How a design is declared:

- A net name means one net in the whole design. A net on one sheet is drawn with local labels, a net on
  several sheets with global labels, a rail (`d.rail('GND', '+3V3')`) with power symbols.
- A repeated circuit is a function, called once per instance: `sheet.block('LED2', led, drive='LED2')`.
  Inside, `b.net('A')` is a net of that instance (`LED2_A`) and `b.ref('R')` the next free reference.
- Every part carries an `LCSC` field, or is named in `d.not_assembled(...)`.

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
examples/usb_led/     the example board (intent and expected netlist)
tests/                pytest
eval/phase0/          the phase 0 experiment scripts (kept as a record; not part of the package)
docs/                 evaluation and status notes
```

## License

Not chosen yet.

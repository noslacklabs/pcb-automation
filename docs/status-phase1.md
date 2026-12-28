# Phase 1 status: repository skeleton

Done 2026-11-14. The repository is an installable package with tests, an example board, a README and a CI
workflow. The example board already goes from its Python declaration to a KiCad schematic that KiCad accepts.

## What is in place

| Item | State |
|---|---|
| `pyproject.toml` | package `pcb-automation` 0.1.0, Python 3.11 or newer, no runtime dependency. Copper 1.1.0 is an optional extra, pinned by URL and SHA-256. |
| `src/pcb_automation/` | `config`, `kicad`, `intent`, `parity`, `copper` (the one adapter), `schematic`, and `pcba doctor`. |
| `examples/usb_led/` | USB-C, AP2112K-3.3, STM32F042F6P6, one LED, SWD header: 14 parts, 13 nets, 13 deliberate no-connects. |
| `tests/` | 47 tests: 34 need only Python, 6 need KiCad, 7 need KiCad and Copper. |
| `.github/workflows/tests.yml` | runs the 34 plain tests on Linux and Windows, Python 3.11 and 3.13. |
| `README.md` | what the project is, setup, tests, the example, the module table. |

## Measured on this machine (KiCad 10.0.3, Copper 1.1.0)

| Check | Result |
|---|---|
| Full suite on KiCad's Python | 47 passed, about 35 s |
| CI selection on a clean Python 3.13, no KiCad, no Copper | 34 passed, 13 deselected |
| Same environment, plain `pytest` | 34 passed, 13 skipped with the reason shown |
| Setup commands from the README, in a fresh environment | Copper installs from the pinned URL; 47 passed |
| Example board: `python examples/usb_led/board.py` | 30 ops, about 19 s; KiCad ERC 0 errors, 0 warnings; netlist 13 nets, 0 differences |

Checks shown to fail on a broken input:

| Broken input | Caught by |
|---|---|
| LED drawn the wrong way round (ERC stays clean) | parity: 2 differing nets, `D1.1` and `D1.2` named |
| PWR_FLAGs left out | KiCad ERC: `power_pin_not_driven` |
| A batch with a pin that does not exist | Copper refuses it (`REF_NOT_FOUND`); the file is byte-identical |
| A misspelt net name (`GDN`) | `intent`, before KiCad runs: net with a single pin |
| A net split over two sheets under one name | parity: reported as `split` |
| A pin name with no pad on the footprint | `kicad` test against KiCad's stock footprints |
| `kicad-cli` 10.0.3 with an empty config folder (F1) | the test expects the crash; it will fail once KiCad is fixed |

## Decisions taken without you, easy to change

- **KiCad 10.0.3 stays, with the shim (evaluation, decision 1).** The shim is in `copper.py` and is harmless on a
  fixed KiCad. One test documents the crash and will tell us when the shim can go.
- **Copper's project folder.** Copper treats `dir` as the project folder only when it ends in the project name.
  The adapter always passes `parent/name`, so a build lands in the same place either way.
- **The schematic stage refuses to delete a folder it did not write** (a marker file decides).
- **A net with a single pin is an error in `intent`.** No exception list yet; add one when a design needs it.
- **Phase 1 reaches a little into phase 2**: the single-sheet path (intent, ops, Copper, ERC, parity) runs end to
  end. It was the only way to have KiCad confirm that the example's symbols, pins and footprints are real.

## Not done

- CI has not run: the repository has no remote yet. The workflow file parses, and its test command was run
  locally on Windows only. Linux is untested.
- No license (the README says so) and no `NOTICE`; no Copper code was copied.
- The example carries no LCSC part numbers.
- No board, so no DRC wrapper yet. `mech`, `recipes`, `route`, `bench`, `pipeline` and the skill do not exist.
- The generated example schematic was judged by KiCad's ERC and netlist only; nobody has looked at how it reads.

## Open from phase 0, still yours to decide

1. KiCad: stay on 10.0.3 or update (see above for the default taken).
2. Which fab pack goes to JLCPCB (needed in phase 4).
3. Reporting the two Copper bugs upstream (F1, F6).
4. Whether `docs/evaluation.md` may quote ic-tester net names in a public repository.
5. The license, and creating and pushing the GitHub repository. (Both done; the license is Apache-2.0, 2026-12-29.)

## Next: phase 2

Hierarchical sheets and repeated blocks in `intent` (we write the root sheet and sheet symbols; Copper fills the
leaf sheets), `sch_tidy` on the generated sheets with the parity check as witness, parts with LCSC numbers, and
a parity command with its mutation test.

# Phase 2 status: intent and parity on the example board

Done 2026-11-14. The example board goes from its Python declaration to a two-sheet KiCad schematic through
Copper's ops, is redrawn by Copper, and is judged by KiCad: ERC, the netlist against the declaration, and the
parts. Nothing was pushed; there is still no remote.

## What is in place

| Item | State |
|---|---|
| `intent` | Sheets (`d.sheet`), repeated blocks (`sheet.block(name, function, ...)`), rails (`d.rail`), parts the assembler does not fit (`d.not_assembled`). One batch of ops per sheet. A net on several sheets becomes a global label, a rail a power symbol, any other net a local label. |
| `schematic` | Writes the hierarchy (the root's sheet symbols and one blank file per sheet), has Copper fill each sheet, runs `sch_tidy` on each sheet with KiCad's netlist as witness, then ERC, parity and the parts check. |
| `parity` | Unchanged comparison. New: a text report that names every differing pin, and a mutation test that renames one label in a temporary copy. |
| `pcba parity <schematic> [expected] [--mutation]` | The parity check as a command; exit code 0, 1 (differs, or the mutation was not caught) or 2 (file missing). |
| `parts` | Every assembled part needs an `LCSC` field. Each number is looked up in Copper's bundled JLCPCB table (1,783 parts, snapshot of 2026-11-09, offline) and compared by value, chip size and MPN. |
| `copper` adapter | Added `tidy` and `lcsc`. Still the only module that imports Copper. |
| Example | Two sheets (Power, MCU), three LEDs from one block, an LCSC number on every assembled part. 18 parts, 17 nets, 11 deliberate no-connects. |
| Tests | 110: 86 need only Python, 6 need KiCad, 18 need KiCad and Copper. |

## Measured on this machine (KiCad 10.0.3, Copper 1.1.0)

| Check | Result |
|---|---|
| Full suite on KiCad's Python | 110 passed, 110 s |
| Same suite on a clean Python 3.13, no KiCad, no Copper | 86 passed, 24 skipped with the reason shown |
| CI selection in that environment | 86 passed, 24 deselected |
| Example: `python examples/usb_led/board.py` | 43 ops in two batches, 6.5 s; redraw 9.4 s and 8.6 s |
| Example: KiCad ERC | 0 errors, 0 warnings |
| Example: parity | 17 nets, 0 differences |
| Example: redraw | both sheets written in style `pro2`; KiCad's netlist identical before and after; Copper's readability score 26.9 to 90.4 (Power) and 25.0 to 79.9 (MCU) |
| Example: parts | 15 numbers verified (14 Basic, 1 Extended), 2 not in the table (U1, U2), 1 part not assembled (J2) |
| `pcba parity ... --mutation` on the built example | 0 differences; one renamed label in a copy: caught, 2 nets differ |

I looked at the three rendered sheets. Both leaf sheets read as drawn schematics: the USB-C input and the LDO
as two titled blocks; the MCU with its decoupling, reset and boot parts wired at the pins, the three LED
chains in line, and the USB pair leaving the sheet as two global labels. Copper reports one text collision
left on the MCU sheet.

Checks shown to fail on a broken input (new in this phase):

| Broken input | Caught by |
|---|---|
| One LED of the block drawn the wrong way round (ERC stays clean) | parity: 2 differing nets, `D2.1` and `D2.2` named |
| The USB D+ net drawn with local labels on both sheets | parity: `USB_DP` reported as split into `/MCU/USB_DP` and `/Power/USB_DP` |
| PWR_FLAGs left out of the hierarchy | KiCad ERC: `power_pin_not_driven` |
| A redraw that renames one label (a stand-in for Copper's tidy) | the witness: KiCad's netlist differs, the sheet files are put back byte for byte |
| One label renamed in a copy of the built example | `pcba parity --mutation` |
| A declared netlist with one pin moved to another net | `pcba parity`: exit code 1, both pins named |
| A 5.1 k resistor carrying the LCSC number of the 10 k one; an LED with another LED's MPN | the parts check against Copper's table |
| A part without an LCSC number that is not declared as not assembled | the parts check |
| A part on the root of a design with sheets, an empty sheet, a sheet or block declared twice | `intent`, before KiCad runs |
| A root sheet in a format other than Copper's blank one | the hierarchy writer refuses it and writes nothing |

## Decisions taken without you, easy to change

- **The example changed.** One LED became three (PA0 to PA2), so that the repeated block is exercised through
  KiCad; the parts moved onto two sheets. The LED is now red (KT-0603R, a Basic part): the emerald-green 0603
  LEDs in the table need about 3 V, which leaves almost no current from a 3.3 V pin through 1 k.
- **The SWD header J2 is declared as not assembled** (hand-soldered when needed), so it has no LCSC number.
- **Sheets are connected by name, not by sheet pins.** Copper cannot add sheet pins, and ic-tester does the
  same. The root sheet therefore shows the sheet symbols with no wires between them.
- **A design is either one sheet or a hierarchy.** Parts on the root of a design that has sheets are refused.
- **Blocks are Python calls, not KiCad sheet instances.** Every instance has its own references and net names.
  Copper's tidy refuses a sheet file that is used by several instances, which is one more reason.
- **A sheet that Copper leaves alone or refuses to redraw does not fail the build**; a redraw that changes the
  netlist does.
- **The parts check compares what can be compared safely**: the value of R, C and L parts, the chip size, and
  the MPN. Other package names are not compared, because the fab's names and KiCad's footprint names differ.
- **A number that is not in the table is reported as unknown, not as an error.** For the example these are
  the two ICs. I looked both up on lcsc.com on 2026-11-14: C51118 is the Diodes AP2112K-3.3TRG1 and C81000 is
  the STM32F042F6P6 in TSSOP-20. That was a one-off web search by me; no code in the repository goes online.
- **Version 0.2.0.**

## Not done, or not as hoped

- **Block hints have no visible effect.** The block instances are passed to `sch_tidy` as block hints. On the
  example the drawing is the same with and without them (same blocks, same score, dry run): Copper keeps the
  three LED chains inside the MCU block. Whether hints help on a sheet with larger blocks (an ic-tester
  channel) is not tried.
- **No live stock or price check.** Copper's live look-up needs the network, and the brief asks for your
  decision first. The offline table holds Basic and Preferred parts and a curated set, so most ICs will be
  "unknown" until then.
- **The table check is only as good as Copper's snapshot** (dated 2026-11-09). A number that changed at JLCPCB
  since would not be noticed.
- **Builds are not byte-identical from run to run.** Copper gives the root sheet a random identifier and
  today's date. The sheet symbols and sheet files do get stable identifiers. The netlist is what is compared.
- **CI still has not run**: no remote. The CI selection was run locally on Windows only; Linux is untested.
- **Windows line endings.** Copper writes the sheet files with CRLF here. KiCad reads them; nothing depends
  on it, but it is untested elsewhere.
- No board yet: no DRC wrapper, no `mech`, `recipes`, `route`, `bench`, `pipeline`, no skill.

## Open, still yours to decide

1. KiCad: stay on 10.0.3 with the shim, or update.
2. Which fab pack goes to JLCPCB (needed in phase 4).
3. Reporting the two Copper bugs upstream (F1, F6).
4. Whether `docs/evaluation.md` may quote ic-tester net names in a public repository.
5. The license, and creating and pushing the GitHub repository. (Both done; the license is Apache-2.0, 2026-12-29.)
6. New: whether the parts check may go online (Copper's live JLCPCB look-up) for stock and for parts outside
   the bundled table.

## Next: phase 3

`mech` (outline, holes and fixed connectors from a constraints file, through a pcbnew worker), `recipes` (the
USB pair first), `route` over Copper's router v2 and Freerouting, and a DRC wrapper, all on the example board.
Then the ic-tester board from its intent: its `build_schematic.py` ported to this `intent` API, read from the
ic-tester checkout by path and not copied here.

# Phase 4 status: pipeline, bench, skill

Done 2026-12-23. One command takes a board from its Python script to a checked fab pack, through five gates, and stops at
the first one that fails. The example board passes in a minute and a half. The ic-tester board (436 parts, four layers)
passes from nothing in 65.6 minutes: 0 DRC errors, 0 open connections, 0 differences from the schematic, 442 solids without
an overlap. A fresh agent with only the skill took one line of text to a passing board. The full test suite passes (245).
Nothing was pushed.

## What is in place

| Item | State |
|---|---|
| `pipeline` | `pcba build <board.py>`: schematic, layout, route, fab, interference, in that order, stopping at the first failed gate. Every stage's full report goes to `<project>/pipeline.json`, one screen to `<project>/report.md`. `--stage` reruns a later stage on what the earlier ones left (their old reports are kept, later ones are dropped). A stage that raises is a failed gate with its reason. The heading says PASS only when every stage has passed; a run of some stages is `PASS so far`, and a failed DRC is listed in KiCad's own words. |
| Board scripts | One contract for every board: `design()`, `CONSTRAINTS`, `layout(board)`, `SETUP`, `ROUTE`, `MODEL`, `OUTPUT`, and optionally `FILES`, `DRU`, `FAB_REFS`, `check_schematic`. A name in capitals may be a function in lower case. The example, the ic-tester board and the skill's template use it. |
| `fab` | Gerbers (every copper, paste, silk and mask layer and the outline, mask subtracted from silk), drill files (plated and unplated apart, with maps), the zip, BOM and CPL in JLCPCB's columns, KiCad's placement file of every part, the board STEP, all plotted from the drill origin (the enclosure corner). Gate: a gerber per layer, the plated drill file, BOM and CPL naming the same parts, the outline where the constraints put it and every placed part inside it (in the drill-origin frame), an LCSC number on every BOM line except consigned parts, the STEP written. |
| `interference` | The board STEP and the placement file loaded with build123d, every body matched to its reference by position; the board's own `MODEL` adds the enclosure. Gate: no overlap above 0.01 mm3 between two items not allowed to meet, the board body where the constraints put the outline, a body for every part (KiCad's model or the model's stand-in), no body without a part. Runs in a CAD Python (`[cad] python`, or the running one with build123d). |
| `bench` | `pcba bench <board.py> ...`: copies of each board's unrouted board routed with each engine, with the board's own ROUTE options and only the engine changed; `freerouting+copper` after `freerouting` imports the same Freerouting session. Writes `bench.json` and `bench.md`. |
| `library` | `pcba part <Lib:Symbol> --footprint <Lib:Footprint>`: the symbol's pin numbers and names from KiCad's stock library (following `extends`), and pins without a pad. `pcba parts "<spec>"`: Copper's bundled JLCPCB table, offline. |
| Skill | `.claude/skills/pcb-design/`: `SKILL.md` (the flow, the gates, what to do when each fails, the rules), `reference.md` (intent, mechanics, layout and recipe API), and `template/` (a header powering an LED in a box: a complete board that passes every gate). |
| Intent | `not_assembled` parts are now DNP on the schematic (KiCad leaves them out of BOM and CPL; the STEP still has them). New: `consign` for parts the assembler fits from parts we send (ic-tester's L1 and U20): no LCSC number needed, still in BOM and CPL. |
| Example | `enclosure.py` is now a build123d model too: base with four standoffs, the USB-C opening and the SWD slot; lid with three light-pipe holes and the boss; three light pipes; a stand-in body for the receptacle, placed from J1's position on the board. |
| Version | 0.4.0 |

## Measured on this machine (KiCad 10.0.3, Copper 1.1.0, Freerouting 1.9.0, build123d 0.13.0)

### The example board: `pcba build examples/usb_led/board.py`

| Stage | Seconds | Result |
|---|---|---|
| schematic | 49 | 18 parts, 17 nets; ERC 0 / 0; parity 0 differences; 15 LCSC numbers verified; both sheets redrawn, netlist unchanged |
| layout | 4 | 22 footprints, all placed; DRC 0 errors, 0 parity differences |
| route | 22 | Copper's router: DRC 0 errors, 0 open, 0 parity differences, 4 warnings; 227 mm of track, 38 vias; 13 locked items unchanged |
| fab | 5 | 14 gerber and drill files; 9 BOM lines, 17 placed parts (J2, the hand-soldered header, is DNP); J1 has no KiCad model |
| interference | 6 | 24 solids, 0 overlaps; the board body at 2.5–35.5 × 2.5–43.5 mm, as the outline; J1 by its stand-in |

84 s in all. CPL positions are in the enclosure frame: J1 at (19.0, 5.7), D1 at (13.0, 40.5), as in
`constraints.json`.

The skill's template board passes the same five gates in 50 s.

### The ic-tester board: `pcba build boards/ic_tester/board.py`

| Stage | Minutes | Result |
|---|---|---|
| schematic | 8.1 | 436 parts, 306 nets; ERC 0 / 0; parity 0 differences; 337 LCSC numbers verified, none missing or mismatched; all 12 sheets redrawn, netlist unchanged; ic-tester's own expected netlist matched |
| layout | 0.6 | 440 footprints, all placed; DRC 0 errors, 0 parity differences |
| route | 55.6 | Freerouting 52.6 min (38.8 routing, 13.4 optimising), which left 2 connections open; Copper's router closed both in 1.2 min; then the finish. DRC 0 errors, 0 open, 0 parity differences, 18 silkscreen warnings; 27.75 m of track, 1,574 vias; 479 locked items unchanged; no track on the ground plane |
| fab | 0.2 | 16 gerber and drill files; 55 BOM lines; 416 placed parts, 2 of them consigned (L1, U20); no part without a 3D model |
| interference | 1.1 | ic-tester's own enclosure model around this build's STEP: 442 solids, 0 overlaps; the board body at 3–193 × 3–123 mm, as the outline |

65.6 min in all, while the bench below ran beside it, so the times are longer than on an idle machine. This was the
second start: the first was ended from outside while Freerouting ran, and was reported as a failed route stage.

### The bench

`pcba bench examples/usb_led/board.py boards/ic_tester/board.py`, 99 minutes; the whole table is in
[bench.md](bench.md). Every engine got the same unrouted board, the same finish and the same judge.

| Board | Engine | Gate | Router min | Open after the router | Open at the end | DRC errors | Vias | Track m |
|---|---|---|---|---|---|---|---|---|
| usb_led | copper | pass | 0.3 | 19 | 0 | 0 | 38 | 0.23 |
| usb_led | freerouting | pass | 0.6 | 0 | 0 | 0 | 34 | 0.33 |
| usb_led | freerouting+copper | pass | (same session) | 0 | 0 | 0 | 34 | 0.33 |
| ic-tester | copper | **fail** | 16.2 | 102 | 99 | 0 | 1,781 | 22.48 |
| ic-tester | freerouting | pass | 55.4 | 1 | 0 | 0 | 1,535 | 28.05 |
| ic-tester | freerouting+copper | pass | (same session) 0.8 | 0 | 0 | 0 | 1,535 | 28.05 |

Locked copper came through unchanged in all six, and no engine put a track on the ground plane. On the small board
Copper's own router is enough and the fastest; on the 436-part board only Freerouting gets there, and the last one or two
connections are closed by Copper's router or by the finish.

### The skill test

A fresh agent got a copy of the repository without the example board, the skill, and one line: a USB-C board
with an STM32F042, a 3.3 V regulator, three LEDs and an SWD header, in an enclosure. It wrote a board script and
an enclosure and reached a passing `report.md` in six builds, one of which failed (at the layout stage). Its board,
rebuilt here separately, passes the five gates: 19 parts, 17 nets, 30 x 26 mm in a 34 x 30 mm enclosure; DRC 0
errors, 0 open, 0 parity differences; 18 placed parts; 25 solids, 0 overlaps; 1.0 min.

The agent was a subagent of the session that wrote this phase: a new context, but not a separately started
`claude` process, because the command line was not signed in on this machine. What it found is fixed:

| Found | Now |
|---|---|
| An open pin whose name has a `/` (`SWO/TDO`) failed the layout's parity check: KiCad writes that net with `{slash}` on the board and with `/` in the netlist | `kicad.board_net` writes the board's spelling |
| The report of that failure was an empty `DRC:` line, because KiCad rates the difference as a warning | the report lists what fails: `DRC parity net_conflict: ...` |
| A schematic-only run was headed PASS | `PASS so far, not finished (layout, ... not run)` |
| The reference's sample regulator had an LCSC number the bundled table does not know, and nothing on what the USB-C crossover returns | both corrected |

## Checks shown to fail on a broken input (new in this phase)

| Broken input | Caught by |
|---|---|
| A board without its drill origin, more than 100 mm from its enclosure | fab gate, and the interference gate on its own: the outline is compared with the constraints |
| A missing or empty gerber, no plated drill file, no STEP | fab gate |
| A part in the BOM without a placement; a BOM line without an LCSC number | fab gate |
| Light pipes 0.3 mm into the LEDs; the receptacle moved into the front wall | interference gate: the overlapping pairs by name |
| A part without a 3D body | interference gate |
| A layout that places nothing | the pipeline stops at layout; route and fab do not run |
| An open pin's net spelled as in the netlist | layout gate: schematic parity, named in the report |
| A stage that raises | a failed gate with the reason |

The first line was a hole until the end of this phase. The fab gate measured the outline from the board's own drill
origin, as KiCad does the placements, so without an origin both moved together and agreed; the interference stage was
given that same outline. A test for it existed and failed the first time the whole suite ran. Both gates now take the
outline from the constraints file.

## Decisions taken without you, easy to change

- **The fab pack is JLCPCB's**: BOM and CPL in its columns, KiCad's rotations without per-package corrections. Check
  them in the fab's viewer before ordering.
- **build123d is an extra** (`cad`), not a dependency; the interference stage can also use another Python (`[cad] python`).
- **A board without a `MODEL` passes**, with the interference stage reported as `not checked`.
- **`consign`** is a declaration of its own, apart from `not_assembled`: consigned parts stay in the BOM and CPL.
- **The parts look-up stays offline** (Copper's bundled JLCPCB table).
- **No MCP server.** The skill, `pcba` and Copper's own server were enough in the skill test.
- **`graphify-out/` is git-ignored**: it is generated from the repository.
- **Version 0.4.0.**

## Not done, or not as hoped

- **Copper's router alone does not finish the ic-tester board**: 99 connections open after its time budget. The board
  needs Freerouting, and so Java and about an hour.
- **Freerouting does not give the same board twice.** Of the ic-tester runs so far it left 1 or 2 connections to the
  second router, and in phase 3 one run of three ended one short. A build can fail at the route gate and pass on
  the next run; it cannot pass with a connection open.
- **The times are from a loaded machine**: the bench ran beside the ic-tester build above and beside test runs. Compare
  the engines with care, and expect less on an idle one.
- **CPL rotations are not checked** against the fab's library, and neither is live stock.
- **Stand-in bodies have typical sizes**, from the footprint and not from the maker's drawing (J1 on the example).
- **The gates do not judge the circuit.** ERC, parity, DRC and the interference check show that the board is what the
  script declares, not that the design works.

## Open, still yours to decide

1. The license: the repository on GitHub is public and has none. (Decided 2026-12-29: Apache-2.0.)
2. Pushing: phases 0 to 2 are on GitHub; phases 3 and 4 are committed here only.
3. Whether the public repository may name ic-tester parts and nets (`docs/evaluation.md`, already public, and
   `boards/ic_tester/board.py`).
4. Which fab pack goes to JLCPCB.
5. Reporting the two Copper bugs upstream (F1, F6).
6. KiCad: stay on 10.0.3 or update.
7. Whether the parts check may go online (Copper's live JLCPCB look-up).

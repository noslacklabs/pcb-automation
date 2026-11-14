# Phase 0 evaluation: Copper 1.1.0 on the ic-tester board

Done 2026-11-14. Copper (`copper-kicad` 1.1.0, tag `v1.1.0`, commit `eef1b29`) was installed in an isolated
environment and run against a scratch copy of the ic-tester Rev A project (ic-tester commit `493c435`: 12 sheets,
436 parts, 306 nets, 4 layers, 190 x 120 mm). KiCad 10.0.3 judged every result: ERC, DRC and the netlist were read
from `kicad-cli` directly, not from Copper's own reports.

Nothing was written to the ic-tester repository. Its files hash the same after the experiments as before, and
`git status` there is clean (see [Reproducing](#reproducing)).

## Recommendation per module

| # | Module | Verdict | Engine | Why, in one line |
|---|---|---|---|---|
| 1 | `intent` | **Go** | our Python API, emitting Copper ops, applied with `apply_ops` | A 45-part channel sheet replayed as 88 ops in 2.3 s with 0 netlist differences; batches are atomic. We must write the sheet hierarchy ourselves: Copper cannot create sub-sheets. |
| 2 | `parity` | **Go, our own code** | `kicad-cli` netlist against the declared netlist | Copper has nothing like it. 30 lines here reproduce ic-tester's result (306 nets, 0 differences) and catch a corrupted net. |
| 3 | `mech` | **Go, our own code** (pcbnew worker) | pcbnew; Copper only for the outline, if at all | Copper has no drill origin: its placement file comes out 20 / -150 mm away from the enclosure frame. Not exercised beyond that (see [limits](#what-this-evaluation-did-not-cover)). |
| 4 | `recipes` | **Go, our own code** (pcbnew worker) | pcbnew | Copper's `pcb_edit` cannot lock a track or draw a copper area. It does respect locked copper: all 479 locked items survived a full rip-up unchanged. |
| 5 | `route` | **Go for the interface. Copper v2 is not yet a replacement for Freerouting on the ic-tester board.** | Freerouting (ported) as the engine for big boards; Copper v2 as second engine | With the ground plane kept solid, v2 closed 815 of 890 connections (91.6 %) in 16 min, 0 DRC errors, locked copper untouched; Freerouting plus clean-up reaches 100 % in about an hour. |
| 6 | `bench` | **Go, our own harness** | `kicad-cli` DRC + pcbnew statistics | Copper's bench scripts are not in the wheel. Its metric definitions are sound and worth following. The statistics script written for this evaluation is the seed. |
| 7 | `pipeline` | **Go** | gates on `kicad-cli`; Copper's `fab_export` for the JLCPCB pack | `fab_export` adds JLC rotation corrections (97 parts here) and a parts-number gate that our export lacks, but ignores the drill origin, so the board STEP and enclosure-frame files stay ours. |
| 8 | Agent layer | **Skill + scripts first. No MCP server of our own.** | Copper's MCP server for interactive work | Copper 1.1.0 does not work with KiCad 10.0.3 on this machine without a workaround (F1), which decides how its server is launched. |

Overall: **go**. The plan in the brief holds, with three changes:

1. The hierarchy (root sheet and sheet symbols) is ours to write; Copper fills the leaf sheets.
2. Freerouting stays the default engine for the ic-tester board in phase 3. Copper's router v2 is the default for
   the small example board and the second engine in the bench.
3. KiCad 10.0.3 needs a decision before phase 1 (F1): keep a small shim, or update KiCad.

## Decisions needed from you

1. **KiCad version (F1).** Keep 10.0.3 with the shim in our launcher, or update to the current 10.0.x? Copper's own
   advisory says 10.0.3 has a zone-fill defect fixed in 10.0.7 (F7); I have not verified that claim.
2. **Fab pack (F8).** Send JLCPCB Copper's pack (rotation-corrected CPL, page coordinates) or ours (enclosure
   frame, no rotation corrections)? Ours share the drill origin between gerbers and CPL. Copper's profile says it
   plots both in absolute coordinates; I did not overlay its gerbers on its CPL.
3. **Upstream.** F1 and F6 look like plain bugs worth reporting to Copper. You asked to be consulted before any
   upstream contact, so nothing was filed.
4. **Names in this document.** It quotes ic-tester net names and reference designators. Say so if the public repo
   should not carry them.

## Findings

| # | Finding | Effect |
|---|---|---|
| F1 | **Copper 1.1.0 cannot detect KiCad 10.0.3 here.** Copper asks `kicad-cli` for its version and help texts with `KICAD_CONFIG_HOME` set to an empty temporary folder. `kicad-cli` 10.0.3 exits with an access violation (0xC0000005) whenever that folder lacks `sym-lib-table` or `fp-lib-table` (reproduced with 5 folder variants; removing either file from a copy of the real config is enough). Every Copper tool then fails with `KICAD_CLI_BROKEN`. | The harness works around it without touching Copper: the temporary folders Copper creates get two empty library tables (`_seed_probe_configs` in `eval/phase0/common.py`). Copper's MCP server needs the same shim, or a KiCad that does not crash. `copper status` shows a tick next to KiCad anyway. |
| F2 | **`sch_tidy` leaves our generated sheets alone unless forced**, and when forced it redraws 3 of the 6 distinct sheets. The other 3 (and so 9 of the 12 sheets) are refused by its identity gate at their multi-unit symbols. The same channel circuit written by Copper's own ops is accepted. | Tidy is usable on sheets that come from Copper ops, which is the phase 2 flow. It never changed the netlist. |
| F3 | **`design_review` is a supplement, not a gate.** It found nothing wrong with the design (16 checks). On broken copies it caught a USB-C CC resistor changed to 51 k but missed the buck-boost feedback resistor changed from 475 k to 300 k. | Keep the design calculations in our own checks. |
| F4 | **Copper writes into the project folder**: `.copper/` (even from read-only tools), `copper-out/`, checkpoints. A write also re-saves the sheet in KiCad 10 format: ic-tester's generator stamps sheets with the KiCad 9 format version (`20250114`). | Ignore those folders in git; expect a one-time format change on generated sheets. |
| F5 | **Router v2 puts signal tracks on the ground plane layer by design** (1.32 m in 33 nets on In1 at the maximum budget, ADC sense lines included). Its "plane rescue" stage opens plane layers to whatever is still unrouted; KiCad's DRC does not flag the result, and naming the signal layers in the plan does not prevent it. The off switch is an environment variable found in the source. It also necks short stretches of power nets to 0.15 mm and leaves dangling track ends (KiCad warnings). | Our adapter must switch plane rescue off for boards with a reserved plane, and the bench must count tracks on plane layers. See experiment 3. |
| F6 | **Moving a pin to another net through ops fails.** `disconnect` leaves a dangling label (KiCad ERC: `label_dangling`), and the following `connect` is refused with `NO_ROOM`, in the same batch or the next. | Regenerate sheets from intent; do not patch them with ops. |
| F7 | Copper's advisory on every board check: "KiCad 10.0.3 can fill zones so that they short through-hole pins or other-net pads (fixed in 10.0.7)". KiCad's DRC on the committed board reports 0 errors after a refill. | Not verified. Part of decision 1. |
| F8 | **JLC rotation corrections.** Copper's placement file rotates 97 parts (the SOT-23 family) by 270° against ours, from its JLC rotation table. ic-tester's CPL has no such corrections. | Likely a real gap in our export; JLCPCB's placement preview is the check. |
| F9 | **API surface.** `apply_ops` is an internal function: its signature already differs from Copper's own architecture document (an extra `sheet` argument). The wheel has no docs and no bench scripts. | Pin the exact version and keep every Copper call behind one adapter module with tests. |
| F10 | **Network.** All experiments ran with `COPPER_OFFLINE=1`. Parts search, part import, stock checks, the update check and Copper's Freerouting download are the features that go online. | The pinned wheel needs nothing from the network; installing it pulled no dependency (Pillow is already in KiCad's Python). |

## Setup

| Item | Value |
|---|---|
| Copper | `copper_kicad-1.1.0-py3-none-any.whl` from the GitHub release `v1.1.0`; SHA-256 `669b380e0923d0d5090a2a10b3fd530f93b57cedee29c97c98b230eb1485b79f`, equal to the release's `SHA256SUMS.txt` |
| Environment | `uv venv --python <KiCad 10 python> --system-site-packages`, then `uv pip install --no-deps --offline <wheel>`. Python 3.11.5, `pcbnew` 10.0.3 and Pillow 12.2.0 come from KiCad. |
| Isolation | `COPPER_HOME` inside the scratch folder, `COPPER_OFFLINE=1`, `COPPER_NO_UPDATE_CHECK=1`, `COPPER_KICAD_CLI` pinned to KiCad 10. No `copper setup` or `copper install` was run, so no AI client was registered and no user setting was changed. |
| Scratch | Each experiment copies the ic-tester KiCad project (without `out/`) into a fresh folder under `.scratch/work/`. |
| Copper size | 31 tools, about 100,000 lines of Python. |

Copper's tools were called in-process through its registry (`registry.call_tool`), which is the code path its MCP
server uses minus the transport and the result compaction. Experiment 4 calls `apply_ops` directly.

## Experiment 0: baseline and the parity check

`eval/phase0/e0_baseline.py`. KiCad on the untouched copy:

| Check | Result | ic-tester README |
|---|---|---|
| ERC, all severities | 0 errors, 0 warnings | 0 |
| DRC with schematic parity | 0 errors, 0 unrouted, 18 silkscreen warnings | same |
| Netlist against `expected_nets.json` | 306 nets, 0 differences | same |
| Board | 440 footprints, 8,631 track segments, 1,543 vias, 21 zones | 440, -, 1,543, - |

Mutation: one label on the control sheet renamed (`MCP_CS5_N`). The parity check reports 2 differing nets and names
the pin (`U15.8`). The check is `parity()` in `eval/phase0/common.py`, written against KiCad's XML netlist with the
same matching rule as ic-tester's `check_schematic.py`.

## Experiment 1: `verify`, `design_review`, `sch_read`

`eval/phase0/e1_review.py`.

| Tool | Time | Result |
|---|---|---|
| `verify(what=['erc','drc'])` | 22.8 s | ERC 0 / 0, DRC 0 errors, 18 warnings, 0 unconnected, 0 parity: identical to KiCad's own counts. Each finding carries a `fix` text. |
| `design_review()` | 4.6 s | 0 errors. 1 warning: 18 parts without an LCSC number (L1, U20 and the 16 test points). 1 note: 24 Extended parts, about USD 72 of loading fees. |
| `sch_read(query='nets')` | 0.7 s | 306 nets, pin for pin identical to KiCad's exported netlist. |
| `sch_read(query='readability')` | about 1 s per sheet | Scores 12.6 to 34.0 out of 100 for the generated sheets; almost no local connection is drawn as a wire (0 % on the channel sheets, 8 % on the power sheet). |

What it found that our checks did not:

- The KiCad 10.0.3 zone-fill advisory (F7).
- A sourcing summary from its offline JLC table: 25 Basic, 2 Preferred, 24 Extended part types. ic-tester's
  `bom_cost.py` counts 25 basic and 26 extended from its catalogue snapshot; the difference is the 2 Preferred
  types, which carry no fee.
- A board "elegance" score (59 out of 100). Its items are heuristics and partly wrong for this design: it calls
  C29 and C30 decoupling capacitors placed 113 mm from U17, while they are the socket's VDUT capacitors, and it
  asks for the socket and the display header to move to the board edge.
- Nothing else. The 16 engineering heuristics (decoupling, USB-C CC, USB ESD, regulator capacitors and set point,
  enable pins, LED resistors, single-pin nets, net names, power path, thermal pad and others) raised no finding.

Does `design_review` fail on a broken design? Two fresh copies, one value changed in each:

| Change | Caught |
|---|---|
| USB-C CC pull-down R1 from 5.1 k to 51 k | yes: `usb_c_cc_wrong_value` |
| Buck-boost feedback resistor R4 from 475 k to 300 k (output would be about 3.5 V on the +5V rail) | **no** |

The three tools changed no design file. They did add `.copper/erc.json`, `drc.json` and `verify.json` to the
project folder (F4).

## Experiment 2: `sch_tidy`, with our parity check as witness

`eval/phase0/e2_tidy.py`, `e2b_tidy_copper_sheet.py`, `e2c_tidy_after_upgrade.py`. For every sheet the witness
compared KiCad's full netlist before and after, ran the parity check against `expected_nets.json`, and ran ERC.

Without `force`, Copper classifies all six sheets as hand-wired and leaves them alone (`style_used: kept`). With
`force=true`:

| Sheet | Result | Time | Netlist identical | Parity differences | ERC | Readability | Paper |
|---|---|---|---|---|---|---|---|
| `channels_01_04` | **refused**: "G0 symbol U25: data other than its position would change" | 21 s | yes (nothing written) | 0 | 0 | 25.4, unchanged | A2 |
| `control` | **refused**, same reason at U15 | 32 s | yes | 0 | 0 | 13.0, unchanged | A2 |
| `sense` | **refused**, same reason at U14 | 6 s | yes | 0 | 0 | 12.6, unchanged | A3 |
| `power` | redrawn, style `pro2` | 20 s | **yes** | **0** | 0 | 28.8 to 62.0 | A2 to A3 |
| `mcu` | redrawn, style `pro2` | 15 s | **yes** | **0** | 0 | 15.3 to 72.6 | A3 to A4 |
| `socket` | redrawn, style `pro2` | 15 s | **yes** | **0** | 0 | 34.0 to 62.0 | A4 |

- The gate did its job in both directions: nothing was written for a refused sheet, and every sheet it wrote has
  the same netlist by KiCad's export and by our parity check.
- The redrawn power sheet reads like a drawn schematic: five titled blocks (USB-C input, buck-boost, LDO, eFuse,
  INA226), supplies up, grounds down, the feedback divider and soft-start network wired at the pins. Copper lists
  what it could not solve: 1 overlap, 3 wires through text, 8 text collisions.
- U25 (74ACT125), U15 (74AHCT125) and U14 (MCP6002) are the multi-unit symbols. Every channel sheet has one, so
  9 of the 12 sheets are refused as generated today.
- **A channel sheet written by Copper's ops is accepted** (`e2b`): the same 45 parts, including the five-unit
  74ACT125, redrawn in 26 s, netlist identical, readability 30.7 to 61.0, A3 to A4. The blocks follow the ICs
  (595, 125, ESD array), not the channels; `sch_tidy` takes block hints for that.
- Re-saving the copy with `kicad-cli sch upgrade --force` first did not help (`e2c`): the sub-sheets kept their
  KiCad 9 stamp and the refusals stayed. Why the generator's multi-unit symbols trip the gate is not found; it
  stops mattering once the sheets come from ops.

## Experiment 3: `pcb_route_guided` (router v2) against the committed board

`eval/phase0/e3_route.py`, `board_stats.py`.

The committed board is fully routed, so the test is a re-route. On a scratch copy `ripup='all'` removes every
unlocked track and via. The 479 locked items stay: the USB pair (24 segments, 2 vias), the Kelvin pair
(4 segments) and the ground fan-out (225 segments, 224 vias). All 21 zones stay too: the In1 ground plane, the
ground pours on F.Cu and B.Cu, the four power-stage copper areas and the rule areas. That leaves **890 connections
in 299 nets**. Run 1 gives the router no plan at all (built-in heuristics, search budget 90). Run 2 changes one
thing: the search budget, raised to its maximum of 600. Run 4 is run 2 with the router's "plane rescue" stage
switched off (`COPPER_V2_PLANES=0`), so that In1 stays a solid ground plane. After the router returns, the harness runs KiCad's DRC with
schematic parity itself and reads the copper statistics with pcbnew.

| | Committed board (Freerouting 1.9 + `route_pcb.py` clean-up) | Run 1: Copper v2, no plan | Run 2: budget 600 | Run 4: budget 600, plane rescue off |
|---|---|---|---|---|
| Wall time | 52 min routing + 7 min optimisation, then clean-up (ic-tester README) | **7.5 min** | 22.6 min | **15.8 min** |
| Connections closed | 890 of 890 | 727 (81.7 %) | 848 (95.3 %) | **815 (91.6 %)** |
| KiCad: unrouted | 0 | **163** (in 137 nets) | **42** (in 31 nets) | **75** (in 64 nets) |
| KiCad: DRC errors | 0 | 0 | 0 | 0 |
| KiCad: warnings | 18 (silkscreen) | 132 (the same 18 + 114 dangling track ends) | 73 (the same 18 + 55 dangling track ends) | 92 (the same 18 + 74 dangling track ends) |
| KiCad: schematic parity items | 0 | 0 | 0 | 0 |
| Track length | 27.79 m | 12.82 m | 28.24 m | 24.63 m |
| Vias | 1,543 (701 ground) | 926 (241 ground) | 1,808 (241 ground) | 1,541 (241 ground) |
| Signal tracks on the In1 ground plane | none | **62 segments, 0.18 m, 17 nets** | **342 segments, 1.32 m, 33 nets** | none |
| Locked copper | - | 479 of 479 items unchanged | 479 of 479 unchanged | 479 of 479 unchanged |

Run 4 is the one to compare with the committed board, because it obeys the same rule (In1 stays solid).

Run 3 (not in the table) repeated run 2 with one line of plan added, `global.layers: [F.Cu, In2.Sig, B.Cu]`
(`eval/phase0/plans/signal-layers.json`), to keep signals off In1. It did not: the result is the same copper as
run 2 to the last segment (7,371 tracks, 1,582 vias and 27,900.5 mm added; the same 342 segments on In1), in
23.2 min. Runs 2 and 3 ran at the same time on a 12-core machine, so their wall times are a little pessimistic.

Reading the numbers:

- **Hand-laid nets stay untouched.** Every locked track and via is still there with the same net, layer,
  coordinates and width. This is the property the `route` interface needs from an engine.
- **No DRC errors, by construction**: Copper removes any of its copper that KiCad rejects and reports the
  connection as open. The open connections are honest: Copper's count and KiCad's agree in every run.
- **Track length and vias are not comparable** while the board is incomplete, and the committed board's 477
  stitching vias were not locked, so the rip-up took them and Copper does not stitch.
- **It routes signals on the ground plane, on purpose.** ic-tester keeps In1 solid under the ADC path and the
  socket. Copper's analysis lists In1 as a plane and leaves it out of the signal layers, but router v2 has a
  "plane rescue" stage that opens plane layers to whatever is still unrouted. Run 2 ends with 1.32 m of signal
  track on In1 in 33 nets, the ADC sense lines (`SNS3`, `SNS6`, `SNS20`, `SNS22`) among them. KiCad's DRC does not
  object, because the plane refills around the tracks. Naming the signal layers in the plan does not stop it
  (run 3); the switch is the environment variable `COPPER_V2_PLANES=0`, found in the source and not in the tool's
  help (run 4). The bench must count tracks on plane layers, since DRC will not.
- **Deterministic.** Runs 2 and 3 resolve to the same plan and gave identical copper in two separate processes,
  as Copper claims.
- **Power nets**: short stretches are necked below the 0.3 mm class width, down to 0.15 mm (in run 1, 22 mm of
  +5V's 1,039 mm and 14 of VBUS_RAW's 20 mm). The 8 mm² power-stage copper area made the router classify all of +5V (140 pads) as a plane
  and connect it in a late "pads the pour does not reach" pass.
- **Why it stops short**: in run 1, 160 of the 164 failed connections ran out of search budget. At the maximum
  budget (run 2) the listed failures are pads "boxed in" by already routed nets around the 74ACT125 and 74HCT595
  pins, and connections that ran out of budget during repair. Copper returns ready plan patches for them (route
  the stuck net first, keep a named net out of a spot); none was applied here.
- **No clean-up needed, but no finish either.** Freerouting needed `route_pcb.py` to remove shorts and copper
  inside the power-stage areas before DRC passed. Copper's result passes DRC as it comes, with 42 connections
  (75 with the plane kept solid) left for a maze router or a second plan.

Verdict for `route`: on this board, with the ground plane kept solid, router v2 closes 91.6 % of the connections
in 16 minutes with no DRC error and no clean-up, against 100 % in about an hour plus clean-up for Freerouting.
Copper's own documentation expects "about 90 to 95 %" on dense boards, and that is what came out. It is a strong
second engine and probably the right first engine for small boards, but it does not yet reproduce the ic-tester
board. Not tried, and the natural phase 3 work: the plan patches it suggests (`global.effort: 2`, net order),
routing in batches with `nets=[...]`, and handing its leftovers to the gap closer ported from `route_pcb.py`.

## Experiment 4: `apply_ops` as a library

`eval/phase0/e4_apply_ops.py`. `copper_kicad.sch.ops.apply_ops(pr, ops)` is called from a script; no MCP server
and no tool registry is involved in those calls.

| Part | What | Result |
|---|---|---|
| A | A 6-part intent (header, LDO, two capacitors, resistor, LED) declared in Python as parts and pin-to-net connections; one declaration emits the ops and the expected netlist | 13 ops, 0.5 s. KiCad ERC 0 / 0. Parity: 4 nets, 0 differences. |
| A | Atomicity: a batch with a valid `place` followed by a pin that does not exist | Refused (`REF_NOT_FOUND`); the file is byte-identical. |
| A | Mutation: R1.2 taken off its net | Parity reports the net as differing; KiCad ERC reports 3 errors. The check fails on a broken schematic. |
| A | Moving a pin to another net (`disconnect` + `connect`) | **Fails** with `NO_ROOM`, in one batch and in two (F6). |
| B | Scale: the 45 parts, 128 connected pins, 40 nets and 4 no-connects of "Channels 1-4", taken from KiCad's netlist of the copy and replayed into an empty project | 88 ops, **2.3 s**. Parity: 40 nets, **0 differences**. The five-unit 74ACT125 is placed and connected correctly. ERC shows 4 undriven power pins and 13 single-pin labels, as expected for one sheet cut out of its design. |
| C | An edit on one of our generated sheets: a test point added to net `SNS1` on the sense sheet | 1.3 s. ERC 0 / 0. Parity reports exactly the declared change (`TP99.1` extra on `SNS1`) and nothing else. |
| D | Hierarchy: ops addressed to a sub-sheet that does not exist yet | Refused: "Copper cannot create new hierarchical sheets yet: use global labels, or add the sheet in KiCad". |

Consequences for `intent`:

- Copper works as a library. One call edits one sheet, so the emitter produces one batch per sheet.
- We write the root sheet with its sheet symbols and empty sub-sheet files (a port of that part of `schgen.py`).
  Part C shows ops work on sheets inside an existing hierarchy. Nets between sheets stay global labels, as in
  ic-tester today; Copper cannot add sheet pins.
- At 2.3 s for 45 parts, the whole 436-part design is on the order of half a minute of `apply_ops`, measured on
  one sheet only.
- Parts were placed by `lib_id` from KiCad's stock libraries, offline. Placing by LCSC number or by a spec such as
  "10k 0603" goes through Copper's parts providers and was not tried.

## Extra: `fab_export`

`eval/phase0/e5_fab.py`, offline (`check_stock=false`).

- The first call refuses the export: 18 assembled parts have no LCSC number. With `waive=['parts']` it writes
  13 gerber and drill files, a zip, a BOM and a CPL in JLCPCB's format in 41 s, after its own ERC and DRC.
- All 416 placed parts are in both CPL files. Copper's positions are KiCad page coordinates: 20.00 mm in X and
  -150.00 mm in Y from ic-tester's file for all but 4 parts, which is the enclosure origin on the page. The drill
  origin is not used. The 4 others differ by more; Copper's JLCPCB profile reports the centre of the pads, not the
  footprint anchor, which I take to be the reason (not checked part by part).
- 97 parts differ by 270° in rotation (F8).
- No board STEP, and no render in the pack.

## What this evaluation did not cover

- `mech` and `recipes` were not built or tried. The verdicts rest on reading Copper's tool descriptions and source
  (`pcb_setup` takes a polygon or a STEP / DXF outline; `pcb_place` moves and locks footprints; `pcb_edit` adds
  tracks and vias but has no lock flag and no zone op) and on the measured drill-origin offset.
- Freerouting was not re-run. Its numbers are the ones recorded in ic-tester's README for the committed board.
- Copper's parts providers, part import, stock check, `board_build`, placement and pour tools were not exercised.
- Copper's MCP server was not started. The result compaction it applies on the wire was therefore not measured.
- One machine, one KiCad version, one board. The crash in F1 was not tried on another KiCad release.

## Reproducing

Create `local.toml` from `local.example.toml`, build the environment as in [Setup](#setup), then run with that
environment's Python from the repo root:

| Script | Runs |
|---|---|
| `eval/phase0/e0_baseline.py` | KiCad baseline and the parity mutation test |
| `eval/phase0/e1_review.py` | `verify`, `design_review`, `sch_read`, and `design_review` on two broken copies |
| `eval/phase0/e2_tidy.py`, `e2b_tidy_copper_sheet.py`, `e2c_tidy_after_upgrade.py` | `sch_tidy` (run `e4_apply_ops.py b` before `e2b`) |
| `eval/phase0/e3_route.py plan`, `e3_route.py route <name> [budget_s] [limit_s] [plan.json]` | router analysis and routing runs; run `route` in the background with a log file. Run 1: `route default`. Run 2: `route budget600 600`. Run 3: the same with `eval/phase0/plans/signal-layers.json`. Run 4: run 2 with `COPPER_V2_PLANES=0` in the environment. |
| `eval/phase0/render_board.py <work folder>` | a picture of a routed scratch board |
| `eval/phase0/e4_apply_ops.py [a b c d]` | `apply_ops` as a library |
| `eval/phase0/e5_fab.py` | `fab_export` |
| `eval/phase0/board_stats.py <board>` | copper statistics and locked items of any board |
| `eval/phase0/tool_catalog.py [tool ...]` | Copper's tool list and help texts for this version |

Results are written as JSON to `.scratch/results/` (git-ignored). The ic-tester checkout was verified untouched by
hashing its 21 project files before the first experiment and after the last, and with `git status`.

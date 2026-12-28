# Phase 5 plan: one engine for any supported board

Planned 2026-12-23. Not started; it begins after the phase 4 commit.

## Goal

A new board needs only its own files: the board script, the enclosure and its constraints. It must not need
a change under `src/`. What the engine supports is written down, anything it cannot do is refused in the first
seconds, and the fab is a choice and not an assumption.

Three parts are missing for that: a profile that holds what the fab can do, a written scope, and proof on boards other
than the reference.

## Where the engine stands

Measured on 2026-12-23 with small probe boards kept outside the repository, on unchanged phase 4 code:

| Probe | Result |
|---|---|
| Parts on both sides, two layers | passes all five gates |
| A multi-unit symbol (LM324, four amplifiers and a supply unit) | passes all five gates |
| Four layers with two planes (GND on In1, +5V on In2) | passes all five gates, no track on a plane |
| The two-sided board with PCBWay's and with OSH Park's design rules | passes all five gates with both |
| The example board with PCBWay's rules | stops at layout: its own hand-laid via (0.45 / 0.2 mm) is below that fab's 0.6 / 0.3 mm. The gate is right; the via size is written into the board script |
| A part directly under another part | **wrong pass**: six parts, five 3D bodies, and the interference gate says nothing |
| `place_near` on a part put on the back | **wrong**: it moves the part to the front without a word |
| Cut-outs or arcs in the outline | refused, but only as `unknown keys` |

Known from reading the code:

- **JLCPCB is built in.** BOM and CPL columns (`fab.py`), the `LCSC` field and its gate (`parts.py`, called by `schematic.py`), the
  silkscreen text size (`board.py`, `cleanup.py`), via sizes (`cleanup.VIAS`, the defaults in `recipes.py`).
- **Silkscreen text is 0.8 mm high.** JLCPCB publishes a 1.0 mm minimum: 17 texts on the example and 166 on ic-tester are
  under it.
- **Hole spacing is not gated.** KiCad reports a `hole_to_hole` violation as a warning, and the gates count errors.
- **CPL rotations are KiCad's.** Copper's JLCPCB table turns 97 ic-tester parts by 270 degrees (finding F8).
- **A typing error in `ROUTE` shows up only when routing starts**, about eight minutes into an ic-tester build.
- **The engine knows one board by name**: the `[ic_tester] repo` setting in `config.py`.

## Work

### 1. Close the two holes the probes found

- Interference: match a 3D body to its part by position *and side* (the STEP has both), and require one body for
  every part of the placement file unless it is listed as having no model.
- Placement: `place_near(..., side='back')`, keeping a part's side when none is given; the packer tracks each side
  on its own, and a through-hole part blocks both. A fixed part's side is checked like its position.

Done when the probe boards are tests, and each hole has a test that failed before the fix.

### 2. Fab profiles

- A board script names its fab: `FAB = 'jlcpcb'`, `'pcbway'`, `'oshpark'`, or a JSON file next to the script. `pcba build
  --fab` overrides it. The default stays JLCPCB.
- Numbers come from the fabs' own pages (`src/pcb_automation/data/fabs.json`, each with its page and date); file formats and
  rotation corrections from Copper's profiles, read through the `copper.py` adapter. No new dependency, no copied files.
- A profile supplies: design rules, via sizes, silkscreen minimums, BOM and CPL columns, the part-number field and
  its gate (LCSC for JLCPCB, manufacturer and MPN for PCBWay), rotation corrections, and whether the fab assembles.
- A board may be stricter than its fab. Looser rules stop the build. Sizes the fab charges extra for are named in the report.
- Our own export stays, because Copper's ignores the drill origin. Only its fixed values move into the profile.
- `pos.csv` keeps KiCad's rotations, which the interference stage needs. Corrections go into the CPL only.

**The numbers, checked against the fabs' own pages on 2026-12-23** (JLCPCB `capabilities/pcb-capabilities`, PCBWay
`capabilities.html`, OSH Park `services/two-layer` and `four-layer`). Copper's profiles differ from them in places:

| Limit (mm) | Copper's profile | Published |
|---|---|---|
| JLCPCB, 0.2 mm via hole | "may cost extra" at 0.45 / 0.2 | costs extra only when the via is under 0.45 wide, so 0.45 / 0.2 does not |
| JLCPCB, hole to hole | 0.5 for everything | vias 0.2, pad holes 0.45 |
| JLCPCB, pad hole to track | 0.2 | 0.28 (0.35 recommended) |
| JLCPCB, ring of a plated pad | 0.15 | two layers 0.18, multilayer 0.15 |
| JLCPCB, silkscreen text height | 0.8 | 1.0 |
| PCBWay, hole to hole | 0.41 for everything | vias 0.28 (11 mil), component holes 0.41 (16 mil) |
| PCBWay, holes under 0.2 | not said | cost extra |
| OSH Park, hole to hole | 0.4 | no minimum; 0.127 recommended |

KiCad's DRC with JLCPCB's published numbers as custom rules finds nothing on the example or on ic-tester except the text
height. The same five rules set absurdly high all fire, so the check works.

So a small data file of ours, with the source and date of every number, goes on top of Copper's profile. Via and pad hole
spacing become separate rules, written into the board's custom rules, and count as errors.

Done when:

- the JLCPCB pack of the example is byte for byte what phase 4 writes, before the rotation corrections go in as a
  change of their own;
- one board passes with JLCPCB and PCBWay, and as a bare board with OSH Park (no BOM or CPL);
- these fail with the reason: an unknown fab, a via below the fab's minimum, a PCBWay part without an MPN.

### 3. A written scope, checked first

`docs/supported-boards.md` sorts every feature into three groups, and a new first stage, `check`, applies them in seconds
(`pcba check <board.py>` runs it alone):

| Group | Meaning | At the start |
|---|---|---|
| Supported | an acceptance board covers it | 2 or 4 layers, parts on both sides, planes, multi-unit symbols, straight-edged outlines |
| Unproven | the engine may do it, no board has shown it | the build runs and the report lists it: more than 4 layers, a second ground net, BGA |
| Refused | the engine cannot do it | the build stops with the reason: cut-outs and arcs in the outline, blind or buried vias |

The stage also checks the script itself: unknown names, and unknown keys in `SETUP` and `ROUTE`.

Done when every refused feature and every kind of typing error has a test, and `ROUTE = {'pases': 30}` fails in seconds.

### 4. No board names in the engine

`[ic_tester] repo` becomes a general table for board scripts that read another checkout (`[boards.<name>]`), with the
old key still read. A test fails if anything under `src/` uses a board's name outside a comment or docstring.

### 5. Prove it on three different boards

| Board | What it tries that the others do not |
|---|---|
| **Motor driver**: 12 V in, H-bridge, screw terminals, two layers | wide copper areas, high-current net classes, a Kelvin shunt, through-hole and SMD parts together |
| **Two-sided sensor node**: coin cell on the back, non-rectangular outline, built for PCBWay | back-side placement, the enclosure on both sides, the second fab |
| **RP2040 board**: QFN-56 at 0.4 mm pitch, flash, USB-C, four layers with a 3.3 V plane | fine pitch, two planes, dense decoupling |

Each is designed by a fresh Claude Code session from a short request, using only the skill. Rules:

- The engine is frozen at a commit. A board's commit touches nothing under `src/`.
- If a board needs an engine change, that is a finding. It gets its own commit and a test, and then **every** acceptance
  board is built again.
- Each board also gets one deliberate fault that its gates must catch.

Done when all three, the example, the template and ic-tester pass at the same commit. `docs/acceptance.md` records the
numbers and how many engine changes each board needed. The target for the last board is none.

## Order

1 → 2 → 3 and 4 → 5. Items 1 to 4 each end with the full test suite passing and a commit. ic-tester is rebuilt
once, at the end; its routing takes about 50 minutes. The phase ends as version 0.5.0 with a status note.

## Not in this phase

- Automatic placement, a router of our own, a GUI.
- High-speed work: controlled impedance, length matching, DDR. RF.
- Other CAD tools, and KiCad versions other than 10.
- A clean install on another machine, KiCad tests in CI, Linux with Freerouting, and a public release. That is a natural
  phase 6. (It needed the license first: Apache-2.0 since 2026-12-29.)

## Decided (2026-12-23)

| Question | Decision |
|---|---|
| Second fab | PCBWay. It assembles boards, so its BOM and part-number rules really differ. OSH Park covers bare boards. |
| Rotation corrections in the JLCPCB CPL | Yes, from Copper's table. JLCPCB's preview still has to be checked before ordering. |
| Acceptance boards | The motor driver, the two-sided sensor node and the RP2040 board above. |

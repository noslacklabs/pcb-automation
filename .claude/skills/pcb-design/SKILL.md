---
name: pcb-design
description: Design a PCB in this repository, from a one-line request to a board KiCad passes, with gerbers, BOM, CPL and a board STEP checked against its enclosure. Use when asked to design, build, change or check a board here ("a USB-C board with an STM32 and LEDs", "add a part", "why does the build fail"), or to run `pcba build` / `pcba bench`.
---

# Designing a board with pcb-automation

A board here is a Python script, never a hand-edited KiCad file. The script declares every part and the
net of every pin, the enclosure gives the board its outline and fixed parts, and one command builds and
judges everything. **KiCad 10 decides what is correct, not you.** A board is done when
the heading of `report.md` is `PASS`, and not before (`PASS so far` means that stages are still to run). Report its numbers, not your own estimate.

## The command

```
.venv/Scripts/python -m pcb_automation build boards/<name>/board.py
```

(`.venv/bin/python` on Linux.) Stages, each with a gate, stopping at the first that fails:

| Stage | What it does | Gate |
|---|---|---|
| check | reads the script, in seconds (`pcba check <board.py>` runs it alone) | no unknown key, net or part; nothing the engine cannot do (`docs/supported-boards.md`); nothing the fab cannot make |
| schematic | intent → Copper ops → `.kicad_sch`, redrawn by Copper | KiCad ERC 0 errors; KiCad's netlist equals the declared one pin for pin; every fitted part has the number its fab orders by, and LCSC numbers match the table; no part is asked for more than its rating |
| layout | footprints from the schematic, outline/holes/fixed parts from `constraints.json`, your `layout(board)` | every part placed; DRC 0 errors; no difference from the schematic |
| route | Copper's router (or Freerouting), ground pours, finish | DRC 0 errors, 0 open connections, 0 parity differences; locked copper unchanged; no track on a plane; copper wide enough for `CURRENTS` |
| fab | gerbers, drill, BOM, placement file as the fab wants them, board STEP, in the enclosure frame | the pack is complete and consistent |
| interference | the board STEP inside the enclosure's build123d model | no overlap; the board where the outline says; every part has a 3D body |

The report: `<scratch>/<OUTPUT>/<design name>/report.md` (one screen) and `pipeline.json` (everything).
The command prints the path. To rerun from a stage: `--stage layout --stage route --stage fab --stage interference`
(each later stage starts from what the earlier ones left). `--engine freerouting` changes the router.

First run `.venv/Scripts/python -m pcb_automation doctor`: it must find KiCad 10, Copper 1.1.0, KiCad's
Python and a CAD Python. If something is missing, say so and stop; do not work around it.

## From a request to a passing board

1. **Restate the design** in a few lines: blocks (power input, regulator, MCU, indicators, connectors),
   supply nets, which parts the enclosure fixes, what is soldered by hand, and the fab (`FAB`: `jlcpcb` unless the user
   names `pcbway` or `oshpark`). Read `docs/supported-boards.md`: if the request needs something it refuses or does not
   check (impedance, heat), say so before designing. Pick a short name
   (lower case, underscores). Ask only about what you cannot choose sensibly yourself; say what you chose.
2. **Copy the template**: `.claude/skills/pcb-design/template/` → `boards/<name>/` (`board.py`,
   `enclosure.py`). Change `Design('<name>')` and the title.
3. **Declare every part** in `design()` (see [reference.md](reference.md), "Intent"). For each part:
   - Read the maker's datasheet, and the reference design where there is one, before you use a circuit you remember. Pins, values
     and part numbers can all agree and the part can still be wrong: two of the three boards here had one
     (`docs/datasheets.md`). Look at what the part has to stand, not only at its value: ripple in a bulk capacitor behind a PWM,
     the ESR a crystal oscillator allows, voltage, power. Declare it with `d.volts` and `d.need`; note the document and its
     revision. If you cannot open a datasheet, say so to the user.
   - `pcba part <Lib:Symbol> --footprint <Lib:Footprint>` prints the symbol's pin numbers and names from
     KiCad's own library and checks that every pin has a pad. Name pins by these numbers. A datasheet's
     pin-out is not enough: KiCad's symbol may number differently.
   - Every pin gets a net name or `None` (deliberately open). A net with one pin is refused: it is
     almost always a typo.
   - `pcba parts "10k 0603"` searches the fab's parts table (offline), also by number (`pcba parts C25804`). Use the LCSC
     number it shows. The table does not name the maker, and another maker's copy can carry the original's part number with
     lower limits: read the ratings in the description. If the part is not in the table, do not invent a number: use one you can name a source for, or
     give the part its `MPN` and declare it `d.consign(ref)`: it has no number of the fab, the BOM names the MPN
     instead, and whoever orders picks it on the fab's page or sends it. The report lists these; tell the user.
     `d.not_assembled(ref)` is for parts nobody fits at the fab (holes, test pads, a header soldered by hand).
   - Supplies: `d.rail(...)` for nets drawn as power symbols; `d.power_flag(...)` on nets fed from a connector.
   - A repeated circuit is a function called once per instance: `sheet.block('LED2', led, drive='LED2')`.
   - PCBWay orders by manufacturer part number: give every fitted part `MPN` (and `Manufacturer` when you know it). The
     table's MPN is in the `pcba parts` output. The table is JLCPCB's, so a part it does not have cannot be checked offline:
     the report names it, and the user has to confirm it. PCBWay wants through-hole parts in the BOM only, not in the
     placement file; the report names those too.
   - `pcba part ... --footprint` also says when KiCad has no 3D model: that part needs a stand-in body in `model()`.
     It prints where every pad is, which you need for copper laid by hand.
4. **Run the schematic stage alone** until it passes:
   `... build boards/<name>/board.py --stage schematic`. Fix the script, never the generated files.
5. **The enclosure** (`enclosure.py`): set the board size, the holes, and fix the parts that sit in an
   opening, under a light pipe or against a wall (`fixed`, with a `check` pad so a wrong rotation is caught).
   Run `python boards/<name>/enclosure.py` to rewrite `constraints.json`. The frame is Y up: in it a
   vertical pin header at rotation 0 runs *down* from pin 1; at 90 it runs right, at 180 up, at 270 left.
   In `model()`, put in everything that must come in from outside: the plug with its moulding, the wires, the
   screwdriver, the jumper housings. The gate only sees overlaps, so an opening that is missing passes otherwise.
6. **The layout** (`layout(board)`): place what the enclosure does not fix, near the pins each part serves
   (decoupling capacitors at their supply pins, pull-ups at their pins). Lay what must not be left to a
   router (a USB pair, amperes, a crystal) with `recipes`, then name those nets in `board.hand_laid`. Label what a
   person has to connect: header pins, polarity, voltage (`board.text`). See reference.md, "Layout".
7. **Build everything.** Read `report.md`. Fix the first failed gate (table below) and rerun from that stage. Then
   look at the board: `pcba render <project>/<name>.kicad_pcb` writes a picture of each side. Labels over pads, a
   connector facing inwards or a part in the wrong place pass every gate and show there.
8. **Finish** by quoting `report.md` to the user: every stage's gate and numbers, where the fab pack is, and
   what was not verified. The report names it: parts without a number or with one that is not in the table, stand-in
   bodies of typical size, KiCad's warnings, what is unproven, and the parts turned in the placement file (by a
   community table: the fab's preview decides).

## When a gate fails

| Report says | Usual cause | Fix in the script |
|---|---|---|
| check: `unknown key`, `did you mean` | a typing error in SETUP, ROUTE or CONSTRAINTS | correct the key |
| check: `... makes 0.15 mm or more` | a size below the fab's minimum | use a larger one; do not change the fab's numbers |
| ERC `power_pin_not_driven` | a supply fed from a connector | `d.power_flag('VBUS', 'GND')` |
| ERC `pin_not_connected` | a pin you meant to leave open | give it `None` |
| parity differences | a pin number that is not the symbol's, two names for one net | `pcba part` again; one net name per net |
| `nets with a single pin` | a misspelt net name | correct the name |
| part number missing / mismatch | no number, or the number is another value or size | `pcba parts`; with no number to be had, its `MPN` and `consign` (step 3) |
| check: `no 3D model for ..., and enclosure.py does not name` (a note) | the interference stage will fail on it | a stand-in body in `model()` (reference.md) |
| schematic: `the part is rated ...` | a part below what `d.volts` or `d.need` asks for | another part; correct the need only if it was wrong |
| route: `the copper carries ... A` | a path in `CURRENTS` has a narrow place or too few vias | wider hand-laid copper, a `copper_zone`, more vias where it changes layer |
| DRC naming a rule `JLCPCB: ...` (or the other fab) | two holes, a hole and copper, or a pad ring closer than the fab makes | move the parts or the via |
| layout: `X is not placed` | the layout script does not place X | `board.put` or `board.place_near` |
| layout: `pad N sits at (...)` | the enclosure's fixed part has the wrong rotation or anchor | fix `rot` / `anchor` in enclosure.py |
| layout: `RecipeError ... it meets pad X` | hand-laid copper too close to that pad, track or via | go round it, or move the part |
| layout: `In1.Cu is declared as a plane ... pours nothing` | `planes` only reserves the layer | `board.pour('GND', 'In1.Cu')` in `layout` |
| layout: packer has no room | board too small or blocked areas too large | move parts, enlarge the board |
| route: connections left open | parts too close, a pin boxed in | move parts apart; a second engine: `--engine freerouting+copper` |
| route: locked copper changed | a recipe's net also routed by hand elsewhere | name the net in `board.hand_laid` |
| layout or route: `DRC parity ...` | the layout script changed a pad's net, or the board is older than the schematic | the line names the pad and the net; rerun from the layout stage |
| fab: `the board outline is at ...` | the board is older than `constraints.json` | rerun from the layout stage |
| route: `tracks on the plane layers` | the nets it names had no way on the signal layers | more room, or a second engine |
| fab: BOM lines without a number | a part neither stocked nor declared | see step 3 |
| interference: overlap A <-> B | a part hits the enclosure or another part | move the part, or change the enclosure |
| interference: no 3D body | KiCad has no model for the part | add a stand-in body in `model()` (reference.md) |

Never make a gate pass by weakening it: no `allowed` pair for a real collision, no `consign` to skip a
missing number without saying so, no editing of generated KiCad files, no lower clearance than the fab's.

## Rules of the repository

- Scripts are the source of truth. Anything decided in KiCad's GUI is written back into the script.
- No machine paths or personal data in committed files; machine settings live in `local.toml` (git-ignored).
- Routing a large board runs for most of an hour: start it in the background, with the time limit in
  `ROUTE`, and read its log. The small boards here route in under a minute.
- The ic-tester board is read from another checkout: never write there.
- Ask before adding a dependency that calls the network, creating a remote, or pushing.

More: [reference.md](reference.md) (APIs), `examples/usb_led/` (a complete board: USB-C, LDO, MCU, LEDs),
`pcb_automation/pipeline.py` (every name a board script may define).

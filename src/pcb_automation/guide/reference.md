# pcb-automation reference

## Intent (`pcb_automation.intent`)

```python
d = Design('name', title='...')            # name: the project folder and file names
d.rail('GND', '+3V3')                       # supply nets, drawn with power symbols, joined on every sheet
s = d.sheet('Power', 'power.kicad_sch', 'USB-C input and 3.3 V')   # optional hierarchy; then parts go on sheets
s.part('U1', 'Regulator_Linear:AP2112K-3.3', 'AP2112K-3.3', 'Package_TO_SOT_SMD:SOT-23-5',
       {1: 'VBUS', 2: 'GND', 3: 'VBUS', 4: None, 5: '+3V3'}, MPN='AP2112K-3.3TRG1', LCSC='C51118')
s.block('LED1', led, drive='LED1')          # led(b, drive): b.part(b.ref('R'), ...), b.net('A') -> 'LED1_A'
d.not_assembled('J2')                       # DNP: out of BOM and CPL, still on the board and in the STEP
d.consign('U9')                             # no number of the fab: in BOM (by its MPN) and CPL; picked by hand or sent
d.power_flag('VBUS', 'GND')                 # nets fed from outside (ERC)
d.volts(VBUS=5.5, **{'+3V3': 3.4})          # highest working voltages: capacitors and resistors between them are rated
d.need('C1', 'ripple', at_least=0.75, why='PWM', rated=2.3, source='EEH-ZA, 13-Dec-19')   # what one part has to stand
return d.validate()
```

- `part(ref, lib_id, value, footprint, pins, **fields)`: `pins` maps **every** pin number (as KiCad's symbol
  numbers it: `pcba part`) to a net name or `None`. Fields become symbol fields. The fab orders
  by one of them: `LCSC` for JLCPCB, `MPN` for PCBWay (add `Manufacturer` when you know it). `Notes` goes to the
  assembler in PCBWay's BOM (`Notes='do not wash'`).
- A net on one sheet is drawn with local labels, on several sheets with global labels, a rail with power
  symbols. A design with sheets keeps all its parts on sheets.
- `need(ref, quantity, at_least=, at_most=)`: `quantity` is `volts`, `watts`, `ripple` (A r.m.s.) or `esr` (ohm). The rating comes
  from the parts table when it states one, else from `rated`, which needs its `source`. The report names what nobody rates.
- Stock libraries only, unless `FILES` lists the project's own library folders and tables.

## Mechanics (`enclosure.py` → `constraints.json`)

```python
{'units': 'mm', 'frame': {'origin': [100, 100], 'y': 'up'}, 'thickness': 1.6,
 'outline': [[x, y], ...],                                   # the board edge, in the enclosure frame; round corners: below
 'cutouts': [{'slot': [[x0, y0], [x1, y1]], 'width': 3}],    # openings in the board, optional
 'holes': [{'ref': 'H1', 'at': [x, y], 'footprint': 'MountingHole:MountingHole_2.2mm_M2'}],
 'fixed': [{'ref': 'J1', 'at': [x, y], 'rot': 0, 'anchor': 'origin',          # origin | center | ll | pad:N
            'check': [{'pad': 'A6', 'at': [x, y]}]}],                         # where a pad must land
 'keepouts': [{'name': '...', 'rect': [x0, y0, x1, y1], 'no': ['footprints'], 'layers': ['F.Cu']}]}
```

A shape, for `outline` and for each of `cutouts`, is one of these:

- `[[x, y], ...]`, a polygon; `[x, y, 3]` rounds that corner with 3 mm, `{'points': [...], 'radius': 3}` rounds them all;
- `{'rect': [x0, y0, x1, y1], 'radius': 3}`, `{'circle': [x, y], 'diameter': 30}`, `{'slot': [[x0, y0], [x1, y1]], 'width': 3}`
  (from the centre of one round end to the centre of the other).

A cut-out needs round corners (0.5 mm is usual) and the width the fab mills: 1 mm at JLCPCB. It lies inside the outline; a notch at
the edge belongs to the outline. The routers, `place_near`, the pours and the finish go round it, and the fab stage proves that the
board has exactly these. In `model()` the opening is in the board body by itself.

`frame.origin` is where the enclosure's corner sits on the KiCad page; it becomes the drill origin, so
every fab file and the STEP are in the enclosure's frame. A fixed part is locked: `layout()` cannot move it.

- `fixed` also takes `'side': 'back'`. A part on the back is flipped top to bottom: at rotation 0 its pad 1 stays on
  the left, seen from the front. The same holds for `board.put(..., side='back')`. A `check` pad proves it.
- `keepouts`: `no` lists any of `footprints` (the default), `tracks`, `vias`, `fills`; `layers` is `['F.Cu']` unless given,
  so name both layers for screws. No stitching via and no closing track goes where the area forbids it.
- `layout(board)` can read the enclosure's numbers instead of repeating them:
  `mech.constants_of(HERE / 'enclosure.py')['PCB_X0']` gives the constants at the top of that file without running it.

`model(board, **params)` returns `{'items': [(label, shape)], 'allowed': [(a, b)], 'stand_ins': [refs]}`:

- `board.items(z=PCB_Z)`: the board body and one body per part, labelled `'<ref> <value>'`, moved so that
  the board's bottom face is at `z`.
- `board.parts` `{ref: shape}`, `board.rows` (KiCad's placement file: `Ref`, `PosX`, `PosY`, `Rot`),
  `board.assembled()` (refs in the CPL).
- A part the fab report lists under `no_model` needs a body of your own, placed from `board.rows` (see
  `examples/usb_led/enclosure.py`, `receptacle()`), and its ref in `stand_ins`.
- What comes in from outside gets a body too, placed from the connector's row: a plug's moulding, wires, a
  screwdriver, jumper housings. The gate reports overlaps only, so a missing or too small opening passes without it.
  `usb_plug()` in the example is one. A USB-C cable's moulding is up to about 12.4 x 6.5 mm (typical): it has to
  pass the wall when the receptacle sits behind it.
- `allowed`: pairs that meet by design (a light pipe in its lid hole). A pair is skipped when one label
  contains `a` and the other `b`.

## Layout (`layout(board)`, runs in KiCad's Python)

Positions are mm in the enclosure frame.

| Call | Does |
|---|---|
| `board.put(ref, x, y, rot=0, at='center', side=None)` | place a part; `at`: `center`, `origin`, `ll`, `pad:N`; `side`: `front` or `back` (default: the side it is on, at first the front) |
| `board.place_near(ref, x, y, rots=(0, 90), gap=0.4, side=None)` | the nearest free spot to a point (a pin: `*board.pad_xy(ref, pin)`) on that side |
| `board.pad_xy(ref, pin)` | a pad's position (of the first one, when several have the number) |
| `board.text('5V', x, y, side='front', size=None, rot=0)` | silkscreen text, centred, by default as high as the fab prints well |
| `board.pour(net, 'In1.Cu')` | copper over the whole layer: this makes a plane (`planes` in SETUP only keeps the router off it) |
| `board.copper_zone(net, [(x, y), ...], layer='F.Cu')` | a copper area of your own shape, joined solidly to its pads: for amperes and heat |
| `board.occ[ref]` | a placed part's box `(x0, y0, x1, y1)` |
| `board.edge_strips(w)` | no tracks within `w` mm of the edge; only for an outline of horizontal and vertical edges |
| `board.blocked.append((x0, y0, x1, y1))` | keep the packer out of an area (a corridor for a pair) |
| `recipes.usb_c_crossover(board, 'J1')` | joins the receptacle's two D+ and two D- pads (rotation 0 or 180 only); returns where to go on, below |
| `recipes.lay(board, net, [p0, p1, ...], layer='F.Cu', width=0.2)` | a locked track, only if it clears every other net |
| `recipes.via(board, net, (x, y), d=0.6, hole=0.3)` | a locked via |
| `recipes.link(board, ('C1', 1), ('U1', 3), width=0.25)` | a locked straight track between two pads of a net |
| `recipes.gnd_fanout(board, net='GND')` | a locked via beside every surface-mount pad of a net that has a plane, on either side of the board; call it after the hand-laid tracks |
| `recipes.kelvin_pair(board, shunt, (pad, pad), amp, (pin, pin))` | the sense pair of a four-terminal shunt, below |
| `recipes.stub_via(board, ref, pad)` | a via under a part's body for a boxed-in pin |
| `board.hand_laid = ['USB_DP', 'USB_DM']` | nets laid in full: the router's copper on them is removed |

`usb_c_crossover` returns a dict. Both nets still have to be taken on to the MCU, from these points (enclosure frame):

- `dp_net`, `dm_net`: the two nets' names as the board has them, for `lay` and `hand_laid`;
- `dp_ends`: the two ends of the D+ bar, and `dp` its middle: go on from there on `F.Cu`;
- `dm_via`: where D- comes out, through a via: go on from there on `B.Cu`;
- `inward`: `(0, 1)` or `(0, -1)`, the direction from the receptacle into the board.

A recipe that does not fit raises `RecipeError` (the layout stage fails) rather than leaving the net to the router; it
names the pad, track or via it meets. `examples/usb_led/board.py` lays a USB pair from a receptacle to an MCU.

**Where pads are.** `pcba part <symbol> --footprint <footprint>` prints every pad's centre and size and the courtyard,
from the origin at rotation 0 with Y up. Rotation turns counter-clockwise: at 90, (x, y) is at (-y, x). In `layout`,
`board.pad_xy` gives the final place. Which way a connector faces is not in those numbers. KiCad's screw terminals
(`TerminalBlock_*`) take their wires from -Y at rotation 0, USB receptacles face -Y; `pcba render` shows it.

**Planes** (4 layers). `'planes': ['In1.Cu', 'In2.Cu']` in SETUP and, in `layout`, `board.pour('GND', 'In1.Cu')` and
`board.pour('+3V3', 'In2.Cu')`. Through-hole pads join a plane by themselves; surface-mount pads need a via:
`recipes.gnd_fanout(board, 'GND')`, `recipes.gnd_fanout(board, '+3V3')`, after the hand-laid tracks. It returns `no_room`, the
pads it could not serve.

**Fine pitch** (0.4 mm QFN, as `boards/rp2040_board`). A 0.15 mm track with 0.15 mm clearance leaves each pin; a via does
not fit between two pins. What worked: supply pins run inwards to 0.45/0.2 mm vias between the pins and the exposed
pad, a second supply as a ring there, ground vias in the exposed pad between its paste openings, the decoupling
capacitors outside, and the signals left to the router. JLCPCB charges more for vias under 0.3 mm holes: the report says so.

**Amperes** (as `boards/motor_driver`). Declare them in `CURRENTS` (below), and the route stage measures the finished copper. IPC-2221's formula, for 35 um copper on an
outer layer and 10 degrees more: 1 A 0.3 mm, 2 A 0.8 mm, 3 A 1.4 mm, 5 A 2.8 mm. Lay such a path as locked wide tracks
(`recipes.lay(..., width=2.4)`), put a `copper_zone` over them, name the nets in `board.hand_laid`, use several vias where it
changes layer (a 0.3 mm via carries about 0.8 A), and do not forget the way back through ground.

**A shunt's sense pair.** `kelvin_pair` lays an L from each sense pad to the amplifier's pin right below or above it, on
the front, with nothing else on the two nets. The two inputs must therefore sit side by side, facing the shunt, under
the gap between its pads: a TSSOP-8 INA240 or an MSOP-10 INA226 fits, a SOIC-8 INA240 (inputs at opposite corners) does not.

## What else a board script may define

| Name | Example | Used by |
|---|---|---|
| `FAB` | `'jlcpcb'` (default), `'pcbway'`, `'oshpark'`, or a JSON file next to the script (below) | check, schematic, layout, fab |
| `SETUP` | `{'layers': 2, 'netclasses': {'Default': (0.2, 0.15, 0.6, 0.3)}, 'class_nets': {'GND': 'Power'}}` | layout |
| `ROUTE` | `{'engine': 'copper', 'ground': {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 5.0, 'pads': 'solid_smd'}, 'gap_track': (0.2, 0.15)}`; also `passes`, `budget` (s), `time_limit` (s), `attempts` | route |
| `ROUTE`, two grounds | `'ground': [{'net': 'GND', 'stitch': 5.0}, {'net': 'AGND', 'area': {'rect': [18, 1, 39, 21]}, 'stitch': 5.0}]`: the first is poured over the whole board, each other one over its `area` (a shape as in the constraints, in their frame). Let them meet in one place, a `Device:NetTie_2` with a `NetTie:` footprint on the border, `not_assembled` | route |
| `CURRENTS` | `{'rise': 10, 'paths': [('VIN', 3.0, 'J1', 'F1'), ('GND', 3.0, 'U1', 'J1')]}`: net, amperes r.m.s., from, to (a part, or a pad as `U1.33`); `outer` and `inner` copper in um | check, route |
| `CONSTRAINTS`, `MODEL` | `'constraints.json'`, `'enclosure.py:model'` | check, layout, interference |
| `FAB_REFS` | `['Resistor_SMD:*']`: references on the silkscreen only where they fit | layout |
| `FILES`, `DRU`, `check_schematic(design, report)` | project libraries, custom rules, an extra schematic gate | schematic, layout |
| `OUTPUT` | `'boards'`: the build goes to `<scratch>/boards/<design name>` | all |

`SETUP` takes `layers` (2 or 4), `planes` (`['In1.Cu']`, each also needs its `board.pour`), `layer_names`, `netclasses` (track, clearance, via diameter, via
hole), `class_nets`, `rules` and `title`. Leave `rules` out: the fab gives them. Set one only to be stricter than the fab.

A fab of your own is a JSON file that extends a known one, `{"extends": "jlcpcb", "label": "My house", "rules": {"min_track": 0.15}}`;
the keys are those of `src/pcb_automation/data/fabs.json`. Its numbers must come from the fab's own page.

Engines: `copper` (Copper's router, seconds on a small board), `freerouting` (Freerouting 1.9, slower,
finishes dense boards), `freerouting+copper` (Copper's router on what Freerouting left).

## Look-ups

```
pcba find usb_c receptacle 16p      KiCad's own symbols and footprints that have all of these words
pcba check boards/<name>/board.py   everything the check stage finds, in under a second
pcba part MCU_ST_STM32F0:STM32F042F6Px --footprint Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm
pcba parts "100nF 0603"             also an MPN or a number: pcba parts C25804
pcba drc <board.kicad_pcb>          KiCad's DRC with parity on any board: what fails, and the warnings
pcba render <board.kicad_pcb>       a picture of each side, with the parts
pcba parity <root.kicad_sch>        KiCad's netlist against expected_nets.json, pin by pin
```

KiCad's stock symbols: `<KiCad>/share/kicad/symbols/<Library>.kicad_sym`; footprints:
`<KiCad>/share/kicad/footprints/<Library>.pretty/`. `pcba doctor` shows where KiCad is.

"""The example board's enclosure: its numbers, the constraints file they give the board, and its solids.

Two jobs, and the numbers at the top serve both:

- `constraints()`: what the enclosure fixes on the board (outline, screw holes, the receptacle, the
  SWD header, the LEDs under their light pipes, a keep-out). Written to `constraints.json`, the one
  file the board is laid out from. Needs nothing but Python.
- `model(board)`: the enclosure as build123d solids around the board STEP, for the interference
  check (pcb_automation.interference). Runs in a Python with build123d.

    python examples/usb_led/enclosure.py          rewrite examples/usb_led/constraints.json
    python examples/usb_led/enclosure.py --step   also write the enclosure alone to <scratch>/examples/enclosure.step

All positions are in the enclosure's frame, in mm: X to the right, Y towards the back wall, Z up,
origin at the enclosure's outer front-left-bottom corner. The board's drill origin is that corner,
so gerbers, the placement file and the board STEP are in the enclosure's frame too.

A stand-in for a production enclosure: two parts, no screws or fillets. Sizes marked "typical" are
catalogue sizes, to be checked against the part bought.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------------- the enclosure
ENC_L, ENC_W = 38.0, 46.0            # outer X, Y
WALL = 2.0
FLOOR = 2.0                          # base floor
LID_T = 2.0                          # lid top plate
GAP = 0.5                            # between the walls and the board
PCB_T = 1.6
PCB_X0, PCB_Y0 = WALL + GAP, WALL + GAP
PCB_X1, PCB_Y1 = ENC_L - WALL - GAP, ENC_W - WALL - GAP
CORNER = 3.0                         # chamfer at the two back corners, clears the lid's screw bosses

STANDOFF_D, STANDOFF_H = 4.5, 3.0    # the board sits on four standoffs on the floor
PCB_Z = FLOOR + STANDOFF_H           # board's bottom face
PCB_TOP = PCB_Z + PCB_T
HEADROOM = 10.0                      # inside height above the board: clears the SWD header's pins (8.5 mm)
INNER_TOP = PCB_TOP + HEADROOM
ENC_H = INNER_TOP + LID_T

HOLE_INSET = 3.5                     # M2 screws into the standoffs, front corners and back centre line
HOLES = [(PCB_X0 + HOLE_INSET, PCB_Y0 + HOLE_INSET), (PCB_X1 - HOLE_INSET, PCB_Y0 + HOLE_INSET),
         (PCB_X0 + HOLE_INSET, PCB_Y1 - 6.0), (PCB_X1 - HOLE_INSET, PCB_Y1 - 6.0)]
M2_PILOT = 1.8

USB_X = ENC_L / 2                    # receptacle on the front wall, centred
USB_FACE_Y = WALL                    # its face flush with the inside of the front wall
USB_FACE_TO_ORIGIN = 3.70            # HRO TYPE-C-31-M-12: front edge to the footprint's origin
USB_BODY = (8.94, 7.35, 3.26)        # its shell, W x L x H (typical); KiCad 10 ships no model for it
USB_PLUG = (12.35, 6.5)              # the moulding of a cable's plug, a large one (typical, check yours)
USB_OPENING = (13.0, 7.2)            # the moulding's way in: it has to pass the wall for the plug to go in fully

LED_Y = PCB_Y1 - 3.0                 # three light pipes in the lid, in a row along the back
LED_X = (ENC_L / 2 - 6.0, ENC_L / 2, ENC_L / 2 + 6.0)
LED_H = 1.1                          # 0603 LED body above the board (KiCad's model)
PIPE_D = 3.0
PIPE_GAP = 0.3                       # between a light pipe's end and its LED

SWD_X = PCB_X1 - 3.0                 # programming header, pin 1 at the front, behind a slot in the right wall
SWD_Y1 = 16.0
SWD_PITCH = 2.54
SWD_SLOT = (SWD_Y1 - 2.5, SWD_Y1 + 3 * SWD_PITCH + 2.5)    # Y range of the slot, from the board up to the lid

BOSS = (ENC_L / 2 - 2.5, 26.5, ENC_L / 2 + 2.5, 31.5)   # a lid boss comes down to 1 mm above the board here
BOSS_CLEAR = 1.0

PAGE_ORIGIN = (100.0, 120.0)         # where the enclosure's corner sits on the KiCad page


def constraints():
    """The constraints dict (see pcb_automation.mech)."""
    c = CORNER
    return {
        'units': 'mm',
        'source': 'examples/usb_led/enclosure.py',
        'frame': {'origin': list(PAGE_ORIGIN), 'y': 'up'},
        'thickness': PCB_T,
        'outline': [[PCB_X0, PCB_Y0], [PCB_X1, PCB_Y0], [PCB_X1, PCB_Y1 - c], [PCB_X1 - c, PCB_Y1],
                    [PCB_X0 + c, PCB_Y1], [PCB_X0, PCB_Y1 - c]],
        'holes': [{'ref': f'H{i}', 'at': [x, y], 'footprint': 'MountingHole:MountingHole_2.2mm_M2', 'value': 'M2'}
                  for i, (x, y) in enumerate(HOLES, start=1)],
        'fixed': [
            # receptacle mouth towards the front wall (rotation 0); its D+ pad A6 is the cross-check
            {'ref': 'J1', 'at': [USB_X, USB_FACE_Y + USB_FACE_TO_ORIGIN], 'rot': 0, 'anchor': 'origin',
             'check': [{'pad': 'A6', 'at': [USB_X - 0.25, USB_FACE_Y + USB_FACE_TO_ORIGIN + 4.045]}]},
            {'ref': 'J2', 'at': [SWD_X, SWD_Y1], 'rot': 180, 'anchor': 'pad:1',
             'check': [{'pad': '4', 'at': [SWD_X, SWD_Y1 + 3 * SWD_PITCH]}]},
            *({'ref': f'D{i}', 'at': [x, LED_Y], 'rot': 0, 'anchor': 'center'} for i, x in enumerate(LED_X, start=1)),
        ],
        'keepouts': [{'name': 'No parts: lid boss above', 'rect': list(BOSS), 'no': ['footprints'], 'layers': ['F.Cu']}],
    }


# ---------------------------------------------------------------------- the solids (build123d)
def _box(x0, x1, y0, y1, z0, z1):
    from build123d import Align, Box, Pos
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=(Align.MIN, Align.MIN, Align.MIN))


def _cyl(x, y, z0, d, h):
    from build123d import Align, Cylinder, Pos
    return Pos(x, y, z0) * Cylinder(d / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN))


def base(opening=USB_OPENING):
    """Floor, four walls up to the lid, the standoffs; the USB-C opening and the SWD slot cut out."""
    shell = _box(0, ENC_L, 0, ENC_W, 0, INNER_TOP) - _box(WALL, ENC_L - WALL, WALL, ENC_W - WALL, FLOOR, INNER_TOP)
    for x, y in HOLES:
        shell += _cyl(x, y, FLOOR, STANDOFF_D, STANDOFF_H) - _cyl(x, y, FLOOR, M2_PILOT, STANDOFF_H)
    w, h = opening
    z = PCB_TOP + USB_BODY[2] / 2
    shell -= _box(USB_X - w / 2, USB_X + w / 2, 0, WALL, z - h / 2, z + h / 2)
    shell -= _box(ENC_L - WALL, ENC_L, *SWD_SLOT, PCB_TOP, INNER_TOP)
    return shell


def lid():
    """Top plate with a hole per light pipe, and the boss that comes down near the MCU."""
    plate = _box(0, ENC_L, 0, ENC_W, INNER_TOP, ENC_H)
    for x in LED_X:
        plate -= _cyl(x, LED_Y, INNER_TOP, PIPE_D, LID_T)
    x0, y0, x1, y1 = BOSS
    return plate + _box(x0, x1, y0, y1, PCB_TOP + BOSS_CLEAR, INNER_TOP)


def light_pipes(gap=PIPE_GAP):
    """One light pipe per LED, from the lid's top face down to `gap` above the LED."""
    bottom = PCB_TOP + LED_H + gap
    return [(f'Light pipe {i}', _cyl(x, LED_Y, bottom, PIPE_D, ENC_H - bottom)) for i, x in enumerate(LED_X, start=1)]


def receptacle(x, y, rot):
    """A body for J1, which KiCad 10 has no 3D model for: its shell, at the footprint's origin and rotation.

    In the footprint's own frame the mouth faces -Y, USB_FACE_TO_ORIGIN in front of the origin.
    """
    from build123d import Pos, Rot
    w, length, h = USB_BODY
    front = -USB_FACE_TO_ORIGIN
    return Pos(x, y, PCB_TOP) * Rot(0, 0, rot) * _box(-w / 2, w / 2, front, front + length, 0, h)


def usb_plug(x, y, rot):
    """The moulding of a cable's plug, pushed home against the receptacle's face. Not a part of the product: it is
    in the model because an opening that is missing or too small overlaps with nothing else."""
    from build123d import Pos, Rot
    (w, h), z = USB_PLUG, USB_BODY[2] / 2
    front = -USB_FACE_TO_ORIGIN
    return Pos(x, y, PCB_TOP) * Rot(0, 0, rot) * _box(-w / 2, w / 2, front - 15.0, front, z - h / 2, z + h / 2)


def model(board, pipe_gap=PIPE_GAP, stand_ins=True, opening=USB_OPENING):
    """The enclosure around the board, for pcb_automation.interference. `board` is its BoardModel."""
    items = board.items(z=PCB_Z) + [('Enclosure base', base(opening)), ('Enclosure lid', lid())] + light_pipes(pipe_gap)
    j1 = next(r for r in board.rows if r['Ref'] == 'J1')            # where the board has it, not where it should be
    items.append(('USB-C plug', usb_plug(float(j1['PosX']), float(j1['PosY']), float(j1['Rot']))))
    if stand_ins and 'J1' not in board.parts:
        items.append(('J1 USB-C (stand-in: shell, typical size)',
                      receptacle(float(j1['PosX']), float(j1['PosY']), float(j1['Rot']))))
    return {'items': items, 'stand_ins': ['J1'] if stand_ins else [],
            # the light pipes pass through the lid's holes; the board rests on the standoffs (faces touch)
            'allowed': [('Light pipe', 'Enclosure lid')]}


if __name__ == '__main__':
    sys.path.insert(0, str(HERE.parents[1] / 'src'))
    from pcb_automation import config, mech
    (HERE / 'constraints.json').write_text(mech.dumps(constraints()), encoding='utf-8', newline='\n')
    print(f'wrote {HERE / "constraints.json"}')
    if '--step' in sys.argv:
        from build123d import Compound, export_step
        out = config.scratch_dir() / 'examples' / 'enclosure.step'
        out.parent.mkdir(parents=True, exist_ok=True)
        export_step(Compound([base(), lid()] + [s for _, s in light_pipes()]), str(out))
        print(f'wrote {out}')

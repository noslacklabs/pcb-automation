"""Template enclosure: a box around a small board. Copy it next to your board.py and change the numbers.

Two jobs, both from the numbers at the top:

- `constraints()`: what the enclosure fixes on the board (outline, holes, parts in openings or
  under light pipes, keep-outs). `python enclosure.py` writes it to constraints.json.
- `model(board)`: the enclosure as build123d solids around the board STEP, for the interference
  stage. `board` is a pcb_automation.interference.BoardModel.

Frame: mm, X right, Y towards the back, Z up, origin at the enclosure's outer front-left-bottom
corner. The board's drill origin is that corner, so every fab file is in this frame.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

ENC_L, ENC_W = 30.0, 24.0            # outer X, Y
WALL, FLOOR, LID_T = 2.0, 2.0, 2.0
GAP = 0.5                            # walls to board
PCB_T = 1.6
PCB_X0, PCB_Y0, PCB_X1, PCB_Y1 = WALL + GAP, WALL + GAP, ENC_L - WALL - GAP, ENC_W - WALL - GAP
STANDOFF_D, STANDOFF_H, PILOT = 4.5, 3.0, 1.8
PCB_Z = FLOOR + STANDOFF_H           # board's bottom face
PCB_TOP = PCB_Z + PCB_T
HEADROOM = 10.0                      # inside height above the board (the header's pins are 8.5 mm)
INNER_TOP = PCB_TOP + HEADROOM
ENC_H = INNER_TOP + LID_T

HOLES = [(PCB_X0 + 3.0, PCB_Y0 + 3.0), (PCB_X1 - 3.0, PCB_Y1 - 3.0)]    # M2, diagonal corners
HDR_X, HDR_Y = PCB_X0 + 2.5, ENC_W / 2 - 1.27   # power header J1, pin 1 at the front, behind a slot in the left wall
HDR_SLOT = (HDR_Y - 2.0, HDR_Y + 2.54 + 2.0)
LED_X, LED_Y = ENC_L / 2 + 5.0, ENC_W / 2      # LED D1 under a light pipe
LED_H, PIPE_D, PIPE_GAP = 1.1, 3.0, 0.3
PAGE_ORIGIN = (100.0, 100.0)         # where the enclosure's corner sits on the KiCad page


def constraints():
    return {
        'units': 'mm', 'source': 'enclosure.py', 'frame': {'origin': list(PAGE_ORIGIN), 'y': 'up'}, 'thickness': PCB_T,
        'outline': [[PCB_X0, PCB_Y0], [PCB_X1, PCB_Y0], [PCB_X1, PCB_Y1], [PCB_X0, PCB_Y1]],
        'holes': [{'ref': f'H{i}', 'at': [x, y], 'footprint': 'MountingHole:MountingHole_2.2mm_M2', 'value': 'M2'}
                  for i, (x, y) in enumerate(HOLES, start=1)],
        'fixed': [
            {'ref': 'J1', 'at': [HDR_X, HDR_Y], 'rot': 180, 'anchor': 'pad:1',
             'check': [{'pad': '2', 'at': [HDR_X, HDR_Y + 2.54]}]},       # a wrong rotation puts pin 2 elsewhere
            {'ref': 'D1', 'at': [LED_X, LED_Y], 'rot': 0, 'anchor': 'center'},
        ],
        'keepouts': [],
    }


def _box(x0, x1, y0, y1, z0, z1):
    from build123d import Align, Box, Pos
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=(Align.MIN, Align.MIN, Align.MIN))


def _cyl(x, y, z0, d, h):
    from build123d import Align, Cylinder, Pos
    return Pos(x, y, z0) * Cylinder(d / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN))


def base():
    shell = _box(0, ENC_L, 0, ENC_W, 0, INNER_TOP) - _box(WALL, ENC_L - WALL, WALL, ENC_W - WALL, FLOOR, INNER_TOP)
    for x, y in HOLES:
        shell += _cyl(x, y, FLOOR, STANDOFF_D, STANDOFF_H) - _cyl(x, y, FLOOR, PILOT, STANDOFF_H)
    return shell - _box(0, WALL, *HDR_SLOT, PCB_TOP, INNER_TOP)          # the cable's way in


def lid():
    return _box(0, ENC_L, 0, ENC_W, INNER_TOP, ENC_H) - _cyl(LED_X, LED_Y, INNER_TOP, PIPE_D, LID_T)


def model(board, pipe_gap=PIPE_GAP):
    bottom = PCB_TOP + LED_H + pipe_gap
    pipe = _cyl(LED_X, LED_Y, bottom, PIPE_D, ENC_H - bottom)
    items = board.items(z=PCB_Z) + [('Enclosure base', base()), ('Enclosure lid', lid()), ('Light pipe', pipe)]
    # A part KiCad has no 3D model for (fab report: no_model) needs a body here, placed from board.rows,
    # and its reference in 'stand_ins'. Pairs that meet by design go in 'allowed'.
    # What has to come in from outside (a plug's moulding, wires, a screwdriver) goes in as a body too: a missing or
    # too small opening overlaps with nothing else. examples/usb_led/enclosure.py does it for a USB-C plug.
    return {'items': items, 'stand_ins': [], 'allowed': [('Light pipe', 'Enclosure lid')]}


if __name__ == '__main__':
    from pcb_automation import mech
    (HERE / 'constraints.json').write_text(mech.dumps(constraints()), encoding='utf-8', newline='\n')
    print(f'wrote {HERE / "constraints.json"}')

"""The RP2040 board's box: its numbers, the constraints they give the board, and its solids.

- `constraints()`: outline, screw holes, and every part an opening in the box fixes. `python enclosure.py`
  writes it to constraints.json.
- `model(board)`: the box as build123d solids around the board STEP, for the interference stage.

Frame: mm, X right, Y towards the back, Z up, origin at the box's outer front-left-bottom corner (the drill origin).

The box: a base with four standoffs and a lid held by a lip. The USB-C plug comes in through the front wall. The lid
is low: the headers' pins stand in slots and end just below its top face, so jumper leads plug in from outside.
Two holes let a pen reach the buttons, a light pipe shows the LED. Sizes marked "typical" are catalogue sizes.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------------- the box
PCB_L, PCB_W, PCB_T = 34.0, 64.0, 1.6     # X, Y: the headers run along Y, the long edges
WALL, FLOOR, LID_T = 2.0, 2.0, 2.0
GAP = 0.5                                 # walls to board
ENC_L, ENC_W = PCB_L + 2 * (WALL + GAP), PCB_W + 2 * (WALL + GAP)
PCB_X0, PCB_Y0 = WALL + GAP, WALL + GAP
PCB_X1, PCB_Y1 = PCB_X0 + PCB_L, PCB_Y0 + PCB_W
STANDOFF_D, STANDOFF_H, PILOT = 4.5, 3.0, 1.8
PCB_Z = FLOOR + STANDOFF_H                # the board's bottom face
PCB_TOP = PCB_Z + PCB_T
HEADROOM = 7.0                            # above the board; the headers' pins are 8.5 mm high and end inside the lid's slots
INNER_TOP = PCB_TOP + HEADROOM
ENC_H = INNER_TOP + LID_T
LIP_T, LIP_H, LIP_GAP = 1.0, 1.5, 0.2     # the lid's lip, inside the walls

CX = ENC_L / 2
HOLE_INSET = 3.2                          # M2 screws from above into the standoffs
HOLES = [(PCB_X0 + HOLE_INSET, PCB_Y0 + HOLE_INSET), (PCB_X1 - HOLE_INSET, PCB_Y0 + HOLE_INSET),
         (PCB_X0 + HOLE_INSET, PCB_Y1 - HOLE_INSET), (PCB_X1 - HOLE_INSET, PCB_Y1 - HOLE_INSET)]

# ---------------------------------------------------------------------- what the openings fix
USB_FACE_Y = WALL                         # the receptacle's face, flush with the inside of the front wall
USB_FACE_TO_ORIGIN = 3.70                 # HRO TYPE-C-31-M-12: front edge to the footprint's origin
USB_BODY = (8.94, 7.35, 3.26)             # its shell, W x L x H (typical); KiCad 10 ships no model for it
USB_OPENING = (13.0, 7.2)                 # for the plug's moulding (12.35 x 6.5 at most), which must pass the wall

PITCH, PINS = 2.54, 20
HDR_DX = 11 * PITCH / 2                   # the two GPIO headers, 27.94 mm apart
HDR_Y1 = PCB_Y0 + PCB_W / 2 - (PINS - 1) * PITCH / 2      # pin 1 at the USB end
SWD_X1, SWD_Y = CX - 1.5 * PITCH, PCB_Y1 - 3.0            # SWD header along the back edge, pin 1 at the left
SLOT_W, SLOT_END = 4.0, 2.0               # lid slot: width, and how far it goes beyond the end pins

BTN_Y, BTN_DX = 51.0, 4.4                 # RESET left, BOOTSEL right
BTN_BODY = (5.1, 5.1, 1.5)                # XKB TS-1187A (typical); KiCad 10 ships no model for it
BTN_HOLE = 4.0
LED_AT = (CX, 55.0)
LED_H, PIPE_D, PIPE_GAP = 1.1, 3.0, 0.3
PAGE_ORIGIN = (100.0, 120.0)              # where the box's corner sits on the KiCad page


def constraints():
    y20 = HDR_Y1 + (PINS - 1) * PITCH
    header = lambda ref, x: {'ref': ref, 'at': [x, HDR_Y1], 'rot': 180, 'anchor': 'pad:1',      # noqa: E731
                             'check': [{'pad': str(PINS), 'at': [x, y20]}]}
    return {
        'units': 'mm', 'source': 'enclosure.py', 'frame': {'origin': list(PAGE_ORIGIN), 'y': 'up'}, 'thickness': PCB_T,
        'outline': [[PCB_X0, PCB_Y0], [PCB_X1, PCB_Y0], [PCB_X1, PCB_Y1], [PCB_X0, PCB_Y1]],
        'holes': [{'ref': f'H{i}', 'at': [x, y], 'footprint': 'MountingHole:MountingHole_2.2mm_M2', 'value': 'M2'}
                  for i, (x, y) in enumerate(HOLES, start=1)],
        'fixed': [
            {'ref': 'J1', 'at': [CX, USB_FACE_Y + USB_FACE_TO_ORIGIN], 'rot': 0, 'anchor': 'origin',
             'check': [{'pad': 'A6', 'at': [CX - 0.25, USB_FACE_Y + USB_FACE_TO_ORIGIN + 4.045]}]},
            header('J2', CX - HDR_DX), header('J3', CX + HDR_DX),
            {'ref': 'J4', 'at': [SWD_X1, SWD_Y], 'rot': 90, 'anchor': 'pad:1',
             'check': [{'pad': '4', 'at': [SWD_X1 + 3 * PITCH, SWD_Y]}]},
            {'ref': 'SW1', 'at': [CX + BTN_DX, BTN_Y], 'rot': 0, 'anchor': 'center'},
            {'ref': 'SW2', 'at': [CX - BTN_DX, BTN_Y], 'rot': 0, 'anchor': 'center'},
            {'ref': 'D1', 'at': list(LED_AT), 'rot': 0, 'anchor': 'center'},
        ],
        'keepouts': [],
    }


# ---------------------------------------------------------------------- the solids (build123d)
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
    w, h = USB_OPENING
    z = PCB_TOP + USB_BODY[2] / 2
    return shell - _box(CX - w / 2, CX + w / 2, 0, WALL, z - h / 2, z + h / 2)


def lid():
    a, b = WALL + LIP_GAP, WALL + LIP_GAP + LIP_T
    plate = _box(0, ENC_L, 0, ENC_W, INNER_TOP, ENC_H)
    plate += _box(a, ENC_L - a, a, ENC_W - a, INNER_TOP - LIP_H, INNER_TOP) \
        - _box(b, ENC_L - b, b, ENC_W - b, INNER_TOP - LIP_H, INNER_TOP)
    z = (INNER_TOP - LIP_H, ENC_H)
    for x in (CX - HDR_DX, CX + HDR_DX):
        plate -= _box(x - SLOT_W / 2, x + SLOT_W / 2, HDR_Y1 - SLOT_END, HDR_Y1 + (PINS - 1) * PITCH + SLOT_END, *z)
    plate -= _box(SWD_X1 - SLOT_END, SWD_X1 + 3 * PITCH + SLOT_END, SWD_Y - SLOT_W / 2, SWD_Y + SLOT_W / 2, *z)
    for x in (CX - BTN_DX, CX + BTN_DX):
        plate -= _cyl(x, BTN_Y, INNER_TOP, BTN_HOLE, LID_T)
    return plate - _cyl(*LED_AT, INNER_TOP, PIPE_D, LID_T)


def _stand_in(row, w, length, h, front):
    """A box for a part without a 3D model, in the footprint's own frame, where the placement file has the part."""
    from build123d import Pos, Rot
    return Pos(float(row['PosX']), float(row['PosY']), PCB_TOP) * Rot(0, 0, float(row['Rot'])) \
        * _box(-w / 2, w / 2, front, front + length, 0, h)


def model(board, pipe_gap=PIPE_GAP):
    bottom = PCB_TOP + LED_H + pipe_gap
    items = board.items(z=PCB_Z) + [('Enclosure base', base()), ('Enclosure lid', lid()),
                                    ('Light pipe', _cyl(*LED_AT, bottom, PIPE_D, ENC_H - bottom))]
    rows = {r['Ref']: r for r in board.rows}
    stand_ins = []
    for ref, body, front in (('J1', USB_BODY, -USB_FACE_TO_ORIGIN), ('SW1', BTN_BODY, -BTN_BODY[1] / 2),
                             ('SW2', BTN_BODY, -BTN_BODY[1] / 2)):
        if ref not in board.parts:
            items.append((f'{ref} (stand-in, typical size)', _stand_in(rows[ref], *body, front)))
            stand_ins.append(ref)
    return {'items': items, 'stand_ins': stand_ins, 'allowed': [('Light pipe', 'Enclosure lid')]}


if __name__ == '__main__':
    from pcb_automation import mech
    (HERE / 'constraints.json').write_text(mech.dumps(constraints()), encoding='utf-8', newline='\n')
    print(f'wrote {HERE / "constraints.json"}')

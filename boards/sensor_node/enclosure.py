"""Enclosure of the sensor node: a box with two screw posts in diagonal corners, a vent over the sensor and room for the cell.

Two jobs, both from the numbers at the top:

- `constraints()`: what the enclosure fixes on the board (outline with its two cut corners, holes, the battery
  holder on the back, the sensor under the vent, the LED under its light pipe, keep-outs).
  `python enclosure.py` writes it to constraints.json.
- `model(board)`: the enclosure as build123d solids around the board STEP, for the interference stage.

Frame: mm, X right, Y towards the back, Z up, origin at the enclosure's outer front-left-bottom corner. The board's
drill origin is that corner, so every fab file is in this frame.

    back-left: post, corner cut          back-right: M2 hole
    +-------------------------------------------------+
    |  J1 (SWD)      U1 (MCU)                U2 | vent |
    |              BT1 + cell on the back             |
    +-------------------------------------------------+
    front-left: M2 hole                  front-right: post, corner cut

The lid is held by two M2.5 screws into the posts. The board sits on two M2 standoffs and on a ledge around each post.
The cell is changed with the lid and the board out, so that no coin cell can be reached from outside without a tool.
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent

WALL, FLOOR, LID_T = 2.0, 2.0, 2.0
GAP = 0.5                            # walls to board
PCB_L, PCB_W, PCB_T = 44.0, 30.0, 1.6
PCB_X0, PCB_Y0 = WALL + GAP, WALL + GAP
PCB_X1, PCB_Y1 = PCB_X0 + PCB_L, PCB_Y0 + PCB_W
ENC_L, ENC_W = PCB_X1 + GAP + WALL, PCB_Y1 + GAP + WALL        # outer X, Y

HOLDER_H = 5.2                       # Keystone 1060 below the board (KiCad's model: 5.18)
CELL_ROOM = 1.3                      # free height under the holder
STANDOFF_D, STANDOFF_H, PILOT = 5.0, HOLDER_H + CELL_ROOM, 1.8
PCB_Z = FLOOR + STANDOFF_H           # board's bottom face
PCB_TOP = PCB_Z + PCB_T
HEADROOM = 10.0                      # inside height above the board (the header's pins are 8.54 mm)
INNER_TOP = PCB_TOP + HEADROOM
ENC_H = INNER_TOP + LID_T

CUT = 7.0                            # the two cut corners, 45 degrees
POST_D, POST_PILOT, POST_SCREW = 6.0, 2.1, 2.9       # lid screw posts, M2.5 self-tapping
POSTS = [(PCB_X0 + 1.0, PCB_Y1 - 1.0), (PCB_X1 - 1.0, PCB_Y0 + 1.0)]        # back-left, front-right
LEDGE_D = 9.0                        # around each post, under the board's cut corner

HOLES = [(PCB_X0 + 3.5, PCB_Y0 + 3.5), (PCB_X1 - 3.5, PCB_Y1 - 3.5)]        # M2, in the two corners that are not cut

BAT_X, BAT_Y = (PCB_X0 + PCB_X1) / 2, (PCB_Y0 + PCB_Y1) / 2                 # holder BT1, on the back
BAT_PAD = 14.65                      # its centre to the middle of either pad
CELL_D, CELL_T, CELL_DROP = 20.0, 3.2, 1.0           # CR2032, and its upper face below the board (typical)

SENSOR_X, SENSOR_Y = PCB_X1 - 4.0, BAT_Y             # U2, beyond the end of the holder
SENSOR_BODY = (1.5, 1.5, 0.54)       # SHT4x, W x L x H (typical); KiCad 10 ships no model for it
NO_POUR = 3.0                        # half width of the area around it without ground copper
DUCT_IN, DUCT_T, DUCT_GAP = 5.0, 1.2, 1.5            # lid duct around the sensor: inside, wall, end above the board
VENT_SLOTS, VENT_W = 3, 1.0          # slots through the lid inside the duct

LED_X, LED_Y = PCB_X0 + 31.0, PCB_Y0 + 5.0           # D1 under a light pipe
LED_H, PIPE_D, PIPE_GAP = 1.1, 3.0, 0.3
PAGE_ORIGIN = (100.0, 100.0)         # where the enclosure's corner sits on the KiCad page


def constraints():
    c, both = CUT, ['F.Cu', 'B.Cu']
    return {
        'units': 'mm', 'source': 'enclosure.py', 'frame': {'origin': list(PAGE_ORIGIN), 'y': 'up'}, 'thickness': PCB_T,
        'outline': [[PCB_X0, PCB_Y0], [PCB_X1 - c, PCB_Y0], [PCB_X1, PCB_Y0 + c], [PCB_X1, PCB_Y1],
                    [PCB_X0 + c, PCB_Y1], [PCB_X0, PCB_Y1 - c]],
        'holes': [{'ref': f'H{i}', 'at': [x, y], 'footprint': 'MountingHole:MountingHole_2.2mm_M2', 'value': 'M2'}
                  for i, (x, y) in enumerate(HOLES, start=1)],
        'fixed': [
            {'ref': 'BT1', 'at': [BAT_X, BAT_Y], 'rot': 0, 'anchor': 'origin', 'side': 'back',
             'check': [{'pad': '1', 'at': [BAT_X - BAT_PAD, BAT_Y]}]},                       # + on the left
            {'ref': 'U2', 'at': [SENSOR_X, SENSOR_Y], 'rot': 0, 'anchor': 'origin',
             'check': [{'pad': '1', 'at': [SENSOR_X - 0.7, SENSOR_Y + 0.4]}]},               # SDA, towards the MCU
            {'ref': 'D1', 'at': [LED_X, LED_Y], 'rot': 0, 'anchor': 'center'},
        ],
        'keepouts': [
            # heat and moisture reach the sensor through the air, not through the ground copper
            {'name': 'No ground copper at the sensor', 'no': ['fills'], 'layers': both,
             'rect': [SENSOR_X - NO_POUR, SENSOR_Y - NO_POUR, PCB_X1, SENSOR_Y + NO_POUR]},
            # 'fills' too: the engine's ground stitching looks at the fill only, not at what a keep-out says of vias
            *({'name': f'No copper under screw H{i}', 'no': ['tracks', 'vias', 'fills'], 'layers': both,
               'rect': [x - STANDOFF_D / 2, y - STANDOFF_D / 2, x + STANDOFF_D / 2, y + STANDOFF_D / 2]}
              for i, (x, y) in enumerate(HOLES, start=1)),
            *({'name': f'No copper on the ledge of post {i}', 'no': ['tracks', 'vias', 'fills'], 'layers': ['B.Cu'],
               'rect': [x - LEDGE_D / 2, y - LEDGE_D / 2, x + LEDGE_D / 2, y + LEDGE_D / 2]}
              for i, (x, y) in enumerate(POSTS, start=1)),
        ],
    }


def _box(x0, x1, y0, y1, z0, z1):
    from build123d import Align, Box, Pos
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=(Align.MIN, Align.MIN, Align.MIN))


def _cyl(x, y, z0, d, h):
    from build123d import Align, Cylinder, Pos
    return Pos(x, y, z0) * Cylinder(d / 2, h, align=(Align.CENTER, Align.CENTER, Align.MIN))


def _square(x, y, side, z0, z1):
    return _box(x - side / 2, x + side / 2, y - side / 2, y + side / 2, z0, z1)


def base():
    """Floor and walls, two standoffs under the board's holes, two posts for the lid with a ledge under the cut corners."""
    inside = _box(WALL, ENC_L - WALL, WALL, ENC_W - WALL, FLOOR, INNER_TOP)
    shell = _box(0, ENC_L, 0, ENC_W, 0, INNER_TOP) - inside
    for x, y in HOLES:
        shell += _cyl(x, y, FLOOR, STANDOFF_D, STANDOFF_H) - _cyl(x, y, FLOOR, PILOT, STANDOFF_H)
    for x, y in POSTS:
        post = _cyl(x, y, FLOOR, LEDGE_D, STANDOFF_H) + _cyl(x, y, FLOOR, POST_D, INNER_TOP - FLOOR)
        shell += (post & inside) - _cyl(x, y, INNER_TOP - 10.0, POST_PILOT, 10.0)
    return shell


def lid():
    """Top plate: the posts' screw holes, the light pipe's hole, the vent slots and the duct that leads them to the sensor."""
    plate = _box(0, ENC_L, 0, ENC_W, INNER_TOP, ENC_H) - _cyl(LED_X, LED_Y, INNER_TOP, PIPE_D, LID_T)
    for x, y in POSTS:
        plate -= _cyl(x, y, INNER_TOP, POST_SCREW, LID_T)
    duct = (_square(SENSOR_X, SENSOR_Y, DUCT_IN + 2 * DUCT_T, PCB_TOP + DUCT_GAP, INNER_TOP)
            - _square(SENSOR_X, SENSOR_Y, DUCT_IN, PCB_TOP + DUCT_GAP, INNER_TOP))
    plate += duct & _box(WALL, ENC_L - WALL - 0.2, WALL, ENC_W - WALL, PCB_TOP, INNER_TOP)      # 0.2 mm off the wall
    pitch = DUCT_IN / VENT_SLOTS
    for i in range(VENT_SLOTS):
        x = SENSOR_X + (i - (VENT_SLOTS - 1) / 2) * pitch
        plate -= _box(x - VENT_W / 2, x + VENT_W / 2, SENSOR_Y - DUCT_IN / 2, SENSOR_Y + DUCT_IN / 2, INNER_TOP, ENC_H)
    return plate


def sensor(row):
    """A body for U2, which KiCad has no 3D model for, where the board has it."""
    from build123d import Pos, Rot
    w, length, h = SENSOR_BODY
    return Pos(float(row['PosX']), float(row['PosY']), PCB_TOP) * Rot(0, 0, float(row['Rot'])) * _box(
        -w / 2, w / 2, -length / 2, length / 2, 0, h)


def model(board, pipe_gap=PIPE_GAP):
    bottom = PCB_TOP + LED_H + pipe_gap
    rows = {r['Ref']: r for r in board.rows}
    bat = rows['BT1']                                   # the cell goes where the board has the holder
    cell = _cyl(float(bat['PosX']), float(bat['PosY']), PCB_Z - CELL_DROP - CELL_T, CELL_D, CELL_T)
    items = board.items(z=PCB_Z) + [
        ('Enclosure base', base()), ('Enclosure lid', lid()), ('Light pipe', _cyl(LED_X, LED_Y, bottom, PIPE_D, ENC_H - bottom)),
        ('Coin cell CR2032 (stand-in, typical position)', cell), ('U2 SHT40 (stand-in, typical size)', sensor(rows['U2']))]
    return {'items': items, 'stand_ins': ['U2'],
            # the pipe sits in the lid's hole; the cell sits in its holder
            'allowed': [('Light pipe', 'Enclosure lid'), ('Coin cell', 'BT1')]}


if __name__ == '__main__':
    from pcb_automation import mech
    (HERE / 'constraints.json').write_text(mech.dumps(constraints()), encoding='utf-8', newline='\n')
    print(f'wrote {HERE / "constraints.json"}')

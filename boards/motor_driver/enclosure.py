"""The motor driver's box: what it fixes on the board, and its solids for the interference check.

    python boards/motor_driver/enclosure.py       rewrite constraints.json

Frame: mm, X right, Y towards the back, Z up, origin at the box's outer front-left-bottom corner.

- 12 V terminal J1: wires through a window in the front wall. Motor terminal J2: a window in the right wall.
- Control header J3: a slot in the lid; jumper-wire housings go in from above.
- Four 5 mm holes in the lid let a screwdriver reach the terminals' clamping screws.

The box is two parts, walls and floor, and a lid, with four M3 screws into standoffs for the board. Sizes marked
"typical" are catalogue sizes, to be checked against the part bought.
"""

from pathlib import Path

HERE = Path(__file__).resolve().parent

PCB_W, PCB_H, PCB_T = 54.0, 48.0, 1.6
WALL, FLOOR, LID_T, GAP = 2.0, 2.0, 2.0, 0.5         # GAP: walls to board
PCB_X0, PCB_Y0 = WALL + GAP, WALL + GAP
PCB_X1, PCB_Y1 = PCB_X0 + PCB_W, PCB_Y0 + PCB_H
ENC_L, ENC_W = PCB_X1 + GAP + WALL, PCB_Y1 + GAP + WALL
STANDOFF_D, STANDOFF_H, PILOT = 6.0, 4.0, 2.5        # room for the through-hole leads under the board
PCB_Z = FLOOR + STANDOFF_H                           # board's bottom face
PCB_TOP = PCB_Z + PCB_T
HEADROOM = 12.0                                      # tallest: the bulk capacitors, 10.5 mm
INNER_TOP = PCB_TOP + HEADROOM
ENC_H = INNER_TOP + LID_T


def at(u, v):
    """A point given from the board's front-left corner, in the box's frame."""
    return round(PCB_X0 + u, 4), round(PCB_Y0 + v, 4)


INSET = 3.7
HOLES = [at(u, v) for u in (INSET, PCB_W - INSET) for v in (INSET, PCB_H - INSET)]    # M3
PITCH_T, PITCH_H = 5.0, 2.54
J1 = at(11.5, 4.15)                                  # 12 V terminal, pin 1 (+), wires to the front
J2 = at(PCB_W - 4.15, 24.5)                          # motor terminal, pin 1 (M-), wires to the right
J3 = at(3.5, 37.43)                                  # control header, pin 1 (3V3) at the back, pin 10 (GND) at the front

# KF301-5.0-2P, typical, in the footprint's frame (pin 1 at the origin, wires towards -Y): X, Y, height
TERMINAL = (-3.0, 7.5, -3.8, 4.0, 10.0)
WINDOW = 0.6                                         # around a terminal's face
SCREW_D = 5.0
SHUNT = (6.35, 3.18, 0.64)                           # Vishay WSK2512, typical: L, W, H
FUSE = (6.1, 2.69, 2.69)                             # Littelfuse 451, typical: L, W, H
WIRE = (4.0, 1.5, 7.0)                               # what goes into a terminal: width, lowest and highest point
DRIVER_D = 4.0                                       # screwdriver
HOUSING = (0.4, 2.6, 14.5)                           # jumper housings around J3: play at each end, bottom, height
SLOT = 1.6                                           # lid slot around the header's plastic (jumper housings 2.54 mm)
PAGE_ORIGIN = (100.0, 120.0)


def constraints():
    return {
        'units': 'mm', 'source': 'boards/motor_driver/enclosure.py', 'frame': {'origin': list(PAGE_ORIGIN), 'y': 'up'},
        'thickness': PCB_T,
        'outline': [[PCB_X0, PCB_Y0], [PCB_X1, PCB_Y0], [PCB_X1, PCB_Y1], [PCB_X0, PCB_Y1]],
        'holes': [{'ref': f'H{i}', 'at': list(p), 'footprint': 'MountingHole:MountingHole_3.2mm_M3', 'value': 'M3'}
                  for i, p in enumerate(HOLES, start=1)],
        'fixed': [
            {'ref': 'J1', 'at': list(J1), 'rot': 0, 'anchor': 'pad:1',
             'check': [{'pad': '2', 'at': [J1[0] + PITCH_T, J1[1]]}]},
            {'ref': 'J2', 'at': list(J2), 'rot': 90, 'anchor': 'pad:1',
             'check': [{'pad': '2', 'at': [J2[0], J2[1] + PITCH_T]}]},
            {'ref': 'J3', 'at': list(J3), 'rot': 0, 'anchor': 'pad:1',
             'check': [{'pad': '10', 'at': [J3[0], J3[1] - 9 * PITCH_H]}]},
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
    x0, x1, _, _, h = TERMINAL
    z0, z1 = PCB_TOP, PCB_TOP + h + WINDOW
    shell -= _box(J1[0] + x0 - WINDOW, J1[0] + x1 + WINDOW, 0, WALL, z0, z1)                     # 12 V, front wall
    shell -= _box(ENC_L - WALL, ENC_L, J2[1] + x0 - WINDOW, J2[1] + x1 + WINDOW, z0, z1)         # motor, right wall
    return shell


def lid():
    plate = _box(0, ENC_L, 0, ENC_W, INNER_TOP, ENC_H)
    half = PITCH_H / 2 + SLOT
    plate -= _box(J3[0] - half, J3[0] + half, J3[1] - 9 * PITCH_H - half, J3[1] + half, INNER_TOP, ENC_H)
    for n in (0, 1):
        plate -= _cyl(J1[0] + n * PITCH_T, J1[1], INNER_TOP, SCREW_D, LID_T)
        plate -= _cyl(J2[0], J2[1] + n * PITCH_T, INNER_TOP, SCREW_D, LID_T)
    return plate


def _placed(board, ref, shape):
    """A stand-in body, drawn in the footprint's own frame, where the board has the part."""
    from build123d import Pos, Rot
    r = next(r for r in board.rows if r['Ref'] == ref)
    return Pos(float(r['PosX']), float(r['PosY']), PCB_TOP) * Rot(0, 0, float(r['Rot'])) * shape


def model(board):
    items = board.items(z=PCB_Z) + [('Enclosure base', base()), ('Enclosure lid', lid())]
    x0, x1, y0, y1, h = TERMINAL
    bodies = {'J1': _box(x0, x1, y0, y1, 0, h), 'J2': _box(x0, x1, y0, y1, 0, h)}
    for ref, (length, width, height) in (('R1', SHUNT), ('F1', FUSE)):
        bodies[ref] = _box(-length / 2, length / 2, -width / 2, width / 2, 0, height)
    stand_ins = [ref for ref in bodies if ref not in board.parts]        # KiCad 10 has no model for these
    items += [(f'{ref} (stand-in, typical size)', _placed(board, ref, bodies[ref])) for ref in stand_ins]
    # what has to come in through the openings, from where the board has the connectors: a closed or shifted opening
    # is then an overlap
    width, low, high = WIRE
    for ref in ('J1', 'J2'):
        for n in (0, 1):
            x = n * PITCH_T
            items.append((f'Wire {n + 1} into {ref}', _placed(board, ref, _box(x - width / 2, x + width / 2, y0 - 12, y0, low, high))))
            items.append((f'Screwdriver {n + 1} over {ref}', _placed(board, ref, _cyl(x, 0, h, DRIVER_D, 30))))
    play, bottom, tall = HOUSING
    half = PITCH_H / 2 + play
    items.append(('Jumper housings', _placed(board, 'J3', _box(-half, half, -9 * PITCH_H - half, half, bottom, bottom + tall))))
    return {'items': items, 'stand_ins': stand_ins, 'allowed': [('Jumper housings', 'J3')]}       # the pins go into them


if __name__ == '__main__':
    from pcb_automation import mech
    (HERE / 'constraints.json').write_text(mech.dumps(constraints()), encoding='utf-8', newline='\n')
    print(f'wrote {HERE / "constraints.json"}')

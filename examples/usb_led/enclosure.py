"""The example board's enclosure, reduced to the numbers the board depends on.

A stand-in for a CAD model (build123d, FreeCAD, ...): a real one would compute the same numbers from
its solids. Its job here is to write `constraints.json`, the one file the board is laid out from:

    python examples/usb_led/enclosure.py          rewrite examples/usb_led/constraints.json

All positions are in the enclosure's frame, in mm: X to the right, Y towards the back wall, origin
at the enclosure's outer front-left corner. The board's drill origin is that corner, so gerbers,
the placement file and the board STEP are in the enclosure's frame too.
"""

import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------------- the enclosure
ENC_L, ENC_W = 38.0, 46.0            # outer X, Y
WALL = 2.0
GAP = 0.5                            # between the walls and the board
PCB_T = 1.6
PCB_X0, PCB_Y0 = WALL + GAP, WALL + GAP
PCB_X1, PCB_Y1 = ENC_L - WALL - GAP, ENC_W - WALL - GAP
CORNER = 3.0                         # chamfer at the two back corners, clears the lid's screw bosses

HOLE_INSET = 3.5                     # M2 screws into the base, front corners and back centre line
HOLES = [(PCB_X0 + HOLE_INSET, PCB_Y0 + HOLE_INSET), (PCB_X1 - HOLE_INSET, PCB_Y0 + HOLE_INSET),
         (PCB_X0 + HOLE_INSET, PCB_Y1 - 6.0), (PCB_X1 - HOLE_INSET, PCB_Y1 - 6.0)]

USB_X = ENC_L / 2                    # receptacle on the front wall, centred
USB_FACE_Y = WALL                    # its face flush with the inside of the front wall
USB_FACE_TO_ORIGIN = 3.70            # HRO TYPE-C-31-M-12: front edge to the footprint's origin

LED_Y = PCB_Y1 - 3.0                 # three light pipes in the lid, in a row along the back
LED_X = (ENC_L / 2 - 6.0, ENC_L / 2, ENC_L / 2 + 6.0)

SWD_X = PCB_X1 - 3.0                 # programming header behind a slot in the right wall, pin 1 at the front
SWD_Y1 = 16.0
SWD_PITCH = 2.54

BOSS = (ENC_L / 2 - 2.5, 26.5, ENC_L / 2 + 2.5, 31.5)   # a lid boss comes down to 1 mm above the board here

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


if __name__ == '__main__':
    sys.path.insert(0, str(HERE.parents[1] / 'src'))
    from pcb_automation import mech
    (HERE / 'constraints.json').write_text(mech.dumps(constraints()), encoding='utf-8', newline='\n')
    print(f'wrote {HERE / "constraints.json"}')

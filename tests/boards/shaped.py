"""A board that is no rectangle: rounded corners, one sloped edge, and three cut-outs the router has to go round. The long slot
lies between the supply header and the LEDs, so every track of the board has to pass one of its ends."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import C, LED, R, ROUTE, header, model  # noqa: E402

from pcb_automation.intent import Design  # noqa: E402

CONSTRAINTS = {
    'units': 'mm', 'frame': {'origin': [100, 100], 'y': 'up'},
    'outline': {'points': [[0, 0], [34, 0], [40, 10], [40, 26], [0, 26]], 'radius': 3},
    'cutouts': [{'slot': [[12, 6], [12, 20]], 'width': 3},
                {'rect': [20, 10, 26, 16], 'radius': 1},
                {'circle': [33, 20], 'diameter': 5}],
    'holes': [{'ref': 'H1', 'at': [4, 4], 'footprint': 'MountingHole:MountingHole_2.2mm_M2'}],
}
SETUP, MODEL, FAB_REFS = {'layers': 2}, 'model', [R, C, LED]


def design():
    d = Design('shaped', title='A shaped board')
    d.rail('GND', '+5V')
    d.part('J1', 'Connector_Generic:Conn_01x04', '5V', header(4), {1: '+5V', 2: 'GND', 3: 'IN1', 4: 'IN2'})
    d.not_assembled('J1')
    d.part('C1', 'Device:C', '1uF', C, {1: '+5V', 2: 'GND'}, LCSC='C15849', MPN='CL10A105KB8NNNC')
    for i in (1, 2):
        d.part(f'R{i}', 'Device:R', '1k', R, {1: f'IN{i}', 2: f'L{i}'}, LCSC='C21190', MPN='0603WAF1001T5E')
        d.part(f'D{i}', 'Device:LED', 'red', LED, {1: 'GND', 2: f'L{i}'}, LCSC='C2286', MPN='KT-0603R')
    d.power_flag('+5V', 'GND')
    return d.validate()


def layout(board):
    board.put('J1', 5, 13)
    board.put('D1', 32, 13)
    board.put('D2', 16.5, 13, rot=90)
    board.place_near('R1', 23, 13)          # in the middle of the square cut-out: the packer has to look beside it
    board.place_near('R2', *board.pad_xy('D2', 2))
    board.place_near('C1', 33, 20)          # and of the round one

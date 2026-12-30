"""A round board with a hole in its middle."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import LED, R, ROUTE, header, model  # noqa: E402

from pcb_automation.intent import Design  # noqa: E402

CONSTRAINTS = {'units': 'mm', 'frame': {'origin': [100, 100], 'y': 'up'},
               'outline': {'circle': [0, 0], 'diameter': 30}, 'cutouts': [{'circle': [0, 0], 'diameter': 8}]}
SETUP, MODEL, FAB_REFS = {'layers': 2}, 'model', [R, LED]


def design():
    d = Design('round', title='A round board')
    d.rail('GND', '+5V')
    d.part('J1', 'Connector_Generic:Conn_01x02', '5V', header(2), {1: '+5V', 2: 'GND'})
    d.not_assembled('J1')
    for i in (1, 2, 3):
        d.part(f'R{i}', 'Device:R', '1k', R, {1: '+5V', 2: f'L{i}'}, LCSC='C21190', MPN='0603WAF1001T5E')
        d.part(f'D{i}', 'Device:LED', 'red', LED, {1: 'GND', 2: f'L{i}'}, LCSC='C2286', MPN='KT-0603R')
    d.power_flag('+5V', 'GND')
    return d.validate()


def layout(board):
    board.put('J1', -9, 0)
    for i, (x, y) in enumerate(((0, 9), (9, 0), (0, -9)), start=1):
        board.put(f'D{i}', x, y)
        board.place_near(f'R{i}', x, y)

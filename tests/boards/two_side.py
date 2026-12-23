"""Parts on both sides: an LED and its resistor on each, and a capacitor on the back right under a resistor."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import C, LED, R, ROUTE, box, header, model  # noqa: E402

from pcb_automation.intent import Design  # noqa: E402

CONSTRAINTS, SETUP, MODEL = box(24, 16), {'layers': 2}, 'model'
FAB_REFS = [R, C, LED]


def design():
    d = Design('two_side', title='Parts on both sides')
    d.rail('GND', '+5V')
    d.part('J1', 'Connector_Generic:Conn_01x02', '5V', header(2), {1: '+5V', 2: 'GND'})
    d.not_assembled('J1')
    d.part('C1', 'Device:C', '1uF', C, {1: '+5V', 2: 'GND'}, LCSC='C15849', MPN='CL10A105KB8NNNC',
           Notes='do not wash')
    for i, net in ((1, 'LA'), (2, 'LB')):
        d.part(f'R{i}', 'Device:R', '1k', R, {1: '+5V', 2: net}, LCSC='C21190', MPN='0603WAF1001T5E')
        d.part(f'D{i}', 'Device:LED', 'red', LED, {1: 'GND', 2: net}, LCSC='C2286', MPN='KT-0603R')
    d.power_flag('+5V', 'GND')
    return d.validate()


def layout(board):
    board.put('J1', 4, 8)
    board.put('R1', 12, 11)
    board.put('D1', 18, 11)
    board.put('C1', 12, 11, at='origin', side='back')
    board.put('R2', 12, 5, side='back')
    board.place_near('D2', 18, 5, side='back')
    board.text('front', 5, 14)
    board.text('back', 5, 14, side='back')

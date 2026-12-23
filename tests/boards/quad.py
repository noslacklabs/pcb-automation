"""A symbol of several units: an LM324, four amplifiers and a supply unit."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import C, ROUTE, RULES, box, header, model  # noqa: E402

from pcb_automation.intent import Design  # noqa: E402

CONSTRAINTS, SETUP, MODEL = box(30, 22), {'layers': 2, 'rules': RULES}, 'model'


def design(name='quad'):
    d = Design(name)
    d.rail('GND', '+5V')
    d.part('J1', 'Connector_Generic:Conn_01x06', 'io', header(6),
           {1: '+5V', 2: 'GND', 3: 'IN', 4: 'O1', 5: 'O2', 6: 'O3'})
    d.not_assembled('J1')
    d.part('U1', 'Amplifier_Operational:LM324', 'LM324', 'Package_SO:SOIC-14_3.9x8.7mm_P1.27mm',
           {1: 'O1', 2: 'O1', 3: 'IN', 4: '+5V', 5: 'O1', 6: 'O2', 7: 'O2', 8: 'O3', 9: 'O3', 10: 'O2', 11: 'GND',
            12: 'O3', 13: 'O4', 14: 'O4'})
    d.consign('U1')
    d.part('C1', 'Device:C', '1uF', C, {1: '+5V', 2: 'GND'}, LCSC='C15849')
    d.power_flag('+5V', 'GND')
    return d.validate()


def layout(board):
    board.put('J1', 4, 11)
    board.put('U1', 18, 11)
    board.place_near('C1', *board.pad_xy('U1', 4))

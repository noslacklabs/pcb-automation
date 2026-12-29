"""Two grounds: the amplifiers have a quiet one, AGND, on their own part of the board. It meets GND in a net tie."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import C, LED, R, box, header, model  # noqa: E402

from pcb_automation.intent import Design  # noqa: E402

CONSTRAINTS, SETUP, MODEL = box(40, 22), {'layers': 2}, 'model'
ROUTE = {'engine': 'copper', 'gap_track': (0.2, 0.15),
         'ground': [{'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 5.0, 'pads': 'solid_smd'},
                    {'net': 'AGND', 'area': {'rect': [18, 1, 39, 21]}, 'stitch': 5.0, 'pads': 'solid_smd'}]}


def design():
    d = Design('grounds', title='Two grounds')
    d.rail('GND', 'AGND', '+5V')
    d.part('J1', 'Connector_Generic:Conn_01x06', 'io', header(6),
           {1: '+5V', 2: 'GND', 3: 'IN', 4: 'O1', 5: 'O2', 6: 'LED'})
    d.not_assembled('J1')
    d.part('U1', 'Amplifier_Operational:LM324', 'LM324', 'Package_SO:SOIC-14_3.9x8.7mm_P1.27mm',
           {1: 'O1', 2: 'O1', 3: 'IN', 4: '+5V', 5: 'O1', 6: 'O2', 7: 'O2', 8: 'O3', 9: 'O3', 10: 'AGND', 11: 'AGND',
            12: 'AGND', 13: 'O4', 14: 'O4'})
    d.consign('U1')
    d.part('C1', 'Device:C', '1uF', C, {1: '+5V', 2: 'AGND'}, LCSC='C15849')
    d.part('C2', 'Device:C', '1uF', C, {1: '+5V', 2: 'GND'}, LCSC='C15849')
    d.part('R1', 'Device:R', '1k', R, {1: 'LED', 2: 'LED_A'}, LCSC='C21190')
    d.part('D1', 'Device:LED', 'red', LED, {1: 'GND', 2: 'LED_A'}, LCSC='C2286')
    d.part('NT1', 'Device:NetTie_2', 'NetTie_2', 'NetTie:NetTie-2_SMD_Pad0.5mm', {1: 'GND', 2: 'AGND'})
    d.not_assembled('NT1')
    d.power_flag('+5V', 'GND', 'AGND')
    return d.validate()


def layout(board):
    board.put('J1', 4, 11)
    board.put('U1', 28, 11)
    board.put('NT1', 17.9, 5)                   # on the border of the two
    board.place_near('C1', *board.pad_xy('U1', 4))
    board.place_near('C2', *board.pad_xy('J1', 1))
    board.put('D1', 13, 17)
    board.place_near('R1', *board.pad_xy('D1', 2))

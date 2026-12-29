"""Six layers: ground on In1 and In4, the 5 V supply on In2, In3 for signals."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quad  # noqa: E402
from common import ROUTE, box, model  # noqa: E402

CONSTRAINTS, MODEL = box(30, 22), 'model'
SETUP = {'layers': 6, 'planes': ['In1.Cu', 'In2.Cu', 'In4.Cu'],
         'layer_names': {'In1.Cu': 'In1.GND', 'In2.Cu': 'In2.5V', 'In4.Cu': 'In4.GND'}}


def design():
    return quad.design('planes6')


def layout(board):
    board.pour('GND', 'In1_Cu')
    board.pour('+5V', 'In2_Cu')
    board.pour('GND', 'In4_Cu')
    quad.layout(board)

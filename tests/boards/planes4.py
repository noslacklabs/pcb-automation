"""Four layers with two planes: ground on In1, the 5 V supply on In2."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import quad  # noqa: E402
from common import ROUTE, RULES, box, model  # noqa: E402

CONSTRAINTS, MODEL = box(30, 22), 'model'
SETUP = {'layers': 4, 'planes': ['In1.Cu', 'In2.Cu'], 'rules': RULES,
         'layer_names': {'In1.Cu': 'In1.GND', 'In2.Cu': 'In2.5V'}}


def design():
    return quad.design('planes4')


def layout(board):
    board.pour('GND', 'In1_Cu')
    board.pour('+5V', 'In2_Cu')
    quad.layout(board)

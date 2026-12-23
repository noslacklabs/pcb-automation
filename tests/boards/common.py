"""What the small capability boards share."""

R, C, LED = ('Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric', 'LED_SMD:LED_0603_1608Metric')
RULES = {'min_track': 0.127, 'min_clearance': 0.127, 'min_via': 0.45, 'min_drill': 0.2, 'copper_edge': 0.3,
         'hole_to_hole': 0.25, 'hole_clearance': 0.2}
ROUTE = {'engine': 'copper', 'gap_track': (0.2, 0.15),
         'ground': {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 5.0, 'pads': 'solid_smd'}}


def header(n):
    return f'Connector_PinHeader_2.54mm:PinHeader_1x{n:02d}_P2.54mm_Vertical'


def box(w, h):
    return {'units': 'mm', 'frame': {'origin': [100, 100], 'y': 'up'}, 'outline': [[0, 0], [w, 0], [w, h], [0, h]]}


def model(board):
    """No enclosure: the board and its parts against each other."""
    return {'items': board.items(), 'allowed': [], 'stand_ins': []}

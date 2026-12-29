"""Template board: a power header lighting an LED, in a box. Copy this folder to boards/<name>/ and change it.

    python -m pcb_automation build boards/<name>/board.py

The pipeline reads the names below (see pcb_automation/pipeline.py for the full list): design(),
CONSTRAINTS, layout(board), SETUP, ROUTE, MODEL, OUTPUT, and optionally CURRENTS, FAB_REFS, FILES, DRU.
"""

from pathlib import Path

from pcb_automation.intent import Design

HERE = Path(__file__).resolve().parent
R0603, C0603 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric'


def design():
    d = Design('template_led', title='Header-powered LED')       # the name is the project folder's name
    d.rail('GND', '+5V')                                          # supply nets, drawn as power symbols

    # every pin by its number (pcba part <symbol>), on a net or None for a deliberate no-connect
    d.part('J1', 'Connector_Generic:Conn_01x02', '5V in', 'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical',
           {1: '+5V', 2: 'GND'})
    d.not_assembled('J1')                                         # soldered by hand: DNP, no LCSC number needed
    d.part('C1', 'Device:C', '1uF', C0603, {1: '+5V', 2: 'GND'}, LCSC='C15849')
    d.part('R1', 'Device:R', '1k', R0603, {1: '+5V', 2: 'LED_A'}, LCSC='C21190')
    d.part('D1', 'Device:LED', 'red', 'LED_SMD:LED_0603_1608Metric', {1: 'GND', 2: 'LED_A'}, LCSC='C2286')
    d.volts(**{'+5V': 5.5})                                       # its highest voltage: C1's rating is checked against it
    d.power_flag('+5V', 'GND')                                    # fed from a connector: ERC needs a PWR_FLAG
    return d.validate()


# the design rules are the fab's (fabs.py); net classes are (track, clearance, via diameter, via drill) in mm
FAB = 'jlcpcb'                       # or 'pcbway', 'oshpark', or a JSON file next to this one
SETUP = {
    'layers': 2,
    'netclasses': {'Default': (0.2, 0.15, 0.6, 0.3), 'Power': (0.3, 0.15, 0.8, 0.4)},
    'class_nets': {'GND': 'Power', '+5V': 'Power'},
    'title': {'title': 'Header-powered LED', 'rev': '1', 'comments': ['Generated from board.py']},
}
GROUND = {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 5.0, 'pads': 'solid_smd'}
FAB_REFS = ['Resistor_SMD:*', 'Capacitor_SMD:*']    # small parts: reference on the silkscreen only where it fits


def layout(board):
    """Place what the enclosure does not fix (J1 and D1 are fixed by constraints.json). Runs in KiCad's Python."""
    board.place_near('C1', *board.pad_xy('J1', 1))               # bulk capacitor at the supply's entry
    board.place_near('R1', *board.pad_xy('D1', 2))               # series resistor beside the LED's anode


CONSTRAINTS = 'constraints.json'     # written by enclosure.py
ROUTE = {'engine': 'copper', 'ground': GROUND, 'gap_track': (0.2, 0.15)}
MODEL = 'enclosure.py:model'
OUTPUT = 'boards'                    # <scratch>/boards/<design name>

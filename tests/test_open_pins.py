"""An open pin whose name has a '/' (SWO/TDO): on the board KiCad writes its net with '{slash}'.

Found by a session that used the skill: the layout named the net as KiCad's netlist spells it, and the
schematic-parity check took it for another net. The report did not say so either. A small real board.
"""

import pytest

from pcb_automation import kicad, pipeline

SCRIPT = '''
from pcb_automation.intent import Design

CONSTRAINTS = {{'units': 'mm', 'frame': {{'origin': [100, 100], 'y': 'up'}}, 'outline': [[0, 0], [20, 0], [20, 15], [0, 15]]}}
SETUP = {{'layers': 2}}


def design():
    d = Design('slash')
    d.rail('GND', '+3V3')
    d.part('J1', 'Connector:Conn_ARM_JTAG_SWD_10', 'SWD', 'Connector_PinHeader_2.54mm:PinHeader_2x05_P2.54mm_Vertical',
           {{1: '+3V3', 2: 'SWDIO', 3: 'GND', 4: 'SWCLK', 5: 'GND', 6: None, 7: None, 8: None, 9: 'GND', 10: 'NRST'}})
    for i, net in enumerate(('SWDIO', 'SWCLK', 'NRST'), start=1):
        d.part(f'R{{i}}', 'Device:R', '10k', 'Resistor_SMD:R_0603_1608Metric', {{1: net, 2: '+3V3'}}, LCSC='C25804')
    d.not_assembled('J1')
    d.power_flag('+3V3', 'GND')
    return d.validate()


def layout(board):
    board.put('J1', 6, 8)
    for i in (1, 2, 3):
        board.put(f'R{{i}}', 15, 3 + 3 * i)
    if {plain}:                       # the net's name as the netlist spells it, which is what the layout used to do
        pad = next(p for p in board.fp['J1'].Pads() if p.GetNumber() == '6')
        pad.SetNet(board.net('unconnected-(J1-SWO/TDO-Pad6)'))
'''


def test_the_netlists_spelling_becomes_the_boards():
    assert kicad.board_net('unconnected-(J1-SWO/TDO-Pad6)') == 'unconnected-(J1-SWO{slash}TDO-Pad6)'
    assert kicad.board_net('/MCU/NRST') == '/MCU/NRST'          # a sheet path keeps its '/'
    assert kicad.board_net('unconnected-(U1-NC-Pad4)') == 'unconnected-(U1-NC-Pad4)'


@pytest.mark.copper
def test_an_open_pin_with_a_slash_in_its_name_passes_and_its_plain_spelling_is_named(tmp_path):
    good, bad = tmp_path / 'good.py', tmp_path / 'bad.py'
    good.write_text(SCRIPT.format(plain=False), encoding='utf-8')
    bad.write_text(SCRIPT.format(plain=True), encoding='utf-8')
    report = pipeline.run(good, out=tmp_path, stages=['schematic', 'layout'], redraw=False)
    assert report['ok'] and report['stages']['layout']['drc']['parity'] == 0, pipeline.summary(report)
    # Mutation: the plain spelling fails the gate, and the report names the pad
    report = pipeline.run(bad, out=tmp_path, stages=['layout'])
    assert report['stopped_at'] == 'layout' and report['stages']['layout']['drc']['parity'] == 1
    text = pipeline.summary(report)
    assert '- DRC parity net_conflict' in text and 'SWO' in text, text

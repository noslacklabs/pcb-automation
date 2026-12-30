"""The acceptance boards (docs/acceptance.md): each through every stage, and each with one deliberate fault.

The boards were designed by fresh sessions with the skill alone. A change to the engine has to keep all of them passing.
The faults are put into a copy of the board's folder; each is one a person could make, and a different gate stops it.
"""

import json
import shutil
from pathlib import Path

import pytest

from pcb_automation import mech, pipeline

BOARDS = Path(__file__).resolve().parents[1] / 'boards'
NAMES = ['motor_driver', 'sensor_node', 'rp2040_board']


@pytest.mark.parametrize('name', NAMES)
def test_the_check_has_nothing_to_say(name):
    report = pipeline.run(BOARDS / name / 'board.py', stages=['check'])['stages']['check']
    assert report['ok'] and report['unproven'] == [] and report['problems'] == []


@pytest.mark.parametrize('name', NAMES)
def test_the_committed_constraints_are_the_enclosures(name):
    """constraints.json is written by enclosure.py; an edit to one and not the other would move the board in its box."""
    constraints = pipeline.load(BOARDS / name / 'enclosure.py').constraints()
    assert json.loads((BOARDS / name / 'constraints.json').read_text(encoding='utf-8')) == json.loads(mech.dumps(constraints))


def test_the_motor_drivers_circuit_keeps_what_the_drawings_showed():
    """The bridge's datasheet forbids an open CS pin (table 1). Q1 and Q2 stand source to source with a capacitor from source
    to gate: turned the other way, or without it, plugging in a stiff 12 V supply charges C1 and C2 at once (docs/datasheets.md)."""
    parts = pipeline.Board(BOARDS / 'motor_driver' / 'board.py').m.design().parts
    pins = {ref: {str(n): net for n, net in parts[ref].pins.items()} for ref in ('U1', 'R16', 'Q1', 'Q2', 'C9')}
    assert pins['U1']['8'] is not None and set(pins['R16'].values()) == {pins['U1']['8'], 'GND'}
    assert (pins['Q1']['5'], pins['Q1']['1'], pins['Q2']['1'], pins['Q2']['5']) == ('VIN_F', 'VPROT', 'VPROT', '+12V')
    assert pins['Q1']['4'] == pins['Q2']['4'] and set(pins['C9'].values()) == {'VPROT', pins['Q1']['4']}


# ---------------------------------------------------------------------- every stage
EXPECTED = {        # parts placed by the fab, without its number, stand-in bodies
    'motor_driver': (34, [], ['F1', 'J1', 'J2', 'R1']),
    'sensor_node': (14, [], ['U2']),
    'rp2040_board': (34, [], ['J1', 'SW1', 'SW2']),
}


@pytest.mark.copper
@pytest.mark.cad
@pytest.mark.parametrize('name', NAMES)
def test_the_board_passes_every_gate(name, tmp_path):
    report = pipeline.run(BOARDS / name / 'board.py', out=tmp_path)
    assert report['ok'], (report['stopped_at'], json.dumps(report['stages'][report['stopped_at']], default=str)[:2000])
    s = report['stages']
    assert (s['schematic']['erc']['errors'], s['schematic']['erc']['warnings'], s['schematic']['parity']['differences']) == (0, 0, 0)
    assert (s['route']['drc']['errors'], s['route']['drc']['unrouted'], s['route']['drc']['parity']) == (0, 0, 0)
    assert s['route']['locked_copper']['survived'] and s['route']['finish']['vias_in_pads'] == []
    placed, bare, stand_ins = EXPECTED[name]
    assert s['fab']['placed'] == placed and sorted(s['fab']['without_number']) == bare
    assert s['interference']['overlaps'] == [] and sorted(s['interference']['stand_ins']) == stand_ins


# ---------------------------------------------------------------------- one deliberate fault each
def broken(name, tmp_path, file, was, now, *more):
    folder = tmp_path / name
    shutil.copytree(BOARDS / name, folder, ignore=shutil.ignore_patterns('__pycache__'))
    for file, was, now in [(file, was, now), *more]:
        text = (folder / file).read_text(encoding='utf-8')
        assert text.count(was) == 1, f'{was!r} is {text.count(was)} times in {file}'
        (folder / file).write_text(text.replace(was, now), encoding='utf-8')
    return pipeline.run(folder / 'board.py', out=tmp_path / 'out', redraw=False)


@pytest.mark.copper
def test_a_part_number_of_another_value_stops_the_motor_driver(tmp_path):
    """Mutation: the 10k resistors carry the number of a 1k one. The board would be built, with the wrong pull-ups."""
    report = broken('motor_driver', tmp_path, 'board.py', "'10k': 'C25804'", "'10k': 'C21190'")
    assert report['stopped_at'] == 'schematic'
    assert report['stages']['schematic']['part_numbers']['mismatches']


@pytest.mark.copper
def test_a_supply_plane_that_is_not_poured_stops_the_rp2040_board(tmp_path):
    """Mutation: In2 is reserved for +3V3 and left empty."""
    report = broken('rp2040_board', tmp_path, 'board.py', "    board.pour('+3V3', 'In2_Cu')\n", '')
    assert report['stopped_at'] == 'layout'
    assert any(p.startswith('In2.Cu is declared as a plane') for p in report['stages']['layout']['problems'])


@pytest.mark.copper
@pytest.mark.cad
def test_a_board_without_its_cut_corners_does_not_fit_the_sensor_nodes_box(tmp_path):
    """Mutation: the outline is a plain rectangle, with the same bounding box. The lid's screw posts stand in its corners."""
    board = ('constraints.json', '[[2.5, 2.5], [39.5, 2.5], [46.5, 9.5], [46.5, 32.5], [9.5, 32.5], [2.5, 25.5]]',
             '[[2.5, 2.5], [46.5, 2.5], [46.5, 32.5], [2.5, 32.5]]')
    report = broken('sensor_node', tmp_path / 'one', *board)            # the constraints only: the enclosure script says otherwise
    assert report['stopped_at'] == 'check' and 'not what the enclosure script gives now' in str(report['stages']['check']['problems'])
    script = ('enclosure.py', """[[PCB_X0, PCB_Y0], [PCB_X1 - c, PCB_Y0], [PCB_X1, PCB_Y0 + c], [PCB_X1, PCB_Y1],
                    [PCB_X0 + c, PCB_Y1], [PCB_X0, PCB_Y1 - c]]""",
              '[[PCB_X0, PCB_Y0], [PCB_X1, PCB_Y0], [PCB_X1, PCB_Y1], [PCB_X0, PCB_Y1]]')
    report = broken('sensor_node', tmp_path / 'both', *board, script)
    assert report['stopped_at'] == 'interference'
    assert {(h['a'], h['b']) for h in report['stages']['interference']['overlaps']} == {('Main PCB', 'Enclosure base')}

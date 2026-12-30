"""The mechanical constraints file: what is accepted, what is refused, and the example's committed file. No KiCad needed."""

import copy
import importlib.util
import json
from pathlib import Path

import pytest

from pcb_automation import mech

ROOT = Path(__file__).resolve().parents[1]
GOOD = {
    'frame': {'origin': [100, 120], 'y': 'up'},
    'outline': [[0, 0], [30, 0], [30, 20], [0, 20]],
    'holes': [{'ref': 'H1', 'at': [3, 3], 'footprint': 'MountingHole:MountingHole_2.2mm_M2'}],
    'fixed': [{'ref': 'J1', 'at': [15, 5], 'rot': 180, 'anchor': 'pad:A6', 'check': [{'pad': 'B6', 'at': [14, 5]}]}],
    'keepouts': [{'name': 'boss', 'rect': [10, 10, 12, 12], 'no': ['footprints', 'vias']}],
}


def enclosure():
    spec = importlib.util.spec_from_file_location('example_enclosure', ROOT / 'examples' / 'usb_led' / 'enclosure.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_good_file_is_accepted_and_defaults_are_filled_in():
    c = mech.validate(GOOD)
    assert c['units'] == 'mm' and c['thickness'] == 1.6
    assert c['fixed'][0] == {'ref': 'J1', 'at': [15.0, 5.0], 'rot': 180.0, 'anchor': 'pad:A6', 'side': 'front',
                             'check': [{'pad': 'B6', 'at': [14.0, 5.0]}]}
    assert c['keepouts'][0]['layers'] == ['F.Cu'] and c['holes'][0]['value'] == ''
    assert mech.validate({'outline': GOOD['outline']})['frame'] == {'origin': [0.0, 0.0], 'y': 'down'}


def broken(**changes):
    c = copy.deepcopy(GOOD)
    c.update(changes)
    return c


@pytest.mark.parametrize('bad, said', [
    (broken(outline=[[0, 0], [30, 0]]), 'outline'),
    (broken(outline=[[0, 0], [10, 0], [20, 0]]), 'outline'),                       # three points on a line: no area
    (broken(units='inch'), 'units'),
    (broken(frame={'origin': [0, 0], 'y': 'sideways'}), 'frame.y'),
    (broken(frame={'origin': [0]}), 'frame.origin'),
    (broken(thickness=0), 'thickness'),
    (broken(colour='green'), 'unknown keys: colour'),
    (broken(holes=[{'at': [1, 1]}]), '"ref"'),
    (broken(holes=[{'ref': 'H1', 'at': [1]}]), 'hole H1'),
    (broken(fixed=[{'ref': 'H1', 'at': [1, 1]}]), 'H1 appears twice'),             # once as a hole, once as a part
    (broken(fixed=[{'ref': 'J1', 'at': [1, 1], 'anchor': 'corner'}]), 'anchor'),
    (broken(fixed=[{'ref': 'J1', 'at': [1, 1], 'side': 'left'}]), 'side'),
    (broken(fixed=[{'ref': 'J1', 'at': [1, 1], 'check': [{'pad': '1', 'at': 'here'}]}]), 'J1 check'),
    (broken(keepouts=[{'rect': [5, 5, 1, 9]}]), 'rect'),
    (broken(keepouts=[{'rect': [1, 1, 5, 5], 'no': ['silk']}]), '"no"'),
    ([GOOD], 'one JSON object'),
])
def test_a_broken_file_is_refused_with_the_reason(bad, said):
    with pytest.raises(mech.MechError, match=said):
        mech.validate(bad)


def test_the_file_round_trips_with_one_item_per_line(tmp_path):
    text = mech.dumps(GOOD)
    (tmp_path / 'constraints.json').write_text(text, encoding='utf-8')
    assert mech.load(tmp_path / 'constraints.json') == mech.validate(GOOD)
    assert {'cutouts': [], **json.loads(text)} == mech.validate(GOOD)            # a file without cut-outs does not mention them
    assert sum(line.startswith('  {"ref"') for line in text.splitlines()) == 2      # one hole, one fixed part
    (tmp_path / 'bad.json').write_text('{"outline": [', encoding='utf-8')
    with pytest.raises(mech.MechError, match='not JSON'):
        mech.load(tmp_path / 'bad.json')


def test_positions_carry_no_float_noise():
    c = mech.validate(broken(fixed=[{'ref': 'J1', 'at': [0.1 + 0.2, 5.7 + 4.045]}]))
    assert c['fixed'][0]['at'] == [0.3, 9.745]


def test_constants_of_a_cad_script_are_read_without_importing_it(tmp_path):
    script = tmp_path / 'model.py'
    script.write_text('import build123d as bd\n'                   # not installed here: the script is never imported
                      'ENC_L, ENC_W = 196.0, 126.0\nWALL = 2.5\n'
                      'PCB_X1 = ENC_L - WALL - 0.5\n'
                      'HOLES = [(18.0, 7.0), (ENC_L - 18.0, 7.0)]\n'
                      'RULES = dict(min_track=0.127, edge=WALL / 5)\n'
                      'BODY = bd.Box(ENC_L, ENC_W, 20)\n'           # needs the CAD library: skipped
                      'VOLUME = BODY.volume\n'
                      'def helper():\n    return 1\n', encoding='utf-8')
    k = mech.constants_of(script)
    assert k['PCB_X1'] == 193.0 and k['ENC_W'] == 126.0 and k['HOLES'][1] == (178.0, 7.0)
    assert k['RULES'] == {'min_track': 0.127, 'edge': 0.5}
    assert 'BODY' not in k and 'VOLUME' not in k and 'helper' not in k and 'bd' not in k


def test_constants_of_cannot_run_code(tmp_path):
    script = tmp_path / 'model.py'
    script.write_text("A = 1\nB = __import__('os').getcwd()\nC = open('x', 'w')\nD = A + 1\n", encoding='utf-8')
    assert mech.constants_of(script) == {'A': 1, 'D': 2}
    assert not (tmp_path / 'x').exists() and not Path('x').exists()


# ---------------------------------------------------------------------------------- the example
def test_the_examples_committed_constraints_are_what_its_enclosure_script_writes():
    """constraints.json is generated: a change to the enclosure without rewriting the file fails here."""
    committed = (ROOT / 'examples' / 'usb_led' / 'constraints.json').read_text(encoding='utf-8')
    assert committed == mech.dumps(enclosure().constraints())


def test_the_examples_constraints_describe_a_board_inside_its_enclosure():
    e = enclosure()
    c = mech.validate(e.constraints())
    xs, ys = [p[0] for p in c['outline']], [p[1] for p in c['outline']]
    assert min(xs) == e.WALL + e.GAP and max(xs) == e.ENC_L - e.WALL - e.GAP          # a gap to every wall
    assert min(ys) == e.WALL + e.GAP and max(ys) == e.ENC_W - e.WALL - e.GAP
    assert c['frame'] == {'origin': [100.0, 120.0], 'y': 'up'}
    assert [h['ref'] for h in c['holes']] == ['H1', 'H2', 'H3', 'H4']
    assert [f['ref'] for f in c['fixed']] == ['J1', 'J2', 'D1', 'D2', 'D3']
    j1 = c['fixed'][0]
    assert j1['at'] == [e.ENC_L / 2, 5.7] and j1['check'] == [{'pad': 'A6', 'at': [18.75, 9.745]}]

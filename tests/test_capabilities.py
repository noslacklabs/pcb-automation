"""What the engine supports, one small board per feature, each through the whole pipeline.

docs/supported-boards.md calls a feature supported when a board here, or an acceptance board, covers it.
"""

import csv
import json
import re
from pathlib import Path

import pytest

from pcb_automation import pipeline, worker

pytestmark = [pytest.mark.copper, pytest.mark.cad]
BOARDS = Path(__file__).resolve().parent / 'boards'


def build(name, folder, fab=None):
    result = pipeline.run(BOARDS / f'{name}.py', out=folder, redraw=False, fab=fab)
    assert result['ok'], json.dumps(result.get('problems') or result, default=str)[:2000]
    return result['stages'], next(Path(folder).rglob('pipeline.json')).parent


def test_parts_on_both_sides(tmp_path):
    stages, out = build('two_side', tmp_path)
    assert stages['interference']['parts_with_body'] == 6 and stages['interference']['items'] == 7
    cpl = {r['Designator']: r['Layer'] for r in csv.DictReader((out / 'fab' / 'two_side-cpl.csv').open(encoding='utf-8'))}
    assert cpl == {'C1': 'Bottom', 'R2': 'Bottom', 'D2': 'Bottom', 'R1': 'Top', 'D1': 'Top'}
    assert stages['route']['finish']['silk_refs_moved'] >= 4              # the back's references are on its silkscreen
    texts = re.findall(r'\(gr_text "(\w+)".*?\(layer "([\w.]+)"', (out / 'two_side.kicad_pcb').read_text(encoding='utf-8'), re.S)
    assert sorted(texts) == [('back', 'B.SilkS'), ('front', 'F.SilkS')]
    assert '(title "Parts on both sides")' in (out / 'two_side.kicad_sch').read_text(encoding='utf-8')


def test_a_symbol_of_several_units(tmp_path):
    stages, _ = build('quad', tmp_path)
    assert stages['route']['drc']['errors'] == 0 and stages['schematic']['parity']['differences'] == 0


def test_two_planes_on_four_layers(tmp_path):
    stages, _ = build('planes4', tmp_path)
    assert stages['route']['drc']['errors'] == 0 and stages['fab']['ok']


def test_six_layers(tmp_path):
    stages, out = build('planes6', tmp_path)
    assert stages['check']['unproven'] == [] and stages['route']['tracks_on_plane_layers']['segments'] == 0
    assert len(list((out / 'fab' / 'gerbers').glob('*-In*'))) == 4


def test_two_grounds(tmp_path):
    stages, out = build('grounds', tmp_path)
    assert stages['check']['unproven'] == [] and stages['check']['notes'] == ['GND and AGND meet in NT1']
    copper = worker.call(f"{Path(__file__).with_name('pcb_jobs.py')}:fills", pcb=str(out / 'grounds.kicad_pcb'))
    quiet = copper['AGND F.Cu']
    assert quiet['box'] == pytest.approx([18, 1, 39, 21], abs=0.1) and quiet['pieces'] == 1 and quiet['area'] > 300
    assert copper['GND F.Cu']['area'] > 200 and copper['AGND B.Cu']['area'] > 300


def test_grounds_that_meet_in_a_second_place_are_a_short(tmp_path):
    """Mutation: a track of GND into the quiet part, by hand, onto a pad of AGND."""
    script = tmp_path / 'grounds.py'
    text = (BOARDS / 'grounds.py').read_text(encoding='utf-8').replace('Path(__file__).resolve().parent', repr(str(BOARDS)))
    script.write_text(text + """    from pcb_automation.board import add_track
    page = board.frame.page
    add_track(board.b, board.net('GND'), page(13, 11), page(*board.pad_xy('U1', 11)), 0, 0.2, locked=True)
""", encoding='utf-8')
    result = pipeline.run(script, out=tmp_path / 'out', redraw=False)
    assert result['stopped_at'] == 'layout' and 'shorting_items' in pipeline.summary(result), pipeline.summary(result)


def test_rounded_and_sloped_edges_and_cut_outs(tmp_path):
    stages, out = build('shaped', tmp_path)
    assert stages['check']['unproven'] == [] and stages['layout']['mech']['cutouts'] == 3
    edge = (out / 'fab' / 'gerbers' / 'shaped-Edge_Cuts.gm1').read_text(encoding='utf-8')
    assert 'G02*' in edge or 'G03*' in edge                 # arcs reach the fab as arcs


def test_a_round_board(tmp_path):
    stages, _ = build('round', tmp_path)
    assert stages['fab']['outline_expected'] == [-15, -15, 15, 15]


FAULTS = [
    # a cut-out is lost on the way: KiCad has nothing against the board, the box would
    ("for s in [s for s in board.b.GetDrawings() if s.GetShape() == __import__('pcbnew').SHAPE_T_CIRCLE]: board.b.Remove(s)",
     'fab', 'the constraints ask for a cut-out that the board has not, around (33.00, 20.00)'),
    # one that nobody asked for
    ("board.cutout({'circle': [35, 8], 'diameter': 2})", 'fab', 'the board has a cut-out that the constraints do not ask for, around (35.00, 8.00)'),
    # a track by hand across the long slot
    ("__import__('pcb_automation.recipes', fromlist=['x']).lay(board, 'IN1', [board.pad_xy('J1', 3), (14.5, board.pad_xy('J1', 3)[1])])",
     'layout', 'copper_edge_clearance'),
    # a part over the edge of the round one
    ("board.put('C1', 33, 17.5)", 'layout', 'copper_edge_clearance'),
]


@pytest.mark.parametrize('line, stage, says', FAULTS)
def test_a_fault_at_a_cut_out_is_caught(tmp_path, line, stage, says):
    """Mutation: the shaped board with one more line in its layout."""
    script = tmp_path / 'shaped.py'
    text = (BOARDS / 'shaped.py').read_text(encoding='utf-8').replace('Path(__file__).resolve().parent', repr(str(BOARDS)))
    script.write_text(text + f'    {line}\n', encoding='utf-8')
    result = pipeline.run(script, out=tmp_path / 'out', redraw=False)
    assert result['stopped_at'] == stage and says in pipeline.summary(result), pipeline.summary(result)


# ---------------------------------------------------------------------------------- the same board for other fabs
def test_the_same_board_for_pcbway(tmp_path):
    stages, out = build('two_side', tmp_path, 'pcbway')
    bom = list(csv.DictReader((out / 'fab' / 'two_side-bom.csv').open(encoding='utf-8')))
    assert {r['Designator']: r['Mfg Part #'] for r in bom} == {'C1': 'CL10A105KB8NNNC', 'D1,D2': 'KT-0603R', 'R1,R2': '0603WAF1001T5E'}
    assert {r['Designator']: r['Your Instructions / Notes'] for r in bom} == {'C1': 'do not wash', 'D1,D2': '', 'R1,R2': ''}
    centroid = list(csv.DictReader((out / 'fab' / 'two_side-cpl.csv').open(encoding='utf-8')))
    assert {r['Ref'] for r in centroid} == {'C1', 'D1', 'D2', 'R1', 'R2'} and stages['fab']['corrected'] == {}
    rules = json.loads((out / 'two_side.kicad_pro').read_text(encoding='utf-8'))['board']['design_settings']['rules']
    assert rules['min_track_width'] == 0.15 and rules['min_via_diameter'] == 0.5


def test_the_same_board_for_oshpark_which_assembles_nothing(tmp_path):
    stages, out = build('two_side', tmp_path, 'oshpark')
    assert stages['schematic']['part_numbers']['checked'] is False
    assert stages['fab']['files']['bom'] is None and stages['fab']['files']['cpl'] is None
    assert [f.name for f in (out / 'fab' / 'gerbers').glob('*.drl')] == ['two_side.drl']       # one drill file
    assert stages['interference']['parts_with_body'] == 6


def test_a_part_without_the_number_the_fab_orders_by_stops_the_build(tmp_path):
    """Mutation: quad's capacitor has an LCSC number and no manufacturer part number."""
    result = pipeline.run(BOARDS / 'quad.py', out=tmp_path, redraw=False, fab='pcbway')
    assert not result['ok'] and result['stopped_at'] == 'schematic'
    assert 'no manufacturer part number (MPN): C1 (C15849 is CL10A105KB8NNNC)' in pipeline.summary(result)

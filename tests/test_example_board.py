"""The example board from its declaration to a routed board, judged by KiCad: mechanics, recipes, routing.

One build serves the module. Every gate is then run against a deliberately broken copy (the tests
marked "Mutation"): the build must not pass when the board is wrong.
"""

import csv
import json
import shutil
from pathlib import Path

import pytest

from pcb_automation import fab, freerouting, interference, kicad, layout, mech, pipeline, route, worker

pytestmark = pytest.mark.copper
JOBS = Path(__file__).resolve().parent / 'pcb_jobs.py'
ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope='module')
def board():
    from conftest import load_example
    return load_example('usb_led')


@pytest.fixture(scope='module')
def built(board, tmp_path_factory):
    """The example as `pcba build examples/usb_led/board.py` leaves it (without the schematic redraw, to save time)."""
    report = board.build(tmp_path_factory.mktemp('board'), redraw=False)
    return Path(report['schematic']['project']), report


@pytest.fixture
def copy(built, tmp_path):
    """A copy of the built project that a test may break."""
    shutil.copytree(built[0], tmp_path / 'usb_led')
    return tmp_path / 'usb_led' / 'usb_led.kicad_pcb'


def test_every_stage_passes_its_gate(built):
    out, report = built
    assert report['ok'] and [report[stage]['ok'] for stage in pipeline.STAGES] == [True] * 6
    assert report['pipeline']['ran'] == list(pipeline.STAGES) and report['pipeline']['stopped_at'] is None
    assert (out / 'report.md').read_text(encoding='utf-8').startswith('# usb_led: PASS')
    saved = json.loads((out / 'pipeline.json').read_text(encoding='utf-8'))
    assert saved['ok'] and set(saved['stages']) == set(pipeline.STAGES)


def test_the_fab_pack_is_in_the_enclosure_frame_and_leaves_out_the_hand_soldered_header(built):
    out, report = built
    f = report['fab']
    assert f['ok'] and f['copper_layers'] == ['F.Cu', 'B.Cu'] and f['gerber_files'] == 14
    cpl = {r['Designator']: r for r in csv.DictReader((out / 'fab' / 'usb_led-cpl.csv').open(encoding='utf-8'))}
    assert (cpl['J1']['Mid X'], cpl['J1']['Mid Y'], cpl['D1']['Mid X'], cpl['D1']['Mid Y']) == \
        ('19.0000mm', '5.7000mm', '13.0000mm', '40.5000mm')                # constraints.json, not page coordinates
    bom = list(csv.DictReader((out / 'fab' / 'usb_led-bom.csv').open(encoding='utf-8')))
    refs = sorted(r for line in bom for r in line['Designator'].split(','))
    assert 'J2' not in refs and 'J2' not in cpl and len(refs) == 17 and all(line['LCSC Part #'] for line in bom)
    assert sorted(f['corrected']) == ['U1', 'U2']                          # turned by Copper's JLCPCB table
    every = fab.parse_pos((out / 'fab' / 'usb_led-pos.csv').read_text(encoding='utf-8'))
    assert 'J2' in {r['ref'] for r in every}                               # DNP, but still on the board and in the STEP
    assert f['no_model'] == ['J1']                                         # KiCad 10 has no model for the receptacle


def test_the_board_step_fits_the_enclosure(built):
    _, report = built
    i = report['interference']
    assert i['ok'] and i['checked'] and i['overlaps'] == [] and i['without_body'] == [] and i['stand_ins'] == ['J1']
    assert i['board_box'] == pytest.approx([2.5, 2.5, 35.5, 43.5], abs=0.01) and i['parts_with_body'] == 17


ENCLOSURE = f'{ROOT / "examples" / "usb_led" / "enclosure.py"}:model'


def _interference(out, **changes):
    f = json.loads((out / 'pipeline.json').read_text(encoding='utf-8'))['stages']['fab']
    args = {'step': f['files']['step'], 'pos': f['files']['pos'], 'model': ENCLOSURE, 'assembled': f['assembled'],
            'outline_box': f['outline_box'], 'no_model': f['no_model']}
    args.update(changes)
    return interference.check(**args)


# Mutation: what the interference stage must catch.
def test_light_pipes_pushed_into_the_leds_are_caught(built):
    out, _ = built
    r = _interference(out, params={'pipe_gap': -0.3})
    assert not r['ok'] and sorted(h['a'] for h in r['overlaps']) == ['D1 red', 'D2 red', 'D3 red']


def test_a_part_the_check_cannot_see_fails_it(built):
    out, _ = built
    r = _interference(out, params={'stand_ins': False})
    assert not r['ok'] and r['without_body'] == ['J1'] and r['overlaps'] == []


def test_a_receptacle_moved_into_the_front_wall_is_caught(built, tmp_path):
    out, _ = built
    pos = (out / 'fab' / 'usb_led-pos.csv').read_text(encoding='utf-8')
    row = '"J1","USB-C","USB_C_Receptacle_HRO_TYPE-C-31-M-12",'
    moved = pos.replace(row + '19.000000,5.700000', row + '20.000000,4.700000')
    assert moved != pos
    (tmp_path / 'moved.csv').write_text(moved, encoding='utf-8')
    r = _interference(out, pos=str(tmp_path / 'moved.csv'))
    assert not r['ok'] and [(h['a'], h['b']) for h in r['overlaps']] == [('Enclosure base', 'USB-C plug')]


def test_an_opening_the_plug_does_not_fit_through_is_caught(built):
    """Mutation: the opening this example had until phase 5. It let the plug's metal shell through and stopped its
    moulding at the wall; nothing overlapped, because the plug was not in the model."""
    out, _ = built
    r = _interference(out, params={'opening': (9.6, 3.9)})
    assert not r['ok'] and [(h['a'], h['b']) for h in r['overlaps']] == [('Enclosure base', 'USB-C plug')]


def test_a_board_without_its_drill_origin_fails_the_fab_and_interference_gates(copy):
    worker.call(f'{JOBS}:clear_drill_origin', pcb=str(copy))
    outline = mech.outline_box(mech.load(ROOT / 'examples' / 'usb_led' / 'constraints.json'))
    assert outline == [2.5, 2.5, 35.5, 43.5]
    f = fab.export(copy, outline=outline)
    assert not f['ok'] and len(f['outside_outline']) == 17                 # every part is where the page puts it
    r = interference.check(f['files']['step'], f['files']['pos'], ENCLOSURE, outline_box=outline, no_model=f['no_model'])
    assert not r['ok'] and 'not where the outline is' in r['problems'][0]
    # and as the pipeline runs them: a board changed after the route stage judged it goes no further
    def run():
        return pipeline.run(ROOT / 'examples' / 'usb_led' / 'board.py', out=copy.parents[1], stages=['fab', 'interference'])
    report = run()
    assert report['stopped_at'] == 'fab' and 'not the board the route stage judged' in pipeline.summary(report)
    # were it judged like this, the gates get the outline from the constraints, not from the board
    kept = copy.parent / pipeline.REPORT
    done = json.loads(kept.read_text(encoding='utf-8'))
    del done['stages']['route']['board_sha256']
    kept.write_text(json.dumps(done), encoding='utf-8')
    report = run()
    assert report['stopped_at'] == 'fab' and 'the constraints put it at' in pipeline.summary(report)


NO_LAYOUT = '''import sys
sys.path.insert(0, {here!r})
from board import *          # the example, with a layout that places nothing
CONSTRAINTS = {constraints!r}


def layout(board):
    pass
'''


def test_the_pipeline_stops_at_the_first_failed_gate_on_the_real_board(built, tmp_path):
    """Mutation: a board script whose layout places nothing. The layout gate fails and nothing after it runs."""
    out, _ = built
    shutil.copytree(out, tmp_path / 'usb_led')
    script = tmp_path / 'no_layout.py'
    here = ROOT / 'examples' / 'usb_led'
    script.write_text(NO_LAYOUT.format(here=str(here), constraints=str(here / 'constraints.json')), encoding='utf-8')
    report = pipeline.run(script, out=tmp_path, stages=['layout', 'route', 'fab'])
    assert report['stopped_at'] == 'layout' and report['ran'] == ['check', 'layout'] and not report['ok']
    assert len(report['stages']['layout']['unplaced']) == 13 and 'route' not in report['stages']
    assert 'Stopped at **layout**' in (tmp_path / 'usb_led' / 'report.md').read_text(encoding='utf-8')


def test_the_layout_places_everything_and_matches_the_schematic_before_routing(built):
    _, report = built
    lay = report['layout']
    assert lay['footprints'] == 22 and lay['unplaced'] == [] and lay['problems'] == []     # 18 parts + 4 board-only holes
    assert lay['fixed'] == ['D1', 'D2', 'D3', 'H1', 'H2', 'H3', 'H4', 'J1', 'J2']
    assert lay['mech'] == {'outline_points': 6, 'cutouts': 0, 'holes': ['H1', 'H2', 'H3', 'H4'], 'fixed': ['J1', 'J2', 'D1', 'D2', 'D3'],
                           'keepouts': 1}
    assert lay['drc']['errors'] == 0 and lay['drc']['parity'] == 0 and lay['drc']['unrouted'] > 0
    assert lay['hand_laid'] == ['USB_DP', 'USB_DM'] and (lay['locked_tracks'], lay['locked_vias']) == (11, 2)


def test_the_routed_board_has_no_error_no_open_connection_and_matches_the_schematic(built):
    out, report = built
    drc = kicad.drc(out / 'usb_led.kicad_pcb')                         # asked again here, not taken from the report
    assert (drc['errors'], drc['unrouted'], drc['parity'], drc['ok']) == (0, 0, 0, True)
    assert report['route']['drc'] == drc


def test_the_router_left_the_hand_laid_usb_pair_alone(built):
    _, report = built
    r = report['route']
    assert r['locked_copper'] == {'before': 13, 'after': 13, 'missing': 0, 'survived': True}
    assert r['hand_laid'] == ['USB_DP', 'USB_DM'] and r['finish']['removed_from_hand_laid_nets'] == 0
    assert [run['engine'] for run in r['router']] == ['copper']
    assert r['router'][0]['open_after'] > 0                             # ground is left to the pours
    assert r['finish']['stitching_vias'] > 10 and r['finish']['left_open'] == []
    assert r['tracks_on_plane_layers']['segments'] == 0
    assert (out_unrouted := Path(r['pcb']).parent / 'routing' / 'usb_led.unrouted.kicad_pcb').is_file(), out_unrouted


def test_the_parts_are_where_the_enclosure_wants_them(board, built):
    """Positions are read back from the board file, in the enclosure's frame, and compared with the constraints."""
    out, _ = built
    c = mech.load(ROOT / 'examples' / 'usb_led' / 'constraints.json')
    snap = worker.call(f'{JOBS}:positions', pcb=str(out / 'usb_led.kicad_pcb'), origin=c['frame']['origin'])
    for hole in c['holes']:
        assert snap['parts'][hole['ref']]['at'] == pytest.approx(hole['at'], abs=0.001)
    assert snap['parts']['J1']['at'] == pytest.approx([19.0, 5.7], abs=0.001) and snap['parts']['J1']['locked']
    assert snap['pads']['J1.A6'] == pytest.approx([18.75, 9.745], abs=0.001)
    assert snap['pads']['J2.1'] == pytest.approx([32.5, 16.0], abs=0.001)
    assert snap['pads']['J2.4'] == pytest.approx([32.5, 23.62], abs=0.001)
    assert snap['aux_origin'] == pytest.approx(c['frame']['origin'])
    # the USB pair: D+ straight from the receptacle's B6 pad up to the MCU's pin 18
    assert snap['pads']['U2.18'][0] == pytest.approx(snap['pads']['J1.B6'][0], abs=0.001)
    assert not snap['parts']['U2']['locked'] and all(snap['parts'][r]['locked'] for r in ('D1', 'D2', 'D3', 'J2', 'H1'))


# ---------------------------------------------------------------------------------- broken inputs
def test_a_connector_the_cad_model_has_elsewhere_stops_the_layout(board, built, tmp_path):
    """Mutation: the enclosure moves the receptacle 1 mm; its cross-check pad no longer matches."""
    out, _ = built
    shutil.copytree(out, tmp_path / 'usb_led')
    c = mech.load(ROOT / 'examples' / 'usb_led' / 'constraints.json')
    c['fixed'][0]['check'][0]['at'][0] += 1.0
    with pytest.raises(worker.WorkerError, match='J1 pad A6 sits at'):
        layout.build(tmp_path / 'usb_led' / 'usb_led.kicad_sch', c, script=f'{ROOT / "examples" / "usb_led" / "board.py"}:layout',
                     setup=board.SETUP)


def test_a_layout_that_leaves_a_part_unplaced_fails_its_gate(board, built, tmp_path):
    """Mutation: no layout script at all. The parts the enclosure does not fix stay unplaced."""
    out, _ = built
    shutil.copytree(out, tmp_path / 'usb_led')
    report = layout.build(tmp_path / 'usb_led' / 'usb_led.kicad_sch', ROOT / 'examples' / 'usb_led' / 'constraints.json',
                          setup=board.SETUP)
    assert not report['ok'] and 'U2 is not placed' in report['problems'] and len(report['unplaced']) == 13


@pytest.mark.parametrize('kind, field', [
    ('drop_track', 'unrouted'),            # a routed connection opened again
    ('short', 'errors'),                   # two nets joined by a stray track
    ('drop_footprint', 'parity'),          # a schematic part missing from the board
    ('swap_pad_net', 'parity'),            # a pad on another net than its pin
])
def test_a_broken_board_fails_kicads_drc_gate(copy, kind, field):
    """Mutation: four ways to break the routed board; each must show up in the count that guards against it."""
    assert kicad.drc(copy)['ok']
    what = worker.call(f'{JOBS}:mutate', pcb=str(copy), kind=kind)
    drc = kicad.drc(copy)
    assert drc[field] > 0 and not drc['ok'], (what, drc)
    assert any(line.startswith({'errors': 'error'}.get(field, field)) for line in drc['lines']), drc['lines']
    assert not route.judge(copy)['ok']


@pytest.mark.parametrize('kind', ['drop_locked', 'move_locked'])
def test_touched_hand_laid_copper_fails_the_route_gate(copy, kind):
    """Mutation: a "router" that removes or changes a locked track. Narrowing one by 2 um passes KiCad's
    DRC; only the fingerprint of the locked copper catches it."""
    before = worker.call('pcb_automation.stats:snapshot', pcb=str(copy))
    assert route.judge(copy, before)['ok']
    worker.call(f'{JOBS}:mutate', pcb=str(copy), kind=kind)
    verdict = route.judge(copy, before)
    assert verdict['locked_copper']['missing'] == 1 and not verdict['locked_copper']['survived'] and not verdict['ok']
    if kind == 'move_locked':
        assert verdict['drc']['ok']


def test_copper_a_router_adds_to_a_hand_laid_net_is_removed_again(copy):
    """Mutation: an unlocked track on the USB pair. The finish removes it and the locked pair stays as it was."""
    before = worker.call('pcb_automation.stats:snapshot', pcb=str(copy))
    worker.call(f'{JOBS}:mutate', pcb=str(copy), kind='extra_on_hand_laid')
    during = worker.call('pcb_automation.stats:snapshot', pcb=str(copy))
    assert during['stats']['track_segments'] == before['stats']['track_segments'] + 1
    report = route.route(copy, engine='none', hand_laid=['USB_DP', 'USB_DM'], gap_track=(0.2, 0.15))
    assert report['finish']['removed_from_hand_laid_nets'] == 1
    assert report['stats']['track_segments'] == before['stats']['track_segments'] and report['ok']
    assert report['locked_copper']['survived']


def test_the_finish_closes_a_connection_a_router_left_open(copy):
    """A routed track is taken out again; the finish closes the gap from KiCad's own list of open connections."""
    worker.call(f'{JOBS}:mutate', pcb=str(copy), kind='drop_track')
    assert kicad.drc(copy)['unrouted'] > 0
    report = route.route(copy, engine='none', gap_track=(0.2, 0.15))
    assert report['finish']['gaps_closed'] >= 1 and report['finish']['left_open'] == []
    assert report['drc']['unrouted'] == 0 and report['ok']


def test_a_restart_routes_again_from_the_unrouted_board_and_keeps_it(board, copy):
    """A second routing run starts from the layout, not from the first result; the unrouted copy is never overwritten."""
    unrouted = copy.parent / 'routing' / 'usb_led.unrouted.kicad_pcb'
    saved = unrouted.read_bytes()
    assert kicad.drc(unrouted, parity=False)['unrouted'] > 0                 # the layout stage's board
    report = route.route(copy, engine='none', restart=True, ground=board.GROUND, gap_track=(0.2, 0.15))
    assert unrouted.read_bytes() == saved and report['ok']
    assert report['finish']['gaps_closed'] >= 20          # it started from the open board (the gap closer laid them all)
    again = route.route(copy, engine='none', ground=board.GROUND, gap_track=(0.2, 0.15))   # without restart
    assert again['ok'] and unrouted.read_bytes() == saved
    # the finish run twice changes nothing the second time
    assert (again['finish']['gaps_closed'], again['finish']['island_vias'], again['finish']['shorts_removed']) == (0, 0, 0)
    assert again['drc']['by_type'].get('warning:holes_co_located', 0) == 0


def test_a_later_engine_is_skipped_once_nothing_is_open(copy):
    """Engines in a list run in turn; one after a fully routed board has nothing to do and is not started."""
    report = route.route(copy, engine=['copper', 'copper'], gap_track=(0.2, 0.15))
    assert [run['engine'] for run in report['router']] == ['copper', 'copper']
    assert report['router'][0]['open_after'] == 0 and report['router'][1] == {'engine': 'copper', 'skipped': 'nothing open'}
    assert report['ok']


def test_freerouting_routes_the_same_board_through_the_same_interface(board, built, tmp_path):
    """The second engine: same unrouted board, same finish, same judge."""
    if not freerouting.available():
        pytest.skip('Freerouting is not configured ([freerouting] jar and java in local.toml)')
    out, _ = built
    shutil.copytree(out, tmp_path / 'usb_led')
    pcb = tmp_path / 'usb_led' / 'usb_led.kicad_pcb'
    shutil.copyfile(out / 'routing' / 'usb_led.unrouted.kicad_pcb', pcb)
    report = route.route(pcb, engine='freerouting', ground=board.GROUND, gap_track=(0.2, 0.15), time_limit=600)
    assert report['ok'], report
    assert report['drc']['errors'] == 0 and report['drc']['unrouted'] == 0 and report['drc']['parity'] == 0
    assert report['locked_copper']['survived'] and report['router'][0]['engine'] == 'freerouting'
    assert report['router'][0]['seconds'] > 0 and not report['router'][0]['interrupted']
    assert (pcb.parent / 'routing' / 'usb_led.ses').is_file()

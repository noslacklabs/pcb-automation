"""The board side through pcbnew: the worker, the frame, the packer, the mechanical constraints and the recipes.

Each test runs a small job from tests/pcb_jobs.py in KiCad's Python. The tests marked "Mutation"
show a check failing on a broken input.
"""

from pathlib import Path

import pytest

from pcb_automation import fabs, geometry, kicad, mech, worker

pytestmark = pytest.mark.kicad
JOBS = Path(__file__).resolve().parent / 'pcb_jobs.py'
GOOD = {
    'frame': {'origin': [100, 120], 'y': 'up'},
    'outline': [[0, 0], [40, 0], [40, 30], [0, 30]],
    'holes': [{'ref': 'H1', 'at': [4, 4], 'footprint': 'MountingHole:MountingHole_2.2mm_M2'}],
    # receptacle mouth at the front edge; its pad A6 is 0.25 mm left of centre, 4.045 mm inwards
    'fixed': [{'ref': 'J1', 'at': [20, 3.2], 'rot': 0, 'check': [{'pad': 'A6', 'at': [19.75, 7.245]}]}],
    'keepouts': [{'name': 'boss', 'rect': [10, 15, 14, 19], 'no': ['footprints']},
                 {'name': 'antenna', 'rect': [30, 20, 40, 30], 'no': ['tracks', 'vias', 'fills'], 'layers': ['F.Cu', 'B.Cu']}],
}


def job(name, tmp_path, **kwargs):
    return worker.call(f'{JOBS}:{name}', pcb=str(tmp_path / 'board.kicad_pcb'), **kwargs)


@pytest.mark.parametrize('y, box', [('up', [2, 3, 32, 23]), ('down', [2, -23, 32, -3])])
def test_the_outline_box_of_the_constraints_is_the_boards_from_its_drill_origin(tmp_path, y, box):
    """The fab gate compares the two; KiCad's exports have Y up from the drill origin in both cases."""
    c = {'frame': {'origin': [100, 120], 'y': y}, 'outline': [[2, 3], [32, 3], [32, 23], [2, 23]]}
    assert mech.outline_box(c) == box
    on_board = job('outline_frame', tmp_path, y_up=y == 'up')
    assert on_board['drill_origin'] == [100, 120] and on_board['outline_box'] == pytest.approx(box, abs=0.051)


# ---------------------------------------------------------------------------------- worker
def test_the_worker_runs_a_function_in_kicads_python_and_returns_its_result(tmp_path):
    out = worker.call(f'{JOBS}:echo', a=1, b=['x', 2.5], c={'k': None})
    assert out['got'] == {'a': 1, 'b': ['x', 2.5], 'c': {'k': None}} and out['pcbnew'].startswith('10.')
    assert worker.call('json:dumps', obj={'a': 1}) == '{"a": 1}'       # a module:function target


def test_a_failing_job_raises_with_the_reason_and_writes_the_log(tmp_path):
    log = tmp_path / 'job.log'
    with pytest.raises(worker.WorkerError, match='ZeroDivisionError: division by zero'):
        worker.call(f'{JOBS}:fail', log=log)
    text = log.read_text(encoding='utf-8')
    assert 'Traceback' in text and 'about to divide' in text and 'pcb_jobs.py:fail' in text
    with pytest.raises(worker.WorkerError, match='module:function'):
        worker.call('no_colon_here')


def test_a_job_past_its_time_limit_is_stopped(tmp_path):
    with pytest.raises(worker.WorkerError, match='time limit of 2 s'):
        worker.call(f'{JOBS}:sleep', seconds=60, timeout=2)


def test_a_job_that_kills_its_process_is_reported_not_swallowed(tmp_path):
    """Mutation: a crash without a Python exception (as pcbnew can do) must not look like a result."""
    with pytest.raises(worker.WorkerError, match='exit code 7'):
        worker.call(f'{JOBS}:die', code=7)


# ---------------------------------------------------------------------------------- frame and placement
def test_a_part_lands_where_the_frame_says_and_the_origin_is_the_drill_origin(tmp_path):
    out = job('frame_and_put', tmp_path)
    assert out['pad1_frame'] == pytest.approx([10.0, 20.0])
    assert out['pad1_page'] == pytest.approx([110.0, 100.0])          # origin (100, 120), Y up: 120 - 20
    # turned a quarter: pad 2 is 1.65 mm from pad 1 along Y
    assert out['pad2_frame'][0] == pytest.approx(10.0) and abs(out['pad2_frame'][1] - 20.0) == pytest.approx(1.65)
    x0, y0, x1, y1 = out['rect']
    assert x0 < 10.0 < x1 and y0 < y1 and (x1 - x0) < (y1 - y0)       # the courtyard stands upright
    assert out['aux_origin'] == pytest.approx([100.0, 120.0])
    assert out['nets'] == ['A', 'B']


def test_a_part_the_mechanics_fixed_cannot_be_moved_by_the_layout(tmp_path):
    """Mutation: a layout script that puts a fixed part 2 mm from its place is refused."""
    out = job('fixed_then_moved', tmp_path)
    assert out['locked'] and 'J1 is fixed by the mechanical constraints at (10.000, 10.000)' in out['refused']
    assert '(12.000, 10.000)' in out['refused']


def test_the_packer_keeps_parts_inside_apart_and_out_of_blocked_areas(tmp_path):
    out = job('packer', tmp_path)
    rects = out['rects']
    outline = [(0, 0), (12, 0), (12, 12), (0, 12)]
    assert len(rects) == 8 and out['problems'] == []
    assert all(geometry.rect_in_polygon(r, outline, 0.6) for r in rects)
    assert not any(geometry.rects_overlap(r, (4.0, 4.0, 8.0, 8.0), 0.4) for r in rects)
    assert not any(geometry.rects_overlap(a, b, 0.4) for i, a in enumerate(rects) for b in rects[i + 1:])


def test_the_packer_reports_a_part_it_has_no_room_for(tmp_path):
    """Mutation: more parts than the board holds. The packer names them instead of stacking them."""
    out = job('packer', tmp_path, count=40)
    assert len(out['rects']) < 40 and len(out['rects']) + len(out['problems']) == 40
    assert all('no free spot near (6.0, 6.0)' in p for p in out['problems'])


# ---------------------------------------------------------------------------------- mechanical constraints
def test_the_constraints_put_outline_holes_fixed_parts_and_keepouts_on_the_board(tmp_path):
    out = job('mech_apply', tmp_path, constraints=GOOD)
    assert out['holes'] == ['H1'] and out['fixed'] == ['J1'] and out['keepouts'] == 2
    assert out['a6'] == pytest.approx([19.75, 7.245])
    assert out['locked'] == ['H1', 'J1'] and out['board_only'] == ['H1']
    assert out['rule_areas'] == ['boss', 'antenna']
    assert out['blocked'] == [[10.0, 15.0, 14.0, 19.0]]               # only the parts keep-out blocks the packer
    assert out['edge_mm'] == pytest.approx([40.1, 30.1], abs=0.01)    # the outline, plus its line width
    assert out['aux_origin'] == pytest.approx([100.0, 120.0])


def broken(**changes):
    return {**GOOD, **changes}


@pytest.mark.parametrize('bad, said', [
    # the CAD model assumes the receptacle the other way round
    (broken(fixed=[{'ref': 'J1', 'at': [20, 3.2], 'rot': 180, 'check': [{'pad': 'A6', 'at': [19.75, 7.245]}]}]),
     'J1 pad A6 sits at'),
    (broken(fixed=[{'ref': 'J9', 'at': [20, 3.2]}]), 'J9 is fixed by the constraints but is not a part'),
    (broken(holes=[{'ref': 'H1', 'at': [4, 4]}]), 'hole H1 is not a schematic part and names no footprint'),
    (broken(fixed=[{'ref': 'J1', 'at': [80, 3.2]}]), 'placed outside the outline: J1'),
])
def test_constraints_that_do_not_fit_the_board_are_refused(tmp_path, bad, said):
    """Mutation: a wrong rotation, a part that does not exist, a hole without a footprint, a part off the board."""
    with pytest.raises(worker.WorkerError, match=said):
        job('mech_apply', tmp_path, constraints=bad)


def test_the_constraints_file_is_checked_before_kicad_starts(tmp_path):
    with pytest.raises(mech.MechError):
        mech.validate(broken(outline=[[0, 0], [1, 1]]))


# ---------------------------------------------------------------------------------- recipes
def test_hand_laid_copper_is_locked_and_is_refused_where_it_does_not_clear_other_nets(tmp_path):
    """Mutation: a track drawn across another net's pad is refused and nothing is added."""
    out = job('lay_tracks', tmp_path)
    assert 'does not clear other copper' in out['through_other_pad'] and out['tracks_after_refusal'] == 0
    assert out['clear'] is True and out['via'] is True
    assert out['locked'] == [True, True, True]                        # two segments and a via


def test_the_usb_c_crossover_joins_both_pad_pairs_and_leaves_d_minus_on_a_via(tmp_path):
    out = job('crossover', tmp_path)
    pads = out['pads']
    assert out['dp_net'] == 'DP' and out['dm_net'] == 'DM'
    assert out['inward'] == [0.0, 1.0]                                 # the board is above the receptacle
    bar_y = pads['A6'][1] + 1.0                                        # D+ bar 1 mm inwards of the pad row
    assert out['dp'] == pytest.approx([(pads['A6'][0] + pads['B6'][0]) / 2, bar_y])
    assert [p[0] for p in out['dp_ends']] == pytest.approx(sorted([pads['A6'][0], pads['B6'][0]]))
    assert out['dm_via'] == pytest.approx([(pads['A7'][0] + pads['B7'][0]) / 2, pads['A7'][1] - 1.7])   # under the shell
    s = out['snapshot']['stats']
    assert s['locked_vias'] == 1 and s['vias_by_net'] == {'DM': 1}
    assert s['locked_track_segments'] == s['track_segments'] == 7      # 3 for D+, 3 for D-, 1 to the via


def test_the_crossover_is_refused_when_other_copper_is_in_its_way(tmp_path):
    """Mutation: another net's track across the place of the D+ bar. No half-laid crossover stays behind... locked."""
    out = job('crossover', tmp_path, block=True)
    assert 'the USB-C crossover does not clear other copper' in out['refused']


def test_the_kelvin_pair_runs_from_the_sense_pads_to_the_amplifier_and_is_recorded_as_hand_laid(tmp_path):
    out = job('kelvin', tmp_path)
    assert out['tracks'] == {'SENSE_P': [True, True], 'SENSE_N': [True, True]}     # two locked segments each
    assert out['hand_laid'] == ['SENSE_P', 'SENSE_N']
    assert abs(out['u1_10'][0] - out['u1_9'][0]) == pytest.approx(0.5)             # the pair arrives 0.5 mm apart


def test_the_kelvin_pair_is_refused_when_a_track_crosses_its_path(tmp_path):
    """Mutation: a supply track between the shunt and the amplifier."""
    out = job('kelvin', tmp_path, block=True)
    assert 'Kelvin pair R1 -> U1' in out['refused']


def test_the_ground_fan_out_gives_every_smd_ground_pad_a_locked_via_to_the_plane(tmp_path):
    out = job('fanout', tmp_path)
    assert out['report'] == {'vias': 4, 'no_room': [], 'plane_layers': ['In1.Cu']}
    assert out['locked_vias'] == 4 and out['locked_tracks'] == 4 and out['nets_of_vias'] == {'GND': 4}
    assert out['plane_tracks']['segments'] == 0


def test_the_fan_out_keeps_clear_of_hand_laid_tracks_and_serves_both_sides(tmp_path):
    """Mutation: a track of another net where the via would go, and a front pad behind a ground pad on the back."""
    from pcb_automation import kicad
    out = job('fanout_among_tracks', tmp_path)
    assert out['vias'] == 2 and out['no_room'] == []
    drc = kicad.drc(tmp_path / 'board.kicad_pcb', parity=False)
    assert drc['errors'] == 0, drc['lines']


def test_a_recipe_that_does_not_fit_says_what_is_in_its_way(tmp_path):
    said = job('obstacles', tmp_path)
    assert 'it meets pad R1.2 (B) at (10.8' in said['pad']
    assert 'it meets a track of D at (' in said['track']
    assert 'it meets a via of D at (20.00, 10.00)' in said['via']
    assert 'it meets pad R1.2 (B)' in said['link']


def test_a_copper_area_takes_a_net_by_its_short_name_and_refuses_one_that_is_not_there(tmp_path):
    """Mutation: a short name used to make a new net, whose copper then connected nothing."""
    out = job('short_net_name', tmp_path)
    assert out['net'] == '/Power/SW' and 'SW' not in out['nets']
    assert "net 'SWX': 0 nets of that name" in out['refused']


def test_a_declared_plane_without_a_pour_is_a_problem_of_the_layout(tmp_path):
    """Mutation: SETUP names two planes and layout() pours one. It used to surface after routing, without a reason."""
    assert job('unpoured_plane', tmp_path) == [
        "In2.Cu is declared as a plane in SETUP and layout() pours nothing on it: board.pour(net, 'In2.Cu')"]


def test_a_signal_track_on_a_plane_layer_is_counted(tmp_path):
    """Mutation: KiCad's DRC accepts a signal track on a ground plane; the route gate needs this count."""
    out = job('plane_track', tmp_path)
    assert out['before']['segments'] == 0 and out['before']['layers'] == ['In1.Cu']
    assert out['after']['segments'] == 1 and out['after']['by_net'] == {'A': [1, 7.0]}


def test_a_saved_board_has_its_plane_filled_and_clear_of_holes_and_edge(tmp_path):
    from pcb_automation import kicad
    out = job('plane_with_hole', tmp_path)
    assert out['filled'] and 1400 < out['area_mm2'] < 1600          # 40 x 40 mm less the edge and the hole
    drc = kicad.drc(tmp_path / 'board.kicad_pcb', parity=False)
    assert drc['errors'] == 0, drc


def test_kicad_10_0_3_fills_a_plane_over_holes_when_filled_in_memory(tmp_path):
    """Why Board.save fills after a reload. When this starts to fail, KiCad no longer has the defect."""
    from pcb_automation import kicad
    if kicad.version() != '10.0.3':
        pytest.skip('seen on KiCad 10.0.3 only')
    job('plane_with_hole', tmp_path, fill_in_memory=True)
    drc = kicad.drc(tmp_path / 'board.kicad_pcb', parity=False)
    assert drc['by_type'].get('error:hole_clearance', 0) + drc['by_type'].get('error:copper_edge_clearance', 0) > 0, drc


# ---------------------------------------------------------------------------------- both sides
def test_the_packer_keeps_a_part_on_its_side_and_treats_each_side_on_its_own(tmp_path):
    out = job('both_sides', tmp_path)
    assert out['problems'] == []
    parts = out['parts']
    assert {ref for ref, p in parts.items() if p['back']} == {'R2', 'R3', 'R5'}
    assert parts['R2']['at'] == pytest.approx([10, 10], abs=0.01)              # under R1, on the other side
    for a, b in (('R2', 'R3'), ('R1', 'R4'), ('J1', 'R5')):                    # one side each, and the pins of J1
        assert not geometry.rects_overlap(parts[a]['rect'], parts[b]['rect'], 0.39), (a, b)


def test_a_part_the_mechanics_fixed_on_the_back_cannot_be_asked_onto_the_front(tmp_path):
    """Mutation: the same place, the other side."""
    out = job('fixed_side', tmp_path)
    assert out['kept'] and 'back' in out['refused'] and 'front' in out['refused']


# ---------------------------------------------------------------------------------- the fab's rules
def test_holes_too_close_for_the_fab_are_errors_and_not_kicads_warnings(tmp_path):
    """Mutation: pad holes and via holes closer than the fab drills them, on a board whose own rules allow it."""
    pcb = tmp_path / 'board.kicad_pcb'
    job('close_holes', tmp_path)
    assert 'error:hole_to_hole' not in kicad.drc(pcb, parity=False)['by_type']
    job('close_holes', tmp_path, dru=fabs.custom_rules(fabs.load('jlcpcb')))
    report = kicad.drc_report(pcb, parity=False)
    found = [v['description'] for v in report['violations'] if v['type'] == 'hole_to_hole' and v['severity'] == 'error']
    assert len(found) == 2 and any('pad hole to pad hole' in d for d in found) and any('JLCPCB: hole to hole' in d for d in found)
    rings = [v['description'] for v in report['violations'] if v['type'] == 'annular_width' and v['severity'] == 'error']
    assert len(rings) == 2 and all('ring of a plated pad' in d and '0.1750 mm' in d for d in rings)       # J3's two pads
    # a fab file of the board's own can say that this ring is accepted
    job('close_holes', tmp_path, dru=fabs.custom_rules({**fabs.load('jlcpcb'), 'pads': {'ring': 0.175}}))
    assert 'error:annular_width' not in kicad.drc(pcb, parity=False)['by_type']

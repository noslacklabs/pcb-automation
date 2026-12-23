"""The finish after a router: what it adds must be allowed where it is added, on either side of the board. KiCad judges."""

from pathlib import Path

import pytest

from pcb_automation import kicad, worker

pytestmark = pytest.mark.kicad
JOBS = Path(__file__).resolve().parent / 'pcb_jobs.py'
POUR = {'net': 'G', 'layers': ['F.Cu', 'B.Cu'], 'pads': 'solid_smd', 'stitch': 4.0}


def finish(tmp_path, kind, ground=None):
    pcb = str(tmp_path / 'board.kicad_pcb')
    worker.call(f'{JOBS}:open_gap', pcb=pcb, kind=kind)
    before = kicad.drc(pcb, parity=False)
    done = worker.call('pcb_automation.route:_finish', pcb=pcb, ground=ground, silk=False,
                       gap_width=0.2)      # KiCad's own minimum on a board without rules
    return before, done, kicad.drc(pcb, parity=False)


@pytest.mark.parametrize('kind', ['front to back', 'keepout between', 'footprint keepout'])
def test_a_gap_is_closed_with_copper_that_is_allowed_there(tmp_path, kind):
    before, done, after = finish(tmp_path, kind)
    assert before['unrouted'] == 1 and before['errors'] == 0, before['lines']
    assert after['errors'] == 0 and after['unrouted'] == 0, (done, after['lines'])
    assert done['gaps_closed'] == 1 and done['left_open'] == []


def test_several_gaps_are_closed_in_one_round(tmp_path):
    """Mutation: closing the first one by a via used to overwrite the distance limit, and the second one crashed."""
    before, done, after = finish(tmp_path, 'two front to back')
    assert before['unrouted'] == 2 and before['errors'] == 0, before['lines']
    assert after['errors'] == 0 and after['unrouted'] == 0, (done, after['lines'])
    assert done['gaps_closed'] == 2 and done['left_open'] == []


def test_a_pad_on_the_back_that_its_pour_does_not_reach_gets_a_via(tmp_path):
    _, done, after = finish(tmp_path, 'back pad off its pour', POUR)
    assert after['errors'] == 0 and after['unrouted'] == 0, (done, after['lines'])
    assert done['gaps_closed'] == 1


def test_stitching_keeps_out_of_areas_without_vias(tmp_path):
    _, done, after = finish(tmp_path, 'no vias here', POUR)
    assert after['errors'] == 0, after['lines']
    assert done['stitching_vias'] >= 20                     # and still stitches the rest of the 40 x 40 mm board


def test_no_via_of_the_finish_lands_on_a_solder_pad(tmp_path):
    """A hole in a pad draws the solder away. Both ground pads lie on the stitching grid."""
    _, done, after = finish(tmp_path, 'pads on the grid', POUR)
    assert after['errors'] == 0 and after['unrouted'] == 0, (done, after['lines'])
    assert done['vias_in_pads'] == [] and done['stitching_vias'] >= 40
    assert worker.call(f'{JOBS}:vias_on_pads', pcb=str(tmp_path / 'board.kicad_pcb')) == []


def test_a_via_that_has_to_go_into_a_pad_is_named(tmp_path):
    """Mutation: the tab's own pour does not reach it, and it is too large for a via beside it."""
    _, done, after = finish(tmp_path, 'pad larger than the reach of a via', POUR)
    assert after['errors'] == 0 and after['unrouted'] == 0, (done, after['lines'])
    assert done['vias_in_pads'] == ['Q1.2']

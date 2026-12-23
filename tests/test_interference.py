"""The overlap search on plain solids. The example board inside its enclosure is tested in test_example_board.py."""

import pytest

pytestmark = pytest.mark.cad


def box(x0, x1, y0, y1, z0, z1):
    from build123d import Align, Box, Pos
    return Pos(x0, y0, z0) * Box(x1 - x0, y1 - y0, z1 - z0, align=(Align.MIN, Align.MIN, Align.MIN))


def test_a_part_inside_the_enclosures_box_is_still_compared_with_it():
    """build123d 0.13's BoundBox.overlaps says no when one box contains the other; the search must not use it."""
    from pcb_automation import interference
    case = box(0, 20, 0, 20, 0, 10) - box(1, 19, 1, 19, 1, 10)            # a tray: floor 1 mm, walls 1 mm
    part = box(5, 7, 5, 7, 0.5, 2)                                         # sunk 0.5 mm into the floor
    assert not case.bounding_box().overlaps(part.bounding_box())           # what build123d's own test says
    assert interference.boxes_meet(case.bounding_box(), part.bounding_box())
    hits = interference.overlaps([('Case', case), ('U1 chip', part)])
    assert hits == [('Case', 'U1 chip', pytest.approx(2.0, abs=1e-3))]


def test_solids_that_only_touch_or_are_allowed_to_meet_are_not_overlaps():
    from pcb_automation import interference
    case = box(0, 20, 0, 20, 0, 10) - box(1, 19, 1, 19, 1, 10)
    resting = box(5, 7, 5, 7, 1, 2)                                        # on the floor: faces touch
    pin = box(10, 11, 10, 11, 0, 3)                                        # through the floor, by design
    assert interference.overlaps([('Case', case), ('R1 resistor', resting)]) == []
    assert interference.overlaps([('Case', case), ('J1 pin', pin)], allowed=[('pin', 'Case')]) == []
    assert len(interference.overlaps([('Case', case), ('J1 pin', pin)])) == 1


# ---------------------------------------------------------------------------------- bodies and their parts
def board_step(folder, bodies):
    """A board STEP as KiCad writes one, 20 x 20 x 1.6 mm, and its placement file: `bodies` is [(ref, x, y, side, size)],
    with size None for a part the STEP has no body of."""
    from build123d import Align, Box, Compound, Location, export_step
    pcb = Box(20, 20, 1.6, align=(Align.MIN, Align.MIN, Align.MIN))
    pcb.label = 'case_PCB'
    children, rows = [pcb], ['Ref,Val,Package,PosX,PosY,Rot,Side']
    for ref, x, y, side, size in bodies:
        rows.append(f'"{ref}","v","P",{x:.6f},{y:.6f},0.000000,{side}')
        if size:
            body = Box(*size, align=(Align.CENTER, Align.CENTER, Align.MIN))
            body.label = 'P'
            body.location = Location((x, y, 1.6)) if side == 'top' else Location((x, y, 0), (180, 0, 0))
            children.append(body)
    step, pos = folder / 'case.step', folder / 'case-pos.csv'
    export_step(Compound(label='case', children=children), step)
    pos.write_text('\n'.join(rows) + '\n', encoding='utf-8')
    return step, pos


def plain_model(board):
    return {'items': board.items(), 'allowed': [], 'stand_ins': []}


def judge(folder, bodies, **kwargs):
    from pcb_automation import interference
    step, pos = board_step(folder, bodies)
    return interference._check(step, pos, f'{__file__}:plain_model', **kwargs)


def test_a_part_right_under_another_keeps_its_own_body(tmp_path):
    """Matched by position alone, both bodies went to whichever part came first in the placement file."""
    from pcb_automation import interference
    bodies = [('C1', 12, 11, 'bottom', (2, 1, 0.5)), ('R1', 12, 11, 'top', (3, 2, 1))]
    step, pos = board_step(tmp_path, bodies)
    board = interference.BoardModel(step, pos)
    assert sorted(board.parts) == ['C1', 'R1'] and board.unmatched == []
    assert board.parts['C1'].volume == pytest.approx(1.0) and board.parts['C1'].bounding_box().max.Z <= 0.001
    assert board.parts['R1'].volume == pytest.approx(6.0) and board.parts['R1'].bounding_box().min.Z >= 1.599
    report = judge(tmp_path, bodies)
    assert report['ok'] and report['parts_with_body'] == 2 and report['items'] == 3


def test_a_placed_part_without_a_body_fails_unless_it_is_listed(tmp_path):
    """Mutation: a part of the placement file that the STEP lost, on its own and under another part."""
    alone = [('R1', 5, 5, 'top', (3, 2, 1)), ('R2', 12, 11, 'top', None)]
    under = [('R1', 12, 11, 'top', (3, 2, 1)), ('C1', 12, 11, 'bottom', None)]
    for bodies, lost in ((alone, 'R2'), (under, 'C1')):
        report = judge(tmp_path, bodies)
        assert not report['ok'] and report['without_body'] == [lost] and lost in report['problems'][0]

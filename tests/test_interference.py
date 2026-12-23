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

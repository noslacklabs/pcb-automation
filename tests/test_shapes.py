"""Outlines and cut-outs as shapes: what may be written, what it means in numbers, and what is refused. Plain Python."""

import math

import pytest

from pcb_automation import geometry, mech, shapes


def area(points):
    return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))) / 2


@pytest.mark.parametrize('shape, exact', [
    ([[0, 0], [10, 0], [10, 5], [0, 5]], 50),
    ({'rect': [0, 0, 10, 5], 'radius': 1}, 50 - 4 + math.pi),
    ({'points': [[0, 0], [10, 0], [10, 5], [0, 5, 0]], 'radius': 1}, 50 - 0.75 * (4 - math.pi)),    # a corner of its own: none
    ({'slot': [[1, 1], [7, 9]], 'width': 2}, 20 + math.pi),
    ({'circle': [3, 3], 'diameter': 10}, math.pi * 25),
    ([[0, 0], [10, 0], [10, 10], [5, 5, 1], [0, 10]], 75 + (1 - math.pi / 4)),       # rounding an inward corner adds
])
def test_a_shape_has_the_area_it_should_and_the_same_normal_form_twice(shape, exact):
    normal = shapes.normal(shape)
    assert shapes.normal(normal) == normal
    assert area(shapes.polygon(normal)) == pytest.approx(exact, rel=2e-3)
    pieces = shapes.path(normal)
    if pieces[0][0] != 'circle':
        assert all(a[-1] == b[1] for a, b in zip(pieces, pieces[1:] + pieces[:1]))          # closed, to the last digit


@pytest.mark.parametrize('shape, says', [
    ([[0, 0], [1, 0]], 'three points'), ('round', 'list of points or a dict'), ({'rect': [5, 0, 1, 1]}, 'x0 < x1'),
    ({'rect': [0, 0, 4, 4], 'radius': 2.1}, 'radius is too large for the edge'), ({'rect': [0, 0, 4, 4], 'radius': -1}, 'radius must be a size'),
    ({'rect': [0, 0, 4, 4], 'r': 1}, 'unknown keys beside rect: r'), ({'circle': [0, 0]}, 'diameter must be a size'),
    ({'circle': [0, 0], 'rect': [0, 0, 1, 1]}, 'one of points, rect, slot or circle'), ({'slot': [[0, 0], [0, 0]], 'width': 1}, 'use circle'),
    ({'slot': [[0, 0], [1, 0]]}, 'width must be a size'), ([[0, 0], [1, 0], [1, 'x']], 'point 3'),
    ([[0, 0, 1], [10, 0], [5, 0], [0, 5]][:0], 'three points'),
])
def test_what_makes_no_shape_is_refused_with_the_reason(shape, says):
    with pytest.raises(shapes.ShapeError, match=says):
        shapes.normal(shape)


def test_the_narrowest_place_and_the_corners_a_cutter_cannot_reach():
    assert shapes.narrowest(shapes.normal({'slot': [[0, 0], [10, 10]], 'width': 1.5})) == pytest.approx(1.5)
    neck = shapes.normal([[0, 0], [10, 0], [10, 4], [6, 4], [6, 1], [4, 1], [4, 4], [0, 4]])
    assert shapes.narrowest(neck) == 1
    assert len(shapes.square_corners(neck)) == 6 and (4, 1) not in shapes.square_corners(neck)     # the two inward ones are no trouble
    assert shapes.square_corners(shapes.normal({'rect': [0, 0, 4, 4], 'radius': 1})) == []


def test_a_rectangle_meets_a_cut_out_across_inside_and_around_it():
    hole = [[4, 4], [6, 4], [6, 6], [4, 6]]
    assert geometry.rect_meets_polygon((0, 0, 5, 5), hole) and geometry.rect_meets_polygon((4.5, 4.5, 5, 5), hole)
    assert geometry.rect_meets_polygon((0, 0, 9, 9), hole) and geometry.rect_meets_polygon((0, 4.5, 9, 5), hole)
    assert not geometry.rect_meets_polygon((0, 0, 3.8, 9), hole) and geometry.rect_meets_polygon((0, 0, 3.8, 9), hole, 0.5)


def test_the_constraints_file_keeps_shapes_and_an_old_file_stays_as_it_was():
    c = {'outline': {'points': [[0, 0], [30, 0], [30, 20], [0, 20]], 'radius': 2}, 'cutouts': [{'circle': [10, 10], 'diameter': 4}],
         'frame': {'origin': [0, 0], 'y': 'down'}}
    import json
    assert mech.validate(json.loads(mech.dumps(c))) == mech.validate(c)
    assert mech.outline_box(c) == [0, -20, 30, 0] and mech.cutout_points(c)[0][0] == [12, -10]
    old = {'outline': [[0, 0], [30, 0], [30, 20]]}
    assert 'cutouts' not in mech.dumps(old) and mech.validate(old)['outline'] == [[0, 0], [30, 0], [30, 20]]

"""Plane geometry of the layout code: distances, clearance, the outline test and the maze router. No KiCad needed."""

import pytest

from pcb_automation import geometry as g


def test_distances():
    assert g.dist((0, 0), (3, 4)) == 5
    assert g.dist_to_box(5, 5, (0, 0, 10, 10)) == 0                 # inside
    assert g.dist_to_box(13, 14, (0, 0, 10, 10)) == 5               # off a corner
    assert g.seg_point_dist(0, 0, 10, 0, 5, 3) == 3
    assert g.seg_point_dist(0, 0, 10, 0, 14, 3) == 5                # beyond the end
    assert g.seg_seg_dist((0, 0), (10, 0), (5, -1), (5, 1)) == 0    # crossing
    assert g.seg_seg_dist((0, 0), (10, 0), (0, 2), (10, 2)) == 2    # parallel


def test_a_track_is_clear_only_at_full_clearance_from_other_nets():
    pad = (2, 'box', (4.0, -0.4, 5.0, 0.4), 0.0)
    track = (2, 'seg', ((0.0, 2.0), (10.0, 2.0)), 0.1)
    via = (3, 'pt', (8.0, -2.0), 0.3)
    items = [pad, track, via]
    # 0.2 wide, 0.15 clearance: needs 0.25 from the pad's edge, 0.35 from the track's centre line
    assert g.clear_of(items, 1, (0, 1.0), (10, 1.0), 0.1, 0.15)
    assert not g.clear_of(items, 1, (0, 0.6), (10, 0.6), 0.1, 0.15)          # 0.2 from the pad
    assert not g.clear_of(items, 1, (0, 1.7), (10, 1.7), 0.1, 0.15)          # 0.3 from the track's centre line
    assert g.clear_of(items, 1, (7.5, -1.4), (8.5, -1.4), 0.1, 0.15)         # 0.6 from the via's centre, 0.55 needed
    assert not g.clear_of(items, 1, (7.5, -1.5), (8.5, -1.5), 0.1, 0.15)     # 0.5 from the via's centre
    assert g.clear_of(items, 2, (0, 0.6), (10, 0.6), 0.1, 0.15)              # the same net may touch its own copper
    assert not g.clear_of(items, 2, (8.0, -3.0), (8.0, -1.0), 0.1, 0.15)     # ...but not another net's via


def test_point_and_rectangle_inside_a_notched_outline():
    notched = [(1, 0), (9, 0), (9, 1), (10, 1), (10, 9), (9, 9), (9, 10), (1, 10), (1, 9), (0, 9), (0, 1), (1, 1)]
    assert g.point_in_polygon(5, 5, notched) and not g.point_in_polygon(0.5, 0.5, notched)
    assert g.rect_in_polygon((2, 2, 4, 4), notched)
    assert g.rect_in_polygon((2, 2, 4, 4), notched, margin=0.9)
    assert not g.rect_in_polygon((2, 2, 4, 4), notched, margin=2.5)          # the margin reaches past the edge
    assert not g.rect_in_polygon((0.2, 0.2, 2, 2), notched)                  # a corner in the notch
    assert not g.rect_in_polygon((0.5, 3, 2, 4), notched, margin=0.6)        # too close to the left edge
    assert not g.rect_in_polygon((-1, 4, 11, 6), notched)                    # wider than the board, corners outside
    # all four corners inside, but the rectangle spans a notch between them
    u_shape = [(0, 0), (10, 0), (10, 10), (7, 10), (7, 4), (3, 4), (3, 10), (0, 10)]
    assert not g.rect_in_polygon((1, 6, 9, 8), u_shape)
    assert g.rect_in_polygon((1, 1, 9, 3), u_shape)


def test_rectangles_overlap_with_a_gap():
    assert g.rects_overlap((0, 0, 1, 1), (0.5, 0.5, 2, 2))
    assert not g.rects_overlap((0, 0, 1, 1), (1.2, 0, 2, 1))
    assert g.rects_overlap((0, 0, 1, 1), (1.2, 0, 2, 1), gap=0.3)


def wall(x, y0, y1, net=9):
    return (net, 'seg', ((x, y0), (x, y1)), 0.1)


def test_the_maze_router_goes_round_an_obstacle_and_the_path_is_clear():
    items = [wall(5.0, -3.0, 3.0)]
    a, b = (0.0, 0.0), (10.0, 0.0)
    assert not g.clear_of(items, 1, a, b, 0.075, 0.15)                       # the straight line is blocked
    pts = g.maze(items, [], 1, a, b, 0.075, 0.15)
    assert pts and pts[0] == a and pts[-1] == b and len(pts) > 2
    assert all(g.clear_of(items, 1, p, q, 0.075, 0.15) for p, q in zip(pts, pts[1:]))
    assert max(abs(y) for _, y in pts) > 3.0                                 # it went past the end of the wall


def test_the_maze_router_gives_up_when_the_target_is_walled_in():
    """Mutation: the same search with the wall closed all the way across its search box finds nothing."""
    items = [wall(5.0, -30.0, 30.0)]
    assert g.maze(items, [], 1, (0.0, 0.0), (10.0, 0.0), 0.075, 0.15) is None
    assert g.maze([wall(5.0, -3.0, 3.0)], [(4.0, -30.0, 6.0, 30.0)], 1, (0.0, 0.0), (10.0, 0.0), 0.075, 0.15) is None   # a keep-out


def test_the_maze_router_ignores_copper_of_its_own_net():
    pts = g.maze([wall(5.0, -30.0, 30.0, net=1)], [], 1, (0.0, 0.0), (10.0, 0.0), 0.075, 0.15)
    assert pts == [(0.0, 0.0), (10.0, 0.0)]


@pytest.mark.parametrize('box, expected', [((0, 0, 1, 1), 0.0), ((0, 1, 10, 2), 1.0)])
def test_segment_to_box_distance(box, expected):
    assert g.seg_box_dist((0, 0), (10, 0), box) == pytest.approx(expected, abs=0.02)

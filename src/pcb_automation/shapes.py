"""Closed shapes of the board's edge: outlines and cut-outs with straight and round parts, in mm. Plain Python, no KiCad.

What a script may write (`normal` turns each into a dict of the first or the last kind):

    [[x, y], [x, y, r], ...]                               a polygon; a corner with r is rounded with that radius
    {'points': [...], 'radius': r}                         the same, with r for every corner that has none of its own
    {'rect': [x0, y0, x1, y1], 'radius': r}
    {'slot': [[x0, y0], [x1, y1]], 'width': w}             a slot with round ends, from the centre of one end to the other's
    {'circle': [x, y], 'diameter': d}

`path` gives the edge as lines and arcs, the way KiCad draws it, and `polygon` as points close enough for every measurement
here (within ERROR), for the packer, the pours and the checks.
"""

import math

from . import geometry

ERROR = 0.005                   # mm between an arc and the chords that stand for it


class ShapeError(ValueError):
    pass


def _numbers(value, n, what):
    if not (isinstance(value, (list, tuple)) and len(value) in n
            and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in value)):
        raise ShapeError(what)
    return [round(float(v), 6) for v in value]


def _size(value, what):
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not value > 0 or not math.isfinite(value):
        raise ShapeError(f'{what} must be a size in mm, not {value!r}')
    return round(float(value), 6)


def normal(shape):
    """A shape as {'points': [[x, y] or [x, y, r], ...]} or {'circle': [x, y], 'diameter': d}. ShapeError with the reason."""
    if isinstance(shape, (list, tuple)):
        shape = {'points': shape}
    if not isinstance(shape, dict):
        raise ShapeError(f'a list of points or a dict is needed, not {shape!r}')
    kinds = [k for k in ('points', 'rect', 'slot', 'circle') if k in shape]
    if len(kinds) != 1:
        raise ShapeError('one of points, rect, slot or circle is needed')
    kind = kinds[0]
    more = {'points': 'radius', 'rect': 'radius', 'slot': 'width', 'circle': 'diameter'}[kind]
    unknown = sorted(set(shape) - {kind, more})
    if unknown:
        raise ShapeError(f'unknown keys beside {kind}: {", ".join(map(str, unknown))}; known: {more}')
    if kind == 'circle':
        return {'circle': _numbers(shape['circle'], (2,), 'circle needs its centre [x, y]'), 'diameter': _size(shape.get('diameter'), 'diameter')}
    if kind == 'slot':
        ends = shape['slot']
        if not isinstance(ends, (list, tuple)) or len(ends) != 2:
            raise ShapeError('slot needs the centres of its two ends')
        (x0, y0), (x1, y1) = (_numbers(p, (2,), 'slot needs the centres of its two ends as [x, y]') for p in ends)
        r, n = _size(shape.get('width'), 'width') / 2, math.hypot(x1 - x0, y1 - y0)
        if n < 1e-6:
            raise ShapeError('the two ends of a slot are at the same place: use circle')
        ux, uy = (x1 - x0) / n * r, (y1 - y0) / n * r
        return {'points': [[round(v, 6) for v in p] + [r] for p in ((x0 - ux + uy, y0 - uy - ux), (x1 + ux + uy, y1 + uy - ux),
                                                                   (x1 + ux - uy, y1 + uy + ux), (x0 - ux - uy, y0 - uy + ux))]}
    radius = shape.get('radius', 0)
    radius = _size(radius, 'radius') if radius != 0 else 0.0
    if kind == 'rect':
        x0, y0, x1, y1 = _numbers(shape['rect'], (4,), 'rect needs [x0, y0, x1, y1]')
        if not (x0 < x1 and y0 < y1):
            raise ShapeError('rect needs [x0, y0, x1, y1] with x0 < x1 and y0 < y1')
        points = [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]
    else:
        if not isinstance(shape['points'], (list, tuple)) or len(shape['points']) < 3:
            raise ShapeError('a polygon of at least three points is needed')
        points = [_numbers(p, (2, 3), f'point {i + 1}: [x, y] or [x, y, radius] is needed, not {p!r}') for i, p in enumerate(shape['points'])]
        if any(len(p) == 3 and p[2] < 0 for p in points):
            raise ShapeError('a radius must not be below 0')
    points = [p if len(p) == 3 else [*p, radius] if radius else p for p in points]
    out = {'points': [p[:2] if len(p) == 3 and p[2] == 0 else p for p in points]}
    path(out)                                   # a radius that does not fit its corner is refused here
    return out


def path(shape):
    """The edge of a normal shape as [('line', a, b), ('arc', a, middle, b)] or [('circle', centre, radius)]."""
    if 'circle' in shape:
        return [('circle', tuple(shape['circle']), shape['diameter'] / 2)]
    points, n = shape['points'], len(shape['points'])
    corners, used = [], [0.0] * n               # used[i]: what the corners take of the edge from i to i + 1
    for i, p in enumerate(points):
        a, b, r = points[i - 1], points[(i + 1) % n], p[2] if len(p) == 3 else 0.0
        if not r:
            corners.append((tuple(p[:2]), None, tuple(p[:2])))
            continue
        (ax, ay), (bx, by) = (((q[0] - p[0]), (q[1] - p[1])) for q in (a, b))
        la, lb = math.hypot(ax, ay), math.hypot(bx, by)
        if la < 1e-9 or lb < 1e-9:
            raise ShapeError(f'two points at the same place, ({p[0]:g}, {p[1]:g})')
        ux, uy, vx, vy = ax / la, ay / la, bx / lb, by / lb
        half = math.acos(max(-1.0, min(1.0, ux * vx + uy * vy))) / 2
        if half > math.pi / 2 - 1e-6:           # a point on a straight edge has no corner to round
            corners.append((tuple(p[:2]), None, tuple(p[:2])))
            continue
        if half < 1e-6:
            raise ShapeError(f'the edge turns back on itself at ({p[0]:g}, {p[1]:g})')
        t = r / math.tan(half)
        used[i - 1] += t
        used[i] += t
        mx, my = ux + vx, uy + vy
        m = math.hypot(mx, my)
        reach = r / math.sin(half) - r          # from the corner to the middle of the arc
        corners.append(((p[0] + ux * t, p[1] + uy * t), (p[0] + mx / m * reach, p[1] + my / m * reach), (p[0] + vx * t, p[1] + vy * t)))
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        if used[i] > math.hypot(b[0] - a[0], b[1] - a[1]) + 1e-5:
            raise ShapeError(f'the radius is too large for the edge from ({a[0]:g}, {a[1]:g}) to ({b[0]:g}, {b[1]:g})')
    out = []
    for i, (start, middle, end) in enumerate(corners):
        if middle:
            out.append(('arc', start, middle, end))
        after = corners[(i + 1) % n][0]
        if math.hypot(after[0] - end[0], after[1] - end[1]) > 1e-4:
            out.append(('line', end, after))
    # pieces meet in exactly one point: rounding must not leave a gap in the board's edge
    return [(*piece[:-1], out[(i + 1) % len(out)][1]) for i, piece in enumerate(out)]


def _arc(a, m, b):
    """Points along the arc from a through m to b, without b."""
    (ax, ay), (mx, my), (bx, by) = a, m, b
    d = 2 * (ax * (my - by) + mx * (by - ay) + bx * (ay - my))
    sa, sm, sb = ax * ax + ay * ay, mx * mx + my * my, bx * bx + by * by
    cx, cy = (sa * (my - by) + sm * (by - ay) + sb * (ay - my)) / d, (sa * (bx - mx) + sm * (ax - bx) + sb * (mx - ax)) / d
    r = math.hypot(ax - cx, ay - cy)
    t0, tm, t1 = (math.atan2(y - cy, x - cx) for x, y in (a, m, b))
    turn = (t1 - t0) % (2 * math.pi)
    if (tm - t0) % (2 * math.pi) > turn:
        turn -= 2 * math.pi
    n = max(2, math.ceil(abs(turn) / _step(r)))
    return [(cx + r * math.cos(t0 + turn * i / n), cy + r * math.sin(t0 + turn * i / n)) for i in range(n)]


def _step(r):
    return 2 * math.acos(max(0.0, 1 - ERROR / r)) if r > ERROR else math.pi / 2


def polygon(shape):
    """A normal shape as a list of points [x, y]."""
    out = []
    for piece in path(shape):
        if piece[0] == 'circle':
            (cx, cy), r = piece[1:]
            n = 4 * math.ceil(math.pi / 2 / _step(r))           # with a point at each side: the box is exact
            out += [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
        elif piece[0] == 'arc':
            out += _arc(*piece[1:])
        else:
            out.append(piece[1])
    return [[round(x, 6), round(y, 6)] for x, y in out]


def straight(shape):
    """True for a polygon without a round part."""
    return 'points' in shape and all(len(p) == 2 for p in shape['points'])


def square_corners(shape):
    """The corners of a cut-out that are not rounded and point outwards from it: a milling cutter cannot reach into them."""
    if 'circle' in shape:
        return []
    points = shape['points']
    area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
    out = []
    for i, p in enumerate(points):
        a, b = points[i - 1], points[(i + 1) % len(points)]
        turn = (p[0] - a[0]) * (b[1] - p[1]) - (p[1] - a[1]) * (b[0] - p[0])
        if len(p) == 2 and turn * area > 1e-9:
            out.append((p[0], p[1]))
    return out


def narrowest(shape):
    """The width of a shape at its narrowest, measured across its middle line for a circle, else as the smallest distance
    between two of its straight edges that face each other (its box for a shape without such a pair)."""
    if 'circle' in shape:
        return shape['diameter']
    points = [p[:2] for p in shape['points']]
    edges = list(zip(points, points[1:] + points[:1]))
    xs, ys = zip(*points)
    best = min(max(xs) - min(xs), max(ys) - min(ys))
    for i, (a, b) in enumerate(edges):
        for j, (c, d) in enumerate(edges[i + 2:], i + 2):
            if (i, j) == (0, len(edges) - 1):
                continue
            (ux, uy), (vx, vy) = (b[0] - a[0], b[1] - a[1]), (d[0] - c[0], d[1] - c[1])
            if ux * vx + uy * vy < 0:                           # they run against each other: the shape lies between them
                best = min(best, geometry.seg_seg_dist(a, b, c, d))
    return best


def crossing(poly):
    """True when two edges of a closed polygon that are not neighbours cross."""
    return any(_cross(a, b, c, d) for a, b, edges in _rest(poly) for c, d in edges)


def _rest(poly):
    edges = list(zip(poly, poly[1:] + poly[:1]))
    for i, (a, b) in enumerate(edges):
        yield a, b, [e for j, e in enumerate(edges[i + 2:], i + 2) if (i, j) != (0, len(edges) - 1)]


def _cross(a, b, c, d):
    def turn(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return turn(a, b, c) * turn(a, b, d) < 0 and turn(c, d, a) * turn(c, d, b) < 0


def gap(p, q):
    """The smallest distance between the edges of two polygons; 0 when they cross."""
    return min(geometry.seg_seg_dist(a, b, c, d) for a, b in zip(p, p[1:] + p[:1]) for c, d in zip(q, q[1:] + q[:1]))

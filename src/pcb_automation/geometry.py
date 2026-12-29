"""Plane geometry for the layout code, in millimetres. Plain Python: nothing here needs KiCad.

Copper on one layer is a list of items `(net, kind, shape, half_width)`:
`('seg', ((x0, y0), (x1, y1)))` a track, `('pt', (x, y))` a round pad or via, `('box', (x0, y0, x1, y1))`
a pad's bounding box. `clear_of` answers whether a new track keeps its clearance from every item of
another net, and `maze` finds a path between two points on a grid. Both are ports of the gap closer in
ic-tester's route_pcb.py.
"""

import heapq


def dist(a, b):
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5


def dist_to_box(x, y, box):
    dx = max(box[0] - x, 0.0, x - box[2])
    dy = max(box[1] - y, 0.0, y - box[3])
    return (dx * dx + dy * dy) ** 0.5


def seg_point_dist(ax, ay, bx, by, px, py):
    dx, dy = bx - ax, by - ay
    n = dx * dx + dy * dy
    f = 0.0 if n == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / n))
    return ((ax + f * dx - px) ** 2 + (ay + f * dy - py) ** 2) ** 0.5


def seg_seg_dist(a, b, c, d):
    def ccw(p, q, r):
        return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    if (ccw(a, b, c) > 0) != (ccw(a, b, d) > 0) and (ccw(c, d, a) > 0) != (ccw(c, d, b) > 0):
        return 0.0
    return min(seg_point_dist(*a, *b, *c), seg_point_dist(*a, *b, *d),
               seg_point_dist(*c, *d, *a), seg_point_dist(*c, *d, *b))


def seg_box_dist(a, b, box, step=0.05):
    """Distance from a segment to a box, sampled every `step` along the segment."""
    n = max(2, int(dist(a, b) / step))
    return min(dist_to_box(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, box) for i in range(n + 1))


def blocker(items, net, a, b, half, clearance):
    """The first item of another net that a track from a to b (half width `half`) comes closer to than `clearance`,
    or None."""
    for item in items:
        code, kind, g, w = item
        if code == net:
            continue
        need = half + w + clearance
        if kind == 'seg':
            d = seg_seg_dist(a, b, g[0], g[1])
        elif kind == 'pt':
            d = seg_point_dist(*a, *b, *g)
        else:
            d = seg_box_dist(a, b, g)
        if d < need:
            return item
    return None


def clear_of(items, net, a, b, half, clearance):
    """True when a track from a to b (half width `half`) keeps `clearance` from every item of another net."""
    return blocker(items, net, a, b, half, clearance) is None


def point_in_polygon(x, y, poly):
    inside = False
    for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            inside = not inside
    return inside


def _seg_hits_rect(a, b, r):
    """True when the segment a-b touches the open rectangle r = (x0, y0, x1, y1)."""
    x0, y0, x1, y1 = r
    t0, t1 = 0.0, 1.0
    for p, d, lo, hi in ((a[0], b[0] - a[0], x0, x1), (a[1], b[1] - a[1], y0, y1)):
        if abs(d) < 1e-12:
            if p <= lo or p >= hi:
                return False
            continue
        ta, tb = sorted(((lo - p) / d, (hi - p) / d))
        t0, t1 = max(t0, ta), min(t1, tb)
        if t0 >= t1:
            return False
    return True


def rect_in_polygon(rect, poly, margin=0.0):
    """True when the rectangle (x0, y0, x1, y1), grown by `margin` on every side, lies inside the polygon."""
    r = (rect[0] - margin, rect[1] - margin, rect[2] + margin, rect[3] + margin)
    if not all(point_in_polygon(x, y, poly) for x in (r[0], r[2]) for y in (r[1], r[3])):
        return False
    return not any(_seg_hits_rect(a, b, r) for a, b in zip(poly, poly[1:] + poly[:1]))


def rect_meets_polygon(rect, poly, margin=0.0):
    """True when the rectangle, grown by `margin` on every side, shares any area with the polygon."""
    r = (rect[0] - margin, rect[1] - margin, rect[2] + margin, rect[3] + margin)
    return any(_seg_hits_rect(a, b, r) for a, b in zip(poly, poly[1:] + poly[:1])) or point_in_polygon((r[0] + r[2]) / 2, (r[1] + r[3]) / 2, poly)


def rects_overlap(a, b, gap=0.0):
    return a[0] < b[2] + gap and a[2] > b[0] - gap and a[1] < b[3] + gap and a[3] > b[1] - gap


def maze(items, keepouts, net, a, b, half, clearance, step=0.2, margin=8.0):
    """A* on a grid over one layer, inside the box around a and b plus `margin`.

    Cells within clearance of other-net copper, or inside a keep-out box, are blocked. Returns the
    corner points of the path from a to b, or None. The caller checks the returned segments with
    `clear_of`: the grid is a search aid, not the proof.
    """
    x0, y0 = min(a[0], b[0]) - margin, min(a[1], b[1]) - margin
    nx = int((max(a[0], b[0]) + margin - x0) / step) + 1
    ny = int((max(a[1], b[1]) + margin - y0) / step) + 1
    blocked = bytearray(nx * ny)

    def mark(bx0, by0, bx1, by1, inside):
        i0, i1 = max(0, int((bx0 - x0) / step)), min(nx - 1, int((bx1 - x0) / step) + 1)
        j0, j1 = max(0, int((by0 - y0) / step)), min(ny - 1, int((by1 - y0) / step) + 1)
        for j in range(j0, j1 + 1):
            y = y0 + j * step
            for i in range(i0, i1 + 1):
                if inside(x0 + i * step, y):
                    blocked[j * nx + i] = 1

    for code, kind, g, w in items:
        if code == net:
            continue
        r = w + half + clearance
        if kind == 'seg':
            (sx, sy), (ex, ey) = g
            mark(min(sx, ex) - r, min(sy, ey) - r, max(sx, ex) + r, max(sy, ey) + r,
                 lambda x, y, sx=sx, sy=sy, ex=ex, ey=ey, r=r: seg_point_dist(sx, sy, ex, ey, x, y) < r)
        elif kind == 'pt':
            mark(g[0] - r, g[1] - r, g[0] + r, g[1] + r, lambda x, y, g=g, r=r: (x - g[0]) ** 2 + (y - g[1]) ** 2 < r * r)
        else:
            mark(g[0] - r, g[1] - r, g[2] + r, g[3] + r, lambda x, y, g=g, r=r: dist_to_box(x, y, g) < r)
    for k in keepouts:
        mark(k[0] - half, k[1] - half, k[2] + half, k[3] + half, lambda x, y: True)

    def cell(p):
        return int(round((p[0] - x0) / step)), int(round((p[1] - y0) / step))
    start, goal = cell(a), cell(b)
    for c in (start, goal):                  # the ends sit on their own pads or vias: free a small disc round them
        for dj in range(-3, 4):
            for di in range(-3, 4):
                i, j = c[0] + di, c[1] + dj
                if 0 <= i < nx and 0 <= j < ny and di * di + dj * dj <= 9:
                    blocked[j * nx + i] = 0
    moves = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]
    came, cost = {start: None}, {start: 0.0}
    heap = [(0.0, start)]
    while heap:
        _, c = heapq.heappop(heap)
        if c == goal:
            break
        for di, dj, w in moves:
            n = (c[0] + di, c[1] + dj)
            if not (0 <= n[0] < nx and 0 <= n[1] < ny) or blocked[n[1] * nx + n[0]]:
                continue
            g = cost[c] + w + (0.3 if came[c] and (c[0] - came[c][0], c[1] - came[c][1]) != (di, dj) else 0.0)
            if g < cost.get(n, 1e18):
                cost[n], came[n] = g, c
                dx, dy = abs(goal[0] - n[0]), abs(goal[1] - n[1])
                heapq.heappush(heap, (g + max(dx, dy) + 0.4142 * min(dx, dy), n))
    if goal not in came:
        return None
    cells = []
    c = goal
    while c is not None:
        cells.append(c)
        c = came[c]
    cells.reverse()
    pts = [a]
    for k in range(1, len(cells) - 1):        # keep only the corners
        d0 = (cells[k][0] - cells[k - 1][0], cells[k][1] - cells[k - 1][1])
        d1 = (cells[k + 1][0] - cells[k][0], cells[k + 1][1] - cells[k][1])
        if d0 != d1:
            pts.append((x0 + cells[k][0] * step, y0 + cells[k][1] * step))
    pts.append(b)
    return pts

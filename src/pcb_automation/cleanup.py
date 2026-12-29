"""What happens to a board after a router ran: a port of the clean-up steps of ic-tester's route_pcb.py.

- `clear_copper_areas`: take router copper of other nets out of the hand-drawn copper areas.
- `prune_hand_laid`: take router copper off the nets that were laid in full by hand.
- `pour_ground`, `stitch`, `stitch_islands`: ground pours on the outer layers, tied to each other
  (and to a ground plane) by vias.
- `remove_shorts`: take out the router's side of every short or clearance error KiCad's DRC finds.
- `close_gaps`: join what the router left open, from KiCad's own list of open connections: a
  straight or one-bend track, a via and a track on another layer, or a small maze route. Every new
  track and via is checked for clearance against every other net before it is added.
- `silk_refs`: move references parked on the fabrication layer onto the silkscreen where one fits.

No via goes into a surface-mount pad, its own net's included: an open hole there draws the solder away. Only when a
pad cannot be connected otherwise does it get one, and `vias_in_pads` names it for the report.

Locked copper is never removed here: locked means laid by hand (recipes.py).
Runs in KiCad's Python (see worker.py). Geometry is in page mm.
"""

import math

import pcbnew

from . import geometry
from .board import add_track, add_via, box_mm, copper_items, copper_layers, is_via, plane_layers, smd_pads, xy_mm

MM = pcbnew.FromMM
VIAS = ((0.6, 0.3), (0.45, 0.2))        # (diameter, hole): the standard via, then the smallest; a fab gives its own
PAD_GAP = 0.05                          # mm between a via's ring and a solder pad


def _point(x, y):
    return pcbnew.VECTOR2I(MM(x), MM(y))


class KeepOuts:
    """Where the board forbids tracks or vias: its keep-out areas, those KiCad's own footprints bring along, and its edge."""

    def __init__(self, b):
        self.b, self.tracks, self.vias = b, {layer: [] for layer in copper_layers(b)}, []
        for z in [*b.Zones(), *(z for fp in b.GetFootprints() for z in fp.Zones())]:
            if not z.GetIsRuleArea():
                continue
            layers = [layer for layer in self.tracks if z.IsOnLayer(layer)]
            if z.GetDoNotAllowTracks():
                for layer in layers:
                    self.tracks[layer].append(z)
            if z.GetDoNotAllowVias() and layers:
                self.vias.append(z)
        self.gap = pcbnew.ToMM(b.GetDesignSettings().m_CopperEdgeClearance)
        self.edges = []                     # the board's edge and its cut-outs, as straight pieces in page mm
        outline = pcbnew.SHAPE_POLY_SET()
        b.GetBoardPolygonOutlines(outline, False)
        for i in range(outline.OutlineCount()):
            for line in (outline.Outline(i), *(outline.Hole(i, k) for k in range(outline.HoleCount(i)))):
                points = [xy_mm(line.CPoint(k)) for k in range(line.PointCount())]
                self.edges += list(zip(points, points[1:] + points[:1]))

    def _off_edge(self, a, c, need):
        x0, x1, y0, y1 = min(a[0], c[0]) - need, max(a[0], c[0]) + need, min(a[1], c[1]) - need, max(a[1], c[1]) + need
        return not any(min(p[0], q[0]) < x1 and max(p[0], q[0]) > x0 and min(p[1], q[1]) < y1 and max(p[1], q[1]) > y0
                       and geometry.seg_seg_dist(a, c, p, q) < need for p, q in self.edges)

    def track_fits(self, layer, a, c, half):
        if not self._off_edge(a, c, half + self.gap):
            return False
        s = pcbnew.SEG(_point(*a), _point(*c))
        return not any(z.Outline().Collide(s, MM(half)) for z in self.tracks[layer])

    def via_fits(self, v, diameter):
        return self._off_edge(v, v, diameter / 2 + self.gap) and not any(z.Outline().Collide(_point(*v), MM(diameter / 2)) for z in self.vias)

    def boxes(self, layer):
        """What a search on a grid has to go round: the keep-outs' boxes, and the board's edge in short pieces."""
        out = [box_mm(z) for z in self.tracks[layer]]
        for (ax, ay), (bx, by) in self.edges:
            n = max(1, math.ceil(max(abs(bx - ax), abs(by - ay)) / 0.5)) if ax != bx and ay != by else 1
            pts = [(ax + (bx - ax) * i / n, ay + (by - ay) * i / n) for i in range(n + 1)]
            out += [(min(p[0], q[0]) - self.gap, min(p[1], q[1]) - self.gap, max(p[0], q[0]) + self.gap, max(p[1], q[1]) + self.gap)
                    for p, q in zip(pts, pts[1:])]
        return out


def _off_pads(pads, v, diameter):
    """True when a via at v touches none of the solder pads (board.smd_pads)."""
    return all(geometry.dist_to_box(*v, box) >= diameter / 2 + PAD_GAP for _, box in pads)


def vias_in_pads(b):
    """The surface-mount pads with the hole of a via in them, by name. Vias laid by hand (locked) are not counted."""
    pads = smd_pads(b)
    vias = [(xy_mm(t.GetPosition()), pcbnew.ToMM(t.GetDrillValue()) / 2) for t in b.GetTracks() if is_via(t) and not t.IsLocked()]
    return sorted({name for name, box in pads if any(geometry.dist_to_box(*v, box) < r for v, r in vias)})


def signal_layers(b):
    """Copper layers a track may use: every copper layer that is not reserved for a plane."""
    planes = set(plane_layers(b))
    return [layer for layer in copper_layers(b) if layer not in planes]


# ---------------------------------------------------------------------- removing router copper
def clear_copper_areas(b, grounds=('GND',), clearance=0.15):
    """Remove the router's (unlocked) tracks and vias of other nets that reach into a hand-drawn copper area.

    Freerouting gets such areas as planes but still routes through them, which splits the fill.
    Ground copper inside them goes too, locked or not. `close_gaps` reconnects what this opens.
    """
    areas = [z for z in b.Zones() if not z.GetIsRuleArea() and z.GetNetname() not in grounds
             and z.GetLayer() in (pcbnew.F_Cu, pcbnew.B_Cu)]
    gnd = {b.FindNet(net).GetNetCode() for net in grounds if b.FindNet(net) is not None}
    gone = []
    for t in list(b.GetTracks()):
        if t.IsLocked() and t.GetNetCode() not in gnd:
            continue
        for z in areas:
            if t.GetNetCode() == z.GetNetCode():
                continue
            if is_via(t):
                hit = z.Outline().Collide(t.GetPosition(), t.GetWidth(z.GetLayer()) // 2 + MM(clearance))
            elif t.GetLayer() == z.GetLayer():
                hit = z.Outline().Collide(pcbnew.SEG(t.GetStart(), t.GetEnd()), t.GetWidth() // 2 + MM(clearance))
            else:
                hit = False
            if hit:
                b.Remove(t)
                gone.append(t)
                break
    return gone


def prune_hand_laid(b, nets):
    """The nets laid in full before routing keep only that copper: remove whatever a router added to them."""
    codes = {b.FindNet(n).GetNetCode() for n in nets if b.FindNet(n) is not None}
    gone = [t for t in b.GetTracks() if t.GetNetCode() in codes and not t.IsLocked()]
    for t in gone:
        b.Remove(t)
    return gone


def remove_shorts(b, report):
    """Remove the router's (unlocked) item of each short, crossing or clearance error in a DRC report."""
    ids = {t.m_Uuid.AsString(): t for t in b.GetTracks()}
    gone = []
    for v in report.get('violations', []):
        if v['type'] not in ('shorting_items', 'tracks_crossing', 'clearance'):
            continue
        for i in v['items']:
            t = ids.get(i.get('uuid'))
            if t is not None and not t.IsLocked() and t not in gone:
                b.Remove(t)
                gone.append(t)
                break
    return gone


# ---------------------------------------------------------------------- ground
PAD_CONNECTIONS = {'thermal': 'ZONE_CONNECTION_THERMAL', 'solid': 'ZONE_CONNECTION_FULL',
                   'solid_smd': 'ZONE_CONNECTION_THT_THERMAL'}


def pour_ground(b, net='GND', layers=('F.Cu', 'B.Cu'), clearance=0.25, min_width=0.2, thermal_gap=0.3, spoke=0.4,
                pads='thermal', area=None):
    """A ground pour over the whole board on each given layer, replacing any ground pour already there.

    `pads`: 'thermal' (reliefs on every pad), 'solid_smd' (reliefs on through-hole pads only: a small
    SMD pad between its neighbours has no room for two spokes) or 'solid'.
    `area`: the part of the board that is this ground's own, as points from the drill origin with Y up. It wins over the pour of
    the whole board and gives way to hand-drawn copper areas.
    """
    gnd = b.FindNet(net)
    if gnd is None:
        return 0
    ids = [b.GetLayerID(name) for name in layers]
    old = [z for z in b.Zones() if not z.GetIsRuleArea() and z.GetNetCode() == gnd.GetNetCode() and z.GetLayer() in ids
           and len(z.GetLayerSet().Seq()) == 1 and z.GetZoneName().startswith(f'{net} ')]
    for z in old:
        b.Remove(z)
    outline = pcbnew.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(outline, False)
    edge = outline.Outline(0)
    points = [edge.CPoint(i) for i in range(edge.PointCount())]
    if area:
        origin = b.GetDesignSettings().GetAuxOrigin()
        points = [pcbnew.VECTOR2I(origin.x + MM(x), origin.y - MM(y)) for x, y in area]
        for z in b.Zones():                                 # room between the whole board's pour (0) and hand-drawn copper
            if not z.GetIsRuleArea() and z.GetAssignedPriority() and z not in old and not z.GetZoneName().endswith(' area'):
                z.SetAssignedPriority(z.GetAssignedPriority() + 1)
    for layer in ids:
        z = pcbnew.ZONE(b)
        z.SetLayer(layer)
        z.SetNet(gnd)
        z.SetZoneName(f'{net} {b.GetLayerName(layer)}' + (' area' if area else ''))
        z.SetAssignedPriority(1 if area else 0)
        z.SetMinThickness(MM(min_width))
        z.SetLocalClearance(MM(clearance))
        z.SetPadConnection(getattr(pcbnew, PAD_CONNECTIONS[pads]))
        z.SetThermalReliefGap(MM(thermal_gap))
        z.SetThermalReliefSpokeWidth(MM(spoke))
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        o = z.Outline()
        o.NewOutline()
        for p in points:
            o.Append(p)
        b.Add(z)
    return old                              # the caller keeps the removed zones referenced until it is done


def fill(b):
    pcbnew.ZONE_FILLER(b).Fill(b.Zones())


def _fills(b, code):
    fills = {}
    for z in b.Zones():
        if not z.GetIsRuleArea() and z.GetNetCode() == code and len(z.GetLayerSet().Seq()) == 1:
            fills[z.GetLayer()] = z.GetFilledPolysList(z.GetLayer())
    return fills


def _ring(via_d):
    r = via_d / 2 + 0.05
    return [(0, 0)] + [(r * dx, r * dy) for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1),
                                                       (0.7, 0.7), (-0.7, 0.7), (0.7, -0.7), (-0.7, -0.7))]


def stitch(b, net='GND', pitch=4.0, via_d=0.6, via_hole=0.3):
    """Ground vias on a grid wherever the top and bottom pours both have room, clear of inner-layer tracks, of solder
    pads and of areas without vias."""
    gnd = b.FindNet(net)
    fills = _fills(b, gnd.GetNetCode())
    outer = [layer for layer in (pcbnew.F_Cu, pcbnew.B_Cu) if layer in fills]
    if len(outer) < 2:
        return 0
    inner = [(xy_mm(t.GetStart()), xy_mm(t.GetEnd()), pcbnew.ToMM(t.GetWidth()) / 2) for t in b.GetTracks()
             if not is_via(t) and t.GetLayer() not in (pcbnew.F_Cu, pcbnew.B_Cu) and t.GetNetCode() != gnd.GetNetCode()]
    vias = [xy_mm(t.GetPosition()) for t in b.GetTracks() if is_via(t)]
    bb = b.GetBoardEdgesBoundingBox()
    x0, y0, x1, y1 = (pcbnew.ToMM(v) for v in (bb.GetX(), bb.GetY(), bb.GetRight(), bb.GetBottom()))
    ring, keepouts, pads = _ring(via_d), KeepOuts(b), smd_pads(b)

    def inside(layer, x, y):
        return all(fills[layer].Contains(_point(x + dx, y + dy)) for dx, dy in ring)
    added = 0
    y = y0 + pitch / 2
    while y < y1:
        x = x0 + pitch / 2
        while x < x1:
            if (all(inside(layer, x, y) for layer in outer)
                    and all(geometry.seg_point_dist(*a, *c, x, y) >= via_d / 2 + w + 0.2 for a, c, w in inner)
                    and all((x - vx) ** 2 + (y - vy) ** 2 >= 1.0 for vx, vy in vias) and keepouts.via_fits((x, y), via_d)
                    and _off_pads(pads, (x, y), via_d)):
                add_via(b, gnd, (x, y), via_d, via_hole)
                vias.append((x, y))
                added += 1
            x += pitch
        y += pitch
    return added


def stitch_islands(b, net='GND', via_d=0.6, via_hole=0.3, step=0.25, hole_gap=0.25, in_pads=False):
    """One via into every top or bottom ground island that has no ground via or through-hole pad of its own.

    A through-hole pad with a thermal relief sits in a gap of the fill, so it counts as the island's when
    the island's outline comes within reach of it. The new via goes inside that island (not merely inside
    some fill of the layer), clear of other nets on the other layers and of solder pads, and `hole_gap` from every
    other hole. `in_pads` allows a solder pad where an island has no other place.
    Returns (vias added, islands without room).
    """
    gnd = b.FindNet(net)
    code = gnd.GetNetCode()
    fills = _fills(b, code)
    vias = [t.GetPosition() for t in b.GetTracks() if is_via(t) and t.GetNetCode() == code]
    pth = [(p.GetPosition(), max(p.GetSize().x, p.GetSize().y) // 2 + MM(0.6)) for p in b.GetPads()
           if p.GetNetCode() == code and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    holes = [(xy_mm(t.GetPosition()), pcbnew.ToMM(t.GetDrillValue()) / 2) for t in b.GetTracks() if is_via(t)]
    holes += [(xy_mm(p.GetPosition()), pcbnew.ToMM(max(p.GetDrillSize().x, p.GetDrillSize().y)) / 2) for p in b.GetPads()
              if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)]
    others = {layer: copper_items(b, layer) for layer in copper_layers(b)}
    ring, keepouts, pads = _ring(via_d), KeepOuts(b), smd_pads(b)
    added, stuck = 0, 0

    def anchored(outline):
        return any(outline.PointInside(v) for v in vias) or any(
            outline.PointInside(c) or outline.Collide(c, reach) for c, reach in pth)

    for layer in (pcbnew.F_Cu, pcbnew.B_Cu):
        f = fills.get(layer)
        if f is None:
            continue
        for i in range(f.OutlineCount()):
            outline = f.Outline(i)
            if anchored(outline):
                continue
            bb = outline.BBox()
            x0, y0, x1, y1 = (pcbnew.ToMM(v) for v in (bb.GetX(), bb.GetY(), bb.GetRight(), bb.GetBottom()))
            spot, on_pad = None, None
            y = y0
            while spot is None and y <= y1:
                x = x0
                while x <= x1:
                    if outline.PointInside(_point(x, y)) and all(f.Contains(_point(x + dx, y + dy)) for dx, dy in ring) \
                            and all(geometry.dist((x, y), c) >= via_hole / 2 + r + hole_gap for c, r in holes) \
                            and all(geometry.clear_of(others[ly], code, (x, y), (x, y), via_d / 2, 0.2)
                                    for ly in others if ly != layer) and keepouts.via_fits((x, y), via_d):
                        if _off_pads(pads, (x, y), via_d):
                            spot = (x, y)
                            break
                        on_pad = on_pad or (x, y)
                    x += step
                y += step
            spot = spot or (on_pad if in_pads else None)
            if spot is None:
                stuck += 1
                continue
            via = add_via(b, gnd, spot, via_d, via_hole)
            vias.append(via.GetPosition())
            holes.append((spot, via_hole / 2))
            for ly in others:
                others[ly].append((code, 'pt', spot, via_d / 2))
            added += 1
    return added, stuck


# ---------------------------------------------------------------------- closing gaps
def close_gaps(b, unrouted, width=0.15, clearance=0.15, reach=40.0, vias=VIAS):
    """Join the pairs a router left open, where the new copper clears every other net.

    `unrouted` is the `unconnected_items` list of KiCad's DRC report. Each end is a pad centre, a
    via, or the end of the reported track nearest the other item. Tried in order: a straight or
    one-bend track (or a maze route) on a layer both ends reach; a via beside an end that is on one
    outer layer only and a track on another layer to the other end (or to a via beside it); a track
    from a stranded pad to any other copper of its net within 6 mm, on the pad's own side. A pad that
    its net's pour does not reach (KiCad reports the pour as the other end) gets a via beside it into
    the same net's copper on another layer, or else a track to other copper of its net on its side.
    Keep-out areas are respected throughout. `vias` are the sizes to try, in order; a via goes into a solder pad only
    when no size fits beside it.
    Returns (closed, [what is still open]).
    """
    holes = {float(d): hole for d, hole in vias}
    layers = {str(b.GetLayerName(layer)): layer for layer in signal_layers(b)}
    every = set(layers.values())
    top = pcbnew.F_Cu
    order = [layer for layer in (pcbnew.F_Cu, pcbnew.B_Cu) if layer in every] + [layer for layer in layers.values()
                                                                                if layer not in (pcbnew.F_Cu, pcbnew.B_Cu)]
    below = [layer for layer in order if layer != top]
    below = [layer for layer in below if layer != pcbnew.B_Cu] + [layer for layer in below if layer == pcbnew.B_Cu]
    items = {layer: copper_items(b, layer) for layer in copper_layers(b)}
    tracks = [t for t in b.GetTracks() if not is_via(t)]
    # every hole that reaches all layers: (centre, net code); a via is never put on or against one
    through = [(xy_mm(t.GetPosition()), t.GetNetCode()) for t in b.GetTracks() if is_via(t)]
    through += [(xy_mm(p.GetPosition()), p.GetNetCode()) for p in b.GetPads()
                if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)]
    dist = geometry.dist
    closed, left = 0, []

    def end_point(desc, pos, other):
        """(point, layers it can be reached on), or None. A track end sitting on a via or a through-hole
        pad is reachable on every layer, and is preferred."""
        if desc.startswith('Zone'):
            return None
        if desc.startswith('PTH pad') or desc.startswith('Via'):
            return pos, every
        layer = next((layers[n] for n in layers if f'on {n}' in desc), None)
        if layer is None:
            return None
        if not desc.startswith('Track'):
            return pos, {layer}
        ends = [e for t in tracks if t.GetLayer() == layer and f'[{t.GetNetname()}]' in desc
                and dist(xy_mm(t.GetStart()), pos) < 0.01 for e in (xy_mm(t.GetStart()), xy_mm(t.GetEnd()))]
        if not ends:
            return None
        ranked = sorted(((not any(dist(e, h) < 0.05 for h, _ in through), dist(e, other), e) for e in ends))
        on_hole, _, e = ranked[0]
        return e, ({layer} if on_hole else every)

    keepouts, pads = KeepOuts(b), smd_pads(b)

    def clear(layer, net, a, c):
        return geometry.clear_of(items[layer], net, a, c, width / 2, clearance) and keepouts.track_fits(layer, a, c, width / 2)

    def via_clear(net, v, vd):
        return all(geometry.clear_of(items[ly], net, v, v, vd / 2, clearance) for ly in items) and keepouts.via_fits(v, vd)

    def path(layer, net, a, c):
        """Points of a clear path from a to c on one layer: straight, one bend (L or dog-leg), or a maze route."""
        if clear(layer, net, a, c):
            return [a, c]
        d = dist(a, c) or 1.0
        nx, ny = -(c[1] - a[1]) / d, (c[0] - a[0]) / d
        mids = [(a[0], c[1]), (c[0], a[1])]
        mids += [((a[0] + c[0]) / 2 + nx * s * k * 0.25, (a[1] + c[1]) / 2 + ny * s * k * 0.25)
                 for k in range(1, 17) for s in (1, -1)]
        for m in mids:
            if clear(layer, net, a, m) and clear(layer, net, m, c):
                return [a, m, c]
        pts = geometry.maze(items[layer], keepouts.boxes(layer), net, a, c, width / 2, clearance)
        if pts and all(clear(layer, net, p, q) for p, q in zip(pts, pts[1:])):
            return pts
        return None

    def vias_beside(net, p, side, toward, limit=8):
        """Up to `limit` via sites 0.6-2 mm from p whose barrel and stub (on the layer `side`) clear everything.

        An existing via of the net within reach comes first, as (its centre, 0): only the stub is new. Sites in a
        solder pad come last.
        """
        found = [(h, 0) for h, code in sorted(through, key=lambda t: dist(t[0], p))
                 if code == net and 0.3 < dist(h, p) <= 2.0 and clear(side, net, p, h)][:limit]
        for on_pad, vd in [(on_pad, vd) for on_pad in (False, True) for vd, _ in vias]:
            cands = [(p[0] + r * math.cos(2 * math.pi * k / 16), p[1] + r * math.sin(2 * math.pi * k / 16))
                     for k in range(16) for r in (0.6, 0.8, 1.0, 1.3, 1.6, 2.0)]
            cands.sort(key=lambda v: dist(v, toward) + dist(v, p))
            for v in cands:
                if len(found) >= limit:
                    return found
                if _off_pads(pads, v, vd) == on_pad:
                    continue
                if any(dist(v, h) < vd + 0.1 for h, _ in through):   # never on or against another hole
                    continue
                if clear(side, net, p, v) and via_clear(net, v, vd):
                    found.append((v, vd))
                    if len(found) >= limit:
                        return found
        return found

    def track(net, a, c, layer):
        add_track(b, net, a, c, layer, width)
        items[layer].append((net.GetNetCode(), 'seg', (a, c), width / 2))

    def via(net, v, vd):
        add_via(b, net, v, vd, holes[vd])
        through.append((v, net.GetNetCode()))
        for layer in items:
            items[layer].append((net.GetNetCode(), 'pt', v, vd / 2))

    def outer(on):
        """The outer layer a one-sided end is on, or None."""
        return next((layer for layer in (pcbnew.F_Cu, pcbnew.B_Cu) if layer in on), None)

    def to_copper(net, end, side):
        """A track on the pad's own side from a stranded pad to the nearest other copper of its net."""
        code = net.GetNetCode()
        targets = [xy_mm(t.GetStart()) for t in tracks if t.GetNetCode() == code and t.GetLayer() == side]
        targets += [xy_mm(t.GetEnd()) for t in tracks if t.GetNetCode() == code and t.GetLayer() == side]
        targets += [xy_mm(p.GetPosition()) for p in b.GetPads() if p.GetNetCode() == code and p.IsOnLayer(side)]
        targets = sorted((t for t in targets if 0.3 < dist(t, end) < 6.0), key=lambda t: dist(t, end))
        for t in targets[:40]:
            pts = path(side, code, end, t)
            if pts:
                for p, q in zip(pts, pts[1:]):
                    track(net, p, q, side)
                return True
        return False

    def to_pour(net, end, side):
        """A via beside a pad into its net's pour or plane on another layer."""
        fills = {layer: f for layer, f in _fills(b, net.GetNetCode()).items() if layer != side}
        for v, vd in vias_beside(net.GetNetCode(), end, side, end, limit=24):
            ring = _ring(vd)
            if any(all(f.Contains(_point(v[0] + dx, v[1] + dy)) for dx, dy in ring) for f in fills.values()):
                via(net, v, vd)
                track(net, end, v, side)
                return True
        return False

    def ways_to(layer, code, end, on, toward):
        """[(point, via)] from which a track on `layer` can leave an end: the end itself (via None) when it is on that
        layer, else vias beside it on its own outer side (their diameter, 0 for one that is there already)."""
        if layer in on:
            return [(end, None)]
        return vias_beside(code, end, outer(on), toward) if outer(on) is not None else []

    for u in unrouted:
        (a_desc, pa), (b_desc, pb) = ((i['description'], (i['pos']['x'], i['pos']['y'])) for i in u['items'])
        net = b.FindNet(a_desc.split('[', 1)[1].split(']', 1)[0]) if '[' in a_desc else None
        zone_ends = [d.startswith('Zone') for d in (a_desc, b_desc)]
        if net is not None and sum(zone_ends) == 1:                      # a pad its pour does not reach
            desc, pos = (b_desc, pb) if zone_ends[0] else (a_desc, pa)
            side = outer({layer for name, layer in layers.items() if f'on {name}' in desc}) if desc.startswith('Pad') else None
            if side is not None and (to_pour(net, pos, side) or to_copper(net, pos, side)):
                closed += 1
            else:
                left.append(f'{a_desc} / {b_desc}')
            continue
        ea, eb = end_point(a_desc, pa, pb), end_point(b_desc, pb, pa)
        if net is None or ea is None or eb is None or dist(ea[0], eb[0]) > reach:
            left.append(f'{a_desc} / {b_desc}')
            continue
        code = net.GetNetCode()
        (a, la), (c, lc) = ea, eb
        done, why = False, 'no clear path'
        for layer in order:                                                # 1: on a layer both ends reach
            pts = path(layer, code, a, c) if layer in la and layer in lc else None
            if pts:
                for p, q in zip(pts, pts[1:]):
                    track(net, p, q, layer)
                done = True
                break
        if not done:                                                       # 2: via(s), then another layer
            tries = []
            for rank, layer in enumerate([*below, top]):
                if layer in la and layer in lc:                            # was step 1
                    continue
                va, vb = ways_to(layer, code, a, la, c), ways_to(layer, code, c, lc, a)
                if not va or not vb:
                    why = 'no room for a via beside ' + ('the first end' if not va else 'the second end')
                tries += [(n, rank, layer, x, y) for n, (x, y) in enumerate((x, y) for x in va for y in vb)]
            for _, _, layer, (pa_, vda), (pb_, vdb) in sorted(tries, key=lambda t: t[:2]):       # the nearest vias first
                if (vda and vdb and dist(pa_, pb_) < (vda + vdb) / 2 + clearance) or pa_ == pb_:
                    continue
                pts = path(layer, code, pa_, pb_)
                if pts:
                    for end, on, v, vd in ((a, la, pa_, vda), (c, lc, pb_, vdb)):
                        if vd:                       # a new via
                            via(net, v, vd)
                        if vd is not None:           # a new via or an existing one: the stub to it
                            track(net, end, v, outer(on))
                    for p, q in zip(pts, pts[1:]):
                        track(net, p, q, layer)
                    done = True
                    break
        if not done:                    # 3: from a stranded pad to any other copper of its net on its side
            for end, on, desc in ((a, la, a_desc), (c, lc, b_desc)):
                if not done and desc.startswith('Pad') and outer(on) is not None:
                    done = to_copper(net, end, outer(on))
        if done:
            closed += 1
        else:
            left.append(f'{a_desc} / {b_desc} ({why})')
    return closed, left


# ---------------------------------------------------------------------- silkscreen
def silk_refs(b, size=0.8, thickness=0.15, gap=0.15, skip=('H', 'TP')):
    """Move each reference left on the fabrication layer to the silkscreen of its side where it fits: beside its
    own courtyard, clear of every pad and via of that side (plus gap), every other courtyard, the board edge and
    the references already placed. Parts with no room keep the reference where it is. Returns (moved, kept)."""
    def hit(r, boxes):
        return any(r[0] < o[2] and r[2] > o[0] and r[1] < o[3] and r[3] > o[1] for o in boxes)

    edge = pcbnew.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(edge, False)

    def inside(r, m=0.5):
        return all(edge.Contains(_point(x, y)) for x in (r[0] - m, r[2] + m) for y in (r[1] - m, r[3] + m))

    moved, kept = 0, 0
    for copper_layer, silk, fab, courtyard in ((pcbnew.F_Cu, pcbnew.F_SilkS, pcbnew.F_Fab, pcbnew.F_CrtYd),
                                               (pcbnew.B_Cu, pcbnew.B_SilkS, pcbnew.B_Fab, pcbnew.B_CrtYd)):
        copper = [box_mm(p, gap) for p in b.GetPads() if p.IsOnLayer(copper_layer) or p.GetDrillSize().x]
        copper += [box_mm(t, gap) for t in b.GetTracks() if is_via(t)]
        courts = {}
        for fp in b.GetFootprints():
            fp.BuildCourtyardCaches()
            cy = fp.GetCourtyard(courtyard)
            if cy.OutlineCount():
                bb = cy.BBox()
                courts[fp.GetReference()] = (pcbnew.ToMM(bb.GetX()), pcbnew.ToMM(bb.GetY()),
                                             pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom()))
        texts = [box_mm(fp.Reference()) for fp in b.GetFootprints() if fp.Reference().GetLayer() == silk
                 and fp.Reference().IsVisible()]
        texts += [box_mm(g) for fp in b.GetFootprints() for g in fp.GraphicalItems() if g.GetLayer() == silk]
        texts += [box_mm(d) for d in b.GetDrawings() if d.GetLayer() == silk]
        for fp in sorted(b.GetFootprints(), key=lambda f: f.GetReference()):
            ref = fp.Reference()
            if ref.GetLayer() != fab or fp.GetReference().startswith(tuple(skip)) or fp.GetReference() not in courts:
                continue
            own = courts[fp.GetReference()]
            others = [c for r, c in courts.items() if r != fp.GetReference()]
            ref.SetLayer(silk)
            ref.SetTextSize(pcbnew.VECTOR2I(MM(size), MM(size)))
            ref.SetTextThickness(MM(thickness))
            cx, cy = (own[0] + own[2]) / 2, (own[1] + own[3]) / 2
            placed = False
            for angle in (0, 90):
                ref.SetTextAngleDegrees(angle)
                ref.SetPosition(pcbnew.VECTOR2I(0, 0))
                w0 = box_mm(ref)
                tw, th = w0[2] - w0[0], w0[3] - w0[1]
                for x, y in ((cx, own[1] - th / 2 - 0.05), (cx, own[3] + th / 2 + 0.05),
                             (own[0] - tw / 2 - 0.05, cy), (own[2] + tw / 2 + 0.05, cy)):
                    ref.SetPosition(_point(x, y))
                    r = box_mm(ref)
                    if inside(r) and not hit(r, copper) and not hit(r, others) and not hit(r, texts):
                        texts.append(box_mm(ref, 0.1))
                        placed = True
                        break
                if placed:
                    break
            if placed:
                moved += 1
            else:
                ref.SetLayer(fab)
                ref.SetTextAngleDegrees(0)
                ref.SetPosition(fp.GetPosition())
                kept += 1
    return moved, kept

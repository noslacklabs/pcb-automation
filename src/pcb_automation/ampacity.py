"""Copper against current: does the finished board have a wide enough way for the amperes a script declares?

    CURRENTS = {'rise': 10, 'paths': [('VIN', 3.0, 'J1', 'F1'), ('OUTA', 3.0, 'U1.33', 'R1')]}      # in the board script

Each path is (net, amperes, from, to); an end is a part, or one pad of it as `ref.pad`. The route stage measures the copper
that is there after routing and pouring, whoever laid it, and fails when a path carries less than it has to.

What is measured is the narrowest place of the widest way: all copper of the net on a layer (tracks, pads, areas, pours) is
shrunk by half of the width a current needs, and the current passes if what is left still leads from one end to the other. The
width comes from IPC-2221's formula, I = k dT^0.44 A^0.725 (A in square mils; k 0.048 on an outer layer, 0.024 inside), for
the declared rise in temperature. A change of layer needs vias whose barrels carry the current together.

What it does not see:
- Two narrow ways side by side do not add up (the spokes of a pad's thermal relief do): the result is on the safe side there.
- A neck shorter than half its width, as where a pad meets a track, is not counted: it cools through its ends.
- Pads, wires and the parts themselves. Heat that parts put into the copper. Pulses: declare the r.m.s. current.
"""

import math

RISE = 10.0                                 # degrees C, when a script gives none
OUTER, INNER, PLATING = 35.0, 17.5, 20.0    # um: finished outer copper (1 oz), inner copper (0.5 oz), the wall of a via
MOST = 40.0                                 # A; the formula's charts end near 35 A
_SQ_MIL = 0.0254 ** 2                       # mm2


def width(amps, rise=RISE, inner=False, thickness=None):
    """Track width in mm that IPC-2221 asks for."""
    area = (amps / ((0.024 if inner else 0.048) * rise ** 0.44)) ** (1 / 0.725) * _SQ_MIL
    return area / ((thickness or (INNER if inner else OUTER)) / 1000)


def via_amps(hole, rise=RISE, plating=PLATING):
    """What the barrel of one via carries, by the formula for inner copper."""
    wall = plating / 1000
    return 0.024 * rise ** 0.44 * (math.pi * (hole + wall) * wall / _SQ_MIL) ** 0.725


def problems(currents, design):
    """What is wrong with a script's CURRENTS, in words. Needs no KiCad (the check stage calls it)."""
    out = []
    unknown = [k for k in currents if k not in ('rise', 'paths', 'outer', 'inner')]
    out += [f"CURRENTS: unknown key {k!r}; known: rise, paths, outer, inner" for k in unknown]
    for key in ('rise', 'outer', 'inner'):
        if key in currents and not (isinstance(currents[key], (int, float)) and currents[key] > 0):
            out.append(f'CURRENTS: {key} must be a number above 0, not {currents[key]!r}')
    nets = design.nets()
    for path in currents.get('paths') or ():
        if not (isinstance(path, (tuple, list)) and len(path) == 4 and isinstance(path[1], (int, float)) and 0 < path[1] <= MOST):
            out.append(f'CURRENTS: a path is (net, amperes up to {MOST:g}, from, to), not {path!r}')
            continue
        net, _, *ends = path
        if net not in nets:
            out.append(f'CURRENTS: {net!r} is no net of the design')
            continue
        for end in ends:
            ref, _, pad = str(end).partition('.')
            if not any(r == ref and (not pad or p == pad) for r, p in nets[net]):
                out.append(f'CURRENTS: {end} is not on {net}')
        if ends[0] == ends[1]:
            out.append(f'CURRENTS: the path on {net} starts and ends at {ends[0]}')
    return out


# ---------------------------------------------------------------------------------- in KiCad's Python
def _copper(b, code, layer):
    """All copper of a net on a layer, as one polygon set."""
    import pcbnew
    from .board import is_via
    poly = pcbnew.SHAPE_POLY_SET()
    error, side = pcbnew.FromMM(0.005), pcbnew.ERROR_INSIDE
    for t in b.GetTracks():
        if t.GetNetCode() == code and t.IsOnLayer(layer) and not is_via(t):
            t.TransformShapeToPolygon(poly, layer, 0, error, side)
    for f in b.GetFootprints():
        for p in f.Pads():
            if p.GetNetCode() == code and p.IsOnLayer(layer):
                p.TransformShapeToPolygon(poly, layer, 0, error, side)
    for z in b.Zones():
        if z.GetNetCode() == code and z.IsOnLayer(layer) and not z.GetIsRuleArea() and z.HasFilledPolysForLayer(layer):
            poly.Append(z.GetFilledPolysList(layer))
    poly.Simplify()
    return poly


def _grown(pad, layer, by):
    """A pad's shape on a layer, `by` larger on every side."""
    import pcbnew
    shape = pcbnew.SHAPE_POLY_SET()
    pad.TransformShapeToPolygon(shape, layer, int(by), pcbnew.FromMM(0.005), pcbnew.ERROR_INSIDE)
    return shape


def _overlap(a, b):
    a.BooleanIntersection(b)
    return a.OutlineCount() > 0


class _Net:
    """The copper of one net on every layer, ready to be asked what it carries."""

    def __init__(self, b, code, rise, outer, inner):
        import pcbnew
        from .board import is_via
        self.b, self.rise = b, rise
        self.layers = list(b.GetEnabledLayers().CuStack())
        self.copper = {i: _copper(b, code, i) for i in self.layers}
        self.inner = {i: i not in (pcbnew.F_Cu, pcbnew.B_Cu) for i in self.layers}
        self.thickness = {i: inner if self.inner[i] else outer for i in self.layers}
        mm = pcbnew.ToMM
        self.barrels = [(t.GetPosition(), mm(t.GetDrillValue()), t.GetWidth(pcbnew.F_Cu) // 2) for t in b.GetTracks()
                        if is_via(t) and t.GetNetCode() == code]
        self.zones = [z for z in b.Zones() if not z.GetIsRuleArea()]
        self.pads = []
        for f in b.GetFootprints():
            for p in f.Pads():
                if p.GetNetCode() == code:
                    self.pads.append((str(f.GetReference()), str(p.GetNumber()), p))
                    if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH:
                        size = p.GetSize()
                        self.barrels.append((p.GetPosition(), mm(min(p.GetDrillSize().x, p.GetDrillSize().y)), min(size.x, size.y) // 2))

    def relief(self, pad, half):
        """How far a pad reaches over its thermal relief: the gap, when the spokes on all its layers together are as wide
        as the current needs, else 0. A pour that joins the pad solidly has none."""
        import pcbnew
        gap = max((z.GetThermalReliefGap() for z in self.zones if z.GetNetCode() == pad.GetNetCode()), default=0)
        if not gap or not half:
            return 0
        share, thin = 0.0, pcbnew.FromMM(0.02)
        for i in self.layers:
            if pad.IsOnLayer(i):
                ring = _grown(pad, i, gap // 2 + thin)
                ring.BooleanSubtract(_grown(pad, i, gap // 2 - thin))
                ring.BooleanIntersection(self.copper[i])
                share += ring.Area() / (2 * thin) / (2 * half[i])
        return gap if share >= 1 else 0

    def passes(self, amps, start, end):
        """True when copper wide enough for `amps` leads from pads `start` to pads `end`."""
        import pcbnew
        slack = pcbnew.FromMM(0.02)
        islands, half = [], {}          # (layer, polygon set of one island)
        for i in self.layers:
            half[i] = pcbnew.FromMM(width(amps, self.rise, self.inner[i], self.thickness[i]) / 2)
            left = pcbnew.SHAPE_POLY_SET(self.copper[i])
            if not left.OutlineCount():
                continue
            left.Deflate(half[i], pcbnew.CORNER_STRATEGY_ROUND_ALL_CORNERS, pcbnew.FromMM(0.005))
            for n in range(left.OutlineCount()):
                one = pcbnew.SHAPE_POLY_SET(left.Outline(n))
                for h in range(left.HoleCount(n)):
                    one.AddHole(left.Hole(n, h), 0)
                islands.append((i, one))
        group = list(range(len(islands)))

        def find(k):
            while group[k] != k:
                k = group[k]
            return k

        joined = {}                     # two islands on different layers -> amperes of the barrels between them
        for at, hole, radius in self.barrels:
            on = [k for k, (i, poly) in enumerate(islands) if poly.Collide(at, half[i] + radius + slack)]
            for x in on:
                for y in on:
                    if x < y and islands[x][0] != islands[y][0]:
                        joined[x, y] = joined.get((x, y), 0.0) + via_amps(hole, self.rise)
        for (x, y), carried in joined.items():
            if carried >= amps:
                group[find(x)] = find(y)

        def reached(end):
            ref, _, number = end.partition('.')
            found = set()
            for r, n, pad in self.pads:
                if r != ref or (number and n != number):
                    continue
                gap = self.relief(pad, half)
                for k, (i, poly) in enumerate(islands):
                    if pad.IsOnLayer(i) and _overlap(_grown(pad, i, half[i] + slack + gap), poly):
                        found.add(find(k))
            return found

        return bool(reached(start) & reached(end))

    def carries(self, start, end):
        """The most amperes that pass from `start` to `end`, to 2 %."""
        low, high = 0.05, MOST
        if not self.passes(low, start, end):
            return 0.0
        if self.passes(high, start, end):
            return high
        while high / low > 1.02:
            middle = (low * high) ** 0.5
            low, high = (middle, high) if self.passes(middle, start, end) else (low, middle)
        return low


def measure(pcb, currents):
    """Every declared path on a routed board: what it has to carry and what it carries. Runs in KiCad's Python."""
    import pcbnew
    from .board import find_net
    b = pcbnew.LoadBoard(str(pcb))
    rise, nets, rows = float(currents.get('rise', RISE)), {}, []
    for net, amps, start, end in currents.get('paths') or ():
        if net not in nets:
            nets[net] = _Net(b, find_net(b, net).GetNetCode(), rise, currents.get('outer', OUTER), currents.get('inner', INNER))
        got = nets[net].carries(str(start), str(end))
        rows.append({'net': net, 'amps': amps, 'from': start, 'to': end, 'carries': round(got, 2), 'ok': got >= amps,
                     'width': round(width(got, rise, thickness=currents.get('outer', OUTER)), 2) if got else 0.0,
                     'needs': round(width(amps, rise, thickness=currents.get('outer', OUTER)), 2)})
    return {'ok': all(r['ok'] for r in rows), 'rise': rise, 'paths': rows}

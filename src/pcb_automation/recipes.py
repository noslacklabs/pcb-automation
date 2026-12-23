"""Hand-laid layout blocks as code: copper that is laid before routing and locked, so a router leaves it alone.

Ports of the hand-laid parts of ic-tester's build_pcb.py and route_pcb.py, with the board-specific
numbers turned into arguments:

- `lay` / `via`: a locked track along given points, laid only if it clears every other net.
- `usb_c_crossover`: joins the two D+ pads and the two D- pads of a USB-C receptacle.
- `kelvin_pair`: the sense pair from a four-terminal shunt to its amplifier.
- `stub_via`: a via straight in from a pin, under the part's body (a ground pin boxed in by neighbours).
- `gnd_fanout`: a via to the ground plane beside every SMD ground pad.
- copper areas (a switching regulator's power stage after its datasheet): `Board.copper_zone`.

Every recipe raises RecipeError when its copper does not fit, unless called with `required=False`:
a hand-laid block that silently falls back to the autorouter is not hand-laid any more. Nets laid
in full are recorded in `board.hand_laid`; the route stage removes whatever a router adds to them.

Runs in KiCad's Python (see worker.py). Points given by the caller are in the board's frame.
"""

import pcbnew

from . import geometry
from .board import add_track, add_via, box_mm, copper_items, copper_layers, layer_id, plane_layers, smd_pads, xy_mm


class RecipeError(RuntimeError):
    pass


def _net(board, net):
    return board.find_net(net) if isinstance(net, str) else net


def _hand_laid(board, *nets):
    laid = getattr(board, 'hand_laid', None)
    if laid is None:
        laid = board.hand_laid = []
    for net in nets:
        if net.GetNetname() not in laid:
            laid.append(str(net.GetNetname()))


def _obstacle(board, item):
    """An item of board.copper_items in words, with its place in the board's frame: 'pad C2.1 (GND) at (3.20, 4.00)'."""
    code, kind, g, _ = item
    found = board.b.FindNet(code)
    net = str(found.GetNetname()) if found is not None else ''
    if kind == 'box':
        what = next((f'pad {p.GetParentFootprint().GetReference()}.{p.GetNumber()}' for p in board.b.GetPads()
                     if p.GetNetCode() == code and box_mm(p) == g), 'a pad') + f' ({net or "no net"})'
        at = ((g[0] + g[2]) / 2, (g[1] + g[3]) / 2)
    elif kind == 'pt':
        what, at = f'a via of {net}', g
    else:
        what, at = f'a track of {net}', ((g[0][0] + g[1][0]) / 2, (g[0][1] + g[1][1]) / 2)
    x, y = board.frame.xy(pcbnew.VECTOR2I(pcbnew.FromMM(at[0]), pcbnew.FromMM(at[1])))
    return f'{what} at ({x:.2f}, {y:.2f})'


def _meets(why):
    return f'; it meets {why[0]}' if why else ''


def lay_page(board, net, pts, layer='F.Cu', width=0.2, clearance=0.15, why=None):
    """A locked track along page-mm points, after checking that it clears every other net on its layer.

    Returns False, and adds nothing, when a segment would come closer than `clearance` to other copper; `why` (a list)
    then gets what is in the way.
    """
    layer = layer_id(layer)
    items = copper_items(board.b, layer)
    code = net.GetNetCode()
    for a, b in zip(pts, pts[1:]):
        hit = geometry.blocker(items, code, a, b, width / 2, clearance)
        if hit:
            if why is not None:
                why.append(_obstacle(board, hit))
            return False
    for a, b in zip(pts, pts[1:]):
        if geometry.dist(a, b) > 1e-6:
            add_track(board.b, net, a, b, layer, width, locked=True)
    return True


def lay(board, net, pts, layer='F.Cu', width=0.2, clearance=0.15, required=True):
    """A locked track along points in the board's frame. See `lay_page`."""
    net, why = _net(board, net), []
    ok = lay_page(board, net, [board.frame.page(*p) for p in pts], layer, width, clearance, why)
    if not ok and required:
        raise RecipeError(f'{net.GetNetname()}: the hand-laid track on {layer} does not clear other copper: '
                          + ' -> '.join(f'({x:.2f}, {y:.2f})' for x, y in pts) + _meets(why))
    return ok


def via(board, net, at, d=0.6, hole=0.3, clearance=0.15, required=True):
    """A locked via at a point in the board's frame, if it clears every other net on every copper layer."""
    net = _net(board, net)
    p = board.frame.page(*at)
    for layer in board.b.GetEnabledLayers().CuStack():
        hit = geometry.blocker(copper_items(board.b, layer), net.GetNetCode(), p, p, d / 2, clearance)
        if hit:
            if required:
                raise RecipeError(f'{net.GetNetname()}: no room for a via at ({at[0]:.2f}, {at[1]:.2f}); it meets '
                                  + _obstacle(board, hit))
            return False
    add_via(board.b, net, p, d, hole, locked=True)
    return True


def usb_c_crossover(board, ref, width=0.15, bar=1.0, via_d=0.6, via_hole=0.3, required=True):
    """Join a USB-C receptacle's two D+ pads (A6, B6) and two D- pads (A7, B7), and lock the result.

    The pads alternate B6 D+, A7 D-, A6 D+, B7 D- at 0.5 mm pitch, so one pair has to cross the
    other, and autorouters tend to box one pad in. D+ is joined by a bar on the board side of the
    pad row, `bar` mm from the pad centres; D- by a bar on the receptacle side, with a via 0.7 mm
    beyond it. Returns where the two nets continue from, in the board's frame:
    {'dp': (x, y) the middle of the D+ bar, 'dp_ends': the bar's two ends, 'dm_via': (x, y), 'inward': (dx, dy)}.
    """
    fp = board.fp[ref]
    pads = {p.GetNumber(): p for p in fp.Pads()}
    missing = [n for n in ('A6', 'B6', 'A7', 'B7') if n not in pads]
    if missing:
        raise RecipeError(f'{ref} has no pads {missing}: not a 16-pin USB-C receptacle footprint')
    angle = round(fp.GetOrientationDegrees()) % 360
    if angle % 180 != 0:
        raise RecipeError(f'{ref}: the crossover is written for a receptacle whose pad row runs along X (rotation 0 or 180)')
    centre, row = xy_mm(fp.GetPosition()), xy_mm(pads['A6'].GetPosition())
    shell = [xy_mm(p.GetPosition())[1] for p in fp.Pads() if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH]
    body_y = sum(shell) / len(shell) if shell else centre[1]
    inward = -1.0 if body_y > row[1] else 1.0             # page Y towards the board interior, away from the shell
    out, ok, why = {}, True, []
    for (p, q), offset in ((('A6', 'B6'), bar), (('A7', 'B7'), -bar)):
        net = pads[p].GetNet()
        (px, py), (qx, qy) = xy_mm(pads[p].GetPosition()), xy_mm(pads[q].GetPosition())
        y = py + inward * offset
        ok &= lay_page(board, net, [(px, py), (px, y), (qx, y), (qx, qy)], 'F.Cu', width, why=why)
        if offset > 0:
            out['dp'] = ((px + qx) / 2, y)
            out['dp_ends'] = ((min(px, qx), y), (max(px, qx), y))
        else:                                              # D- leaves through a via beyond its bar
            mx, vy = (px + qx) / 2, y - inward * 0.7
            ok &= lay_page(board, net, [(mx, y), (mx, vy)], 'F.Cu', width, why=why)
            if ok:
                add_via(board.b, net, (mx, vy), via_d, via_hole, locked=True)
            out['dm_via'] = (mx, vy)
        out.setdefault('nets', []).append(net)
    if not ok:
        if required:
            raise RecipeError(f'{ref}: the USB-C crossover does not clear other copper' + _meets(why))
        return None
    to_frame = lambda p: board.frame.xy(pcbnew.VECTOR2I(pcbnew.FromMM(p[0]), pcbnew.FromMM(p[1])))  # noqa: E731
    result = {'dp': to_frame(out['dp']), 'dp_ends': tuple(to_frame(p) for p in out['dp_ends']), 'dm_via': to_frame(out['dm_via']),
              'inward': (0.0, (-inward if board.frame.y_up else inward)),
              'dp_net': str(out['nets'][0].GetNetname()), 'dm_net': str(out['nets'][1].GetNetname())}
    return result


def kelvin_pair(board, shunt, sense_pads, amp, amp_pins, width=0.2, inset=0.2, required=True):
    """The sense pair of a four-terminal shunt: from its two sense pads to the amplifier's two inputs.

    Each line leaves its sense pad at the pad's inner end (`inset` mm off the force terminal), runs
    along the resistor to above its amplifier pin, then both turn together straight to the
    amplifier. Place the amplifier with its input pins under the middle of the shunt first.
    Nothing else may be routed on the two nets: they are recorded as hand-laid.
    """
    ok, nets, why = True, [], []
    mid = xy_mm(board.fp[shunt].GetPosition())[0]
    for sense, pin in zip(sense_pads, amp_pins):
        p = board.pad(shunt, sense)
        a, b = xy_mm(p.GetPosition()), xy_mm(board.pad(amp, pin).GetPosition())
        a = (a[0] + (inset if mid > a[0] else -inset), a[1])
        ok &= lay_page(board, p.GetNet(), [a, (b[0], a[1]), b], 'F.Cu', width, why=why)
        nets.append(p.GetNet())
    if ok:
        _hand_laid(board, *nets)
    elif required:
        raise RecipeError(f'Kelvin pair {shunt} -> {amp}: the pair does not clear other copper' + _meets(why))
    return ok


def stub_via(board, ref, pad, via_d=0.6, via_hole=0.3, width=0.25, gap=0.2, required=True):
    """A via straight in from a pin, under the part's body, joined to the pin by a short locked track.

    For a ground pin between two other pins, where a fan-out via finds no room on the outside.
    """
    p = board.pad(ref, pad)
    a, c = xy_mm(p.GetPosition()), xy_mm(board.fp[ref].GetPosition())
    bb = p.GetBoundingBox()
    if bb.GetHeight() > bb.GetWidth():                     # pin along Y: step in along Y
        tip = pcbnew.ToMM(bb.GetBottom()) if c[1] > a[1] else pcbnew.ToMM(bb.GetY())
        v = (a[0], tip + (1 if c[1] > a[1] else -1) * (gap + via_d / 2))
    else:
        tip = pcbnew.ToMM(bb.GetRight()) if c[0] > a[0] else pcbnew.ToMM(bb.GetX())
        v = (tip + (1 if c[0] > a[0] else -1) * (gap + via_d / 2), a[1])
    why = []
    ok = lay_page(board, p.GetNet(), [a, v], 'F.Cu', width, why=why)
    if ok:
        add_via(board.b, p.GetNet(), v, via_d, via_hole, locked=True)
    elif required:
        raise RecipeError(f'{ref} pad {pad}: no room for a via under the part' + _meets(why))
    return ok


def link(board, a, b, width=0.25, layer='F.Cu', required=True):
    """A locked straight track between two pads of the same net, each given as (ref, pad), or a frame point."""
    def point(end):
        if isinstance(end[0], str):
            return xy_mm(board.pad(*end).GetPosition()), board.pad(*end).GetNet()
        return board.frame.page(*end), None
    (pa, na), (pb, nb) = point(a), point(b)
    net = na or nb
    if net is None:
        raise RecipeError('link: at least one end must be a pad')
    why = []
    ok = lay_page(board, net, [pa, pb], layer, width, why=why)
    if not ok and required:
        raise RecipeError(f'link {a} -> {b} does not clear other copper' + _meets(why))
    return ok


def gnd_fanout(board, net='GND', via_d=0.6, via_hole=0.3, width=0.3, clearance=0.2, edge=0.4, skip=()):
    """A locked via to the plane of `net` next to every SMD pad on it, on either side, joined by a short track, before
    routing.

    A router treats a plane as reachable from anywhere and often leaves SMD ground pads without a
    via; doing the fan-out first keeps ground off the routing layers. The via goes on the first
    free spot stepping outwards from the pad (away from its footprint's centre first, then
    sideways, then inwards), clear of other nets' pads, tracks and vias, of every solder pad, of earlier vias, of
    the board edge and of via keep-outs. Lay the tracks by hand first, then call this. A pad of a footprint that has a through-hole pad on the net (an exposed pad
    with thermal vias) is skipped, and so is every `(ref, pad)` in `skip`.
    Returns {'vias': n, 'no_room': ['U1.3', ...]}.
    """
    b = board.b
    gnd = _net(board, net)
    code = gnd.GetNetCode()
    pads = list(b.GetPads())
    outer = (pcbnew.F_Cu, pcbnew.B_Cu)
    foreign = {side: [box_mm(p) for p in pads if p.GetNetCode() != code and p.IsOnLayer(side)] for side in outer}
    laid = {layer: [i for i in copper_items(b, layer) if i[1] != 'box'] for layer in copper_layers(b)}     # tracks and vias
    solder = smd_pads(b)
    holes = [box_mm(p) for p in pads if p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH)]
    keepouts = [box_mm(z) for z in b.Zones() if z.GetIsRuleArea() and z.GetDoNotAllowVias()]
    outline = pcbnew.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(outline, False)
    via_pads = {(p.GetParentFootprint().GetReference(), p.GetNumber()) for p in pads
                if p.GetNetCode() == code and p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH}
    skip = {(str(r), str(n)) for r, n in skip}
    vias = [xy_mm(t.GetPosition()) for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    placed, failed = 0, []
    r = via_d / 2
    for p in pads:
        side = next((s for s in outer if p.IsOnLayer(s)), None)
        if p.GetNetCode() != code or p.GetAttribute() != pcbnew.PAD_ATTRIB_SMD or side is None:
            continue
        fp = p.GetParentFootprint()
        key = (fp.GetReference(), p.GetNumber())
        if key in via_pads or key in skip:
            continue
        px, py = xy_mm(p.GetPosition())
        fx, fy = xy_mm(fp.GetPosition())
        ux, uy = px - fx, py - fy
        n = (ux * ux + uy * uy) ** 0.5
        ux, uy = (ux / n, uy / n) if n > 1e-3 else (0.0, -1.0)
        own = box_mm(p)
        reach = max(own[2] - own[0], own[3] - own[1]) / 2
        w = min(width, own[2] - own[0] - 0.05, own[3] - own[1] - 0.05)   # narrower than the pad
        dirs = [(ux, uy), (-uy, ux), (uy, -ux), (-ux, -uy)]
        dirs += [((a + c) / 2 ** 0.5, (e + d) / 2 ** 0.5) for (a, e), (c, d) in ((dirs[0], dirs[1]), (dirs[0], dirs[2]))]
        done = False
        for step in (0.0, 0.3, 0.6, 1.0, 1.5):
            for dx, dy in dirs:
                d = reach + r + clearance + step
                vx, vy = px + dx * d, py + dy * d
                m = r + edge                                       # copper to board edge
                if not all(outline.Contains(pcbnew.VECTOR2I(pcbnew.FromMM(vx + sx), pcbnew.FromMM(vy + sy)))
                           for sx, sy in ((m, 0), (-m, 0), (0, m), (0, -m))):
                    continue
                if any(geometry.dist_to_box(vx, vy, k) < r for k in keepouts):
                    continue
                pts = [(px + (vx - px) * f, py + (vy - py) * f) for f in (0.1, 0.2, 0.3, 0.45, 0.6, 0.75, 0.9)]
                if any(geometry.dist_to_box(vx, vy, o) < r + clearance for s in outer for o in foreign[s]) \
                        or any(geometry.dist_to_box(vx, vy, o) < r + clearance for o in holes):
                    continue
                if any(geometry.dist_to_box(x, y, o) < w / 2 + clearance for x, y in pts for o in foreign[side] if o != own):
                    continue
                if any(geometry.dist_to_box(vx, vy, o) < r for _, o in solder):
                    continue
                if not (all(geometry.clear_of(laid[layer], code, (vx, vy), (vx, vy), r, clearance) for layer in laid)
                        and geometry.clear_of(laid[side], code, (px, py), (vx, vy), w / 2, clearance)):
                    continue
                if any((vx - ox) ** 2 + (vy - oy) ** 2 < (via_d + clearance) ** 2 for ox, oy in vias):
                    continue
                add_via(b, gnd, (vx, vy), via_d, via_hole, locked=True)   # locked: routers and the clean-up leave it alone
                add_track(b, gnd, (px, py), (vx, vy), side, w, locked=True)
                vias.append((vx, vy))
                placed += 1
                done = True
                break
            if done:
                break
        if not done:
            failed.append(f'{fp.GetReference()}.{p.GetNumber()}')
    return {'vias': placed, 'no_room': failed, 'plane_layers': [str(b.GetLayerName(layer)) for layer in plane_layers(b)]}

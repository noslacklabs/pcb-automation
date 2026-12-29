"""A KiCad board under construction, through pcbnew. A port of the Board class of ic-tester's build_pcb.py.

This module imports `pcbnew`, so it runs only in KiCad's Python: call it through `worker.call`
(see layout.py) from anywhere else.

Positions are in the board's own frame, in mm: the frame's origin sits at `Frame.origin` on the
KiCad page and its Y axis points up when `y_up` is set (a CAD model's frame). The origin becomes
the board's drill and grid origin, so gerbers, the placement file and the board STEP use the frame.
Rectangles are (x0, y0, x1, y1) in the frame, with x0 < x1 and y0 < y1.
"""

from pathlib import Path

import pcbnew

from . import geometry, kicad, shapes

MM = pcbnew.FromMM
RULE_KEYS = {'min_track': 'm_TrackMinWidth', 'min_clearance': 'm_MinClearance', 'min_via': 'm_ViasMinSize',
             'min_drill': 'm_MinThroughDrill', 'copper_edge': 'm_CopperEdgeClearance', 'hole_to_hole': 'm_HoleToHoleMin',
             'hole_clearance': 'm_HoleClearance'}
INNER = ('In1_Cu', 'In2_Cu', 'In3_Cu', 'In4_Cu')


class BoardError(RuntimeError):
    pass


class Frame:
    """The board's coordinate frame on the KiCad page."""

    def __init__(self, origin=(0.0, 0.0), y_up=False):
        self.ox, self.oy, self.y_up = float(origin[0]), float(origin[1]), bool(y_up)

    def page(self, x, y):
        """Frame mm to page mm."""
        return self.ox + x, (self.oy - y) if self.y_up else (self.oy + y)

    def P(self, x, y):
        px, py = self.page(x, y)
        return pcbnew.VECTOR2I(MM(px), MM(py))

    def xy(self, v):
        """A pcbnew point to frame mm."""
        x, y = pcbnew.ToMM(v.x) - self.ox, pcbnew.ToMM(v.y) - self.oy
        return x, (-y if self.y_up else y)

    def rect(self, bb):
        """A pcbnew bounding box as a frame rectangle."""
        ax, ay = self.xy(pcbnew.VECTOR2I(bb.GetX(), bb.GetY()))
        bx, by = self.xy(pcbnew.VECTOR2I(bb.GetRight(), bb.GetBottom()))
        return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)


def layer_id(name):
    """'F.Cu', 'F_Cu' or a pcbnew layer number -> the layer number."""
    if isinstance(name, int):
        return name
    return getattr(pcbnew, name.replace('.', '_'))

SIDES = ('front', 'back')


class Board:
    silk = (0.8, 0.15)          # (height, line width) of silkscreen text: the fab's, given to `new`

    SPIRAL = sorted(((i * 0.5, j * 0.5) for i in range(-80, 81) for j in range(-80, 81)),
                    key=lambda d: d[0] ** 2 + d[1] ** 2)

    def __init__(self, path, board, frame=None, parts=None):
        self.path, self.b, self.frame = Path(path), board, frame or Frame()
        self.comps = parts or {}    # ref -> the netlist's record (kicad.parse_board_parts)
        self.fp = {f.GetReference(): f for f in board.GetFootprints()}
        self.nets = {}
        self.occ = {}               # ref -> courtyard rectangle of a placed part, on the sides `sides(ref)` names
        self.blocked = []           # rectangles the packer keeps out of
        self.fixed = {}             # ref -> (x, y, rot) of a part the mechanics fix
        self.poly = []              # the outline as a polygon, arcs as short chords
        self.cutouts = []           # the cut-outs, likewise
        self.problems = []

    # ------------------------------------------------------------------ creation
    @classmethod
    def new(cls, path, parts, frame=None, ref_on_fab=None, silk=(0.8, 0.15)):
        """A new board at `path` with one footprint per part of the netlist, all at the origin.

        Every footprint is linked to its symbol (path, sheet, fields) and every pad carries its net,
        so KiCad's schematic-parity check works on the result. `ref_on_fab(lib, name)` says which
        footprints keep their reference off the silkscreen (dense areas); `silk` is the (height, line width) of the
        references that stay on it.
        """
        path = Path(path)
        if path.exists():
            path.unlink()
        self = cls(path, pcbnew.NewBoard(str(path)), frame, parts)
        self.silk = tuple(silk)
        libs = kicad.footprint_libraries(path.parent)
        stock = kicad.footprint_dir()
        for ref, c in parts.items():
            lib, _, name = c['footprint'].partition(':')
            fp = pcbnew.FootprintLoad(str(libs.get(lib, stock / f'{lib}.pretty')), name)
            if fp is None:
                self.problems.append(f'{ref}: footprint {c["footprint"]} not found')
                continue
            fp.SetFPID(pcbnew.LIB_ID(lib, name))
            fp.SetReference(ref)
            fp.SetValue(c['value'])
            fp.SetPath(pcbnew.KIID_PATH(c['path']))
            fp.SetSheetname(c['sheetname'])
            fp.SetSheetfile(c['sheetfile'])
            for k, v in c['fields'].items():               # Datasheet, Description, MPN, LCSC, as on the symbol
                if k not in ('Footprint', 'Reference', 'Value'):
                    fp.SetField(k, v)
                    fp.GetField(k).SetVisible(False)
            attributes = fp.GetAttributes() & ~(pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_DNP)   # as on the symbol
            attributes |= pcbnew.FP_EXCLUDE_FROM_BOM if c.get('exclude_from_bom') else 0
            fp.SetAttributes(attributes | (pcbnew.FP_DNP if c.get('dnp') else 0))
            pads = {p.GetNumber() for p in fp.Pads()}
            for pin in c['pins']:
                if pin not in pads:
                    self.problems.append(f'{ref}: pin {pin} has no pad in {name}')
            for pad in fp.Pads():
                net = c['pins'].get(pad.GetNumber())
                if net:
                    pad.SetNet(self.net(net))
            if ref_on_fab and ref_on_fab(lib, name):
                fp.Reference().SetLayer(pcbnew.F_Fab)
            else:
                fp.Reference().SetTextSize(pcbnew.VECTOR2I(MM(silk[0]), MM(silk[0])))
                fp.Reference().SetTextThickness(MM(silk[1]))
            self.b.Add(fp)
            self.fp[ref] = fp
        return self

    @classmethod
    def load(cls, path, frame=None, parts=None):
        """An existing board. `poly` (the outline) is not read back; pass the frame the board was built in."""
        return cls(path, pcbnew.LoadBoard(str(path)), frame, parts)

    def setup(self, layers=2, layer_names=None, planes=(), thickness=1.6, rules=None, netclasses=None, class_nets=None,
              title=None):
        """Stack-up, design rules, net classes and the title block.

        `planes` names the inner layers reserved for a plane ('In1.Cu'); `netclasses` is
        {name: (track, clearance, via diameter, via drill)} with 'Default' for the default class;
        `class_nets` maps a net name pattern to a class. The frame's origin becomes the drill origin.
        """
        b = self.b
        b.SetCopperLayerCount(layers)
        for name in planes:
            b.SetLayerType(layer_id(name), pcbnew.LT_POWER)
        for name, shown in (layer_names or {}).items():
            b.SetLayerName(layer_id(name), shown)
        ds = b.GetDesignSettings()
        ds.SetBoardThickness(MM(thickness))
        for key, value in (rules or {}).items():
            if key not in RULE_KEYS:
                raise BoardError(f'unknown rule {key!r}; known: {", ".join(sorted(RULE_KEYS))}')
            setattr(ds, RULE_KEYS[key], MM(value))
        ns = ds.m_NetSettings
        ns.ClearNetclassPatternAssignments()           # the project file keeps old ones otherwise
        for name, (tw, cl, vd, vh) in (netclasses or {}).items():
            nc = ns.GetDefaultNetclass() if name == 'Default' else pcbnew.NETCLASS(name)
            nc.SetTrackWidth(MM(tw))
            nc.SetClearance(MM(cl))
            nc.SetViaDiameter(MM(vd))
            nc.SetViaDrill(MM(vh))
            if name != 'Default':
                ns.SetNetclass(name, nc)
        for pattern, name in (class_nets or {}).items():
            ns.SetNetclassPatternAssignment(pattern, name)
        org = self.frame.P(0, 0)
        ds.SetAuxOrigin(org)
        ds.SetGridOrigin(org)
        if title:
            tb = b.GetTitleBlock()
            for key, setter in (('title', tb.SetTitle), ('company', tb.SetCompany), ('rev', tb.SetRevision), ('date', tb.SetDate)):
                if title.get(key):
                    setter(str(title[key]))
            for i, text in enumerate(title.get('comments', [])):
                tb.SetComment(i, text)

    def net(self, name):
        if name not in self.nets:
            found = self.b.FindNet(name)
            if found is None:
                found = pcbnew.NETINFO_ITEM(self.b, name)
                self.b.Add(found)
            self.nets[name] = found
        return self.nets[name]

    def find_net(self, name):
        """A net of the board by its full name, or by its last segment when that is unambiguous."""
        return find_net(self.b, name)

    # ------------------------------------------------------------------ outline and holes
    def outline(self, shape):
        """The board edge: a list of frame points, or any other shape of shapes.py."""
        self.poly = self._edge(shape)

    def cutout(self, shape):
        """An opening in the board: a shape of shapes.py. Parts packed by `place_near` keep clear of it."""
        self.cutouts.append(self._edge(shape))

    def _edge(self, shape):
        """Draw a closed shape on Edge.Cuts. Returns it as a polygon."""
        shape = shapes.normal(shape)
        for kind, *points in shapes.path(shape):
            s = pcbnew.PCB_SHAPE(self.b, {'line': pcbnew.SHAPE_T_SEGMENT, 'arc': pcbnew.SHAPE_T_ARC, 'circle': pcbnew.SHAPE_T_CIRCLE}[kind])
            if kind == 'circle':
                (x, y), r = points
                s.SetStart(self.frame.P(x, y))              # the centre
                s.SetEnd(self.frame.P(x + r, y))
            elif kind == 'arc':
                s.SetArcGeometry(*(self.frame.P(*p) for p in points))
            else:
                s.SetStart(self.frame.P(*points[0]))
                s.SetEnd(self.frame.P(*points[1]))
            s.SetLayer(pcbnew.Edge_Cuts)
            s.SetWidth(MM(0.1))
            self.b.Add(s)
        return [(x, y) for x, y in shapes.polygon(shape)]

    def text(self, text, x, y, side='front', size=None, rot=0.0):
        """A line of silkscreen text centred at a frame point. `size` is its height in mm; by default the fab's own."""
        height, line = self.silk
        t = pcbnew.PCB_TEXT(self.b)
        t.SetText(text)
        t.SetLayer(pcbnew.F_SilkS if side == 'front' else pcbnew.B_SilkS)
        t.SetMirrored(side != 'front')
        t.SetPosition(self.frame.P(x, y))
        t.SetTextSize(pcbnew.VECTOR2I(MM(size or height), MM(size or height)))
        t.SetTextThickness(MM(line))
        t.SetTextAngleDegrees(rot)
        self.b.Add(t)
        return t

    def hole(self, ref, x, y, footprint, value=''):
        """A hole that exists only on the board (no symbol): kept out of the BOM and the placement file."""
        lib, _, name = footprint.partition(':')
        libs = kicad.footprint_libraries(self.path.parent)
        fp = pcbnew.FootprintLoad(str(libs.get(lib, kicad.footprint_dir() / f'{lib}.pretty')), name)
        if fp is None:
            raise BoardError(f'{ref}: footprint {footprint} not found')
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        fp.SetReference(ref)
        fp.SetValue(value or name)
        fp.SetBoardOnly(True)
        fp.SetAttributes(fp.GetAttributes() | pcbnew.FP_EXCLUDE_FROM_BOM | pcbnew.FP_EXCLUDE_FROM_POS_FILES)
        fp.Reference().SetLayer(pcbnew.F_Fab)
        self.b.Add(fp)
        self.fp[ref] = fp
        return self.put(ref, x, y, at='origin')

    # ------------------------------------------------------------------ geometry
    def rect(self, ref):
        """The courtyard of a part (its fabrication outline when it has no courtyard), as a frame rectangle."""
        fp = self.fp[ref]
        fp.BuildCourtyardCaches()
        side = pcbnew.B_CrtYd if fp.IsFlipped() else pcbnew.F_CrtYd
        cy = fp.GetCourtyard(side)
        if not cy.OutlineCount():
            fab = [item.GetBoundingBox() for item in fp.GraphicalItems() if item.GetLayer() in (pcbnew.F_Fab, pcbnew.B_Fab)]
            bb = fab[0] if fab else fp.GetBoundingBox(False)
            for other in fab[1:]:
                bb.Merge(other)
        else:
            bb = cy.BBox()
        return self.frame.rect(bb)

    def side(self, ref):
        """The side a part is on: 'front' or 'back'. Every part starts on the front."""
        return 'back' if self.fp[ref].IsFlipped() else 'front'

    def sides(self, ref):
        """The sides a part takes up: its own, and both for one with through-hole pads."""
        through = any(p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) for p in self.fp[ref].Pads())
        return SIDES if through else (self.side(ref),)

    def _turn(self, ref, side):
        """Bring a part to `side`; None leaves it where it is."""
        if side not in (None, *SIDES):
            raise BoardError(f"{ref}: side must be 'front' or 'back', not {side!r}")
        if side and side != self.side(ref):
            self.fp[ref].Flip(self.fp[ref].GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)

    def put(self, ref, x, y, rot=0.0, at='center', side=None):
        """Place ref so that its courtyard centre ('center'), lower-left corner ('ll'), origin or a pad ('pad:N')
        sits at (x, y). Records the courtyard as occupied. `side` is 'front' or 'back'; without it the part stays
        on the side it is on (the front, for a new part). A part the mechanics fixed cannot be moved."""
        if ref not in self.fp:
            raise BoardError(f'{ref} is not on the board')
        if ref in self.fixed:
            return self._check_fixed(ref, x, y, rot, at, side)
        fp = self.fp[ref]
        self._turn(ref, side)
        fp.SetOrientationDegrees(rot)
        fp.SetPosition(self.frame.P(x, y))
        if at != 'origin':
            if at.startswith('pad:'):
                cx, cy = self.pad_xy(ref, at[4:])
            else:
                x0, y0, x1, y1 = self.rect(ref)
                cx, cy = ((x0 + x1) / 2, (y0 + y1) / 2) if at == 'center' else (x0, y0)
            fp.SetPosition(self.frame.P(x + (x - cx), y + (y - cy)))
        self.occ[ref] = self.rect(ref)
        return self.occ[ref]

    def _check_fixed(self, ref, x, y, rot, at, side=None):
        """A layout script may name a fixed part again, but only at the place and on the side the mechanics gave it."""
        fx, fy, frot = self.fixed[ref]
        if side and side != self.side(ref):
            raise BoardError(f'{ref} is fixed by the mechanical constraints on the {self.side(ref)}; '
                             f'the layout asks for the {side}')
        fp = self.fp[ref]
        if at == 'origin':
            hx, hy = self.frame.xy(fp.GetPosition())
        elif at.startswith('pad:'):
            hx, hy = self.pad_xy(ref, at[4:])
        else:
            x0, y0, x1, y1 = self.rect(ref)
            hx, hy = ((x0 + x1) / 2, (y0 + y1) / 2) if at == 'center' else (x0, y0)
        if abs(hx - x) > 0.01 or abs(hy - y) > 0.01 or abs((frot - rot + 180) % 360 - 180) > 0.01:
            raise BoardError(f'{ref} is fixed by the mechanical constraints at ({hx:.3f}, {hy:.3f}) rot {frot:g}; '
                             f'the layout asks for ({x:.3f}, {y:.3f}) rot {rot:g}')
        return self.occ[ref]

    def fix(self, ref, x, y, rot=0.0, at='origin', side='front'):
        """Place a part where the mechanics need it and lock it there."""
        r = self.put(ref, x, y, rot, at, side)
        self.fp[ref].SetLocked(True)
        self.fixed[ref] = (x, y, rot)
        return r

    def size(self, ref, rot):
        self.fp[ref].SetOrientationDegrees(rot)
        x0, y0, x1, y1 = self.rect(ref)
        return x1 - x0, y1 - y0

    def pad(self, ref, num):
        if ref not in self.fp:
            raise BoardError(f'{ref} is not on the board')
        found = [p for p in self.fp[ref].Pads() if p.GetNumber() == str(num)]
        if not found:
            raise BoardError(f'{ref} has no pad {num}')
        return found[0]

    def pad_xy(self, ref, num):
        return self.frame.xy(self.pad(ref, num).GetPosition())

    # ------------------------------------------------------------------ packer for parts without a given place
    def inside(self, r, edge=0.6):
        return geometry.rect_in_polygon(r, self.poly, edge) and not any(geometry.rect_meets_polygon(r, c, edge) for c in self.cutouts)

    def clear(self, r, gap=0.15, sides=SIDES, but=None):
        """True when a rectangle is `gap` clear of the blocked rectangles and of every part placed on one of `sides`
        (`but` leaves one part out: the one being placed)."""
        taken = [o for ref, o in self.occ.items() if ref != but and set(self.sides(ref)) & set(sides)]
        return not any(geometry.rects_overlap(r, o, gap) for o in taken + self.blocked)

    def place_near(self, ref, tx, ty, rots=(0, 90), gap=0.4, side=None):
        """Put ref on the free spot nearest (tx, ty): inside the outline, `gap` clear of every courtyard placed on
        its side (room for a via or two tracks between parts) and of the blocked rectangles. `side` as for `put`."""
        if ref not in self.fp:
            raise BoardError(f'{ref} is not on the board')
        if ref in self.fixed:
            raise BoardError(f'{ref} is fixed by the mechanical constraints and cannot be packed')
        self._turn(ref, side)
        sides = self.sides(ref)
        dims = {rot: self.size(ref, rot) for rot in rots}
        for dx, dy in self.SPIRAL:
            for rot in rots:
                w, h = dims[rot]
                cx, cy = tx + dx, ty + dy
                r = (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2)
                if self.inside(r) and self.clear(r, gap, sides, but=ref):
                    self.put(ref, cx, cy, rot)
                    return True
        self.problems.append(f'{ref}: no free spot near ({tx:.1f}, {ty:.1f})')
        return False

    def unplaced(self):
        return sorted(set(self.fp) - set(self.occ))

    # ------------------------------------------------------------------ zones
    def _named(self, net):
        """The net of a copper area, by its full or its short name. A name the board does not have is refused: a new
        net would be copper that connects nothing."""
        return self.nets.get(net) or self.find_net(net)

    def _polygon(self, zone, pts):
        o = zone.Outline()
        o.NewOutline()
        for x, y in pts:
            o.Append(self.frame.P(x, y))

    def rule_area(self, name, x0, y0, x1, y1, footprints=True, tracks=False, vias=False, fills=None, block=True,
                  layers=('F_Cu',)):
        """A keep-out rectangle. `block` also keeps the packer out of it."""
        z = pcbnew.ZONE(self.b)
        z.SetIsRuleArea(True)
        z.SetZoneName(name)
        ls = pcbnew.LSET()
        for layer in layers:
            ls.AddLayer(layer_id(layer))
        z.SetLayerSet(ls)
        z.SetDoNotAllowFootprints(footprints)
        z.SetDoNotAllowTracks(tracks)
        z.SetDoNotAllowVias(vias)
        z.SetDoNotAllowPads(False)
        z.SetDoNotAllowZoneFills(tracks if fills is None else fills)
        self._polygon(z, ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
        self.b.Add(z)
        if block:
            self.blocked.append((x0, y0, x1, y1))
        return z

    def edge_strips(self, w, layers=('F_Cu', 'B_Cu')):
        """No-track strips along every board edge, for a router that only keeps its ordinary clearance from
        the outline (Freerouting). Zone fills are still allowed: they keep the edge clearance by themselves.
        Works for an outline of horizontal and vertical edges."""
        pts = self.poly + self.poly[:1]
        cx = sum(x for x, _ in self.poly) / len(self.poly)
        cy = sum(y for _, y in self.poly) / len(self.poly)
        for (ax, ay), (bx, by) in zip(pts, pts[1:]):
            if ay == by:                                  # horizontal edge: strip on the inside
                s = w if cy > ay else -w
                x0, x1 = sorted((ax, bx))
                box = (x0 - w, min(ay, ay + s), x1 + w, max(ay, ay + s))
            elif ax == bx:
                y0, y1 = sorted((ay, by))
                s = w if cx > ax else -w
                box = (min(ax, ax + s), y0 - w, max(ax, ax + s), y1 + w)
            else:
                raise BoardError('edge_strips needs an outline of horizontal and vertical edges, without rounded corners')
            self.rule_area('Edge clearance', *box, footprints=False, tracks=True, vias=True, fills=False, block=False,
                           layers=layers)

    def pour(self, net, layer, clearance=0.25, min_width=0.2, thermal_gap=0.3, spoke=0.4, priority=0, islands='keep',
             name=None):
        """A copper pour of `net` over the whole board on one layer, with thermal reliefs. This is what makes a plane:
        `planes` in SETUP only keeps the router off the layer."""
        z = pcbnew.ZONE(self.b)
        z.SetLayer(layer_id(layer))
        z.SetNet(self._named(net))
        z.SetZoneName(name or f'{net} {self.b.GetLayerName(layer_id(layer))}')
        z.SetMinThickness(MM(min_width))
        z.SetLocalClearance(MM(clearance))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetThermalReliefGap(MM(thermal_gap))
        z.SetThermalReliefSpokeWidth(MM(spoke))
        z.SetAssignedPriority(priority)
        if islands == 'remove':
            z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        self._polygon(z, self.poly)
        self.b.Add(z)
        return z

    def copper_zone(self, net, pts, layer='F_Cu', priority=1, clearance=0.2, min_width=0.2):
        """A hand-drawn copper area: solid pad connections, above the pours. `net` by its full or its short name."""
        z = pcbnew.ZONE(self.b)
        z.SetLayer(layer_id(layer))
        z.SetNet(self._named(net))
        z.SetZoneName(f'{net.rsplit("/", 1)[-1]} copper')
        z.SetMinThickness(MM(min_width))
        z.SetLocalClearance(MM(clearance))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
        z.SetAssignedPriority(priority)
        self._polygon(z, pts)
        self.b.Add(z)
        return z

    def fill(self):
        pcbnew.ZONE_FILLER(self.b).Fill(self.b.Zones())

    # ------------------------------------------------------------------ output
    def save(self, dru=None, fill=True):
        """Write the board (and its custom rules file, when given), its zones filled.

        A plane saved unfilled connects nothing: a router reading the file counts the pads that reach it
        through vias as open and lays tracks for them. The fill is done on the board as read back from
        the file: filled in memory right after it was built, KiCad 10.0.3 pours the plane over the
        mounting holes and the board edge (11 DRC errors on the ic-tester board, none after a reload).
        """
        self.b.BuildConnectivity()
        pcbnew.SaveBoard(str(self.path), self.b)
        if dru is not None:                       # first: the custom rules shape the fill
            self.path.with_suffix('.kicad_dru').write_text(dru, encoding='utf-8', newline='\n')
        if fill and len(self.b.Zones()):
            again = pcbnew.LoadBoard(str(self.path))
            pcbnew.ZONE_FILLER(again).Fill(again.Zones())
            pcbnew.SaveBoard(str(self.path), again)

    def summary(self):
        tracks = [t for t in self.b.GetTracks()]
        return {'footprints': len(self.b.GetFootprints()), 'nets': self.b.GetNetCount() - 1,
                'placed': len(self.occ), 'unplaced': self.unplaced(), 'fixed': sorted(self.fixed),
                'locked_tracks': sum(1 for t in tracks if t.IsLocked() and t.Type() != pcbnew.PCB_VIA_T),
                'locked_vias': sum(1 for t in tracks if t.IsLocked() and t.Type() == pcbnew.PCB_VIA_T),
                'zones': len(self.b.Zones()), 'problems': list(self.problems)}


# ---------------------------------------------------------------------- copper, in page mm
def xy_mm(v):
    """A pcbnew point as page mm."""
    return pcbnew.ToMM(v.x), pcbnew.ToMM(v.y)


def box_mm(item, grow=0.0):
    bb = item.GetBoundingBox()
    return (pcbnew.ToMM(bb.GetX()) - grow, pcbnew.ToMM(bb.GetY()) - grow,
            pcbnew.ToMM(bb.GetRight()) + grow, pcbnew.ToMM(bb.GetBottom()) + grow)


def find_net(b, name):
    """A net of a pcbnew board by its full name, or by its last segment when that is unambiguous."""
    found = b.FindNet(name)
    if found is not None:
        return found
    hits = [n for n in b.GetNetsByName().values() if str(n.GetNetname()).rsplit('/', 1)[-1] == name]
    if len(hits) != 1:
        raise BoardError(f'net {name!r}: {len(hits)} nets of that name on the board')
    return hits[0]


def is_via(t):
    return t.Type() == pcbnew.PCB_VIA_T


def copper_items(b, layer):
    """Everything copper on one layer as geometry.py items (net code, kind, shape, half width), in page mm."""
    items = []
    for t in b.GetTracks():
        if is_via(t):
            items.append((t.GetNetCode(), 'pt', xy_mm(t.GetPosition()), pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) / 2))
        elif t.GetLayer() == layer:
            items.append((t.GetNetCode(), 'seg', (xy_mm(t.GetStart()), xy_mm(t.GetEnd())), pcbnew.ToMM(t.GetWidth()) / 2))
    for p in b.GetPads():
        if p.IsOnLayer(layer) or p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH):
            items.append((p.GetNetCode(), 'box', box_mm(p), 0.0))
    return items


def smd_pads(b, layers=(pcbnew.F_Cu, pcbnew.B_Cu)):
    """[(name, box)] of every surface-mount pad on one of `layers`, in page mm: where a via would draw the solder away."""
    return [(f'{p.GetParentFootprint().GetReference()}.{p.GetNumber()}', box_mm(p)) for p in b.GetPads()
            if p.GetAttribute() in (pcbnew.PAD_ATTRIB_SMD, pcbnew.PAD_ATTRIB_CONN) and any(p.IsOnLayer(layer) for layer in layers)]


def add_track(b, net, a, c, layer, width, locked=False):
    """A track between two page-mm points."""
    tr = pcbnew.PCB_TRACK(b)
    tr.SetStart(pcbnew.VECTOR2I(MM(a[0]), MM(a[1])))
    tr.SetEnd(pcbnew.VECTOR2I(MM(c[0]), MM(c[1])))
    tr.SetWidth(MM(width))
    tr.SetLayer(layer)
    tr.SetNet(net)
    tr.SetLocked(locked)
    b.Add(tr)
    return tr


def add_via(b, net, at, d, hole, locked=False):
    """A through via at a page-mm point."""
    via = pcbnew.PCB_VIA(b)
    via.SetPosition(pcbnew.VECTOR2I(MM(at[0]), MM(at[1])))
    via.SetWidth(MM(d))
    via.SetDrill(MM(hole))
    via.SetNet(net)
    via.SetLocked(locked)
    b.Add(via)
    return via


def copper_layers(b):
    """The board's copper layers, top to bottom, as pcbnew layer numbers."""
    return [layer for layer in b.GetEnabledLayers().CuStack()]


def plane_layers(b):
    """Copper layers reserved for a plane (layer type 'power')."""
    return [layer for layer in copper_layers(b) if b.GetLayerType(layer) == pcbnew.LT_POWER]

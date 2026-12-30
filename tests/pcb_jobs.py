"""Small pcbnew jobs for the tests. They run in KiCad's Python through worker.call('tests/pcb_jobs.py:name', ...)."""

import pcbnew

from pcb_automation import mech, recipes, stats
from pcb_automation.board import Board, BoardError, Frame, add_track, xy_mm

R0603 = 'Resistor_SMD:R_0603_1608Metric'
USB_C = 'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12'


def echo(**kwargs):
    return {'got': kwargs, 'pcbnew': pcbnew.Version()}


def fail():
    print('about to divide')
    return 1 / 0


def sleep(seconds):
    import time
    time.sleep(seconds)


def die(code):
    import os
    os._exit(code)


def part(footprint, pins, value='x'):
    return {'value': value, 'footprint': footprint, 'fields': {}, 'path': '/00000000-0000-0000-0000-000000000001',
            'sheetname': '', 'sheetfile': '', 'pins': {str(k): v for k, v in pins.items()}}


def _board(pcb, parts, frame=None, size=(40.0, 40.0), layers=2, planes=()):
    board = Board.new(pcb, parts, frame or Frame((100.0, 120.0), y_up=True))
    board.setup(layers=layers, planes=planes, netclasses={'Default': (0.2, 0.15, 0.6, 0.3)})
    board.outline([(0, 0), (size[0], 0), (size[0], size[1]), (0, size[1])])
    return board


def frame_and_put(pcb):
    """A part placed in a Y-up frame: where it lands on the page, and what the board reports back."""
    board = _board(pcb, {'R1': part(R0603, {1: 'A', 2: 'B'})})
    board.put('R1', 10.0, 20.0, rot=90, at='pad:1')
    board.save()
    again = pcbnew.LoadBoard(str(pcb))
    fp = again.FindFootprintByReference('R1')
    pad1 = next(p for p in fp.Pads() if p.GetNumber() == '1')
    return {'pad1_frame': board.pad_xy('R1', 1), 'pad2_frame': board.pad_xy('R1', 2), 'pad1_page': xy_mm(pad1.GetPosition()),
            'rect': board.rect('R1'), 'aux_origin': xy_mm(again.GetDesignSettings().GetAuxOrigin()),
            'nets': sorted(str(n) for n in again.GetNetsByName().keys() if str(n))}


def fixed_then_moved(pcb):
    """A part the mechanics fixed may be named again at the same place, and nowhere else."""
    board = _board(pcb, {'J1': part(R0603, {1: 'A', 2: 'B'})})
    board.fix('J1', 10.0, 10.0)
    board.put('J1', 10.0, 10.0, at='origin')                 # the same place: accepted
    try:
        board.put('J1', 12.0, 10.0, at='origin')
    except BoardError as error:
        return {'refused': str(error), 'locked': bool(board.fp['J1'].IsLocked())}
    return {'refused': None}


def packer(pcb, count=8):
    """The packer puts parts near a point, inside the outline, off each other and off a blocked rectangle."""
    parts = {f'R{i}': part(R0603, {1: 'A', 2: f'N{i}'}) for i in range(1, count + 1)}
    board = _board(pcb, parts, size=(12.0, 12.0))
    board.blocked.append((4.0, 4.0, 8.0, 8.0))
    for ref in parts:
        board.place_near(ref, 6.0, 6.0)
    return {'rects': [board.occ[r] for r in parts if r in board.occ], 'problems': board.problems}


def both_sides(pcb):
    """The packer with parts on both sides: a part stays on its side, and only a part on the same side (or a
    through-hole part, which is on both) is in its way."""
    parts = {f'R{i}': part(R0603, {1: 'A', 2: f'N{i}'}) for i in range(1, 6)}
    parts['J1'] = part('Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical', {1: 'A', 2: 'B'})
    board = _board(pcb, parts)
    board.put('R1', 10.0, 10.0)
    board.put('J1', 30.0, 30.0)
    board.put('R2', 5.0, 5.0, side='back')
    board.place_near('R2', 10.0, 10.0)                         # on the back already: right under R1 is free
    board.place_near('R3', 10.0, 10.0, side='back')            # R2 is there now
    board.place_near('R4', 10.0, 10.0)                         # on the front: R1 is there
    board.place_near('R5', 30.0, 30.0, side='back')            # the header's pins come through
    board.save()
    again = pcbnew.LoadBoard(str(pcb))
    out = {'problems': board.problems, 'parts': {}}
    for ref in parts:
        x0, y0, x1, y1 = board.occ[ref]
        out['parts'][ref] = {'back': bool(again.FindFootprintByReference(ref).IsFlipped()),
                             'at': [round((x0 + x1) / 2, 3), round((y0 + y1) / 2, 3)], 'rect': [x0, y0, x1, y1]}
    return out


def fixed_side(pcb):
    """A part the mechanics fixed on the back: naming it again keeps it there, asking for the front is refused."""
    board = _board(pcb, {'J1': part(R0603, {1: 'A', 2: 'B'})})
    board.fix('J1', 10.0, 10.0, side='back')
    board.put('J1', 10.0, 10.0, at='origin')
    board.put('J1', 10.0, 10.0, at='origin', side='back')
    kept = bool(board.fp['J1'].IsFlipped())
    try:
        board.put('J1', 10.0, 10.0, at='origin', side='front')
    except BoardError as error:
        return {'kept': kept, 'refused': str(error)}
    return {'kept': kept, 'refused': None}


def close_holes(pcb, dru=None):
    """Holes too close for JLCPCB: two pins 1.3 mm apart (0.3 mm between 1 mm holes) and two vias of one net 0.45 mm
    apart (0.15 mm between 0.3 mm holes), under board rules that allow 0.1 mm. And KiCad's own 1.27 mm header, whose
    pads have a ring of 0.175 mm."""
    pin = 'Connector_PinHeader_2.54mm:PinHeader_1x01_P2.54mm_Vertical'
    fine = 'Connector_PinHeader_1.27mm:PinHeader_1x02_P1.27mm_Vertical'
    board = _board(pcb, {'J1': part(pin, {1: 'A'}), 'J2': part(pin, {1: 'A'}), 'J3': part(fine, {1: 'A', 2: 'B'})})
    board.setup(rules={'hole_to_hole': 0.1})
    board.put('J3', 30.0, 30.0)
    board.put('J1', 10.0, 10.0, at='origin')
    board.put('J2', 11.3, 10.0, at='origin')
    from pcb_automation.board import add_via
    for x in (20.0, 20.45):
        add_via(board.b, board.net('A'), xy_mm(board.frame.P(x, 20.0)), 0.6, 0.3)
    board.save(dru)


SHT4X = 'Sensor_Humidity:Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x_NoCentralPad'      # KiCad's own keep-out under the part


TAB = 'Package_TO_SOT_SMD:TO-263-2'                       # a tab of about 11 x 9 mm


def open_gap(pcb, kind):
    """An unrouted board with open connections for route._finish to close. Net G is poured on both sides where a case
    needs a pour; an area named 'no copper' keeps the pours off a pad."""
    parts = {'R1': part(R0603, {1: 'A', 2: 'B'}), 'R2': part(R0603, {1: 'A', 2: 'C'})}
    if kind == 'two front to back':
        parts = {'R1': part(R0603, {1: 'A', 2: 'B'}), 'R2': part(R0603, {1: 'A', 2: 'B'})}
    if kind == 'footprint keepout':
        parts = {'U1': part(SHT4X, {1: 'B', 2: 'C', 3: 'D', 4: 'A'}), 'R2': part(R0603, {1: 'A', 2: 'E'})}
    if kind in ('pads on the grid', 'pad larger than the reach of a via'):
        parts = {'J1': part('Connector_PinHeader_2.54mm:PinHeader_1x01_P2.54mm_Vertical', {1: 'G'}),
                 'C1': part('Capacitor_SMD:C_1206_3216Metric', {1: 'G', 2: 'A'}), 'Q1': part(TAB, {1: 'B', 2: 'G', 3: 'C'})}
    if kind in ('back pad off its pour', 'no vias here'):
        parts = {'R1': part(R0603, {1: 'G', 2: 'B'}), 'J1': part('Connector_PinHeader_2.54mm:PinHeader_1x01_P2.54mm_Vertical', {1: 'G'})}
    board = _board(pcb, parts)
    both = ('F_Cu', 'B_Cu')
    if kind in ('front to back', 'two front to back'):
        board.put('R1', 10.0, 20.0)
        board.put('R2', 20.0, 20.0, side='back')
    elif kind == 'keepout between':                  # the straight track would cross it
        board.put('R1', 10.0, 20.0, rot=180)
        board.put('R2', 20.0, 20.0)
        board.rule_area('no tracks', 14.0, 17.0, 16.0, 23.0, footprints=False, tracks=True, fills=False, layers=both)
    elif kind == 'footprint keepout':
        board.put('U1', 20.0, 20.0)
        x, y = board.pad_xy('U1', 4)
        board.put('R2', x + (6.0 if x < 20.0 else -6.0), y, rot=0 if x < 20.0 else 180, at='pad:1')     # beyond the part
    elif kind == 'back pad off its pour':
        board.put('J1', 30.0, 30.0)
        board.put('R1', 10.0, 20.0, side='back')
        x, y = board.pad_xy('R1', 1)
        board.rule_area('no copper', x - 1.0, y - 1.0, x + 1.0, y + 1.0, footprints=False, fills=True, layers=('B_Cu',))
    elif kind == 'no vias here':
        board.put('J1', 30.0, 30.0)
        board.put('R1', 30.0, 10.0)
        board.rule_area('no vias', 5.0, 5.0, 20.0, 35.0, footprints=False, vias=True, fills=False, layers=both)
    elif kind in ('pads on the grid', 'pad larger than the reach of a via'):
        board.put('J1', 34.0, 34.0)
        board.put('C1', 10.0, 30.0, at='pad:1')              # both on the stitching grid (every 4 mm from 2 mm)
        board.put('Q1', 18.0, 14.0, at='pad:2')
        if kind == 'pad larger than the reach of a via':     # no fill reaches the tab, and no via beside it is near enough
            x, y = board.pad_xy('Q1', 2)
            board.rule_area('no copper', x - 8.0, y - 8.0, x + 8.0, y + 8.0, footprints=False, fills=True, layers=('F_Cu',))
    board.save()
    return {ref: board.pad_xy(ref, 4 if ref == 'U1' else 1) for ref in parts}


def mech_apply(pcb, constraints):
    """Apply a constraints dict to a board with a USB-C receptacle J1 and a resistor R1."""
    c = mech.validate(constraints)
    board = Board.new(pcb, {'J1': part(USB_C, {'A6': 'DP', 'B6': 'DP', 'A7': 'DM', 'B7': 'DM'}),
                            'R1': part(R0603, {1: 'DP', 2: 'DM'})}, mech.frame(c))
    board.setup(layers=2)
    report = mech.apply(board, c)
    board.save()
    again = pcbnew.LoadBoard(str(pcb))
    edge = again.GetBoardEdgesBoundingBox()
    return {**report, 'a6': board.pad_xy('J1', 'A6'), 'locked': sorted(f.GetReference() for f in again.GetFootprints() if f.IsLocked()),
            'board_only': sorted(f.GetReference() for f in again.GetFootprints() if f.IsBoardOnly()),
            'rule_areas': [str(z.GetZoneName()) for z in again.Zones() if z.GetIsRuleArea()],
            'blocked': board.blocked, 'edge_mm': [round(pcbnew.ToMM(edge.GetWidth()), 2), round(pcbnew.ToMM(edge.GetHeight()), 2)],
            'aux_origin': xy_mm(again.GetDesignSettings().GetAuxOrigin())}


def lay_tracks(pcb):
    """A hand-laid track is added only where it clears other nets; what is added is locked."""
    board = _board(pcb, {'R1': part(R0603, {1: 'A', 2: 'B'}), 'R2': part(R0603, {1: 'C', 2: 'D'})})
    board.put('R1', 10.0, 10.0)
    board.put('R2', 10.0, 12.0)
    a, c = board.pad_xy('R1', 1), board.pad_xy('R2', 1)
    out = {'through_other_pad': None}
    try:                                                     # from R1.1 straight across R1.2 (net B): must be refused
        recipes.lay(board, 'A', [a, (a[0] + 5.0, a[1])])
    except recipes.RecipeError as error:
        out['through_other_pad'] = str(error)
    out['tracks_after_refusal'] = len(board.b.GetTracks())
    out['clear'] = recipes.lay(board, 'A', [a, (a[0] - 3.0, a[1]), (a[0] - 3.0, a[1] - 4.0)])
    out['via'] = recipes.via(board, 'C', (c[0] - 2.0, c[1] + 3.0))
    out['locked'] = [bool(t.IsLocked()) for t in board.b.GetTracks()]
    return out


def crossover(pcb, block=False):
    """The USB-C crossover on a lone receptacle; with `block`, another net's track lies where the D+ bar goes."""
    board = _board(pcb, {'J1': part(USB_C, {'A6': 'DP', 'B6': 'DP', 'A7': 'DM', 'B7': 'DM', 'A5': 'CC1', 'B5': 'CC2',
                                            'A4': 'VBUS', 'B4': 'VBUS', 'A9': 'VBUS', 'B9': 'VBUS', 'A1': 'GND', 'B1': 'GND',
                                            'A12': 'GND', 'B12': 'GND', 'SH': 'GND'})})
    board.put('J1', 20.0, 5.0, at='origin')
    if block:
        x, y = board.frame.page(*board.pad_xy('J1', 'A7'))
        add_track(board.b, board.net('CC1'), (x - 3.0, y - 1.0), (x + 3.0, y - 1.0), pcbnew.F_Cu, 0.2)
    try:
        result = recipes.usb_c_crossover(board, 'J1')
    except recipes.RecipeError as error:
        return {'refused': str(error), 'locked': sum(bool(t.IsLocked()) for t in board.b.GetTracks())}
    board.save()
    pads = {n: board.pad_xy('J1', n) for n in ('A6', 'B6', 'A7', 'B7')}
    return {**{k: v for k, v in result.items()}, 'pads': pads, 'snapshot': stats.snapshot(pcb)}


def _shunt(board, ref, nets):
    """A four-terminal shunt made on the spot: force pads 1 and 4, sense pads 2 and 3 at their inner ends."""
    fp = pcbnew.FOOTPRINT(board.b)
    fp.SetReference(ref)
    for number, x, w in (('1', -2.6, 1.6), ('2', -1.5, 0.4), ('3', 1.5, 0.4), ('4', 2.6, 1.6)):
        pad = pcbnew.PAD(fp)
        pad.SetNumber(number)
        pad.SetShape(pcbnew.PAD_SHAPE_RECT)
        pad.SetAttribute(pcbnew.PAD_ATTRIB_SMD)
        pad.SetLayerSet(pad.SMDMask())
        pad.SetSize(pcbnew.VECTOR2I(pcbnew.FromMM(w), pcbnew.FromMM(3.0 if number in '14' else 0.8)))
        pad.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), 0))
        pad.SetNet(board.net(nets[number]))
        fp.Add(pad)
    board.b.Add(fp)
    board.fp[ref] = fp
    return fp


def kelvin(pcb, block=False):
    """A Kelvin pair from a made-up shunt to an MSOP-10 amplifier placed with pins 10 and 9 under the shunt."""
    board = _board(pcb, {'U1': part('Package_SO:MSOP-10_3x3mm_P0.5mm', {10: 'SENSE_P', 9: 'SENSE_N', 8: 'VBUS', 7: 'GND'})})
    _shunt(board, 'R1', {'1': 'IN', '2': 'SENSE_P', '3': 'SENSE_N', '4': 'OUT'})
    board.fp['R1'].SetPosition(board.frame.P(20.0, 25.0))
    board.put('U1', 20.75, 19.5, rot=90, at='origin')
    if block:
        x, y = board.frame.page(20.0, 23.0)
        add_track(board.b, board.net('VBUS'), (x - 4.0, y), (x + 4.0, y), pcbnew.F_Cu, 0.2)
    try:
        recipes.kelvin_pair(board, 'R1', ('2', '3'), 'U1', ('10', '9'))
    except recipes.RecipeError as error:
        return {'refused': str(error), 'tracks': len(board.b.GetTracks()) - (1 if block else 0)}
    by_net = {}
    for t in board.b.GetTracks():
        by_net.setdefault(str(t.GetNetname()), []).append(bool(t.IsLocked()))
    return {'tracks': by_net, 'hand_laid': board.hand_laid, 'u1_10': board.pad_xy('U1', 10), 'u1_9': board.pad_xy('U1', 9)}


def obstacles(pcb):
    """What each recipe says is in its way: a pad, a track and a via of other nets."""
    from pcb_automation.board import add_via
    board = _board(pcb, {'R1': part(R0603, {1: 'A', 2: 'B'}), 'R2': part(R0603, {1: 'C', 2: 'D'})})
    board.put('R1', 10.0, 10.0)
    board.put('R2', 10.0, 20.0)
    add_track(board.b, board.net('D'), board.frame.page(5.0, 14.0), board.frame.page(9.5, 14.0), pcbnew.F_Cu, 0.2)
    add_via(board.b, board.net('D'), board.frame.page(20.0, 10.0), 0.6, 0.3)
    a = board.pad_xy('R1', 1)
    said = {}
    for name, call in (('pad', lambda: recipes.lay(board, 'A', [a, (a[0] + 5.0, a[1])])),
                       ('track', lambda: recipes.lay(board, 'A', [a, (a[0], a[1] + 8.0)])),
                       ('via', lambda: recipes.via(board, 'A', (20.3, 10.0))),
                       ('link', lambda: recipes.link(board, ('R1', '1'), (15.0, 10.0)))):
        try:
            call()
        except recipes.RecipeError as error:
            said[name] = str(error)
    return said


def fanout_among_tracks(pcb):
    """Ground fan-out where a hand-laid track of another net passes right beside the ground pad, and for a part on
    the back, whose via must not land on a pad of the front."""
    parts = {'C1': part('Capacitor_SMD:C_0603_1608Metric', {1: 'V', 2: 'GND'}),
             'C2': part('Capacitor_SMD:C_0603_1608Metric', {1: 'V', 2: 'GND'}), 'R1': part(R0603, {1: 'A', 2: 'B'})}
    board = _board(pcb, parts, layers=4, planes=['In1.Cu'])
    board.put('C1', 10.0, 20.0)
    x, y = board.pad_xy('C1', 2)
    recipes.lay(board, 'A', [(x + 1.1, y - 4.0), (x + 1.1, y + 4.0)])      # where the via would go
    board.put('C2', 25.0, 20.0, side='back')
    x, y = board.pad_xy('C2', 2)
    away = 1.0 if x > 25.0 else -1.0
    board.put('R1', x + away * 1.1, y, at='pad:1', rot=0 if away > 0 else 180)
    board.pour('GND', 'In1.Cu')
    report = recipes.gnd_fanout(board)
    board.save()
    return report


def short_net_name(pcb):
    """A copper area for a net of a sub-sheet, given by its short name; and one for a net the board does not have."""
    board = _board(pcb, {'R1': part(R0603, {1: '/Power/SW', 2: 'B'})})
    board.put('R1', 10.0, 10.0)
    zone = board.copper_zone('SW', [(5, 5), (9, 5), (9, 9), (5, 9)])
    out = {'net': str(zone.GetNetname()), 'nets': sorted(str(n) for n in board.b.GetNetsByName().keys() if str(n))}
    try:
        board.copper_zone('SWX', [(5, 5), (9, 5), (9, 9), (5, 9)])
        out['refused'] = None
    except BoardError as error:
        out['refused'] = str(error)
    return out


def fanout(pcb):
    """Ground fan-out on a four-layer board with a plane: one locked via beside each SMD ground pad."""
    parts = {f'C{i}': part('Capacitor_SMD:C_0603_1608Metric', {1: f'V{i}', 2: 'GND'}) for i in range(1, 5)}
    board = _board(pcb, parts, layers=4, planes=['In1.Cu'])
    for i, ref in enumerate(parts):
        board.put(ref, 8.0 + 6.0 * i, 20.0)
    board.pour('GND', 'In1.Cu')
    report = recipes.gnd_fanout(board)
    board.save()
    snap = stats.snapshot(pcb)
    return {'report': report, 'locked_vias': snap['stats']['locked_vias'], 'locked_tracks': snap['stats']['locked_track_segments'],
            'nets_of_vias': snap['stats']['vias_by_net'], 'plane_tracks': snap['plane_tracks']}


def unpoured_plane(pcb):
    from pcb_automation import layout
    board = _board(pcb, {'R1': part(R0603, {1: 'A', 2: 'GND'})}, layers=4, planes=['In1.Cu', 'In2.Cu'])
    board.pour('GND', 'In1.Cu')
    board.rule_area('no tracks', 1, 1, 5, 5, tracks=True, layers=('In2.Cu',))         # an area is not a pour
    return layout.unpoured(board, ['In1.Cu', 'In2.Cu'])


def plane_track(pcb):
    """A signal track on a plane layer: KiCad's DRC accepts it, stats.plane_tracks has to count it."""
    board = _board(pcb, {'R1': part(R0603, {1: 'A', 2: 'B'})}, layers=4, planes=['In1.Cu'])
    board.net('GND')                                         # no part is on it here
    board.put('R1', 10.0, 10.0)
    board.pour('GND', 'In1.Cu')
    before = stats.plane_tracks(board.b)
    add_track(board.b, board.net('A'), (105.0, 105.0), (112.0, 105.0), pcbnew.In1_Cu, 0.2)
    return {'before': before, 'after': stats.plane_tracks(board.b)}


def mutate(pcb, kind):
    """Break a routed board on purpose. Returns what was changed."""
    b = pcbnew.LoadBoard(str(pcb))
    tracks = [t for t in b.GetTracks() if t.Type() != pcbnew.PCB_VIA_T]
    if kind == 'drop_footprint':
        fp = b.FindFootprintByReference('R3')
        b.Remove(fp)
        what = 'R3 removed'
    elif kind == 'drop_track':
        # every track of the BOOT0 net (R3 to the MCU's pin 1): one track alone may be a dangling stub
        net = next(p for p in b.GetPads() if p.GetParentFootprint().GetReference() == 'R3' and p.GetNumber() == '1').GetNetCode()
        gone = [t for t in b.GetTracks() if t.GetNetCode() == net]
        for t in gone:
            b.Remove(t)
        what = f'{len(gone)} tracks of the BOOT0 net removed'
    elif kind == 'drop_locked':
        t = next(t for t in tracks if t.IsLocked())
        what = f'a locked track of {t.GetNetname()} removed'
        b.Remove(t)
    elif kind == 'move_locked':
        t = next(t for t in tracks if t.IsLocked())
        t.SetWidth(t.GetWidth() - pcbnew.FromMM(0.002))       # narrower: can never break a clearance rule
        what = f'a locked track of {t.GetNetname()} narrowed by 2 um'
    elif kind == 'short':
        pads = {(p.GetParentFootprint().GetReference(), p.GetNumber()): p for p in b.GetPads()}
        a, c = pads[('R1', '1')], pads[('R1', '2')]
        add_track(b, a.GetNet(), xy_mm(a.GetPosition()), xy_mm(c.GetPosition()), pcbnew.F_Cu, 0.2)
        what = f'{a.GetNetname()} joined to {c.GetNetname()} across R1'
    elif kind == 'swap_pad_net':
        pads = {(p.GetParentFootprint().GetReference(), p.GetNumber()): p for p in b.GetPads()}
        pad = pads[('R3', '1')]
        what = f'R3 pad 1 moved from {pad.GetNetname()} to GND'
        pad.SetNet(b.FindNet('GND'))
    elif kind == 'extra_on_hand_laid':
        t = next(t for t in tracks if t.IsLocked() and t.GetNetname() == 'USB_DP')
        end = xy_mm(t.GetEnd())
        add_track(b, t.GetNet(), end, (end[0] + 0.6, end[1] + 0.6), pcbnew.B_Cu, 0.2)
        what = 'an unlocked track added to USB_DP'
    else:
        raise ValueError(kind)
    b.BuildConnectivity()
    pcbnew.SaveBoard(str(pcb), b)
    return what


def positions(pcb, origin):
    """Where the parts and pads of a board file are, in a Y-up frame with the given page origin."""
    b = pcbnew.LoadBoard(str(pcb))
    frame = Frame(origin, y_up=True)
    parts = {f.GetReference(): {'at': frame.xy(f.GetPosition()), 'rot': f.GetOrientationDegrees(), 'locked': bool(f.IsLocked())}
             for f in b.GetFootprints()}
    pads = {f'{p.GetParentFootprint().GetReference()}.{p.GetNumber()}': frame.xy(p.GetPosition()) for p in b.GetPads()}
    return {'parts': parts, 'pads': pads, 'aux_origin': xy_mm(b.GetDesignSettings().GetAuxOrigin())}


def board_from_schematic(sch, pcb):
    """A board with one footprint per part of a schematic, as the layout stage starts it."""
    from pcb_automation import kicad
    board = Board.new(pcb, kicad.board_parts(sch))
    board.save()
    return {'problems': board.problems,
            'footprints': {r: str(f.GetFPID().GetUniStringLibId()) for r, f in board.fp.items()},
            'pads': {r: sorted(p.GetNumber() for p in f.Pads()) for r, f in board.fp.items()}}


def plane_with_hole(pcb, fill_in_memory=False):
    """A four-layer board with a ground plane and a mounting hole, saved the way Board.save does it,
    or (fill_in_memory) filled right after it was built, before saving."""
    board = _board(pcb, {'R1': part(R0603, {1: 'GND', 2: 'B'})}, layers=4, planes=['In1.Cu'])
    board.put('R1', 10.0, 10.0)
    board.hole('H1', 30.0, 30.0, footprint='MountingHole:MountingHole_3.2mm_M3')
    board.pour('GND', 'In1.Cu')
    if fill_in_memory:
        board.fill()
        board.save(fill=False)
    else:
        board.save()
    again = pcbnew.LoadBoard(str(pcb))
    zone = next(z for z in again.Zones() if not z.GetIsRuleArea())
    return {'filled': bool(zone.IsFilled()), 'area_mm2': round(zone.GetFilledArea() / 1e12, 1)}


def outline_frame(pcb, y_up):
    """What the fab stage reads from a board whose outline was laid in a frame with Y up or down."""
    from pcb_automation import fab
    board = Board.new(pcb, {}, Frame((100.0, 120.0), y_up=y_up))
    board.setup(layers=2)
    board.outline([(2, 3), (32, 3), (32, 23), (2, 23)])
    board.save()
    return fab._board_frame(pcb)


def clear_drill_origin(pcb):
    """Mutation: the board's drill origin back at the page origin, as on a board built without the mechanics."""
    b = pcbnew.LoadBoard(str(pcb))
    b.GetDesignSettings().SetAuxOrigin(pcbnew.VECTOR2I(0, 0))
    pcbnew.SaveBoard(str(pcb), b)


def vias_on_pads(pcb):
    """Every surface-mount pad a via's copper touches, measured here and not by the code under test."""
    b, found = pcbnew.LoadBoard(str(pcb)), []
    vias = [t for t in b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    for p in b.GetPads():
        if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and (p.IsOnLayer(pcbnew.F_Cu) or p.IsOnLayer(pcbnew.B_Cu)):
            shape = p.GetEffectiveShape(pcbnew.F_Cu if p.IsOnLayer(pcbnew.F_Cu) else pcbnew.B_Cu)
            if any(shape.Collide(v.GetPosition(), v.GetWidth(pcbnew.F_Cu) // 2) for v in vias):
                found.append(f'{p.GetParentFootprint().GetReference()}.{p.GetNumber()}')
    return found


def current_path(pcb, kind, currents):
    """Two large resistors 20 mm apart, joined on net N in one of several ways; what ampacity.py measures between them."""
    from pcb_automation import ampacity, cleanup
    r2512, header = 'Resistor_SMD:R_2512_6332Metric', 'Connector_PinHeader_2.54mm:PinHeader_1x01_P2.54mm_Vertical'
    parts = {'R1': part(r2512, {1: 'A', 2: 'N'}), 'R2': part(r2512, {1: 'N', 2: 'B'}), 'J1': part(header, {1: 'N'})}
    board = _board(pcb, parts)
    board.put('R1', 8.0, 20.0)
    board.put('R2', 32.0, 20.0)
    board.put('J1', 20.0, 35.0)
    a, z = board.pad_xy('R1', 2), board.pad_xy('R2', 1)
    left, right = (16.0, 20.0), (24.0, 20.0)

    def lay(*points, layer='F.Cu', width=2.0):
        recipes.lay(board, 'N', list(points), layer=layer, width=width)

    if kind == 'wide':
        lay(a, z)
    elif kind == 'neck':
        lay(a, left)
        lay(left, right, width=0.4)
        lay(right, z)
    elif kind == 'open':
        lay(a, left)
        lay(right, z)
    elif kind.endswith('vias'):
        lay(a, left)
        lay(left, right, layer='B.Cu')
        lay(right, z)
        for n in range(int(kind.split()[0])):
            for x in (left[0], right[0]):
                recipes.via(board, 'N', (x + 0.8 * (n % 2) * (1 if x == left[0] else -1), 20.0 + 0.4 * (-1) ** (n // 2)), d=0.6, hole=0.3)
    elif kind.startswith('pour'):
        cleanup.pour_ground(board.b, 'N', ['F.Cu', 'B.Cu'], pads=kind.split()[1])
    else:
        raise ValueError(kind)
    board.save()
    return ampacity.measure(pcb, currents)


def fills(pcb):
    """{'net layer': {'area': mm2, 'pieces': n, 'box': [x0, y0, x1, y1] from the drill origin, Y up}} of the copper pours."""
    b = pcbnew.LoadBoard(pcb)
    o, out = b.GetDesignSettings().GetAuxOrigin(), {}
    for z in b.Zones():
        if not z.GetIsRuleArea():
            for layer in z.GetLayerSet().Seq():
                f = z.GetFilledPolysList(layer)
                bb = f.BBox()
                out[f'{z.GetNetname()} {b.GetLayerName(layer)}'] = {
                    'area': f.Area() / 1e12, 'pieces': f.OutlineCount(),
                    'box': [pcbnew.ToMM(v) for v in (bb.GetX() - o.x, o.y - bb.GetBottom(), bb.GetRight() - o.x, o.y - bb.GetY())]}
    return out

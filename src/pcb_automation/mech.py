"""Mechanical constraints: what the enclosure fixes on the board, read from a file a CAD script writes.

The file (JSON) is the one place where the board and the enclosure meet:

    {
      "units": "mm",
      "frame": {"origin": [20.0, 150.0], "y": "up"},
      "outline": [[x, y], ...],
      "cutouts": [{"slot": [[x0, y0], [x1, y1]], "width": 3}],
      "thickness": 1.6,
      "holes": [{"ref": "H1", "at": [x, y], "footprint": "MountingHole:MountingHole_2.2mm_M2"}],
      "fixed": [{"ref": "J1", "at": [x, y], "rot": 180, "anchor": "origin",
                 "check": [{"pad": "A6", "at": [x, y]}]}],
      "keepouts": [{"name": "...", "rect": [x0, y0, x1, y1], "no": ["footprints"], "layers": ["F.Cu"]}]
    }

All positions are in the CAD model's frame. `frame.origin` is where that frame's origin sits on the
KiCad page, and `frame.y` says whether its Y axis points up (a CAD model) or down (KiCad). The
origin becomes the board's drill origin, so gerbers, the placement file and the board STEP come
out in the CAD frame and the STEP drops back into the model without an offset.

- `outline` and each of `cutouts` is a shape of shapes.py: a polygon whose corners may be rounded (`[x, y, radius]`, or
  `{"points": [...], "radius": 3}` for all of them), a `rect`, a `slot` or a `circle`.
- `holes`: a hole whose `ref` is a schematic part is that part, placed and locked; any other is
  added as a board-only footprint and needs `footprint`.
- `fixed`: parts the enclosure positions (connectors, indicators). `anchor` is `origin`
  (default), `center`, `ll` or `pad:N`. `check` lists pads that must then sit at given points:
  it catches a footprint whose pin 1 or rotation is not what the CAD model assumes.
- `keepouts`: rectangles where `no` lists what is forbidden: footprints, tracks, vias, fills.

`load` and `validate` need no KiCad. `apply` takes a board.Board and runs in KiCad's Python.
"""

import json
from pathlib import Path

from . import shapes

ANCHORS = ('origin', 'center', 'll')
FORBID = ('footprints', 'tracks', 'vias', 'fills')
TOLERANCE = 0.01
KEYS = ('units', 'frame', 'outline', 'cutouts', 'thickness', 'holes', 'fixed', 'keepouts', 'source')


class MechError(ValueError):
    pass


def _point(value, what):
    if not (isinstance(value, (list, tuple)) and len(value) == 2 and all(isinstance(v, (int, float)) for v in value)):
        raise MechError(f'{what}: a point [x, y] is needed, not {value!r}')
    return round(float(value[0]), 6), round(float(value[1]), 6)


def _area(poly):
    return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, poly[1:] + poly[:1])) / 2


def _shape(value, what):
    """A shape in its normal form: a list of points, or the dict of a circle."""
    try:
        shape = shapes.normal(value)
    except shapes.ShapeError as error:
        raise MechError(f'{what}: {error}') from error
    if abs(_area(shapes.polygon(shape))) < 1e-6:
        raise MechError(f'{what}: a polygon of at least three points with an area is needed')
    return shape.get('points', shape)


def validate(c):
    """Check a constraints dict and return it with defaults filled in. Raises MechError with the reason."""
    if not isinstance(c, dict):
        raise MechError('the constraints file must hold one JSON object')
    unknown = set(c) - set(KEYS)
    if unknown:
        raise MechError('unknown keys: ' + ', '.join(sorted(unknown)))
    if c.get('units', 'mm') != 'mm':
        raise MechError(f'units must be mm, not {c["units"]!r}')
    frame = dict(c.get('frame') or {})
    frame['origin'] = list(_point(frame.get('origin', [0, 0]), 'frame.origin'))
    if frame.setdefault('y', 'down') not in ('up', 'down'):
        raise MechError(f'frame.y must be "up" or "down", not {frame["y"]!r}')
    outline = _shape(c.get('outline') or [], 'outline')
    cutouts = [_shape(s, f'cutouts[{i}]') for i, s in enumerate(c.get('cutouts') or [])]
    thickness = c.get('thickness', 1.6)
    if not isinstance(thickness, (int, float)) or thickness <= 0:
        raise MechError(f'thickness must be a positive number, not {thickness!r}')
    out = {'units': 'mm', 'frame': frame, 'outline': outline, 'cutouts': cutouts, 'thickness': float(thickness), 'holes': [], 'fixed': [],
           'keepouts': [], 'source': c.get('source', '')}
    seen = set()

    def ref_of(item, what):
        ref = item.get('ref') if isinstance(item, dict) else None
        if not isinstance(ref, str) or not ref:
            raise MechError(f'{what}: a "ref" is needed')
        if ref in seen:
            raise MechError(f'{ref} appears twice in the constraints')
        seen.add(ref)
        return ref

    for i, h in enumerate(c.get('holes') or []):
        ref = ref_of(h, f'holes[{i}]')
        out['holes'].append({'ref': ref, 'at': list(_point(h.get('at'), f'hole {ref}')), 'footprint': h.get('footprint', ''),
                             'value': h.get('value', '')})
    for i, f in enumerate(c.get('fixed') or []):
        ref = ref_of(f, f'fixed[{i}]')
        anchor = f.get('anchor', 'origin')
        if anchor not in ANCHORS and not (isinstance(anchor, str) and anchor.startswith('pad:') and anchor[4:]):
            raise MechError(f'{ref}: anchor must be origin, center, ll or pad:N, not {anchor!r}')
        if f.get('side', 'front') not in ('front', 'back'):
            raise MechError(f'{ref}: side must be front or back')
        checks = [{'pad': str(k.get('pad')), 'at': list(_point(k.get('at'), f'{ref} check'))} for k in f.get('check') or []]
        out['fixed'].append({'ref': ref, 'at': list(_point(f.get('at'), ref)), 'rot': float(f.get('rot', 0)),
                             'anchor': anchor, 'side': f.get('side', 'front'), 'check': checks})
    for i, k in enumerate(c.get('keepouts') or []):
        rect = k.get('rect') if isinstance(k, dict) else None
        if not (isinstance(rect, (list, tuple)) and len(rect) == 4 and rect[0] < rect[2] and rect[1] < rect[3]):
            raise MechError(f'keepouts[{i}]: rect must be [x0, y0, x1, y1] with x0 < x1 and y0 < y1')
        no = list(k.get('no') or ['footprints'])
        if not no or set(no) - set(FORBID):
            raise MechError(f'keepouts[{i}]: "no" lists some of {", ".join(FORBID)}')
        out['keepouts'].append({'name': k.get('name') or f'keep-out {i + 1}', 'rect': [float(v) for v in rect], 'no': no,
                                'layers': list(k.get('layers') or ['F.Cu'])})
    return out


def read(path):
    """A constraints file as it is written, unchecked."""
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except json.JSONDecodeError as error:
        raise MechError(f'{path}: not JSON ({error})') from error


def load(path):
    """Read and check a constraints file."""
    return validate(read(path))


def dumps(c):
    """A constraints dict as the text of its file: one item per line, so that a moved part is one changed line."""
    c = validate(c)
    lines = ['{', f' "units": "mm",', f' "source": {json.dumps(c["source"])},', f' "frame": {json.dumps(c["frame"])},',
             f' "thickness": {json.dumps(c["thickness"])},', f' "outline": {json.dumps(c["outline"])},']
    for key in (*(['cutouts'] if c['cutouts'] else []), 'holes', 'fixed', 'keepouts'):
        rows = ',\n'.join('  ' + json.dumps(item) for item in c[key])
        lines.append(f' "{key}": [' + ('\n' + rows + '\n ' if rows else '') + ']' + (',' if key != 'keepouts' else ''))
    return '\n'.join(lines) + '\n}\n'


def constants_of(script):
    """The top-level constants of a Python CAD script, evaluated without importing it or its CAD library.

    Every assignment whose right-hand side can be computed from literals and earlier constants is
    taken (`PCB_X1 = ENC_L - WALL - 0.5`); anything that needs an import or a function of its own is
    skipped.
    A script that writes a constraints file can use this to read a build123d or CadQuery model's
    numbers on a machine that has neither. A port of `cad_constants` in ic-tester's build_pcb.py.
    """
    import ast
    env = {}
    safe = {f.__name__: f for f in (dict, list, tuple, set, range, min, max, abs, round, len, sum, sorted, float, int)}
    path = Path(script)
    for node in ast.parse(path.read_text(encoding='utf-8')).body:
        if not isinstance(node, ast.Assign):
            continue
        try:
            value = eval(compile(ast.Expression(node.value), str(path), 'eval'), {'__builtins__': safe}, env)
        except Exception:
            continue
        for target in node.targets:
            if isinstance(target, ast.Name):
                env[target.id] = value
            elif isinstance(target, ast.Tuple) and all(isinstance(e, ast.Name) for e in target.elts):
                for name, v in zip(target.elts, value):
                    env[name.id] = v
    return env


def outline_box(c):
    """Where the constraints put the board: the outline's box [x0, y0, x1, y1] as KiCad's exports give it.

    That is from the drill origin (the frame's origin) with Y up, whichever way the frame's own Y runs.
    It is what the fab files and the STEP are checked against: computed from the constraints alone,
    so a board that lost its drill origin cannot agree with it by being wrong the same way.
    """
    xs, ys = zip(*outline_points(c))
    return [min(xs), min(ys), max(xs), max(ys)]


def outline_points(c):
    """The outline's points in the frame of outline_box: a cut or rounded corner does not show in the box."""
    c = validate(c)
    return _up(c, shapes.polygon(shapes.normal(c['outline'])))


def cutout_points(c):
    """The points of every cut-out, in the same frame."""
    c = validate(c)
    return [_up(c, shapes.polygon(shapes.normal(s))) for s in c['cutouts']]


def _up(c, points):
    return [[x, y if c['frame']['y'] == 'up' else -y] for x, y in points]


def frame(c):
    """The board.Frame of a constraints dict (KiCad's Python only)."""
    from .board import Frame
    return Frame(c['frame']['origin'], c['frame']['y'] == 'up')


def apply(board, c):
    """Put the constraints on a board: outline, holes, fixed parts (locked) and keep-outs.

    Returns a report. Raises MechError when a fixed part is missing from the board or one of its
    `check` pads does not land where the CAD model expects it.
    """
    c = validate(c)
    board.outline(c['outline'])
    for shape in c['cutouts']:
        board.cutout(shape)
    report = {'outline_points': len(board.poly), 'cutouts': len(c['cutouts']), 'holes': [], 'fixed': [], 'keepouts': len(c['keepouts'])}
    for h in c['holes']:
        if h['ref'] in board.fp:
            board.fix(h['ref'], *h['at'], at='origin')
        elif not h['footprint']:
            raise MechError(f'hole {h["ref"]} is not a schematic part and names no footprint')
        else:
            board.hole(h['ref'], *h['at'], footprint=h['footprint'], value=h['value'])
            board.fp[h['ref']].SetLocked(True)
            board.fixed[h['ref']] = (*h['at'], 0.0)
        report['holes'].append(h['ref'])
    for f in c['fixed']:
        ref = f['ref']
        if ref not in board.fp:
            raise MechError(f'{ref} is fixed by the constraints but is not a part of the board')
        board.fix(ref, *f['at'], rot=f['rot'], at=f['anchor'], side=f['side'])
        for k in f['check']:
            x, y = board.pad_xy(ref, k['pad'])
            if abs(x - k['at'][0]) > TOLERANCE or abs(y - k['at'][1]) > TOLERANCE:
                raise MechError(f'{ref} pad {k["pad"]} sits at ({x:.3f}, {y:.3f}), the constraints expect '
                                f'({k["at"][0]:.3f}, {k["at"][1]:.3f}): wrong footprint, anchor or rotation')
        report['fixed'].append(ref)
    for k in c['keepouts']:
        no = set(k['no'])
        board.rule_area(k['name'], *k['rect'], footprints='footprints' in no, tracks='tracks' in no, vias='vias' in no,
                        fills='fills' in no, block='footprints' in no, layers=k['layers'])
    outside = [ref for ref in report['holes'] + report['fixed'] if not _touches(board.rect(ref), board.poly)]
    if outside:
        raise MechError('placed outside the outline: ' + ', '.join(outside))
    return report


def _touches(rect, poly):
    """True when a part's courtyard overlaps the board at all (an edge connector may overhang, not float away)."""
    from . import geometry
    xs, ys = (rect[0], (rect[0] + rect[2]) / 2, rect[2]), (rect[1], (rect[1] + rect[3]) / 2, rect[3])
    return any(geometry.point_in_polygon(x, y, poly) for x in xs for y in ys)

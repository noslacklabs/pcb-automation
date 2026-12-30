"""Check stage: can the engine build this board at all? Answered from the script alone, in seconds, before KiCad starts.

    report = scope.check(pipeline.Board('examples/usb_led/board.py'))

docs/supported-boards.md is the scope in words; this module applies it. Three outcomes:

- `problems`: a mistake in the script (an unknown key, a net or part that does not exist), a feature the engine
  does not have (blind vias), or a size the fab does not make. The gate fails and the build stops.
- `unproven`: the engine may do it, but no board has shown it. The build goes on, and the report lists it.
- `notes`: what is probably a slip but may be meant.

`relaxed` lists what the script leaves out of the checks or vouches for itself (guard.py): allowed, and named in the report.
"""

import ast
import difflib
import fnmatch
import inspect
import re
from pathlib import Path

from . import ampacity, config, fabs, geometry, guard, kicad, mech, shapes

# the names a board script may define (pipeline.py), each also as a function in lower case
CONTRACT = ('DESIGN', 'FILES', 'CHECK_SCHEMATIC', 'CONSTRAINTS', 'LAYOUT', 'FAB', 'SETUP', 'DRU', 'FAB_REFS', 'ROUTE',
            'CURRENTS', 'MODEL', 'OUTPUT')
SETUP = ('layers', 'layer_names', 'planes', 'rules', 'netclasses', 'class_nets', 'title')       # Board.setup's arguments
GROUND = ('net', 'layers', 'stitch', 'pads', 'area')
PADS = ('thermal', 'solid_smd', 'solid')
MAX_LAYERS = 6                  # keep-outs and plane handling know four inner layers
PROVEN_PITCH = 0.4              # mm; the finest lead pitch a finished board has had
REFUSED = {'blind or buried vias': ('blind_vias', 'buried_vias', 'microvias')}
MEANT = {'cutouts': ('slots', 'slot', 'inner', 'openings', 'windows'),
         'outline': ('arc', 'arcs', 'radius', 'fillet', 'corner_radius')}      # round corners are a part of the outline
_GROUND = re.compile(r'(^|[^A-Z])[A-Z]?(GND|VSS)([^A-Z]|$)')
_PITCH = re.compile(r'_P(\d+(?:\.\d+)?)mm')
_BALLS = re.compile(r'(BGA|CSP)', re.I)


def _unknown(given, known, where):
    """Keys that are not known, each with the refused feature it stands for or the key it resembles."""
    out = []
    for key in given:
        if key in known:
            continue
        feature = next((name for name, words in REFUSED.items() if str(key).lower() in words), None)
        if feature:
            out.append(f'{where}: {feature} are not supported ({key!r}); see docs/supported-boards.md')
            continue
        near = difflib.get_close_matches(str(key), known, 1, 0.6) or [k for k, words in MEANT.items() if k in known and str(key).lower() in words]
        out.append(f'{where}: unknown key {key!r}' + (f', did you mean {near[0]!r}?' if near else f'; known: {", ".join(known)}'))
    return out


def _names(module):
    """Names that are almost one of the contract's: a misspelt ROUTE would otherwise be ignored without a word."""
    out = []
    for name in vars(module):
        if name.startswith('_') or name.upper() in CONTRACT or len(name) < 3:
            continue
        near = difflib.get_close_matches(name.upper(), CONTRACT, 1, 0.85)
        if near:
            out.append(f'{name} is not a name the pipeline reads: did you mean {near[0]}?')
    return out


def _value(module, name, problems, kind=dict, what='a dict', default=None):
    """One of the script's names, called when it is a function. What goes wrong is a problem in the script's own words."""
    from .pipeline import _get
    try:
        value = _get(module, name, default)
    except Exception as error:
        problems.append(f'{name}(): {type(error).__name__}: {error}')
        return default
    if value is not None and not isinstance(value, kind):
        problems.append(f'{name.upper()} must be {what}, not {value!r}')
        return default
    return value


def _setup(setup, nets):
    problems, notes, unproven = _unknown(setup, SETUP, 'SETUP'), [], []
    layers = setup.get('layers', 2)
    if not isinstance(layers, int) or layers < 2 or layers % 2 or layers > MAX_LAYERS:
        problems.append(f'SETUP: {layers!r} copper layers are not supported (2, 4 or {MAX_LAYERS})')
        layers = 2
    copper = ['F.Cu', *(f'In{i}.Cu' for i in range(1, layers - 1)), 'B.Cu']
    for name in setup.get('planes') or ():
        if name not in copper[1:-1]:
            problems.append(f'SETUP: plane {name!r} is not an inner layer of {layers} ({", ".join(copper[1:-1]) or "none"})')
    problems += [f'SETUP: layer_names names {n!r}, which a board of {layers} layers has not'
                 for n in setup.get('layer_names') or {} if n not in copper]
    rules = setup.get('rules') or {}
    problems += _unknown(rules, tuple(fabs.WORDS), 'SETUP rules')
    problems += [f'SETUP rules: {key} must be a size in mm, not {value!r}' for key, value in rules.items()
                 if key in fabs.WORDS and not (isinstance(value, (int, float)) and value >= 0)]
    classes = setup.get('netclasses') or {}
    for name, sizes in classes.items():
        if not (isinstance(sizes, (tuple, list)) and len(sizes) == 4 and all(isinstance(v, (int, float)) and v > 0 for v in sizes)):
            problems.append(f'SETUP: net class {name} needs (track, clearance, via diameter, via drill) in mm, not {sizes!r}')
        elif sizes[3] >= sizes[2]:
            problems.append(f'SETUP: net class {name}: a {sizes[3]:g} mm hole does not fit a {sizes[2]:g} mm via')
    for pattern, name in (setup.get('class_nets') or {}).items():
        if name not in classes:
            problems.append(f'SETUP: class_nets puts {pattern!r} into net class {name!r}, which is not declared')
        if not any(fnmatch.fnmatchcase(net, pattern) or _short(net) == _short(pattern) for net in nets):
            notes.append(f'SETUP: class_nets pattern {pattern!r} matches no net')
    return problems, unproven, notes, copper


def _short(net):
    return net.rsplit('/', 1)[-1]


def _ground_areas(grounds, poly):
    """What is wrong with the parts of the board that several grounds share it in."""
    problems, areas = [], []
    for i, g in enumerate(grounds):
        net, area = g.get('net', 'GND'), g.get('area')
        if not area:
            if i:
                problems.append(f'ROUTE: ground {net} needs an `area`: only the first ground is poured over the whole board')
            continue
        if not i:
            problems.append(f'ROUTE: the first ground, {net}, is poured over the whole board and has no `area`')
        try:
            area = shapes.polygon(shapes.normal(area))
        except shapes.ShapeError as error:
            problems.append(f'ROUTE: the area of {net}: {error}')
            continue
        if poly and not any(geometry.point_in_polygon(x, y, poly) for x, y in area) and shapes.gap(area, poly) > 0:
            problems.append(f'ROUTE: the area of {net} is not on the board')
        problems += [f'ROUTE: the areas of {net} and {other} overlap' for other, a in areas
                     if shapes.gap(area, a) < 1e-6 or geometry.point_in_polygon(*area[0], a) or geometry.point_in_polygon(*a[0], area)]
        areas.append((net, area))
    return problems


def _route(route, nets, copper, poly=None):
    from . import route as stage
    known = [k for k in inspect.signature(stage.route).parameters if k not in ('pcb', 'log', 'restart')] + ['attempts']
    problems = _unknown(route, known, 'ROUTE')
    engines = route.get('engine', 'copper')
    problems += [f'ROUTE: unknown engine {e!r}; known: {", ".join(stage.ENGINES)}'
                 for e in ([engines] if isinstance(engines, str) else engines) if e not in stage.ENGINES]
    have = {_short(n) for n in nets}
    problems += [f'ROUTE: hand_laid names {n!r}, which is no net of the design' for n in route.get('hand_laid') or ()
                 if _short(n) not in have]
    grounds = route.get('ground') or []
    grounds = [grounds] if isinstance(grounds, dict) else grounds
    if not isinstance(grounds, (list, tuple)) or not all(isinstance(g, dict) for g in grounds):
        return [*problems, f'ROUTE: ground must be a dict, or a list of them, not {route["ground"]!r}']
    problems += _ground_areas(grounds, poly)
    for ground in grounds:
        problems += _unknown(ground, GROUND, 'ROUTE ground')
        if ground.get('net', 'GND') not in nets:
            problems.append(f"ROUTE: ground pours {ground.get('net', 'GND')!r}, which is no net of the design")
        problems += [f'ROUTE: ground names layer {n!r}, which the board has not' for n in ground.get('layers') or () if n not in copper]
        if ground.get('pads', 'thermal') not in PADS:
            problems.append(f"ROUTE: ground pads must be one of {', '.join(PADS)}, not {ground['pads']!r}")
    return problems


def _cutouts(c, poly, parts, fab):
    """(problems, notes) of the cut-outs: on the board, apart from each other, and as a milling cutter can make them."""
    problems, notes = [], []
    cuts = [shapes.normal(s) for s in c['cutouts']]
    polys = [shapes.polygon(s) for s in cuts]
    least, room = fab['limits'].get('cutout_width'), fab['limits'].get('copper_edge', 0.0)
    for i, (s, p) in enumerate(zip(cuts, polys)):
        where = f'CONSTRAINTS: cutouts[{i}]'
        if shapes.crossing(p):
            problems.append(f'{where} crosses itself')
        if not all(geometry.point_in_polygon(x, y, poly) for x, y in p) or shapes.gap(p, poly) < 1e-6:
            problems.append(f'{where} is not inside the outline: make a notch part of the outline')
        if least and shapes.narrowest(s) < least - fabs.EPS:
            problems.append(f"{where} is {shapes.narrowest(s):g} mm wide, {fab['label']} makes {least:g} mm or more")
        square = shapes.square_corners(s)
        if square:
            problems.append(f'{where} has square corners, at ' + ', '.join(f'({x:g}, {y:g})' for x, y in square[:4])
                            + f": a milling cutter leaves them round. Give it a radius, {(least or 1.0) / 2:g} mm or more")
        problems += [f'{where} meets cutouts[{j}]' for j in range(i) if shapes.gap(p, polys[j]) < room
                     or geometry.point_in_polygon(*p[0], polys[j]) or geometry.point_in_polygon(*polys[j][0], p)]
        problems += [f"{where} takes away the place of hole {h['ref']}" for h in c['holes'] if geometry.point_in_polygon(*h['at'], p)]
        notes += [f"{where} lies under {f['ref']}" for f in c['fixed'] if geometry.point_in_polygon(*f['at'], p)]
    return problems, notes


def _constraints(c, parts, fab):
    problems, unproven = [], []
    if isinstance(c, dict):
        problems += _unknown(c, mech.KEYS, 'CONSTRAINTS')
        if problems:
            return problems, unproven, []
    try:
        c = mech.validate(c)
    except mech.MechError as error:
        return [f'CONSTRAINTS: {error}'], unproven, []
    poly = shapes.polygon(shapes.normal(c['outline']))
    if shapes.crossing(poly):
        problems.append('CONSTRAINTS: the outline crosses itself')
    problems += [f"CONSTRAINTS: {f['ref']} is fixed and is no part of the design" for f in c['fixed'] if f['ref'] not in parts]
    problems += [f"CONSTRAINTS: hole {h['ref']} at ({h['at'][0]:g}, {h['at'][1]:g}) is outside the outline" for h in c['holes']
                 if not geometry.point_in_polygon(*h['at'], poly)]
    problems += [f"CONSTRAINTS: hole {h['ref']} is no part of the design and names no footprint" for h in c['holes']
                 if h['ref'] not in parts and not h['footprint']]
    notes = [f"CONSTRAINTS: {f['ref']} is fixed at ({f['at'][0]:g}, {f['at'][1]:g}), outside the outline" for f in c['fixed']
             if not geometry.point_in_polygon(*f['at'], poly)]
    bad, more = _cutouts(c, poly, parts, fab)
    return problems + bad, unproven, notes + more


def _parts(design):
    """What the parts themselves ask of the engine."""
    out = []
    balls = sorted(p.ref for p in design.parts.values() if _BALLS.search(p.footprint))
    if balls:
        out.append('ball-grid parts: ' + ', '.join(balls))
    fine = sorted(p.ref for p in design.parts.values() if p.ref not in balls
                  and any(float(v) < PROVEN_PITCH for v in _PITCH.findall(p.footprint)))
    if fine:
        out.append(f'lead pitch under {PROVEN_PITCH} mm: ' + ', '.join(fine))
    return out


def _grounds(design, route):
    """(unproven, notes): ground nets without copper of their own, and where the grounds meet."""
    grounds = sorted(n for n in design.nets() if _GROUND.search(_short(n).upper()))
    given = route.get('ground')
    poured = [_short(g.get('net', 'GND')) for g in ([given] if isinstance(given, dict) else given or []) if isinstance(g, dict)]
    bare = [n for n in grounds if _short(n) not in poured]
    unproven = [f'more than one ground net, and no copper for {", ".join(bare)}: ROUTE takes a list of grounds, each with its area'] \
        if len(grounds) > 1 and bare else []
    notes, first = [], next((n for n in grounds if _short(n) in poured[:1]), grounds[0] if grounds else None)
    for n in grounds:
        if n != first:
            joints = sorted(p.ref for p in design.parts.values() if {n, first} <= set(p.pins.values()) and len(p.pins) == 2)
            notes.append(f'{_short(first)} and {_short(n)} meet in {", ".join(joints)}' if joints else
                         f'no two-pin part joins {_short(first)} and {_short(n)}: they are apart, as for an isolated supply')
    return unproven, notes


def _footprints(design, own, model):
    """(problems, notes): footprints a stock library of KiCad does not have, and parts without a 3D model that the
    enclosure's file does not name. `own`: the project brings libraries, which are not read here. Nothing is said
    where KiCad is not installed."""
    try:
        stock = kicad.footprint_dir()
    except config.ConfigError:
        return [], []
    problems, bare, modelled = [], [], {}
    text = model.read_text(encoding='utf-8') if model and model.is_file() else None
    for part in design.parts.values():
        lib, _, name = part.footprint.partition(':')
        folder = stock / f'{lib}.pretty'
        if not (folder / f'{name}.kicad_mod').is_file():
            if folder.is_dir() and not own:
                near = difflib.get_close_matches(name, [f.stem for f in folder.glob('*.kicad_mod')], 1, 0.6)
                problems.append(f'{part.ref}: KiCad has no footprint {part.footprint}' + (f', did you mean {near[0]}?' if near else ''))
        elif text is not None:
            if part.footprint not in modelled:
                modelled[part.footprint] = kicad.footprint_has_no_body(part.footprint) or kicad.footprint_model(part.footprint) is not None
            if not modelled[part.footprint] and not re.search(rf"['\"]{re.escape(part.ref)}\b", text):
                bare.append(part.ref)
    return problems, [f"KiCad has no 3D model for {', '.join(bare)}, and {model.name} does not name "
                      f"{'it' if len(bare) == 1 else 'them'}: the interference stage needs a stand-in body"] if bare else []


def _enclosure(board, file):
    """The `constraints()` of the board's enclosure script, called; None when the script has none. `file` is the constraints file."""
    from . import pipeline
    target = board.target('model')
    path = Path(target.rpartition(':')[0]) if target and target.rpartition(':')[0].endswith('.py') else file.parent / 'enclosure.py'
    if not path.is_file() or not re.search(r'^def constraints\(', path.read_text(encoding='utf-8'), re.M):
        return None
    return pipeline.load(path).constraints()


def write_constraints(board):
    """`pcba constraints`: the constraints file, written from the enclosure script. Returns its path."""
    from .pipeline import PipelineError, _get
    name = _get(board.m, 'constraints')
    if isinstance(name, dict):
        raise PipelineError(f'{board.script.name} has its constraints in the script itself: there is no file to write')
    file = board.script.parent / (name or 'constraints.json')
    try:
        found = _enclosure(board, file)
        if found is None:
            raise PipelineError(f'no enclosure script with a constraints() beside {board.script.name}')
        text = mech.dumps(found)
    except mech.MechError as error:
        raise PipelineError(f'constraints(): {error}') from error
    file.write_text(text, encoding='utf-8', newline='\n')
    return file


def _stale(board, file):
    """A constraints file that is not what the enclosure script gives now: the board and the box would drift apart."""
    try:
        found = _enclosure(board, file)
        if found is None or mech.validate(found) == mech.load(file):
            return None
    except Exception:                   # the script needs something that is not here, or says itself what is wrong later
        return None
    return f'CONSTRAINTS: {file.name} is not what the enclosure script gives now: run `pcba constraints {board.script}`'


def _function(target):
    """What is wrong with a 'file.py:function' target, without running the file; None when it is there."""
    where, _, name = target.rpartition(':')
    path = Path(where)
    if path.suffix != '.py':
        return None                     # an importable module: found when the stage runs
    if not path.is_file():
        return f'MODEL: no file {path.name}'
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except SyntaxError as error:
        return f'MODEL: {path.name} does not parse: {error.msg} (line {error.lineno})'
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    imported = {a.asname or a.name for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    return None if name in defined | imported else f'MODEL: {path.name} has no function {name}'


def check(board, stages=()):
    """The gate of the check stage, for a pipeline.Board. `stages` are the ones that will run: a script without a
    layout is fine as long as only the schematic is asked for."""
    m, problems, unproven, notes = board.m, [], [], []
    problems += _names(m)
    try:
        design = board.design
    except Exception as error:           # the script's own mistake, in its words
        return {'ok': False, 'problems': [*problems, f'design(): {error}'], 'unproven': [], 'notes': [], 'relaxed': []}
    nets = design.nets()
    setup = _value(m, 'setup', problems) or {}
    bad, more, notes, copper = _setup(setup, nets)
    problems += bad or fabs.problems(setup, board.fab)
    unproven += _parts(design) + more
    files = _value(m, 'files', problems, (list, tuple), 'a list') or []
    problems += [f'FILES: {f} does not exist' for f in files if not Path(f).exists()]
    later = set(stages) - {'check', 'schematic'}
    target = board.target('model') if 'interference' in later else None
    where = Path(target.rpartition(':')[0]) if target else None
    bad, more = _footprints(design, bool(files), where if where and where.suffix == '.py' else None)
    problems, notes = problems + bad, notes + more
    if later:
        if not callable(getattr(m, 'layout', None)):
            problems.append('the script defines no layout(board)')
        before, poly = len(problems), None
        c = _value(m, 'constraints', problems, (dict, str, Path), 'a dict or a file name')
        if c is None and len(problems) == before:
            problems.append('the script defines no CONSTRAINTS')
        elif c is None:
            pass
        else:
            try:
                stale = None if isinstance(c, dict) else _stale(board, board.script.parent / c)
                problems += [stale] if stale else []
                c = c if isinstance(c, dict) else mech.read(board.script.parent / c)
                bad, more, outside = _constraints(c, design.parts, board.fab)
                problems, unproven, notes = problems + bad, unproven + more, notes + outside
                poly = shapes.polygon(shapes.normal(mech.validate(c)['outline'])) if not bad else None
            except (OSError, ValueError) as error:
                problems.append(f'CONSTRAINTS: {error}')
        route = _value(m, 'route', problems) or {}
        problems += _route(route, nets, copper, poly)
        bad, more = _grounds(design, route)
        unproven, notes = unproven + bad, notes + more
        problems += ampacity.problems(_value(m, 'currents', problems) or {}, design)
    wrong = _function(target) if target else None
    problems += [wrong] if wrong else []
    dru = _value(m, 'dru', problems, str, 'the text of a custom rules file') or ''
    problems += [f'DRU: the rule {name!r} makes a finding less than an error: a check may not be switched off'
                 for name in guard.rules_off(dru)]
    relaxed = guard.relaxed(design, board.fab, dru, _value(m, 'currents', []) or {}, model=bool(target) or not later)
    return {'ok': not problems, 'problems': problems, 'unproven': unproven, 'notes': notes, 'relaxed': relaxed, 'fab': board.fab['label'],
            'parts': len(design.parts), 'nets': len(nets), 'layers': setup.get('layers', 2)}

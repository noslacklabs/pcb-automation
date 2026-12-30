"""Pipeline: one command from a board script to a checked board, stopping at the first failed gate.

    pcba build examples/usb_led/board.py
    report = pipeline.run('examples/usb_led/board.py')

Stages, in order, each with its own gate (judged by KiCad, or by the CAD kernel for the last):

    check         the script against what the engine and the fab can do, in seconds (scope.py)
    schematic     intent -> Copper ops -> .kicad_sch; ERC, parity, parts (schematic.py)
    layout        mechanics, placement, hand-laid copper; DRC and schematic parity (layout.py)
    route         router(s), finish; DRC with parity, locked copper, planes (route.py); copper against current
    fab           gerbers, drill, BOM, CPL, board STEP in the enclosure frame (fab.py)
    interference  the board STEP inside the enclosure's CAD model (interference.py)

The report goes to `<project>/pipeline.json` (every stage's full report) and `<project>/report.md`
(one screen). `check` always runs. A later stage can be run on its own (`stages=['route']`): it starts from what the
earlier stages left in the project folder.

A board script is a Python file that defines (names in capitals may also be functions of the same
name in lower case, called without arguments):

    design()                  the Design (intent.py)                                   required
    FILES                     the project's own libraries, copied into the project     optional
    check_schematic(design, report)   an extra schematic gate: returns {'ok': ...}     optional
    CONSTRAINTS               the constraints file (a path next to the script) or dict  layout
    layout(board)             places the parts and lays the recipes (layout.py)        layout
    FAB                       the board house: a name of fabs.py or a JSON file         optional
    SETUP, DRU, FAB_REFS      Board.setup arguments, custom rules, refs kept off silk  optional
    ROUTE                     route.route arguments, plus 'attempts'                   optional
    CURRENTS                  amperes the finished copper has to carry (ampacity.py)   optional
    MODEL                     'file.py:function', the CAD model (interference.py)      optional
    OUTPUT                    folder under the scratch folder (default 'builds')       optional

Without MODEL the interference stage is reported as not checked, and the build does not fail on it.
"""

import contextlib
import json
import re
import sys
import time
import traceback
from pathlib import Path

from . import __version__, config, fabs, guard, worker

STAGES = ('check', 'schematic', 'layout', 'route', 'fab', 'interference')
REPORT, SUMMARY = 'pipeline.json', 'report.md'


class PipelineError(RuntimeError):
    pass


def load(script):
    """Import a board script as a module (scripts are files, not a package)."""
    path = Path(script).resolve()
    if not path.is_file():
        raise PipelineError(f'no board script at {path}')
    key = f'_pcba_board_{path.stem}_{abs(hash(str(path)))}'
    if key in sys.modules:
        return sys.modules[key]
    try:
        return worker.load_file(key, path)
    except Exception as error:
        lines = [f.lineno for f in traceback.extract_tb(error.__traceback__) if f.filename == str(path)]
        line = getattr(error, 'lineno', None) or (lines[-1] if lines else None)
        raise PipelineError(f'{path.name} does not load: {type(error).__name__}: {error}' + (f' (line {line})' if line else '')) from error


def _get(module, name, default=None):
    """`NAME` of the script, or the value of its function `name()`."""
    if hasattr(module, name.upper()):
        return getattr(module, name.upper())
    if callable(getattr(module, name.lower(), None)):
        return getattr(module, name.lower())()
    return default


def _layers(module):
    """The copper layers of the script's SETUP; 2 when it does not say so sensibly (the check stage says what is wrong)."""
    try:
        layers = _get(module, 'setup', {}).get('layers', 2)
        return layers if isinstance(layers, int) else 2
    except Exception:
        return 2


class Board:
    """A board script and where its build goes."""

    def __init__(self, script, out=None, fab=None):
        self.script = Path(script).resolve()
        self.m = load(self.script)
        if not callable(getattr(self.m, 'design', None)):
            raise PipelineError(f'{self.script.name} defines no design()')
        self._design = None
        self.fab = fabs.load(fab or _get(self.m, 'fab'), self.script.parent, _layers(self.m))
        self.parent = Path(out).resolve() if out else config.scratch_dir() / _get(self.m, 'output', 'builds')

    @property
    def design(self):
        if self._design is None:
            self._design = self.m.design()
        return self._design

    @property
    def name(self):
        return self.design.name

    @property
    def project(self):
        return self.parent / self.name

    @property
    def sch(self):
        return self.project / f'{self.name}.kicad_sch'

    @property
    def pcb(self):
        return self.project / f'{self.name}.kicad_pcb'

    def constraints(self):
        c = _get(self.m, 'constraints')
        if c is None:
            raise PipelineError(f'{self.script.name} defines no CONSTRAINTS (the layout stage needs them)')
        return c if isinstance(c, dict) else self.script.parent / c

    def libraries(self):
        """(symbol libraries, footprint libraries) the board can need: those of its parts, and every 'Library:Name' its files
        write down (holes, parts the layout script adds)."""
        try:
            parts = list(self.design.parts.values())
        except Exception:                   # the check stage says what is wrong
            parts = []
        symbols, footprints = {'power'}, set()
        for p in parts:
            symbols.add(p.lib_id.partition(':')[0])
            footprints.add(p.footprint.partition(':')[0])
        for file in [*self.script.parent.glob('*.py'), *self.script.parent.glob('*.json'), *([self.pcb] if parts and self.pcb.is_file() else [])]:
            footprints |= set(re.findall(r'''["']([\w.+-]+):[\w.+-]''', file.read_text(encoding='utf-8', errors='replace')))
        return symbols, footprints

    def outline_box(self):
        """Where the constraints put the board, for the fab and interference gates (mech.outline_box)."""
        from . import mech
        c = self.constraints()
        return mech.outline_box(c if isinstance(c, dict) else mech.load(c))

    def corners(self):
        """The outline's corners in the same frame (mech.outline_points)."""
        from . import mech
        c = self.constraints()
        return mech.outline_points(c if isinstance(c, dict) else mech.load(c))

    def grounds(self, ground):
        """ROUTE's `ground` as a list, one entry for each ground net, each `area` from the drill origin with Y up."""
        from . import mech, shapes
        c = self.constraints()
        c = mech.validate(c) if isinstance(c, dict) else mech.load(c)
        return [{**g, 'area': mech.up(c, shapes.polygon(shapes.normal(g['area'])))} if g.get('area') else g
                for g in ([ground] if isinstance(ground, dict) else ground or [])]

    def cutouts(self):
        """The points of every cut-out in the same frame (mech.cutout_points)."""
        from . import mech
        c = self.constraints()
        return mech.cutout_points(c if isinstance(c, dict) else mech.load(c))

    def target(self, name):
        """'file.py:function' with the file relative to the script's folder, or a function of the script."""
        value = _get(self.m, name)
        if value is None:
            return None
        where, _, func = value.rpartition(':')
        if not where:
            return f'{self.script}:{func}'
        return f'{(self.script.parent / where).resolve()}:{func}' if where.endswith('.py') else value


# ---------------------------------------------------------------------------------- stages
def _check(b, done, stages=STAGES, **_):
    from . import scope
    return scope.check(b, stages)


def _schematic(b, done, redraw=True, **_):
    from . import schematic
    formats = fabs.formats(b.fab)
    report = schematic.build(b.design, b.parent, redraw=redraw, files=[Path(f) for f in _get(b.m, 'files', [])],
                             part_field=formats['part_field'] if formats['assembles'] else None,
                             part_label=formats['part_label'])
    weaker = guard.problems(b.sch.with_suffix('.kicad_pro'))
    if weaker:
        report['problems'], report['ok'] = weaker, False
    extra = getattr(b.m, 'check_schematic', None)
    if extra:
        report['extra'] = extra(b.design, report)
        report['ok'] = report['ok'] and report['extra']['ok']
    return report


def _layout(b, done, **_):
    from . import layout
    if not getattr(b.m, 'layout', None):
        raise PipelineError(f'{b.script.name} defines no layout(board)')
    return layout.build(b.sch, b.constraints(), script=f'{b.script}:layout', setup=_get(b.m, 'setup'),
                        dru=_get(b.m, 'dru'), fab_refs=_get(b.m, 'fab_refs', ()), fab=b.fab,
                        log=b.project / 'layout.log')


def _route(b, done, engine=None, **_):
    from . import route
    opts = dict(_get(b.m, 'route', {}) or {})
    opts['ground'] = b.grounds(opts.get('ground'))
    attempts = max(1, int(opts.pop('attempts', 1)))
    if engine:
        opts['engine'] = engine.split('+') if isinstance(engine, str) else engine
    tries = []
    for n in range(attempts):
        report = route.route(b.pcb, restart=True, **opts)
        tries.append({k: report.get(k) for k in ('engine', 'ok', 'seconds', 'error')}
                     | {'open': (report.get('drc') or {}).get('unrouted'), 'errors': (report.get('drc') or {}).get('errors')})
        # another attempt only helps when the router left connections open; anything else is not luck
        drc = report.get('drc') or {}
        if report['ok'] or report.get('error') or drc.get('errors') or drc.get('parity') \
                or not (report.get('locked_copper') or {}).get('survived', True):
            break
    report['attempts'] = tries
    weaker = guard.problems(b.pcb.with_suffix('.kicad_pro'), fabs.setup(_get(b.m, 'setup'), b.fab)['rules'],
                            fabs.custom_rules(b.fab, _get(b.m, 'dru')))       # the files may have been edited since the layout stage
    if weaker:
        report['problems'], report['ok'] = [*report.get('problems', []), *weaker], False
    currents = _get(b.m, 'currents')
    if currents and report['ok']:
        report['currents'] = worker.call('pcb_automation.ampacity:measure', pcb=str(b.pcb), currents=currents,
                                         log=report.get('log'), timeout=900)
        report['ok'] = report['currents']['ok']
    report['board_sha256'] = guard.fingerprint(b.pcb)
    return report


def _fab(b, done, **_):
    from . import fab
    judged = (done.get('route') or {}).get('board_sha256')
    if judged and judged != guard.fingerprint(b.pcb):
        raise PipelineError(f'{b.pcb.name} is not the board the route stage judged: it was changed afterwards. Put the change into '
                            f'{b.script.name} and build from the layout stage')
    return fab.export(b.pcb, consigned=b.design.consigned, outline=b.outline_box(), corners=b.corners(), cutouts=b.cutouts(), house=b.fab)


def _interference(b, done, **_):
    from . import interference
    model = b.target('model')
    if not model:
        return {'ok': True, 'checked': False, 'reason': f'{b.script.name} has no MODEL: nothing to check against'}
    f = done.get('fab')
    if not f or not f.get('files', {}).get('step'):
        raise PipelineError('the interference stage needs the fab stage (board STEP and placement files)')
    report = interference.check(f['files']['step'], f['files']['pos'], model, assembled=f.get('assembled'),
                                outline_box=b.outline_box(), no_model=f.get('no_model', []),
                                log=b.project / 'interference.log')
    report['checked'] = True
    return report


_RUN = {'check': _check, 'schematic': _schematic, 'layout': _layout, 'route': _route, 'fab': _fab, 'interference': _interference}


# ---------------------------------------------------------------------------------- the run
def _libraries(b):
    """KiCad with the board's libraries only (kicad.only_libraries); as it is where there is no KiCad: `check` still runs."""
    from . import kicad
    try:
        config.kicad_share()
        return kicad.only_libraries(*b.libraries(), folder=config.scratch_dir() / 'kicad-config')
    except config.ConfigError:
        return contextlib.nullcontext()


def _versions():
    from . import copper, freerouting, kicad
    out = {'pcb-automation': __version__}
    try:
        out['kicad'] = kicad.version()
    except Exception as error:          # the report says what was missing; the stage that needs it fails
        out['kicad'] = f'missing: {error}'
    out['copper'] = copper.installed_version()
    try:
        out['freerouting'] = str(freerouting.settings()[1].name)
    except config.ConfigError:
        out['freerouting'] = None
    return out


def run(script, out=None, stages=None, engine=None, redraw=True, write=True, fab=None):
    """Run the stages of a board script in order and stop at the first failed gate. Returns the report.

    `stages`: a list of stage names, default all of them. A stage that is not the first one starts
    from the project folder the earlier stages left. `engine` overrides ROUTE's engine
    ('copper', 'freerouting', 'freerouting+copper'); `fab` the script's FAB.
    """
    b = Board(script, out, fab)
    stages = list(stages or STAGES)
    unknown = [s for s in stages if s not in STAGES]
    if unknown:
        raise PipelineError(f'unknown stage {", ".join(unknown)}; stages: {", ".join(STAGES)}')
    stages = [s for s in STAGES if s in stages or s == 'check']
    write = write and len(stages) > 1    # the check alone builds nothing: the report of the last build stays
    earlier = {}
    first = STAGES.index(stages[1]) if len(stages) > 1 else 0
    if first > 1 and (b.project / REPORT).is_file():     # only what comes before: the rest is redone
        before = STAGES[1:first]
        last = json.loads((b.project / REPORT).read_text(encoding='utf-8'))
        if last.get('fab', b.fab['name']) != b.fab['name']:
            raise PipelineError(f"the earlier stages were built for {last['fab']}, not for {b.fab['name']}: "
                                'start again from the first stage')
        earlier = {k: v for k, v in last.get('stages', {}).items() if k in before}
    report = {'board': b.name, 'script': str(b.script), 'project': str(b.project),
              'fab': b.fab['name'], 'fab_label': b.fab['label'], 'fab_checked': b.fab.get('checked'), 'started': time.strftime('%Y-%m-%d %H:%M'),
              'versions': _versions(), 'stages': dict(earlier), 'ran': [], 'stopped_at': None}
    t0 = time.time()
    with _libraries(b):
        for stage in stages:
            t1 = time.time()
            try:
                result = _RUN[stage](b, report['stages'], engine=engine, redraw=redraw, stages=stages)
            except Exception as error:      # a stage that cannot run is a failed gate, with the reason
                result = {'ok': False, 'error': f'{type(error).__name__}: {error}'}
            result['stage_seconds'] = round(time.time() - t1, 1)
            report['stages'][stage] = result
            report['ran'].append(stage)
            if write and b.project.is_dir():
                _write(b, report)
            if not result['ok']:
                report['stopped_at'] = stage
                break
    report['seconds'] = round(time.time() - t0, 1)
    report['ok'] = report['stopped_at'] is None and all(report['stages'][s]['ok'] for s in STAGES if s in report['stages'])
    if write and b.project.is_dir():
        _write(b, report)
    return report


def _write(b, report):
    (b.project / REPORT).write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
    (b.project / SUMMARY).write_text(summary(report), encoding='utf-8')


# ---------------------------------------------------------------------------------- the short report
def _line(stage, r):
    """One line of numbers per stage."""
    if 'error' in r and len(r) <= 3:
        return r['error']
    if stage == 'check':
        return (f"{r.get('parts')} parts, {r.get('nets')} nets, {r.get('layers')} layers, for {r.get('fab')}; "
                f"{len(r.get('unproven', []))} unproven features") if r.get('parts') else ''
    if stage == 'schematic':
        erc, par, nums = r.get('erc', {}), r.get('parity', {}), r.get('part_numbers', {})
        text = (f"{r.get('parts')} parts, {r.get('nets')} nets; ERC {erc.get('errors')} errors, {erc.get('warnings')} warnings; "
                f"parity {par.get('differences')} differences; "
                + (f"{nums.get('field')} {len(nums.get('verified', []))} verified, {len(nums.get('unknown', []))} not in the table, "
                   f"{len(nums.get('missing', []))} missing, {len(nums.get('mismatches', []))} mismatches"
                   if nums.get('field') else 'bare board, no part numbers'))
        if r.get('ratings', {}).get('checked'):
            text += f"; {r['ratings']['checked']} ratings checked"
        if r.get('tidy'):
            kept = sum(t['netlist_identical'] for t in r['tidy'])
            text += f"; redraw {kept}/{len(r['tidy'])} sheets with the netlist unchanged"
        if 'extra' in r:
            text += f"; extra check {'passed' if r['extra']['ok'] else 'FAILED'}"
        return text
    if stage == 'layout':
        d = r.get('drc', {})
        return (f"{r.get('footprints')} footprints, {len(r.get('unplaced', []))} unplaced, {len(r.get('problems', []))} problems; "
                f"DRC {d.get('errors')} errors, {d.get('parity')} parity differences, {d.get('unrouted')} connections open")
    if stage == 'route':
        d, s, lc = r.get('drc', {}), r.get('stats', {}), r.get('locked_copper', {})
        text = (f"{r.get('engine')}: DRC {d.get('errors')} errors, {d.get('unrouted')} open, {d.get('parity')} parity "
                f"differences, {d.get('warnings')} warnings; {s.get('track_mm')} mm of track, {s.get('vias')} vias; locked copper "
                f"{lc.get('before')} -> {lc.get('after')}; {(r.get('tracks_on_plane_layers') or {}).get('segments')} tracks on planes")
        if len(r.get('attempts', [])) > 1:
            text += f"; {len(r['attempts'])} attempts"
        if r.get('currents'):
            paths = r['currents']['paths']
            text += f"; {sum(p['ok'] for p in paths)}/{len(paths)} current paths wide enough"
        return text + (f"; {r['error']}" if r.get('error') else '')
    if stage == 'fab':
        return (f"{r.get('gerber_files')} gerber and drill files, {r.get('bom_lines')} BOM lines, {r.get('placed')} placed parts, "
                f"{len(r.get('without_number', []))} without a part number (consigned), {len(r.get('no_model', []))} without a 3D model")
    if stage == 'interference':
        if not r.get('checked'):
            return 'not checked: ' + r.get('reason', '')
        return (f"{r.get('items')} solids, {len(r.get('overlaps', []))} overlaps, {len(r.get('without_body', []))} parts "
                f"without a body, {len(r.get('stand_ins', []))} stand-ins")
    return ''


def _problems(stage, r):
    if r.get('error'):
        return [r['error'].splitlines()[0]]
    found = list(r.get('problems', []))
    if stage == 'schematic':
        if r.get('erc', {}).get('errors'):
            found.append(f"ERC: {r['erc']['by_type']}")
        found += [f"parity: {line}" for line in (r.get('parity', {}).get('lines') or [])[:10]]
        nums = r.get('part_numbers', {})
        if nums.get('missing'):
            hints = nums.get('hints', {})
            found.append(f"no {nums.get('label')}: " + ', '.join(ref + (f' ({hints[ref]})' if ref in hints else '')
                                                                for ref in nums['missing']))
        found += [f"{m['ref']}: {'; '.join(m['problems'])}" for m in nums.get('mismatches', [])]
        found += r.get('ratings', {}).get('problems', [])
        found += [f"redraw of {t['sheet']} changed the netlist (undone)" for t in r.get('tidy', []) if not t['netlist_identical']]
    if stage in ('layout', 'route'):            # open connections are expected before routing
        found += [f'DRC {line}' for line in (r.get('drc') or {}).get('lines', [])
                  if stage == 'route' or not line.startswith('unrouted')]
    if stage == 'route':
        if r.get('finish', {}).get('left_open'):
            found.append('left open: ' + ', '.join(map(str, r['finish']['left_open'][:10])))
        planes = r.get('tracks_on_plane_layers') or {}
        if planes.get('segments'):
            found.append(f"{planes['segments']} tracks on the plane layers {', '.join(planes['layers'])}, of {planes['nets']} nets: "
                         + ', '.join(sorted(planes['by_net'])[:10]))
        if not r.get('locked_copper', {}).get('survived', True):
            found.append(f"locked copper changed: {r['locked_copper']['missing']} items missing")
        found += [f"{p['net']} from {p['from']} to {p['to']}: the copper carries {p['carries']:g} A at "
                  f"{r['currents']['rise']:g} degrees more, {p['amps']:g} A are declared (outer copper {p['needs']:g} mm wide, or vias)"
                  for p in (r.get('currents') or {}).get('paths', []) if not p['ok']]
    return found


def _to_verify(stages):
    """By name, what the numbers of the report could not verify: a person has to."""
    nums, solid = (stages.get('schematic') or {}).get('part_numbers', {}), stages.get('interference') or {}
    route, lines = stages.get('route') or {}, []
    lines += [f'- KiCad warns of {w}.' for w in (route.get('drc') or {}).get('warning_lines', [])]
    if (route.get('finish') or {}).get('vias_in_pads'):
        lines.append('- A via had to go into a solder pad: ' + ', '.join(route['finish']['vias_in_pads'])
                     + '. Solder can run down its hole: ask the fab to fill it, or make room beside the pad.')
    if nums.get('unknown'):
        lines.append(f"- {nums.get('label', 'Part number')} not verified (not in the offline table): " + ', '.join(nums['unknown'][:30])
                     + (f" and {len(nums['unknown']) - 30} more" if len(nums['unknown']) > 30 else '') + '.')
    unrated = (stages.get('schematic') or {}).get('ratings', {}).get('unrated')
    if unrated:
        lines.append('- Rating not known, neither from the offline table nor from the script: ' + ', '.join(unrated[:30]) + '.')
    if solid.get('stand_ins'):
        lines.append("- 3D body by the board's own stand-in, not the maker's: " + ', '.join(solid['stand_ins'][:30]) + '.')
    return ['', *lines] if lines else []


def _before_ordering(f):
    """What the person who orders the board should know, from the fab stage's report."""
    lines = list(f.get('extra_cost', []))
    if f.get('without_number') and f.get('files', {}).get('bom'):
        mpn = f.get('mpn_of', {})
        lines.append(f"No {f.get('part_label', 'part number')}: "
                     + ', '.join(f"{r} ({mpn.get(r) or 'no MPN either'})" for r in f['without_number'][:30])
                     + f". Pick each of them on {f['fab']}'s page when ordering, or send the parts.")
    if f.get('not_in_placement'):
        lines.append(f"In the BOM and not in the placement file, as {f['fab']} asks for through-hole parts: "
                     + ', '.join(f['not_in_placement'][:20]) + '.')
    if f.get('corrected'):
        lines.append(', '.join(sorted(f['corrected'])[:30]) + (f" and {len(f['corrected']) - 30} more" if len(f['corrected']) > 30 else '')
                     + f" are turned or moved in the placement file by {f['fab']}'s correction table.")
    if f.get('off_centre'):
        lines.append("Placed by KiCad's anchor, which is not the middle of the pads; look at these in the fab's preview: "
                     + ', '.join(f['off_centre'][:20]))
    return lines + list(f.get('notes', []))


def relaxed(stages):
    """What the board's script left out of the checks or vouched for itself, one line each: allowed, and not to be missed."""
    lines = list((stages.get('check') or {}).get('relaxed', []))
    pairs = (stages.get('interference') or {}).get('allowed')
    if pairs:
        lines.append('Overlaps the enclosure model allows: ' + '; '.join(f'{a} with {b}' for a, b in pairs) + '.')
    return lines


def verdict(report):
    """The report's heading. PASS is for a board that went through every stage; a run that has not ended says so."""
    if 'ok' not in report:
        return 'NOT FINISHED'
    if not report['ok']:
        return 'FAIL'
    missing = [s for s in STAGES if s not in report['stages']]
    return f"PASS so far, not finished ({', '.join(missing)} not run)" if missing else 'PASS'


def digest(report):
    """The report as data an agent can act on: report.md's content, without the raw numbers of pipeline.json."""
    stages, f = report['stages'], report['stages'].get('fab') or {}
    out = {'board': report['board'], 'ok': bool(report.get('ok')), 'verdict': verdict(report), 'stopped_at': report.get('stopped_at'),
           'project': report['project'], 'report': str(Path(report['project']) / SUMMARY), 'fab': report.get('fab'),
           'minutes': round(report.get('seconds', 0) / 60, 1), 'versions': report['versions'], 'stages': []}
    for stage in STAGES:
        r = stages.get(stage)
        gate = 'not run' if r is None else 'fail' if not r['ok'] else 'not checked' if not r.get('checked', True) else 'pass'
        out['stages'].append({'stage': stage, 'gate': gate, 'result': _line(stage, r) if r else '',
                              'problems': _problems(stage, r) if r and not r['ok'] else []})
    check = stages.get('check') or {}
    return {**out, 'unproven': check.get('unproven', []), 'notes': check.get('notes', []), 'left_out_of_the_checks': relaxed(stages),
            'to_verify_by_a_person': [line.removeprefix('- ') for line in _to_verify(stages) if line], 'before_ordering': _before_ordering(f) if f.get('files') else [],
            'files': {k: v for k, v in f.get('files', {}).items() if v}}


def summary(report):
    """The report as one screen of Markdown."""
    v = report['versions']
    lines = [f"# {report['board']}: {verdict(report)}", '',
             f"{report['started']}, {report.get('seconds', 0) / 60:.1f} min. pcb-automation {v.get('pcb-automation')}, "
             f"KiCad {v.get('kicad')}, Copper {v.get('copper')}, Freerouting {v.get('freerouting') or 'not configured'}."
             + (f" For {report['fab_label']}." if report.get('fab_label') else ''), '',
             '| Stage | Gate | Minutes | Result |', '|---|---|---|---|']
    for stage in STAGES:
        r = report['stages'].get(stage)
        if r is None:
            lines.append(f'| {stage} | not run | | |')
            continue
        gate = 'pass' if r['ok'] else '**FAIL**'
        if stage == 'interference' and r['ok'] and not r.get('checked', True):
            gate = 'not checked'
        ran = '' if stage in report['ran'] else ' (earlier run)'
        lines.append(f"| {stage}{ran} | {gate} | {r.get('stage_seconds', 0) / 60:.1f} | {_line(stage, r)} |")
    if report.get('stopped_at'):
        stage = report['stopped_at']
        lines += ['', f'Stopped at **{stage}**:', '']
        lines += [f'- {p}' for p in _problems(stage, report['stages'][stage])] or ['- (see pipeline.json)']
    c = report['stages'].get('check') or {}
    if c.get('unproven') or c.get('notes'):
        lines += ['', *[f'- Unproven: {u} (docs/supported-boards.md).' for u in c.get('unproven', [])],
                  *[f'- Note: {n}.' for n in c.get('notes', [])]]
    lines += _to_verify(report['stages'])
    left_out = relaxed(report['stages'])
    if left_out:
        lines += ['', "Left out of the checks by the board's script, or on its word alone:", '', *[f'- {line}' for line in left_out]]
    f = report['stages'].get('fab')
    if f and f.get('files'):
        root = Path(report['project'])
        lines += ['', 'Fab pack: ' + ', '.join(f'`{Path(p).relative_to(root).as_posix()}`'
                                                for p in f['files'].values() if p)]
        lines += [''] + [f'- {line}' for line in _before_ordering(f)] if _before_ordering(f) else []
    return '\n'.join(lines) + '\n'

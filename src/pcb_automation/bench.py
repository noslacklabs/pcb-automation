"""Bench: every routing engine on the same unrouted board, finished and judged the same way.

    pcba bench examples/usb_led/board.py boards/ic_tester/board.py --engines copper,freerouting,freerouting+copper

For each board the pipeline's schematic and layout stages run first (or, with `reuse_layout`, the
unrouted board an earlier build left is taken as it is). Each engine then routes its own copy of
that project, from the same unrouted board, with the board's ROUTE options (ground pours, hand-laid
nets, passes, budget, time limit) and only the engine changed. Every run gets the same finish and
the same judge (route.py), so a row differs from another only by its engine.

'freerouting+copper' run after 'freerouting' imports that run's Freerouting session instead of
routing again: the same Freerouting result, then Copper's router on what Freerouting left open.
The two rows then show what Copper's router adds. ('freerouting' runs first when both are asked.)

Per run: wall time of the router(s) and of the finish; connections the router(s) left open (before
the finish); and after the finish KiCad's DRC errors, open connections and parity differences,
vias, track length, locked copper before and after, and track segments on plane layers.
Times depend on the machine and on what else runs; Copper's router works to a time budget and
Freerouting's result varies from run to run.
"""

import json
import shutil
import time
from pathlib import Path

from . import config, pipeline, route

ENGINES = ('copper', 'freerouting', 'freerouting+copper')
REPORT, SUMMARY = 'bench.json', 'bench.md'


def _order(engines):
    engines = list(dict.fromkeys(engines))
    if 'freerouting' in engines and 'freerouting+copper' in engines:      # the session is reused
        engines.remove('freerouting')
        engines.insert(engines.index('freerouting+copper'), 'freerouting')
    return engines


def row(engine, r):
    """The bench's numbers from one route report."""
    drc, s, lc = r.get('drc') or {}, r.get('stats') or {}, r.get('locked_copper') or {}
    routers = [x for x in r.get('router', []) if not x.get('skipped')]
    router_s = sum(x.get('wall_seconds', 0) for x in routers)
    return {'engine': engine, 'ok': bool(r.get('ok')), 'error': (r.get('error') or '').splitlines()[0] if r.get('error') else None,
            'router_min': round(router_s / 60, 1), 'finish_min': round(max(0.0, r.get('seconds', 0) - router_s) / 60, 1),
            'open_after_router': routers[-1].get('open_after') if routers else None,
            'reused_session': any(x.get('reused') for x in routers),
            'drc_errors': drc.get('errors'), 'open': drc.get('unrouted'), 'parity': drc.get('parity'),
            'warnings': drc.get('warnings'), 'vias': s.get('vias'), 'track_m': round(s.get('track_mm', 0) / 1000, 2),
            'locked_before': lc.get('before'), 'locked_after': lc.get('after'), 'locked_survived': lc.get('survived'),
            'plane_tracks': (r.get('tracks_on_plane_layers') or {}).get('segments')}


def run_board(script, engines=ENGINES, out=None, reuse_layout=False, build_parent=None):
    """Bench one board script. Returns {'board', 'rows', 'runs'} and writes nothing outside `out`."""
    b = pipeline.Board(script, build_parent)
    out = Path(out or config.scratch_dir() / 'bench') / b.name
    t0 = time.time()
    unrouted = b.project / 'routing' / f'{b.name}.unrouted.kicad_pcb'
    if not (reuse_layout and unrouted.is_file()):
        built = pipeline.run(script, out=build_parent, stages=['schematic', 'layout'])
        if not built['ok']:
            return {'board': b.name, 'error': f"the build stopped at {built['stopped_at']}", 'rows': [], 'build': built}
    opts = dict(pipeline._get(b.m, 'route', {}) or {})
    opts.pop('attempts', None)
    rows, runs, sessions = [], {}, None
    for engine in _order(engines):
        dest = out / engine.replace('+', '-') / b.name
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(b.project, dest, ignore=shutil.ignore_patterns('fab', 'pass-*', '*.log', 'pipeline.json',
                                                                       'report.md', '*.ses', '*.dsn'))
        reuse = engine == 'freerouting+copper' and sessions is not None
        if reuse:
            for f in sessions.glob(f'{b.name}.*'):
                if f.suffix in ('.ses', '.dsn'):
                    shutil.copyfile(f, dest / 'routing' / f.name)
        r = route.route(dest / f'{b.name}.kicad_pcb', **{**opts, 'engine': engine.split('+')}, restart=True, reuse=reuse)
        if engine == 'freerouting' and r.get('ok') is not None and not r.get('error'):
            sessions = dest / 'routing'
        runs[engine] = r
        rows.append(row(engine, r))
    return {'board': b.name, 'parts': len(b.design.parts), 'rows': rows, 'runs': runs,
            'minutes': round((time.time() - t0) / 60, 1)}


def run(scripts, engines=ENGINES, out=None, reuse_layout=False):
    """Bench every board script; writes bench.json and bench.md into `out` (default <scratch>/bench)."""
    unknown = [e for e in engines if e not in ENGINES]
    if unknown:
        raise ValueError(f'unknown engine {", ".join(unknown)}; the bench knows {", ".join(ENGINES)}')
    out = Path(out or config.scratch_dir() / 'bench')
    out.mkdir(parents=True, exist_ok=True)
    report = {'started': time.strftime('%Y-%m-%d %H:%M'), 'versions': pipeline._versions(), 'boards': []}
    for script in scripts:
        report['boards'].append(run_board(script, engines, out, reuse_layout))
        (out / REPORT).write_text(json.dumps(report, indent=1, default=str), encoding='utf-8')
        (out / SUMMARY).write_text(summary(report), encoding='utf-8')
    return report


def summary(report):
    """The bench as Markdown tables, one per board. No machine paths."""
    v = report['versions']
    lines = ['# Routing bench', '', f"{report['started']}. pcb-automation {v.get('pcb-automation')}, KiCad {v.get('kicad')}, "
             f"Copper {v.get('copper')}, Freerouting {v.get('freerouting') or 'not configured'}.", '']
    head = ('| Engine | Gate | Router min | Finish min | Open after router | DRC errors | Open | Parity | Vias | Track m '
            '| Locked copper | Tracks on planes |')
    for board in report['boards']:
        lines += [f"## {board['board']}" + (f" ({board['parts']} parts)" if board.get('parts') else ''), '']
        if board.get('error'):
            lines += [f"Not benched: {board['error']}.", '']
            continue
        lines += [head, '|' + '---|' * 12]
        for r in board['rows']:
            gate = 'pass' if r['ok'] else ('**error**' if r['error'] else '**fail**')
            locked = f"{r['locked_before']} -> {r['locked_after']}" if r['locked_before'] is not None else ''
            engine = r['engine'] + (' (same session)' if r['reused_session'] else '')
            lines.append(f"| {engine} | {gate} | {r['router_min']} | {r['finish_min']} | {r['open_after_router']} "
                         f"| {r['drc_errors']} | {r['open']} | {r['parity']} | {r['vias']} | {r['track_m']} | {locked} "
                         f"| {r['plane_tracks']} |")
        errors = [r for r in board['rows'] if r['error']]
        lines += [''] + [f"- {r['engine']}: {r['error']}" for r in errors] + ([''] if errors else [])
    lines += ['"Open after router" counts what the router(s) left before the finish (ground pads are left to the '
              'pours); the columns after it are KiCad\'s DRC with schematic parity on the finished board.', '']
    return '\n'.join(lines)

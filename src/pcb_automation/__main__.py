"""`pcba`: from a board script to a checked board.

`doctor` shows what this machine has and what is missing; `new` starts a board from a template that passes; `constraints` writes
what the enclosure fixes on it; `check` reads a board script in seconds; `build` runs it through every stage and stops at the first failed gate; `find`, `part` and `parts`
look up symbols, footprints, pins and the fab's parts; `render` takes pictures of a board; `guide` is the way from a request to
a finished board; `parity` and `drc` are KiCad's verdict on a schematic and a board; `bench` compares the routers; `mcp`
serves the same commands to an agent that has no shell.

Exit codes: 0 passed, 1 a check failed, 2 it could not run. With `--json` the answer is one JSON object on stdout.
"""

import argparse
import contextlib
import json
import os
import sys
from pathlib import Path

from . import __version__, config, copper, fabs, kicad, parity, pipeline, start

REPO = Path(__file__).resolve().parents[2]
GUIDES = {'design': Path(__file__).resolve().parent / 'guide' / 'design.md',
          'reference': Path(__file__).resolve().parent / 'guide' / 'reference.md',
          'supported': REPO / 'docs' / 'supported-boards.md'}


@contextlib.contextmanager
def _quiet_stdout():
    """What a stage or a tool it starts prints goes to stderr: stdout is for the answer."""
    sys.stdout.flush()
    try:
        keep = os.dup(1)
        os.dup2(2, 1)
    except OSError:                     # no real stdout (a test runner): the Python level is enough
        keep = None
    try:
        with contextlib.redirect_stdout(sys.stderr):
            yield
    finally:
        if keep is not None:
            os.dup2(keep, 1)
            os.close(keep)


def _json(data):
    print(json.dumps(data, indent=1, default=str))


def doctor(as_json=False):
    """Exit code 0 when every stage of a build can run here."""
    from . import doctor as doctor_
    report = doctor_.report()
    if as_json:
        _json(report)
    else:
        print('\n'.join(doctor_.lines(report)))
    return 0 if report['ok'] else 1


def new(name, folder, plain, title, as_json=False):
    files = start.create(name, folder, plain, title)
    script = Path(folder) / name / 'board.py'
    if as_json:
        _json({'ok': True, 'script': str(script), 'files': files})
        return 0
    print('\n'.join(files))
    print(f'\nIt builds as it is:   pcba build {script}\nThen change it part by part; `pcba guide` shows how.')
    return 0


def build(script, stages=None, engine=None, out=None, redraw=True, fab=None, as_json=False):
    """Exit code 0 when every stage passed its gate."""
    if as_json:
        with _quiet_stdout():
            report = pipeline.run(script, out=out, stages=stages, engine=engine, redraw=redraw, fab=fab)
        _json(pipeline.digest(report))
        return 0 if report['ok'] else 1
    report = pipeline.run(script, out=out, stages=stages, engine=engine, redraw=redraw, fab=fab)
    print(pipeline.summary(report))
    print(f"report: {Path(report['project']) / pipeline.SUMMARY}")
    return 0 if report['ok'] else 1


def constraints(script, as_json=False):
    """Write the constraints file of a board from its enclosure script."""
    from . import scope
    file = scope.write_constraints(pipeline.Board(script))
    if as_json:
        _json({'ok': True, 'file': str(file)})
    else:
        print(file)
    return 0


def check(script, fab=None, as_json=False):
    """Exit code 0 when nothing stands in the way of a build."""
    from . import scope
    if as_json:
        with _quiet_stdout():
            report = scope.check(pipeline.Board(script, fab=fab), pipeline.STAGES)
        _json(report)
        return 0 if report['ok'] else 1
    report = scope.check(pipeline.Board(script, fab=fab), pipeline.STAGES)
    print(f"{Path(script).name}: " + ('ok' if report['ok'] else f"{len(report['problems'])} problems"))
    for kind, items in (('', report['problems']), ('unproven: ', report['unproven']), ('note: ', report['notes']),
                        ('left out of the checks: ', report['relaxed'])):
        for item in items:
            print(f'- {kind}{item}')
    return 0 if report['ok'] else 1


def part(lib_id, footprint=None, as_json=False):
    from . import library
    try:
        if as_json:
            _json({'ok': True, **library.facts(lib_id, footprint)})
        else:
            print('\n'.join(library.describe(lib_id, footprint)))
    except (library.LibraryError, kicad.KiCadError) as error:
        if as_json:
            _json({'ok': False, 'error': str(error)})
        else:
            print(error)
        return 1
    return 0


def find(text, limit=12, as_json=False):
    from . import library
    try:
        found = library.find(text, limit)
    except library.LibraryError as error:
        found = {'symbols': [], 'footprints': [], 'error': str(error)}
    any_ = bool(found['symbols'] or found['footprints'])
    if as_json:
        _json({'ok': any_, **found})
        return 0 if any_ else 1
    for kind in ('symbols', 'footprints'):
        rows = found[kind]
        if rows:
            print(f"{kind} ({len(rows)} of {found[kind + '_found']}):")
            print('\n'.join(f"  {r['id']:<58} {r['description'][:90]}" + (f"  [{r['footprint']}]" if r.get('footprint') else '') for r in rows))
    if not any_:
        print(found.get('error') or f"KiCad's libraries have nothing with all of these words: {text}. Use fewer or shorter ones.")
    return 0 if any_ else 1


def parts_table(spec, as_json=False):
    from . import library
    found = library.search(spec)
    if as_json:
        _json({'ok': bool(found), 'parts': found, 'table': "JLCPCB's, offline: Basic and some other parts"})
        return 0 if found else 1
    if not found and library.is_number(spec):
        print(f'the bundled JLCPCB table has no part {spec.strip()} (offline; it holds Basic and some other parts)')
        return 1
    if not found:
        print(f'nothing in the bundled JLCPCB table matches {spec!r} (offline; it holds Basic and some other parts)')
        return 1
    for r in found:
        print(f"{r['lcsc']:<10} {r['class']:<9} {r['package']:<12} {r['mpn']:<24} {r['description']}")
    return 0


def guide(topic='design'):
    if not GUIDES[topic].is_file():
        print(f'{topic}: not in this installation, see docs/ in the repository')
        return 2
    print(GUIDES[topic].read_text(encoding='utf-8'), end='')
    return 0


def bench(scripts, engines, out=None, reuse_layout=False):
    from . import bench as bench_
    report = bench_.run(scripts, engines, out, reuse_layout)
    print(bench_.summary(report))
    return 0 if all(b.get('rows') for b in report['boards']) else 1


def check_drc(board, with_parity=True, as_json=False):
    """Exit code 0 when KiCad's DRC finds no error, no open connection and no difference from the schematic."""
    pcb = _there(board)
    report = kicad.drc_report(pcb, parity=with_parity)
    result = kicad.parse_drc(report)
    lines, warnings = kicad.describe_drc(report), kicad.describe_warnings(report)
    if as_json:
        _json({**result, 'lines': lines, 'warning_lines': warnings})
        return 0 if result['ok'] else 1
    print(f"{pcb.name}: {result['errors']} errors, {result['unrouted']} open connections, "
          + (f"{result['parity']} differences from the schematic, " if with_parity else '') + f"{result['warnings']} warnings")
    for line in lines + [f'warning {w}' for w in warnings]:
        print('  ' + line)
    return 0 if result['ok'] else 1


def render(board, out=None, as_json=False):
    files = [str(f) for f in kicad.render(_there(board), out)]
    if as_json:
        _json({'ok': True, 'files': files})
    else:
        print('\n'.join(files))
    return 0


def check_parity(schematic, expected=None, mutation=False, as_json=False):
    """Exit code 0 when KiCad's netlist is the declared one (and, with `mutation`, a corrupted copy is caught)."""
    sch = _there(schematic)
    expected = _there(Path(expected) if expected else sch.parent / 'expected_nets.json')
    result = parity.check(sch, expected)
    say = (lambda *_: None) if as_json else print
    say(f'{sch.name} against {expected.name}: ' + '\n'.join(parity.describe(result)))
    ok = result['differences'] == 0
    if mutation:
        try:
            test = result['mutation'] = parity.mutation_test(sch, expected)
        except ValueError as error:
            test = result['mutation'] = {'caught': False, 'error': str(error)}
            say(f'mutation test: {error}')
        else:
            say(f"mutation test: label {test['label']} renamed in a copy of {test['file']}: "
                + (f"caught, {test['differences']} nets differ" if test['caught'] else 'NOT caught, the check is vacuous here'))
        ok = ok and test['caught']
    if as_json:
        _json({'ok': ok, **result})
    return 0 if ok else 1


def _there(path):
    if not Path(path).is_file():
        raise FileNotFoundError(f'{path} does not exist')
    return Path(path)


def _parser():
    parser = argparse.ArgumentParser(prog='pcba', description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--version', action='version', version=f'pcb-automation {__version__}')
    commands = parser.add_subparsers(dest='command', required=True, metavar='command')

    def command(name, about, answers=True):
        p = commands.add_parser(name, help=about, description=about[0].upper() + about[1:] + '.')
        if answers:
            p.add_argument('--json', action='store_true', dest='as_json', help='answer with one JSON object on stdout')
        return p

    command('doctor', 'show what this machine has, what a build still needs, and how to get it')
    p = command('new', 'start a board from a template that passes every gate')
    p.add_argument('name', help='lower-case letters, digits and underscores: the folder and the KiCad project')
    p.add_argument('--plain', action='store_true', help='a board without an enclosure (one file)')
    p.add_argument('--title', help='what the board is, in a few words')
    p.add_argument('--in', dest='folder', default='boards', help='the folder that gets it (default: boards)')
    p = command('build', 'run a board script through the pipeline, stopping at the first failed gate')
    p.add_argument('script', help="the board's Python script (examples/usb_led/board.py)")
    p.add_argument('--stage', action='append', choices=pipeline.STAGES,
                   help='run only this stage (repeatable); it starts from what the earlier stages left')
    p.add_argument('--engine', help="routing engine(s): copper, freerouting, freerouting+copper (default: the board's ROUTE)")
    p.add_argument('--out', help='parent folder of the project (default: the scratch folder)')
    p.add_argument('--no-redraw', action='store_true', help="skip Copper's schematic redraw")
    p.add_argument('--fab', help=f"the board house: {', '.join(fabs.names())} or a JSON file next to the script (default: the board's FAB)")
    p = command('check', 'what the engine and the fab make of a board script, in seconds, without building it')
    p.add_argument('script', help="the board's Python script")
    p.add_argument('--fab', help="the board house (default: the board's FAB)")
    p = command('constraints', "write a board's constraints.json from its enclosure.py, after a number there changed")
    p.add_argument('script', help="the board's Python script")
    p = command('find', "search KiCad's own symbols and footprints by words")
    p.add_argument('words', nargs='+', help='all of them have to match: usb_c receptacle 16p')
    p.add_argument('--limit', type=int, default=12, help='how many of each kind to show (default: 12)')
    p = command('part', "a symbol's pin numbers and names from KiCad's library, against a footprint")
    p.add_argument('lib_id', help='Library:Symbol, e.g. Regulator_Linear:AP2112K-3.3')
    p.add_argument('--footprint', help='Library:Footprint whose pads the pins must have')
    p = command('parts', 'search the bundled JLCPCB table (offline) for a part')
    p.add_argument('spec', help='"10k 0603", "100nF 0603", "red LED 0603", an MPN, an LCSC number (C25804)')
    p = command('guide', 'print the guide: from a request to a finished board', answers=False)
    p.add_argument('topic', nargs='?', default='design', choices=list(GUIDES), help='design (the default), reference (every call) or supported (what the engine can do)')
    p = command('bench', 'route the same boards with every engine and compare', answers=False)
    p.add_argument('scripts', nargs='+', help='board scripts')
    p.add_argument('--engines', default='copper,freerouting,freerouting+copper', help='comma-separated')
    p.add_argument('--out', help='folder for the copies and bench.md (default: <scratch>/bench)')
    p.add_argument('--reuse-layout', action='store_true', help='take the unrouted board an earlier build left')
    p = command('parity', "compare KiCad's netlist of a schematic with the declared netlist")
    p.add_argument('schematic', help='the root .kicad_sch')
    p.add_argument('expected', nargs='?', help='expected_nets.json (default: next to the schematic)')
    p.add_argument('--mutation', action='store_true',
                   help='also rename one label in a copy and require the check to fail on it')
    p = command('drc', "KiCad's DRC on a board: errors, open connections, schematic parity")
    p.add_argument('board', help='the .kicad_pcb')
    p.add_argument('--no-parity', action='store_true', help='do not compare the board with its schematic')
    p = command('render', 'pictures of a board from above and from below, with its parts')
    p.add_argument('board', help='the .kicad_pcb')
    p.add_argument('--out', help='folder for the two PNG files (default: next to the board)')
    p = command('mcp', 'serve these commands to an agent over MCP (stdin and stdout)', answers=False)
    p.add_argument('--boards', default='boards', help='the only folder it may write board scripts in (default: boards)')
    return parser


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")      # a Windows console cannot show every character
    a = _parser().parse_args(argv)
    sys.dont_write_bytecode = True                        # board folders hold what the person put there, nothing else
    as_json = getattr(a, 'as_json', False)
    def at_hand(command, *args):
        with kicad.stock_libraries(config.scratch_dir() / 'kicad-config'):
            return command(*args)

    run = {
        'doctor': lambda: doctor(as_json),
        'new': lambda: new(a.name, a.folder, a.plain, a.title, as_json),
        'build': lambda: build(a.script, a.stage, a.engine, a.out, not a.no_redraw, a.fab, as_json),
        'check': lambda: check(a.script, a.fab, as_json),
        'constraints': lambda: constraints(a.script, as_json),
        'find': lambda: find(' '.join(a.words), a.limit, as_json),
        'part': lambda: part(a.lib_id, a.footprint, as_json),
        'parts': lambda: parts_table(a.spec, as_json),
        'guide': lambda: guide(a.topic),
        'bench': lambda: bench(a.scripts, a.engines.split(','), a.out, a.reuse_layout),
        'parity': lambda: at_hand(check_parity, a.schematic, a.expected, a.mutation, as_json),
        'drc': lambda: at_hand(check_drc, a.board, not a.no_parity, as_json),
        'render': lambda: render(a.board, a.out, as_json),
        'mcp': lambda: _mcp(a.boards),
    }[a.command]
    try:
        return run()
    except (config.ConfigError, copper.CopperError, kicad.KiCadError, pipeline.PipelineError, fabs.FabError, start.StartError,
            FileNotFoundError) as error:
        if as_json:
            _json({'ok': False, 'error': str(error)})
        else:
            print(error)
        return 2


def _mcp(boards):
    from . import mcp
    return mcp.serve(boards)


if __name__ == '__main__':
    sys.exit(main())

"""`pcba`: `build` runs a board script through every stage and stops at the first failed gate; `check` only reads it; `bench`
routes the same boards with every engine; `doctor` shows what this machine has; `parity` compares a
schematic with its declared netlist; `drc` is KiCad's verdict on a board; `part` and `parts` look up a
symbol's pins and the fab's parts table when declaring a part; `render` takes pictures of a board.
"""

import argparse
import sys
from pathlib import Path

from . import __version__, config, copper, fabs, freerouting, kicad, parity, pipeline


def doctor():
    ok = True
    print(f'pcb-automation {__version__}')
    print(f'local.toml     {config.local_file() or "not found (environment variables only)"}')
    try:
        print(f'kicad-cli      {config.kicad_cli()}')
        version = kicad.version()
        print(f'KiCad          {version}')
        if not version.startswith('10.'):
            ok = False
            print('               KiCad 10 is required')
    except (config.ConfigError, kicad.KiCadError, OSError) as error:
        ok = False
        print(f'KiCad          missing: {error}')
    found = copper.installed_version()
    note = '' if found == copper.PINNED else f'  (pinned: {copper.PINNED}; the schematic stage needs it)'
    print(f'Copper         {found or "not installed"}{note}')
    try:
        print(f'pcbnew Python  {config.kicad_python()}')
    except config.ConfigError as error:
        print(f'pcbnew Python  missing: {error}  (the layout and route stages need it)')
    try:
        java, jar = freerouting.settings()
        print(f'Freerouting    {jar}  (Java: {java})')
    except config.ConfigError as error:
        print(f'Freerouting    not configured: {error}  (optional: the second routing engine)')
    try:
        print(f'CAD Python     {config.cad_python()}')
    except config.ConfigError as error:
        print(f'CAD Python     missing: {error}  (the interference stage needs it)')
    print(f'scratch        {config.scratch_dir()}')
    return 0 if ok else 1


def build(script, stages=None, engine=None, out=None, redraw=True, fab=None):
    """Exit code 0 when every stage passed its gate."""
    report = pipeline.run(script, out=out, stages=stages, engine=engine, redraw=redraw, fab=fab)
    print(pipeline.summary(report))
    print(f"report: {Path(report['project']) / pipeline.SUMMARY}")
    return 0 if report['ok'] else 1


def check(script, fab=None):
    """Exit code 0 when nothing stands in the way of a build."""
    from . import scope
    report = scope.check(pipeline.Board(script, fab=fab), pipeline.STAGES)
    print(f"{Path(script).name}: " + ('ok' if report['ok'] else f"{len(report['problems'])} problems"))
    for kind, items in (('', report['problems']), ('unproven: ', report['unproven']), ('note: ', report['notes'])):
        for item in items:
            print(f'- {kind}{item}')
    return 0 if report['ok'] else 1


def part(lib_id, footprint=None):
    from . import library
    try:
        print('\n'.join(library.describe(lib_id, footprint)))
    except (library.LibraryError, kicad.KiCadError) as error:
        print(error)
        return 1
    return 0


def parts_table(spec):
    from . import library
    found = library.search(spec)
    if not found and library.is_number(spec):
        print(f'the bundled JLCPCB table has no part {spec.strip()} (offline; it holds Basic and some other parts)')
        return 1
    if not found:
        print(f'nothing in the bundled JLCPCB table matches {spec!r} (offline; it holds Basic and some other parts)')
        return 1
    for r in found:
        print(f"{r['lcsc']:<10} {r['class']:<9} {r['package']:<12} {r['mpn']:<24} {r['description']}")
    return 0


def bench(scripts, engines, out=None, reuse_layout=False):
    from . import bench as bench_
    report = bench_.run(scripts, engines, out, reuse_layout)
    print(bench_.summary(report))
    return 0 if all(b.get('rows') for b in report['boards']) else 1


def check_drc(board, with_parity=True):
    """Exit code 0 when KiCad's DRC finds no error, no open connection and no difference from the schematic."""
    pcb = Path(board)
    if not pcb.is_file():
        print(f'{pcb} does not exist')
        return 2
    report = kicad.drc_report(pcb, parity=with_parity)
    result = kicad.parse_drc(report)
    print(f"{pcb.name}: {result['errors']} errors, {result['unrouted']} open connections, "
          + (f"{result['parity']} differences from the schematic, " if with_parity else '') + f"{result['warnings']} warnings")
    for line in kicad.describe_drc(report) + [f'warning {w}' for w in kicad.describe_warnings(report)]:
        print('  ' + line)
    return 0 if result['ok'] else 1


def render(board, out=None):
    pcb = Path(board)
    if not pcb.is_file():
        print(f'{pcb} does not exist')
        return 2
    for file in kicad.render(pcb, out):
        print(file)
    return 0


def check_parity(schematic, expected=None, mutation=False):
    """Exit code 0 when KiCad's netlist is the declared one (and, with `mutation`, a corrupted copy is caught)."""
    sch = Path(schematic)
    expected = Path(expected) if expected else sch.parent / 'expected_nets.json'
    for needed in (sch, expected):
        if not needed.is_file():
            print(f'{needed} does not exist')
            return 2
    result = parity.check(sch, expected)
    print(f'{sch.name} against {expected.name}: ' + '\n'.join(parity.describe(result)))
    ok = result['differences'] == 0
    if mutation:
        try:
            test = parity.mutation_test(sch, expected)
        except ValueError as error:
            print(f'mutation test: {error}')
            return 1
        print(f"mutation test: label {test['label']} renamed in a copy of {test['file']}: "
              + (f"caught, {test['differences']} nets differ" if test['caught'] else 'NOT caught, the check is vacuous here'))
        ok = ok and test['caught']
    return 0 if ok else 1


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")      # a Windows console cannot show every character
    parser = argparse.ArgumentParser(prog='pcba', description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('doctor', help='show the tools this machine has')
    p = commands.add_parser('build', help='run a board script through the pipeline, stopping at the first failed gate')
    p.add_argument('script', help="the board's Python script (examples/usb_led/board.py)")
    p.add_argument('--stage', action='append', choices=pipeline.STAGES,
                   help='run only this stage (repeatable); it starts from what the earlier stages left')
    p.add_argument('--engine', help="routing engine(s): copper, freerouting, freerouting+copper (default: the board's ROUTE)")
    p.add_argument('--out', help='parent folder of the project (default: the scratch folder)')
    p.add_argument('--no-redraw', action='store_true', help="skip Copper's schematic redraw")
    p.add_argument('--fab', help=f"the board house: {', '.join(fabs.names())} or a JSON file next to the script (default: the board's FAB)")
    p = commands.add_parser('check', help='what the engine and the fab make of a board script, in seconds, without building it')
    p.add_argument('script', help="the board's Python script")
    p.add_argument('--fab', help="the board house (default: the board's FAB)")
    p = commands.add_parser('part', help="a symbol's pin numbers and names from KiCad's library, against a footprint")
    p.add_argument('lib_id', help='Library:Symbol, e.g. Regulator_Linear:AP2112K-3.3')
    p.add_argument('--footprint', help='Library:Footprint whose pads the pins must have')
    p = commands.add_parser('parts', help="search the bundled JLCPCB table (offline) for a part")
    p.add_argument('spec', help='"10k 0603", "100nF 0603", "red LED 0603", an MPN, an LCSC number (C25804)')
    p = commands.add_parser('bench', help='route the same boards with every engine and compare')
    p.add_argument('scripts', nargs='+', help='board scripts')
    p.add_argument('--engines', default='copper,freerouting,freerouting+copper', help='comma-separated')
    p.add_argument('--out', help='folder for the copies and bench.md (default: <scratch>/bench)')
    p.add_argument('--reuse-layout', action='store_true', help='take the unrouted board an earlier build left')
    p = commands.add_parser('parity', help="compare KiCad's netlist of a schematic with the declared netlist")
    p.add_argument('schematic', help='the root .kicad_sch')
    p.add_argument('expected', nargs='?', help='expected_nets.json (default: next to the schematic)')
    p.add_argument('--mutation', action='store_true',
                   help='also rename one label in a copy and require the check to fail on it')
    p = commands.add_parser('drc', help="KiCad's DRC on a board: errors, open connections, schematic parity")
    p.add_argument('board', help='the .kicad_pcb')
    p.add_argument('--no-parity', action='store_true', help='do not compare the board with its schematic')
    p = commands.add_parser('render', help='pictures of a board from above and from below, with its parts')
    p.add_argument('board', help='the .kicad_pcb')
    p.add_argument('--out', help='folder for the two PNG files (default: next to the board)')
    args = parser.parse_args(argv)
    try:
        if args.command == 'build':
            return build(args.script, args.stage, args.engine, args.out, not args.no_redraw, args.fab)
        if args.command == 'check':
            return check(args.script, args.fab)
        if args.command == 'part':
            return part(args.lib_id, args.footprint)
        if args.command == 'parts':
            return parts_table(args.spec)
        if args.command == 'bench':
            return bench(args.scripts, args.engines.split(','), args.out, args.reuse_layout)
        if args.command == 'parity':
            return check_parity(args.schematic, args.expected, args.mutation)
        if args.command == 'drc':
            return check_drc(args.board, not args.no_parity)
        if args.command == 'render':
            return render(args.board, args.out)
        return doctor()
    except (config.ConfigError, kicad.KiCadError, pipeline.PipelineError, fabs.FabError) as error:
        print(error)
        return 2


if __name__ == '__main__':
    sys.exit(main())

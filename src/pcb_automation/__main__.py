"""`pcba`: `doctor` shows what this machine has; `parity` compares a schematic with its declared netlist;
`drc` is KiCad's verdict on a board.

The pipeline command comes in phase 4.
"""

import argparse
import sys
from pathlib import Path

from . import __version__, config, copper, freerouting, kicad, parity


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
    print(f'scratch        {config.scratch_dir()}')
    return 0 if ok else 1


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
    for line in kicad.describe_drc(report):
        print('  ' + line)
    return 0 if result['ok'] else 1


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
    parser = argparse.ArgumentParser(prog='pcba', description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('doctor', help='show the tools this machine has')
    p = commands.add_parser('parity', help="compare KiCad's netlist of a schematic with the declared netlist")
    p.add_argument('schematic', help='the root .kicad_sch')
    p.add_argument('expected', nargs='?', help='expected_nets.json (default: next to the schematic)')
    p.add_argument('--mutation', action='store_true',
                   help='also rename one label in a copy and require the check to fail on it')
    p = commands.add_parser('drc', help="KiCad's DRC on a board: errors, open connections, schematic parity")
    p.add_argument('board', help='the .kicad_pcb')
    p.add_argument('--no-parity', action='store_true', help='do not compare the board with its schematic')
    args = parser.parse_args(argv)
    try:
        if args.command == 'parity':
            return check_parity(args.schematic, args.expected, args.mutation)
        if args.command == 'drc':
            return check_drc(args.board, not args.no_parity)
        return doctor()
    except (config.ConfigError, kicad.KiCadError) as error:
        print(error)
        return 2


if __name__ == '__main__':
    sys.exit(main())

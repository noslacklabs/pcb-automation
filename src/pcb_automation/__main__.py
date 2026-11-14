"""`pcba doctor`: what this machine has. The pipeline command comes in phase 4."""

import argparse
import sys

from . import __version__, config, copper, kicad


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
    print(f'scratch        {config.scratch_dir()}')
    return 0 if ok else 1


def main(argv=None):
    parser = argparse.ArgumentParser(prog='pcba', description=__doc__)
    parser.add_subparsers(dest='command', required=True).add_parser('doctor', help='show the tools this machine has')
    parser.parse_args(argv)
    return doctor()


if __name__ == '__main__':
    sys.exit(main())

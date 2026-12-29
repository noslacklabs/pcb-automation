"""Doctor: what this machine has, what a build still needs, and how to get it.

    pcba doctor            exit code 0 only when every stage of a build can run
    pcba doctor --json

Each check is {'name', 'ok', 'required', 'found', 'fix'}. A check that is not `required` never fails the doctor; its `fix`
says what it would be good for.
"""

import importlib.metadata
import os
import re
import sys
import tempfile
from pathlib import Path

from . import __version__, config, copper, freerouting, kicad, worker

ROOT = Path(__file__).resolve().parents[2]
KICAD_PAGE = 'https://www.kicad.org/download/'


def pinned_cad(root=ROOT):
    """The build123d version the enclosure check is tested with (requirements/cad.txt); None outside a checkout."""
    file = root / 'requirements' / 'cad.txt'
    found = re.search(r'^build123d==([\w.]+)', file.read_text(encoding='utf-8'), re.M) if file.is_file() else None
    return found.group(1) if found else None


def _pcbnew():
    """Worker job in KiCad's Python."""
    import pcbnew
    return {'version': pcbnew.Version(), 'python': '.'.join(map(str, sys.version_info[:3]))}


def _build123d():
    """Worker job in the CAD Python: the kernel itself has to load, a package that is only there does not help."""
    import build123d
    solid = build123d.Box(1, 2, 3)
    return {'version': importlib.metadata.version('build123d'), 'volume': round(solid.volume, 6)}


def _short(error):
    return str(error).strip().splitlines()[-1] if str(error).strip() else type(error).__name__


def checks():
    out = []

    def add(name, ok, found, fix='', required=True):
        out.append({'name': name, 'ok': bool(ok), 'required': required, 'found': str(found), 'fix': '' if ok else fix})
        return ok

    python = '.'.join(map(str, sys.version_info[:3]))
    add('Python', sys.version_info >= (3, 11), python, 'Python 3.11 or newer is needed: run ./pcba setup')

    cli = None
    try:
        cli, version = config.kicad_cli(), kicad.version()
        add('KiCad', version.startswith('10.'), f'{version} ({cli})', f'KiCad 10 is needed: {KICAD_PAGE}')
    except (config.ConfigError, kicad.KiCadError, OSError) as error:
        add('KiCad', False, _short(error), f'install KiCad 10 ({KICAD_PAGE}); when it is installed already, set [kicad] bin in '
                                           'local.toml to the folder that has kicad-cli (see local.example.toml)')
    if cli:
        from . import library
        for name, folder, what, required in (('KiCad symbols', library.symbol_dir(), '*.kicad_sym', True),
                                             ('KiCad footprints', kicad.footprint_dir(), '*.pretty', True),
                                             ('KiCad 3D models', kicad.footprint_dir().parent / '3dmodels', '*.3dshapes', False)):
            n = len(list(folder.glob(what))) if folder.is_dir() else 0
            add(name, n, f'{n} libraries in {folder}',
                ("install KiCad's library packages (on Debian and Ubuntu: kicad-symbols, kicad-footprints)" if required else
                 "without KiCad's 3D models (the package kicad-packages3d, or the image kicad/kicad:10.0.4-full) every part needs a "
                 'stand-in body in the enclosure check'), required)
        tables = [t for t in ('sym-lib-table', 'fp-lib-table') if not (_config_dir() / t).is_file()]
        add('KiCad library tables', not tables, _config_dir() if not tables else f"no {' and no '.join(tables)} in {_config_dir()}",
            'start KiCad once, or run ./pcba setup: without them KiCad warns about every part', False)
    try:
        got = worker.call('pcb_automation.doctor:_pcbnew', timeout=120)
        add('KiCad in Python', got['version'].lstrip('(').startswith('10.'), f"pcbnew {got['version']} in {config.kicad_python()}",
            "the environment has to be made on KiCad 10's own Python: run ./pcba setup")
    except (config.ConfigError, worker.WorkerError, OSError) as error:
        add('KiCad in Python', False, _short(error), "the environment has to be made on KiCad 10's own Python: run ./pcba setup")

    found = copper.installed_version()
    add('Copper', found == copper.PINNED, found or 'not installed', f'version {copper.PINNED} is needed, no other: run ./pcba setup')

    want = pinned_cad()
    try:
        got = worker.call('pcb_automation.doctor:_build123d', python=config.cad_python(), timeout=300)
        add('CAD kernel', got['volume'] == 6, f"build123d {got['version']} in {config.cad_python()}", 'run ./pcba setup')
        if want:
            add('CAD kernel version', got['version'] == want, got['version'], f'this repository is tested with {want}: run ./pcba setup', False)
    except (config.ConfigError, worker.WorkerError, OSError) as error:
        add('CAD kernel', False, _short(error), 'the enclosure check needs build123d: run ./pcba setup')

    try:
        java, jar = freerouting.settings()
        add('Freerouting', True, f'{jar} (Java: {java})', required=False)
    except config.ConfigError:
        add('Freerouting', False, 'not configured', 'optional, a second router for dense boards: [freerouting] in local.toml', False)

    scratch = config.scratch_dir()
    try:
        scratch.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryFile(dir=scratch):
            pass
        add('Output folder', True, scratch)
    except OSError as error:
        add('Output folder', False, f'{scratch}: {error.strerror or error}', 'run in a folder you may write to, or set PCBA_SCRATCH')
    return out


def _config_dir():
    """Where KiCad keeps the user's library tables."""
    if os.environ.get('KICAD_CONFIG_HOME'):
        base = Path(os.environ['KICAD_CONFIG_HOME'])
    elif os.name == 'nt':
        base = Path(os.environ.get('APPDATA', Path.home())) / 'kicad'
    elif sys.platform == 'darwin':
        base = Path.home() / 'Library' / 'Preferences' / 'kicad'
    else:
        base = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'kicad'
    return base / '10.0'


def report():
    found = checks()
    return {'ok': all(c['ok'] for c in found if c['required']), 'version': __version__,
            'local_toml': str(config.local_file() or ''), 'checks': found}


def lines(r):
    """The report as text: every check, and under a failed one what to do about it."""
    out = [f"pcb-automation {r['version']}" + (f", settings from {r['local_toml']}" if r['local_toml'] else ''), '']
    for c in r['checks']:
        out.append(f"{'ok  ' if c['ok'] else 'MISSING ' if c['required'] else 'none'}  {c['name']}: {c['found']}")
        if not c['ok']:
            out.append(f"        {'-> ' if c['required'] else ''}{c['fix']}")
    missing = [c['name'] for c in r['checks'] if c['required'] and not c['ok']]
    out += ['', 'A build would stop: missing ' + ', '.join(missing) + '.' if missing else 'Everything a build needs is here.']
    return out

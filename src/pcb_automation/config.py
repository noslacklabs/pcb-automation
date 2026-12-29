"""Machine-local settings: an environment variable first, then local.toml.

No path of this machine belongs in a committed file. local.toml is git-ignored; local.example.toml
is the template. The file is looked up in $PCBA_LOCAL, then in the working directory and its parents.

A board script that reads files outside this repository has its own table there, [boards.<name>]: see `board`.
"""

import json
import os
import shutil
import sys
from pathlib import Path

ENV = {('kicad', 'bin'): 'KICAD_BIN', ('freerouting', 'jar'): 'FREEROUTING_JAR', ('freerouting', 'java'): 'FREEROUTING_JAVA',
       ('scratch', 'dir'): 'PCBA_SCRATCH', ('cad', 'python'): 'PCBA_CAD_PYTHON'}


try:
    import tomllib
except ImportError:                 # Python 3.9, which KiCad brings on macOS: only worker jobs run there, and they get the settings
    tomllib = None                  # from whoever started them (worker.call)


class ConfigError(RuntimeError):
    pass


def local_file():
    """The local.toml in use, or None."""
    if os.environ.get('PCBA_LOCAL'):
        named = Path(os.environ['PCBA_LOCAL'])
        if not named.is_file():
            raise ConfigError(f'PCBA_LOCAL names {named}, which does not exist')
        return named
    here = Path.cwd()
    for folder in (here, *here.parents):
        if (folder / 'local.toml').is_file():
            return folder / 'local.toml'
    return None


def _local():
    if tomllib is None:
        return json.loads(os.environ.get('PCBA_SETTINGS') or '{}')
    local = local_file()
    return tomllib.loads(local.read_text(encoding='utf-8')) if local else {}


def setting(section, key, default=None):
    """One setting as a string with ~ expanded, or `default` when it is not set anywhere."""
    value = os.environ.get(ENV[(section, key)]) or _local().get(section, {}).get(key)
    return os.path.expanduser(value) if value else default


def board(name, key, required=True):
    """A setting of one board script: $<NAME>_<KEY>, then `key` of [boards.<name>] in local.toml, then of [<name>] (the
    older place). Without a value: ConfigError, or None when it is not `required`."""
    env, data = f'{name}_{key}'.upper().replace('-', '_'), _local()
    value = os.environ.get(env) or data.get('boards', {}).get(name, {}).get(key) or data.get(name, {}).get(key)
    if not value and required:
        raise ConfigError(f'set [boards.{name}] {key} in local.toml (see local.example.toml) or {env}')
    return os.path.expanduser(value) if value else None


def require(section, key):
    value = setting(section, key)
    if value is None:
        raise ConfigError(f'set [{section}] {key} in local.toml (see local.example.toml) or {ENV[(section, key)]}')
    return value


def _standard_places():
    """Where KiCad's installers put kicad-cli, newest KiCad 10 first (Linux packages put it on PATH)."""
    if os.name == 'nt':
        bases = [os.environ.get('ProgramFiles'), os.path.join(os.environ.get('LOCALAPPDATA', ''), 'Programs')]
        return [Path(b) / 'KiCad' / '10.0' / 'bin' / 'kicad-cli.exe' for b in bases if b]
    if sys.platform == 'darwin':
        return sorted(Path('/Applications').glob('KiCad*/KiCad.app/Contents/MacOS/kicad-cli'))
    return []


def kicad_share():
    """The folder with KiCad's stock `symbols`, `footprints`, `3dmodels` and `template`."""
    cli = kicad_cli()
    mac = cli.parent.parent / 'SharedSupport'
    return mac if mac.is_dir() else cli.parent.parent / 'share' / 'kicad'


def kicad_cli():
    """Path of kicad-cli: the configured KiCad folder, else what is on PATH, else where KiCad's installer puts it."""
    folder = setting('kicad', 'bin')
    if folder:
        cli = Path(folder) / ('kicad-cli.exe' if os.name == 'nt' else 'kicad-cli')
        if not cli.is_file():
            raise ConfigError(f'no kicad-cli in {folder}')
        return cli
    found = shutil.which('kicad-cli') or next((p for p in _standard_places() if p.is_file()), None)
    if not found:
        raise ConfigError(f'kicad-cli not found: set [kicad] bin in local.toml or {ENV[("kicad", "bin")]}')
    return Path(found)


def kicad_python():
    """KiCad's bundled Python (it has `pcbnew`): next to kicad-cli, or the running one when it has pcbnew."""
    import importlib.util
    if importlib.util.find_spec('pcbnew') is not None:
        return Path(sys.executable)
    folder = kicad_cli().parent
    mac = folder.parent / 'Frameworks' / 'Python.framework' / 'Versions' / 'Current' / 'bin' / 'python3'
    for path in (folder / 'python.exe', folder / 'python3', folder / 'python', mac):
        if path.is_file():
            return path
    found = shutil.which('python3')         # Linux packages put pcbnew into the system Python
    if not found:
        raise ConfigError(f'no Python with pcbnew: none next to kicad-cli in {folder}')
    return Path(found)


def cad_python():
    """A Python with build123d for the CAD jobs: [cad] python, else the running one when it has build123d."""
    import importlib.util
    named = setting('cad', 'python')
    if named:
        if not Path(named).is_file():
            raise ConfigError(f'[cad] python names {named}, which does not exist')
        return Path(named)
    if importlib.util.find_spec('build123d') is not None:
        return Path(sys.executable)
    raise ConfigError('no Python with build123d: run ./pcba setup, or set [cad] python '
                      f'in local.toml or {ENV[("cad", "python")]}')


def scratch_dir():
    """Folder for generated projects, logs and results. A relative setting counts from local.toml's folder."""
    local = local_file()
    base = local.parent if local else Path.cwd()
    return (base / setting('scratch', 'dir', '.scratch')).resolve()

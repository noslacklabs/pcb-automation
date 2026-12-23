"""Machine-local settings: an environment variable first, then local.toml.

No path of this machine belongs in a committed file. local.toml is git-ignored; local.example.toml
is the template. The file is looked up in $PCBA_LOCAL, then in the working directory and its parents.
"""

import os
import shutil
import tomllib
from pathlib import Path

ENV = {('kicad', 'bin'): 'KICAD_BIN', ('ic_tester', 'repo'): 'IC_TESTER_REPO',
       ('freerouting', 'jar'): 'FREEROUTING_JAR', ('freerouting', 'java'): 'FREEROUTING_JAVA',
       ('scratch', 'dir'): 'PCBA_SCRATCH', ('cad', 'python'): 'PCBA_CAD_PYTHON'}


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


def setting(section, key, default=None):
    """One setting as a string with ~ expanded, or `default` when it is not set anywhere."""
    value = os.environ.get(ENV[(section, key)])
    if not value:
        local = local_file()
        data = tomllib.loads(local.read_text(encoding='utf-8')) if local else {}
        value = data.get(section, {}).get(key)
    return os.path.expanduser(value) if value else default


def require(section, key):
    value = setting(section, key)
    if value is None:
        raise ConfigError(f'set [{section}] {key} in local.toml (see local.example.toml) or {ENV[(section, key)]}')
    return value


def kicad_cli():
    """Path of kicad-cli: the configured KiCad folder, else whatever is on PATH."""
    folder = setting('kicad', 'bin')
    if folder:
        cli = Path(folder) / ('kicad-cli.exe' if os.name == 'nt' else 'kicad-cli')
        if not cli.is_file():
            raise ConfigError(f'no kicad-cli in {folder}')
        return cli
    found = shutil.which('kicad-cli')
    if not found:
        raise ConfigError(f'kicad-cli not found: set [kicad] bin in local.toml or {ENV[("kicad", "bin")]}')
    return Path(found)


def kicad_python():
    """KiCad's bundled Python (it has `pcbnew`): next to kicad-cli, or the running one when it has pcbnew."""
    import importlib.util
    import sys
    if importlib.util.find_spec('pcbnew') is not None:
        return Path(sys.executable)
    folder = kicad_cli().parent
    for name in ('python.exe', 'python3', 'python'):
        if (folder / name).is_file():
            return folder / name
    found = shutil.which('python3')         # Linux packages put pcbnew into the system Python
    if not found:
        raise ConfigError(f'no Python with pcbnew: none next to kicad-cli in {folder}')
    return Path(found)


def cad_python():
    """A Python with build123d for the CAD jobs: [cad] python, else the running one when it has build123d."""
    import importlib.util
    import sys
    named = setting('cad', 'python')
    if named:
        if not Path(named).is_file():
            raise ConfigError(f'[cad] python names {named}, which does not exist')
        return Path(named)
    if importlib.util.find_spec('build123d') is not None:
        return Path(sys.executable)
    raise ConfigError('no Python with build123d: install the "cad" extra (README, "Setup") or set [cad] python '
                      f'in local.toml or {ENV[("cad", "python")]}')


def scratch_dir():
    """Folder for generated projects, logs and results. A relative setting counts from local.toml's folder."""
    local = local_file()
    base = local.parent if local else Path.cwd()
    return (base / setting('scratch', 'dir', '.scratch')).resolve()

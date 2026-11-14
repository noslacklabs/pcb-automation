"""The only module that talks to Copper (copper-kicad).

Copper's Python API is internal and moves between releases (docs/evaluation.md, F9), so every call
goes through here, against one pinned version. Copper is imported lazily: the rest of the package
works without it.

Copper is kept off the network and out of the user's home folder: its state lives in the scratch
folder and COPPER_OFFLINE is set unless a caller asks for `online=True`.
"""

import importlib.metadata
import os
import tempfile
from pathlib import Path

from . import config, kicad

PINNED = '1.1.0'
_PROBE_PREFIX = 'copper-kicad-probe-'


class CopperError(RuntimeError):
    def __init__(self, message, code='ERROR', fix=None):
        super().__init__(message)
        self.code, self.fix = code, fix


def installed_version():
    try:
        return importlib.metadata.version('copper-kicad')
    except importlib.metadata.PackageNotFoundError:
        return None


def prepare(online=False):
    """Set Copper's environment for this process. Call before importing anything from copper_kicad."""
    found = installed_version()
    if found is None:
        raise CopperError('Copper is not installed in this environment (README, "Setup")', code='NOT_INSTALLED')
    if found != PINNED:
        raise CopperError(f'Copper {found} is installed; this adapter is written against {PINNED}', code='WRONG_VERSION')
    os.environ['COPPER_HOME'] = str(config.scratch_dir() / 'copper-home')
    os.environ['COPPER_NO_UPDATE_CHECK'] = '1'
    os.environ['COPPER_KICAD_CLI'] = str(config.kicad_cli())
    if online:
        os.environ.pop('COPPER_OFFLINE', None)
    else:
        os.environ['COPPER_OFFLINE'] = '1'
    seed_probe_configs('.'.join(kicad.version().split('.')[:2]))


def seed_probe_configs(series):
    """Work around a kicad-cli 10.0.3 crash that Copper 1.1.0 runs into (docs/evaluation.md, F1).

    Copper asks kicad-cli for its version and help texts with KICAD_CONFIG_HOME pointing at an empty
    throw-away folder. kicad-cli 10.0.3 dies with an access violation when that folder has no
    sym-lib-table and fp-lib-table, and Copper concludes that kicad-cli does not run. Copper's code
    is left alone: the throw-away folders it creates get two empty library tables. `series` is the
    folder KiCad appends to KICAD_CONFIG_HOME ("10.0"). Harmless on a KiCad without the defect.
    """
    if getattr(tempfile.mkdtemp, '_pcba_seeded', False):
        return
    plain = tempfile.mkdtemp

    def mkdtemp(suffix=None, prefix=None, dir=None):
        path = plain(suffix, prefix, dir)
        if prefix == _PROBE_PREFIX:
            cfg = Path(path) / series
            cfg.mkdir()
            (cfg / 'sym-lib-table').write_text('(sym_lib_table\n\t(version 7)\n)\n', encoding='utf-8')
            (cfg / 'fp-lib-table').write_text('(fp_lib_table\n\t(version 7)\n)\n', encoding='utf-8')
        return path

    mkdtemp._pcba_seeded = True
    tempfile.mkdtemp = mkdtemp


def _raise(error):
    raise CopperError(getattr(error, 'message', str(error)), code=getattr(error, 'code', 'ERROR'),
                      fix=getattr(error, 'fix', None)) from error


def create_project(parent, name):
    """A blank KiCad project in the new folder `parent/name`. Returns the path of its root schematic.

    Copper takes `dir` as the project folder only when it already ends in the project's name, and as
    its parent otherwise. Passing parent/name makes the outcome the same in both cases.
    """
    prepare()
    import copper_kicad.tools  # noqa: F401  (registers the tools)
    from copper_kicad.mcp import registry
    out = registry.call_tool('project_create', {'name': name, 'dir': str(Path(parent) / name), 'template': 'blank'})
    if out.get('isError'):
        text = '\n'.join(c.get('text', '') for c in out.get('content', []) if c.get('type') == 'text')
        raise CopperError(f'project_create failed: {text}')
    return Path(out['structuredContent']['project']['schematic'])


def apply(project_dir, ops, sheet=None, dry_run=False):
    """Apply one batch of ops to a sheet of the project. The batch is atomic: on a refusal nothing is written."""
    prepare()
    from copper_kicad import project
    from copper_kicad.mcp.registry import ToolError
    from copper_kicad.sch.ops import apply_ops
    try:
        return apply_ops(project.resolve(str(project_dir)), ops, dry_run=dry_run, **({'sheet': sheet} if sheet else {}))
    except ToolError as error:
        _raise(error)

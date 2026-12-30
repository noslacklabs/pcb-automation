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
        raise CopperError('Copper is not installed in this environment (run ./pcba setup)', code='NOT_INSTALLED')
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
    see_the_whole_app()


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


def see_the_whole_app():
    """Work around Copper 1.1.0 on macOS: of a kicad-cli that is named to it, it takes the folder for KiCad's own, and on macOS that is
    KiCad.app/Contents/MacOS. It then finds neither KiCad's libraries nor its Python. The app itself is two folders up."""
    from copper_kicad.kicad import env
    if getattr(env._mk, '_pcba_app', False):
        return
    plain = env._mk

    def _mk(version, root, cli):
        return plain(version, cli.parents[2] if cli.parent.name == 'MacOS' and root == cli.parent else root, cli)

    _mk._pcba_app, _mk._pcba_plain = True, plain
    env._mk = _mk


def _raise(error):
    raise CopperError(getattr(error, 'message', str(error)), code=getattr(error, 'code', 'ERROR'),
                      fix=getattr(error, 'fix', None)) from error


def _tool(tool, /, _progress=None, **args):
    """Call one Copper tool in-process, the way its MCP server does. Returns the structured result."""
    prepare()
    import copper_kicad.tools  # noqa: F401  (registers the tools)
    from copper_kicad.mcp import registry
    out = registry.call_tool(tool, args, progress=_progress) if _progress else registry.call_tool(tool, args)
    data = out.get('structuredContent') or {}
    if out.get('isError'):
        text = data.get('message') or '\n'.join(c.get('text', '') for c in out.get('content', []) if c.get('type') == 'text')
        raise CopperError(f'{tool} failed: {text}', code=data.get('code', 'ERROR'), fix=data.get('fix'))
    return data


def create_project(parent, name):
    """A blank KiCad project in the new folder `parent/name`. Returns the path of its root schematic.

    Copper takes `dir` as the project folder only when it already ends in the project's name, and as
    its parent otherwise. Passing parent/name makes the outcome the same in both cases.
    """
    return Path(_tool('project_create', name=name, dir=str(Path(parent) / name), template='blank')['project']['schematic'])


def tidy(project_dir, sheet=None, blocks=None):
    """Copper's `sch_tidy` on one leaf sheet: redraw it without changing the circuit.

    Returns Copper's report; `style_used` is 'kept' or 'unchanged' when nothing was written. Copper
    checks the netlist itself before it writes. Do not rely on that: schematic.py compares KiCad's
    netlist before and after as an independent witness.
    """
    args = {'project': str(project_dir), 'preview': False}
    if sheet:
        args['sheet'] = sheet
    if blocks:
        args['blocks'] = blocks
    return _tool('sch_tidy', **args)


def route_guided(project_dir, plan=None, ripup='none', nets=None, keep_planes=True, progress=None):
    """Copper's built-in router (engine v2) on the project's board. Returns Copper's report.

    Locked copper is left alone (docs/evaluation.md, experiment 3). `keep_planes` switches off the
    router's "plane rescue" stage, which otherwise lays signal tracks on plane layers for whatever
    it could not finish (finding F5); the switch is an environment variable of this Copper version.
    KiCad's DRC is the judge of the result, not this report: route.py runs it.
    """
    os.environ['COPPER_V2_PLANES'] = '0' if keep_planes else '1'
    args = {'project': str(project_dir), 'ripup': ripup, 'render': False}
    if plan:
        args['plan'] = plan
    if nets:
        args['nets'] = list(nets)
    return _tool('pcb_route_guided', _progress=progress, **args)


def lcsc(code):
    """A part of Copper's bundled JLCPCB table (Basic and Preferred parts and some more), or None.

    Offline: the table is a snapshot inside the wheel, and its date is returned with every record.
    A number that is not in the table is simply unknown here; live look-ups need the network.
    """
    prepare()
    from copper_kicad.parts import basic
    r = basic.by_lcsc(str(code))
    if r is None:
        return None
    typed = r.get('typed') or {}
    return {'lcsc': r['lcsc'], 'mpn': r.get('mfr') or '', 'package': r.get('package') or '', 'kind': r.get('kind') or '',
            'class': r.get('class') or '', 'value': next((typed[k] for k in ('ohm', 'F', 'H') if k in typed), None),
            'description': r.get('description') or '', 'snapshot': basic.snapshot_date()}


def fab_profile(name):
    """Copper's profile of a board house, as a dict (fabs.py reads the file formats out of it)."""
    prepare()
    from copper_kicad.mcp.registry import ToolError
    from copper_kicad.review import fab_profiles
    try:
        return fab_profiles.load(name)
    except ToolError as error:
        _raise(error)


def fab_rotations(name, placed):
    """Placement rows with the fab's per-package corrections, from the rotation table of Copper's profile `name`.

    `placed` is [{'ref', 'lib', 'package', 'x', 'y', 'rot', 'side', 'fields'}] in the drill-origin frame (mm, Y up),
    `rot` KiCad's. Returns the rows with `x`, `y` and `rot` as the fab counts them, and `corrected`: the table's
    rule or the part's own field (Copper's `JLC Rotation Offset` for JLCPCB), or None.
    """
    prepare()
    from copper_kicad.review import fab as review
    from copper_kicad.review import fab_profiles
    profile = fab_profiles.load(name)
    rules = review.load_rotation_rules(None, profile)
    out = []
    for r in placed:
        got = review.placement_row({'name': r['package'], 'lib': r.get('lib', ''), 'fields': r.get('fields') or {},
                                    'rotation': r['rot'], 'layer': 'bottom' if r['side'] == 'bottom' else 'top',
                                    'pos': (r['x'], -r['y'])}, rules, profile=profile)      # Copper's page has Y down
        out.append({**r, 'x': got['x'], 'y': got['y'], 'rot': got['rotation'], 'corrected': got['correction_source']})
    return out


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

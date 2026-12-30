"""KiCad 10 as the judge: ERC, DRC and the netlist, read from kicad-cli directly.

Each `parse_*` function turns one kicad-cli report into plain data and needs no KiCad, so it is
tested everywhere. The functions that run kicad-cli are tested where KiCad is installed.
"""

import contextlib
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path

from . import NO_WINDOW, config


class KiCadError(RuntimeError):
    pass


def run(*args, ok=(0,), env=None):
    """Run kicad-cli. Any exit code outside `ok` raises KiCadError with kicad-cli's own output."""
    r = subprocess.run([str(config.kicad_cli()), *map(str, args)], capture_output=True, text=True, env=env,
                       stdin=subprocess.DEVNULL,     # no inherited stdin: it may be closed (services, test runners)
                       **NO_WINDOW)
    if r.returncode not in ok:
        raise KiCadError(f'kicad-cli {" ".join(map(str, args[:3]))} failed ({r.returncode}):\n{r.stdout}\n{r.stderr}')
    return r


_LIB = re.compile(r'\(lib\s*\(name\s+(?:"([^"]+)"|([^\s()]+))\)')


def _config_home():
    """KiCad's own settings folder of this user (it appends the version itself)."""
    if os.environ.get('KICAD_CONFIG_HOME'):
        return Path(os.environ['KICAD_CONFIG_HOME'])
    if os.name == 'nt':
        return Path(os.environ.get('APPDATA', Path.home())) / 'kicad'
    if sys.platform == 'darwin':
        return Path.home() / 'Library' / 'Preferences' / 'kicad'
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'kicad'


def config_dir():
    """Where KiCad 10 keeps the user's library tables."""
    return _config_home() / '10.0'


def _slim(tables, names):
    """One library table with only the libraries in `names` (None: with all), each from the first of `tables` (their texts) that
    has it."""
    head, rows = tables[0][:tables[0].index('(lib ')] if '(lib ' in tables[0] else tables[0].rstrip().removesuffix(')'), {}
    for table in tables:
        for m in _LIB.finditer(table):
            name = m.group(1) or m.group(2)
            if (names is None or name in names) and name not in rows:
                end = table.find('\n', m.start())
                rows[name] = '\t' + table[m.start():end if end > 0 else None].strip()
    return head.rstrip() + '\n' + ''.join(row + '\n' for row in rows.values()) + ')\n'


@contextlib.contextmanager
def only_libraries(symbols, footprints, folder):
    """While this is open, KiCad's programs know only these libraries, by a settings folder of their own under `folder`.

    kicad-cli loads every library of the user's tables on each ERC and DRC: 222 symbol and 155 footprint libraries, about
    4 of the 5 seconds such a call takes. With the ones a board uses, the reports are the same. It also makes the verdict
    independent of the settings of whoever runs it, and of whether KiCad was ever opened here: KiCad's own table comes first,
    the user's only for what is not in it. (A table KiCad 10 writes on its first start may be one row that refers to its own.)
    Where the tables cannot be found, nothing changes.
    """
    tables = {}
    for name, names in (('sym-lib-table', symbols), ('fp-lib-table', footprints)):
        sources = [f for f in (config.kicad_share() / 'template' / name, config_dir() / name) if f.is_file()]
        if not sources:
            yield
            return
        tables[name] = _slim([f.read_text(encoding='utf-8') for f in sources], names if names is None else set(names))
    key = hashlib.sha256('\0'.join(tables.values()).encode('utf-8')).hexdigest()[:16]
    home = Path(folder).resolve() / key
    (home / '10.0').mkdir(parents=True, exist_ok=True)
    for name, text in tables.items():
        if not (home / '10.0' / name).is_file():
            part = home / '10.0' / f'{name}.{uuid.uuid4().hex}'          # process numbers repeat between containers
            part.write_text(text, encoding='utf-8', newline='\n')
            part.replace(home / '10.0' / name)              # two builds may do this at once
    before = os.environ.get('KICAD_CONFIG_HOME')
    os.environ['KICAD_CONFIG_HOME'] = str(home)
    try:
        yield
    finally:
        if before is None:
            del os.environ['KICAD_CONFIG_HOME']
        else:
            os.environ['KICAD_CONFIG_HOME'] = before


def stock_libraries(folder):
    """All of KiCad's own libraries, where nobody has opened KiCad yet: it writes the user's tables on its first start, and without
    them it warns about the library of every part. With tables, nothing changes. They are not written for the user: KiCad would
    take that for its first start, and not offer to bring the settings over from an older version."""
    if all((config_dir() / name).is_file() for name in ('sym-lib-table', 'fp-lib-table')):
        return contextlib.nullcontext()
    return only_libraries(None, None, folder)


def version():
    return run('version').stdout.strip()


def parse_erc(report):
    """kicad-cli's ERC report (JSON, all severities) as {'errors', 'warnings', 'by_type'}."""
    found = [v for sheet in report.get('sheets', []) for v in sheet.get('violations', [])]
    by_type = {}
    for v in found:
        by_type[v['type']] = by_type.get(v['type'], 0) + 1
    errors = sum(v['severity'] == 'error' for v in found)
    return {'errors': errors, 'warnings': len(found) - errors, 'by_type': by_type}


def erc(sch):
    """KiCad's ERC on a schematic, all severities."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'erc.json'
        run('sch', 'erc', '--format', 'json', '--severity-all', '-o', out, sch, ok=(0, 5))
        return parse_erc(json.loads(out.read_text(encoding='utf-8')))


def parse_drc(report):
    """kicad-cli's DRC report (JSON, all severities, with schematic parity) as plain counts.

    'errors' counts rule violations of severity error; 'parity' counts every difference between
    the board and the schematic, whatever its severity (KiCad rates a missing footprint as a
    warning); 'unrouted' counts open connections. 'ok' is the gate: all three are zero.
    """
    found, parity, open_ = report.get('violations', []), report.get('schematic_parity', []), report.get('unconnected_items', [])
    by_type = {}
    for v in found + parity:
        key = f"{v['severity']}:{v['type']}"
        by_type[key] = by_type.get(key, 0) + 1
    errors = sum(v['severity'] == 'error' for v in found)
    return {'errors': errors, 'warnings': sum(v['severity'] == 'warning' for v in found), 'unrouted': len(open_),
            'parity': len(parity), 'by_type': dict(sorted(by_type.items())),
            'ok': errors == 0 and not open_ and not parity}


def render(pcb, out=None, sides=('top', 'bottom'), width=1600, height=1200):
    """Pictures of a board with its parts, from KiCad's 3D view: `<name>-top.png` and `<name>-bottom.png` next to it."""
    pcb = Path(pcb)
    files = []
    for side in sides:
        file = (Path(out) if out else pcb.parent) / f'{pcb.stem}-{side}.png'
        file.parent.mkdir(parents=True, exist_ok=True)
        run('pcb', 'render', '--side', side, '--width', width, '--height', height, '--background', 'opaque', '-o', file, pcb)
        files.append(file)
    return files


def drc_report(pcb, parity=True, refill=False, save=False):
    """KiCad's raw DRC report of a board, all severities. `refill` fills the zones first; `save` keeps that fill."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'drc.json'
        flags = ['--schematic-parity'] if parity else []
        flags += ['--refill-zones'] if refill or save else []
        flags += ['--save-board'] if save else []
        run('pcb', 'drc', '--severity-all', *flags, '--format', 'json', '-o', out, pcb, ok=(0, 5))
        return json.loads(out.read_text(encoding='utf-8'))


def drc(pcb, parity=True, refill=False):
    """KiCad's DRC on a board, all severities, with schematic parity unless `parity=False`.

    The counts of parse_drc, and in KiCad's words 'lines', what fails (the first ten of each kind), and
    'warning_lines', what does not.
    """
    report = drc_report(pcb, parity, refill)
    return {**parse_drc(report), 'lines': describe_drc(report, limit=10), 'warning_lines': describe_warnings(report)}


def describe_drc(report, limit=30):
    """The errors, parity differences and open connections of a raw DRC report as text lines."""
    lines = []
    for kind, items in (('error', [v for v in report.get('violations', []) if v['severity'] == 'error']),
                        ('parity', report.get('schematic_parity', [])), ('unrouted', report.get('unconnected_items', []))):
        for v in items[:limit]:
            what = ' / '.join(i.get('description', '') for i in v.get('items', [])) or v.get('description', '')
            lines.append(f"{kind} {v.get('type', '')}: {what}")
        if len(items) > limit:
            lines.append(f'{kind}: {len(items) - limit} more')
    return lines


def describe_warnings(report, limit=4):
    """The warnings of a raw DRC report, one line per kind: 'silk_edge_clearance (2): Segment of J1 on F.Silkscreen'."""
    kinds = {}
    for v in report.get('violations', []):
        if v['severity'] == 'warning':
            what = ' / '.join(i.get('description', '') for i in v.get('items', []))
            kinds.setdefault(v['type'], []).append(what)
    lines = []
    for kind, found in sorted(kinds.items()):
        named = list(dict.fromkeys(filter(None, found)))
        more = f'; and {len(named) - limit} more' if len(named) > limit else ''
        lines.append(f'{kind} ({len(found)})' + (': ' if named else '') + '; '.join(named[:limit]) + more)
    return lines


def netlist_xml(sch):
    """KiCad's exported netlist (kicadxml) as an element tree root."""
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / 'netlist.xml'
        run('sch', 'export', 'netlist', '--format', 'kicadxml', '-o', out, sch)
        return ET.parse(out).getroot()


def parse_nets(root, unconnected=False):
    """{full net name: sorted [(ref, pin)]}. KiCad's `unconnected-*` nets are left out by default."""
    nets = {}
    for net in root.iter('net'):
        name = net.get('name', '')
        if name.startswith('unconnected-') and not unconnected:
            continue
        nets[name] = sorted((n.get('ref'), n.get('pin')) for n in net.iter('node'))
    return nets


def parse_components(root):
    """{ref: {lib_id, value, footprint, sheet, fields}}."""
    comps = {}
    for c in root.iter('comp'):
        src = c.find('libsource')
        sheet = c.find('sheetpath')
        comps[c.get('ref')] = {
            'lib_id': f"{src.get('lib')}:{src.get('part')}" if src is not None else '',
            'value': c.findtext('value') or '', 'footprint': c.findtext('footprint') or '',
            'sheet': sheet.get('names') if sheet is not None else '/',
            'fields': {f.get('name'): f.text or '' for f in c.iter('field')}}
    return comps


def parse_board_parts(root):
    """What a board needs from the netlist: {ref: {value, footprint, fields, path, sheetname, sheetfile, pins}}.

    `path` is the symbol's place in the hierarchy (sheet identifiers, then its own): a footprint that
    carries it is linked to its symbol, which is what KiCad's schematic-parity check and "Update PCB
    from Schematic" go by. `pins` maps a pad number to KiCad's full net name; `exclude_from_bom` and
    `dnp` are the symbol's attributes, which the footprint has to repeat. Parts without a footprint
    (power symbols, flags) are left out.
    """
    parts = {}
    for c in root.iter('comp'):
        ref, footprint = c.get('ref'), c.findtext('footprint') or ''
        if ref.startswith('#') or not footprint:
            continue
        props = {p.get('name'): p.get('value') or '' for p in c.iter('property')}
        sheet = c.find('sheetpath')
        parts[ref] = {'value': c.findtext('value') or '', 'footprint': footprint,
                      'fields': {f.get('name'): f.text or '' for f in c.iter('field')},
                      'path': (sheet.get('tstamps') if sheet is not None else '/') + (c.findtext('tstamps') or ''),
                      'sheetname': props.get('Sheetname', ''), 'sheetfile': props.get('Sheetfile', ''), 'pins': {},
                      'exclude_from_bom': 'exclude_from_bom' in props, 'dnp': 'dnp' in props}
    for net in root.iter('net'):
        for node in net.iter('node'):
            if node.get('ref') in parts:
                parts[node.get('ref')]['pins'][node.get('pin')] = board_net(net.get('name', ''))
    return parts


def board_net(name):
    """The name KiCad gives a netlist net on the board.

    The netlist writes an open pin's net with the pin's name as it is, 'unconnected-(J1-SWO/TDO-Pad6)';
    on the board KiCad escapes the '/' (it separates sheets in a net name), and the schematic-parity
    check reports the plain spelling as a different net. Other nets keep their '/': there it is
    the sheet path.
    """
    if name.startswith('unconnected-(') and name.endswith(')'):
        return 'unconnected-(' + name[len('unconnected-('):-1].replace('/', '{slash}') + ')'
    return name


def board_parts(sch):
    return parse_board_parts(netlist_xml(sch))


def netlist(sch, unconnected=False):
    return parse_nets(netlist_xml(sch), unconnected)


def components(sch):
    return parse_components(netlist_xml(sch))


def footprint_dir():
    """KiCad's stock footprint libraries: $KICAD10_FOOTPRINT_DIR, else next to the configured binaries."""
    if os.environ.get('KICAD10_FOOTPRINT_DIR'):
        return Path(os.environ['KICAD10_FOOTPRINT_DIR'])
    return config.kicad_share() / 'footprints'


def footprint_libraries(project_dir):
    """{nickname: folder} of the project's own footprint libraries, read from its fp-lib-table."""
    table = Path(project_dir) / 'fp-lib-table'
    if not table.is_file():
        return {}
    found = re.findall(r'\(lib\s*\(name "([^"]+)"\).*?\(uri "([^"]+)"\)', table.read_text(encoding='utf-8'), re.S)
    return {name: Path(uri.replace('${KIPRJMOD}', str(Path(project_dir)))) for name, uri in found}


def footprint_text(footprint):
    """The .kicad_mod file of a stock footprint given as 'Library:Name'."""
    lib, _, name = footprint.partition(':')
    path = footprint_dir() / f'{lib}.pretty' / f'{name}.kicad_mod'
    if not path.is_file():
        raise KiCadError(f'footprint {footprint} not found at {path}')
    return path.read_text(encoding='utf-8')


def footprint_pads(footprint):
    """Pad names of a stock footprint given as 'Library:Name'. Unnamed (mechanical) pads are left out."""
    return set(re.findall(r'\(pad "([^"]+)"', footprint_text(footprint)))


def footprint_has_no_body(footprint):
    """True for a hole or a test pad: KiCad leaves it out of the placement files, so nobody looks for its body."""
    return bool(re.search(r'\(attr [^)]*exclude_from_pos_files', footprint_text(footprint)))


def footprint_model(footprint):
    """The STEP file of a stock footprint's 3D model, or None when KiCad has none: the STEP export then lacks the part."""
    models = footprint_dir().parent / '3dmodels'
    for name in re.findall(r'\(model "\$\{KICAD\d*_3DMODEL_DIR\}/([^"]+)"', footprint_text(footprint)):
        for file in (models / name, *((models / name).with_suffix(s) for s in ('.step', '.stp'))):
            if file.suffix.lower() in ('.step', '.stp') and file.is_file():
                return file
    return None

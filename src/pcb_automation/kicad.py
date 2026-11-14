"""KiCad 10 as the judge: ERC and the netlist, read from kicad-cli directly.

Each `parse_*` function turns one kicad-cli report into plain data and needs no KiCad, so it is
tested everywhere. The functions that run kicad-cli are tested where KiCad is installed.
DRC joins in phase 3, with the first board.
"""

import json
import os
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

from . import config


class KiCadError(RuntimeError):
    pass


def run(*args, ok=(0,), env=None):
    """Run kicad-cli. Any exit code outside `ok` raises KiCadError with kicad-cli's own output."""
    r = subprocess.run([str(config.kicad_cli()), *map(str, args)], capture_output=True, text=True, env=env,
                       stdin=subprocess.DEVNULL)     # no inherited stdin: it may be closed (services, test runners)
    if r.returncode not in ok:
        raise KiCadError(f'kicad-cli {" ".join(map(str, args[:3]))} failed ({r.returncode}):\n{r.stdout}\n{r.stderr}')
    return r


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


def netlist(sch, unconnected=False):
    return parse_nets(netlist_xml(sch), unconnected)


def components(sch):
    return parse_components(netlist_xml(sch))


def footprint_dir():
    """KiCad's stock footprint libraries: $KICAD10_FOOTPRINT_DIR, else next to the configured binaries."""
    if os.environ.get('KICAD10_FOOTPRINT_DIR'):
        return Path(os.environ['KICAD10_FOOTPRINT_DIR'])
    return config.kicad_cli().parent.parent / 'share' / 'kicad' / 'footprints'


def footprint_pads(footprint):
    """Pad names of a stock footprint given as 'Library:Name'. Unnamed (mechanical) pads are left out."""
    lib, _, name = footprint.partition(':')
    path = footprint_dir() / f'{lib}.pretty' / f'{name}.kicad_mod'
    if not path.is_file():
        raise KiCadError(f'footprint {footprint} not found at {path}')
    return set(re.findall(r'\(pad "([^"]+)"', path.read_text(encoding='utf-8')))

"""Shared helpers for the phase 0 experiments.

Run every experiment with the isolated Copper environment's Python (KiCad's Python + the pinned
Copper wheel; see docs/evaluation.md, "Setup"). Machine paths come from local.toml or environment
variables, never from this file.

KiCad is the judge everywhere: ERC, DRC and the netlist are read from kicad-cli directly here, not
from Copper, so Copper's own reports can be compared with an independent witness.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import tomllib
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
_ENV = {('kicad', 'bin'): 'KICAD_BIN', ('ic_tester', 'repo'): 'IC_TESTER_REPO',
        ('freerouting', 'jar'): 'FREEROUTING_JAR', ('freerouting', 'java'): 'FREEROUTING_JAVA',
        ('scratch', 'dir'): 'PCBA_SCRATCH'}


def setting(section, key, default=None):
    if os.environ.get(_ENV[(section, key)]):
        return os.environ[_ENV[(section, key)]]
    local = ROOT / 'local.toml'
    data = tomllib.loads(local.read_text(encoding='utf-8')) if local.exists() else {}
    value = data.get(section, {}).get(key) or default
    if value is None:
        sys.exit(f'set [{section}] {key} in local.toml (see local.example.toml) or {_ENV[(section, key)]}')
    return os.path.expanduser(value)


KICAD_BIN = Path(setting('kicad', 'bin'))
CLI = str(KICAD_BIN / ('kicad-cli.exe' if os.name == 'nt' else 'kicad-cli'))
SCRATCH = (ROOT / setting('scratch', 'dir', '.scratch')).resolve()
RESULTS = SCRATCH / 'results'
NAME = 'ic-tester'


def source_project():
    return Path(setting('ic_tester', 'repo')) / 'hardware' / NAME


def fresh_copy(name):
    """A clean copy of the ic-tester KiCad project in the scratch folder. The source is only read."""
    dst = SCRATCH / 'work' / name
    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(source_project(), dst, ignore=shutil.ignore_patterns('out', '*.lck', '*-backups'))
    return dst


def copper_env():
    """Keep Copper inside the scratch folder and off the network, on KiCad 10."""
    os.environ['COPPER_HOME'] = str(SCRATCH / 'copper-home')
    os.environ['COPPER_OFFLINE'] = '1'
    os.environ['COPPER_NO_UPDATE_CHECK'] = '1'
    os.environ['COPPER_LEDGER'] = '0'
    os.environ['COPPER_KICAD_CLI'] = CLI
    os.environ.setdefault('COPPER_DEBUG', '1')
    _seed_probe_configs()


def _seed_probe_configs():
    """Work around a kicad-cli 10.0.3 crash that Copper 1.1.0 runs into (docs/evaluation.md, finding F1).

    Copper asks kicad-cli for its version and its --help texts with KICAD_CONFIG_HOME pointing at an
    empty throw-away folder. kicad-cli 10.0.3 dies with an access violation when that folder has no
    sym-lib-table and fp-lib-table, so Copper concludes "kicad-cli does not run". Copper's code is
    left alone: the throw-away folders it creates get two empty library tables.
    """
    import tempfile
    if getattr(tempfile.mkdtemp, '_seeded', False):
        return
    plain = tempfile.mkdtemp
    series = KICAD_BIN.parent.name          # "10.0": KiCad appends it to KICAD_CONFIG_HOME itself

    def mkdtemp(suffix=None, prefix=None, dir=None):
        path = plain(suffix, prefix, dir)
        if prefix == 'copper-kicad-probe-':
            cfg = Path(path) / series
            cfg.mkdir()
            (cfg / 'sym-lib-table').write_text('(sym_lib_table\n\t(version 7)\n)\n', encoding='utf-8')
            (cfg / 'fp-lib-table').write_text('(fp_lib_table\n\t(version 7)\n)\n', encoding='utf-8')
        return path

    mkdtemp._seeded = True
    tempfile.mkdtemp = mkdtemp


def tool(name, /, _progress=None, **args):
    """Call one Copper MCP tool in-process. Returns (ok, payload, seconds)."""
    copper_env()
    import copper_kicad.tools  # noqa: F401  (registers the tools)
    from copper_kicad.mcp import registry
    t0 = time.time()
    out = registry.call_tool(name, args, progress=_progress)
    payload = out.get('structuredContent')
    if payload is None:
        payload = {'text': '\n'.join(c.get('text', '') for c in out.get('content', []) if c.get('type') == 'text')}
    return not out.get('isError'), payload, round(time.time() - t0, 1)


def kicad_cli(*args, ok=(0,)):
    r = subprocess.run([CLI, *map(str, args)], capture_output=True, text=True)
    if r.returncode not in ok:
        sys.exit(f'kicad-cli {" ".join(map(str, args[:3]))} failed ({r.returncode}):\n{r.stdout}\n{r.stderr}')
    return r


def _tmp(name):
    d = SCRATCH / 'tmp'
    d.mkdir(parents=True, exist_ok=True)
    return d / name


def erc(project, name=NAME):
    """KiCad's ERC, all severities: {'errors', 'warnings', 'by_type'}."""
    report = _tmp('erc.json')
    kicad_cli('sch', 'erc', '--format', 'json', '--severity-all', '-o', report, project / f'{name}.kicad_sch', ok=(0, 5))
    found = [v for s in json.loads(report.read_text(encoding='utf-8'))['sheets'] for v in s['violations']]
    by_type = {}
    for v in found:
        by_type[v['type']] = by_type.get(v['type'], 0) + 1
    return {'errors': sum(v['severity'] == 'error' for v in found),
            'warnings': sum(v['severity'] != 'error' for v in found), 'by_type': by_type}


def drc(project, pcb=None):
    """KiCad's DRC, all severities, with schematic parity."""
    report = _tmp('drc.json')
    kicad_cli('pcb', 'drc', '--severity-all', '--schematic-parity', '--format', 'json', '-o', report,
              pcb or project / f'{NAME}.kicad_pcb', ok=(0, 5))
    d = json.loads(report.read_text(encoding='utf-8'))
    items = d['violations'] + d.get('schematic_parity', [])
    by_type = {}
    for v in items:
        key = f"{v['severity']}:{v['type']}"
        by_type[key] = by_type.get(key, 0) + 1
    return {'errors': sum(v['severity'] == 'error' for v in items),
            'warnings': sum(v['severity'] != 'error' for v in items),
            'unrouted': len(d.get('unconnected_items', [])),
            'parity_items': len(d.get('schematic_parity', [])), 'by_type': by_type}


def _netlist_xml(project, name):
    out = _tmp('netlist.xml')
    kicad_cli('sch', 'export', 'netlist', '--format', 'kicadxml', '-o', out, project / f'{name}.kicad_sch')
    return ET.parse(out).getroot()


def netlist(project, name=NAME, unconnected=False):
    """KiCad's exported netlist as {full net name: sorted [(ref, pin)]}; unconnected-* nets left out by default."""
    nets = {}
    for net in _netlist_xml(project, name).iter('net'):
        if net.get('name', '').startswith('unconnected-') and not unconnected:
            continue
        nets[net.get('name')] = sorted((n.get('ref'), n.get('pin')) for n in net.iter('node'))
    return nets


def components(project, name=NAME):
    """KiCad's component list: {ref: {lib_id, value, footprint, sheet, fields}}."""
    comps = {}
    for c in _netlist_xml(project, name).iter('comp'):
        src = c.find('libsource')
        sheet = c.find('sheetpath')
        comps[c.get('ref')] = {
            'lib_id': f"{src.get('lib')}:{src.get('part')}", 'value': c.findtext('value') or '',
            'footprint': c.findtext('footprint') or '', 'sheet': sheet.get('names') if sheet is not None else '/',
            'fields': {f.get('name'): f.text or '' for f in c.iter('field')}}
    return comps


def parity(project, expected_file=None, name=NAME, expected=None):
    """Pin-for-pin comparison of KiCad's netlist with the declared one (expected_nets.json).

    Same rule as ic-tester's check_schematic.py: nets are matched by the last segment of their
    hierarchical name and power-symbol pins (#PWR...) are ignored.
    """
    got = {k.rsplit('/', 1)[-1]: v for k, v in netlist(project, name).items()}
    if expected is None:
        expected = json.loads((expected_file or project / 'expected_nets.json').read_text())
    expected = {k: sorted(tuple(x) for x in v) for k, v in expected.items()}
    diffs = []
    for name in sorted(set(expected) | set(got)):
        e = {n for n in expected.get(name, []) if not n[0].startswith('#')}
        g = {n for n in got.get(name, []) if not n[0].startswith('#')}
        if e != g:
            diffs.append({'net': name, 'missing': sorted(e - g), 'extra': sorted(g - e)})
    return {'expected_nets': len(expected), 'exported_nets': len(got), 'differences': len(diffs), 'diffs': diffs[:20]}


def save(name, obj):
    RESULTS.mkdir(parents=True, exist_ok=True)
    path = RESULTS / f'{name}.json'
    path.write_text(json.dumps(obj, indent=1, default=str), encoding='utf-8')
    return path


def show(title, obj):
    print(f'--- {title}')
    print(json.dumps(obj, indent=1, default=str)[:6000])

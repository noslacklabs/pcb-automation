"""Intent parity: KiCad's exported netlist against the declared one, pin for pin.

The rule is the one of ic-tester's check_schematic.py: a net is matched by the last segment of its
hierarchical name, and power-symbol pins (#PWR..., #FLG...) are ignored. One addition: a declared
net that KiCad exports as several separate nets of the same short name is a difference, not a match.
"""

import json
import re
import shutil
import tempfile
from pathlib import Path

from . import kicad


def load_expected(path):
    """An expected_nets.json: {net: [[ref, pin], ...]}."""
    return json.loads(Path(path).read_text(encoding='utf-8'))


def _pins(nodes):
    return {(str(ref), str(pin)) for ref, pin in nodes if not str(ref).startswith('#')}


def compare(expected, exported):
    """Compare two netlists given as {net: [(ref, pin), ...]}. `exported` carries KiCad's full net names.

    Returns {'expected_nets', 'exported_nets', 'differences', 'diffs'}; each diff names the net, the
    pins that are `missing` from KiCad's net and the `extra` ones in it, and `split` lists KiCad's
    net names when one declared net came out as several.
    """
    got, full_names = {}, {}
    for full, nodes in exported.items():
        short = full.rsplit('/', 1)[-1]
        got.setdefault(short, set()).update(_pins(nodes))
        full_names.setdefault(short, []).append(full)
    want = {net: _pins(nodes) for net, nodes in expected.items()}
    diffs = []
    for net in sorted(set(want) | set(got)):
        e, g = want.get(net, set()), got.get(net, set())
        split = sorted(full_names.get(net, [])) if len(full_names.get(net, [])) > 1 else []
        if e != g or split:
            diffs.append({'net': net, 'missing': sorted(e - g), 'extra': sorted(g - e), 'split': split})
    return {'expected_nets': len(want), 'exported_nets': len(exported), 'differences': len(diffs), 'diffs': diffs}


def check(sch, expected):
    """Export the netlist of a schematic with kicad-cli and compare it with `expected` (a dict or a file)."""
    if not isinstance(expected, dict):
        expected = load_expected(expected)
    return compare(expected, kicad.netlist(sch))


def describe(result):
    """The comparison as text lines: one summary line, then one line per differing net."""
    lines = [f"{result['expected_nets']} declared nets, {result['exported_nets']} in KiCad's netlist, "
             f"{result['differences']} differ"]
    width = max((len(d['net']) for d in result['diffs']), default=0)
    for d in result['diffs']:
        said = []
        if d['missing']:
            said.append('KiCad lacks ' + ' '.join(f'{r}.{p}' for r, p in d['missing']))
        if d['extra']:
            said.append('KiCad adds ' + ' '.join(f'{r}.{p}' for r, p in d['extra']))
        if d['split']:
            said.append('one net declared, KiCad has ' + ' and '.join(d['split']))
        lines.append(f"  {d['net']:<{width}}  " + '; '.join(said))
    return lines


_LABEL = re.compile(r'\((label|global_label|hierarchical_label) "((?:[^"\\]|\\.)*)"')
_PROJECT_FILES = ('.kicad_sch', '.kicad_pro', '.kicad_sym')


def corrupt(sch, work):
    """Copy the schematic's project into the folder `work` and rename one net label in the copy.

    Returns (the copy of `sch`, a description of the change). The source is only read.
    """
    sch, work = Path(sch), Path(work)
    for src in sorted(sch.parent.rglob('*')):
        rel = src.relative_to(sch.parent)
        hidden = any(part.startswith('.') or part.endswith('-backups') for part in rel.parts)
        if src.is_file() and not hidden and (src.suffix in _PROJECT_FILES or src.name == 'sym-lib-table'):
            (work / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, work / rel)
    for file in sorted(work.rglob('*.kicad_sch')):
        text = file.read_text(encoding='utf-8')
        found = _LABEL.search(text)
        if found:
            kind, name = found.groups()
            file.write_text(text[:found.start()] + f'({kind} "{name}_CORRUPTED"' + text[found.end():],
                            encoding='utf-8', newline='\n')
            return work / sch.name, {'file': str(file.relative_to(work)), 'label': name, 'renamed_to': f'{name}_CORRUPTED'}
    raise ValueError(f'no net label to corrupt in {sch.parent}: the mutation test cannot run on this schematic')


def mutation_test(sch, expected):
    """Show that the check is not vacuous on this schematic: one label renamed in a copy must fail it."""
    with tempfile.TemporaryDirectory() as work:
        copy, change = corrupt(sch, work)
        result = check(copy, expected)
    return {**change, 'differences': result['differences'], 'diffs': result['diffs'], 'caught': result['differences'] > 0}

"""Intent parity: KiCad's exported netlist against the declared one, pin for pin.

The rule is the one of ic-tester's check_schematic.py: a net is matched by the last segment of its
hierarchical name, and power-symbol pins (#PWR..., #FLG...) are ignored. One addition: a declared
net that KiCad exports as several separate nets of the same short name is a difference, not a match.
"""

import json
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

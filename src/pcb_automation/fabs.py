"""Fabs: what a board house can make and what files it wants, as data.

    fab = fabs.load('jlcpcb')                       # 'pcbway', 'oshpark', or 'my_fab.json' next to the board script
    fabs.problems(setup, fab)                       # what in a board's SETUP the fab cannot make
    formats = fabs.formats(fab)                     # the files: BOM and placement columns, drill files, part numbers

A fab is described in two places:

- the numbers are ours, in data/fabs.json. `limits` and `pads` are the fab's own published minimums, with
  the pages they were read from (`source`) and the date (`checked`). `rules` and `vias` are what a board gets when
  its script says nothing: at or above the limits, away from the edge of what the fab can do;
- the file formats come from Copper's fab profile of the same name (copper.fab_profile): BOM columns, placement
  format, drill files, the part-number field, whether the fab assembles, the rotation table. What data/fabs.json
  gives for `bom`, `placement`, `gerber` or `drill` goes on top.

A JSON file of the board's own has the same keys and names the fab it starts from: {"extends": "pcbway", ...}.

A board may be stricter than its fab, not looser. Three checks see to that: `problems` compares the numbers a
script gives; the board's own rules (Board.setup) hold for everything on it; and `custom_rules` writes what KiCad's
board setup cannot say (pads apart from vias) into the custom rules file, as errors. KiCad by itself rates two holes
too close to each other as a warning.
"""

import copy
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / 'data' / 'fabs.json'
DEFAULT = 'jlcpcb'
WORDS = {'min_track': 'track width', 'min_clearance': 'clearance', 'min_via': 'via diameter', 'min_drill': 'via hole',
         'copper_edge': 'copper to board edge', 'hole_to_hole': 'hole to hole', 'hole_clearance': 'hole to copper'}
LAYERED = ('rules', 'limits', 'pads', 'vias')
EPS = 1e-6


class FabError(RuntimeError):
    pass


def names():
    return sorted(json.loads(DATA.read_text(encoding='utf-8')))


def _merge(base, over):
    """`over` on top of `base`: dicts key by key, everything else replaced."""
    out = copy.deepcopy(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else copy.deepcopy(v)
    return out


def load(name=None, folder=None, layers=2):
    """The fab `name` (default JLCPCB) for a board of `layers` copper layers.

    `name` is one of names(), or a JSON file relative to `folder`. The result has `name`, `profile` (the Copper
    profile its formats come from) and the keys of data/fabs.json, the `multilayer` figures already applied.
    """
    name = str(name or DEFAULT)
    known = json.loads(DATA.read_text(encoding='utf-8'))
    if name.endswith('.json'):
        path = Path(folder or '.') / name
        if not path.is_file():
            raise FabError(f'no fab file at {path}')
        try:
            own = json.loads(path.read_text(encoding='utf-8'))
        except ValueError as error:
            raise FabError(f'{path.name} is not valid JSON: {error}') from error
        start = own.pop('extends', None)
        if start not in known:
            raise FabError(f'{path.name} must name the fab it starts from: "extends" one of {", ".join(sorted(known))}')
        unknown = sorted(set(own) - {k for f in known.values() for k in f} - {'gerber', 'drill'})
        if unknown:
            raise FabError(f'{path.name}: unknown keys: {", ".join(unknown)}')
        fab = _merge(known[start], own)
        if 'label' not in own:
            fab['label'] = path.stem
        fab.update(name=path.stem, profile=start)
    elif name in known:
        fab = {**known[name], 'name': name, 'profile': name}
    else:
        raise FabError(f'unknown fab {name!r}; known: {", ".join(sorted(known))}, or a .json file next to the board script')
    more = fab.pop('multilayer', {})
    if layers > 2:
        fab = _merge(fab, {k: v for k, v in more.items() if k in LAYERED})
    fab['layers'] = layers
    return fab


def setup(given, fab):
    """A board's SETUP with the fab's design rules where the script gives none."""
    given = dict(given or {})
    given['rules'] = {**fab['rules'], **(given.get('rules') or {})}
    return given


def problems(given, fab):
    """What a board's SETUP asks for below the fab's published minimums, as text lines."""
    limits, found = fab['limits'], []

    def below(value, key, where):
        if key in limits and value < limits[key] - EPS:
            found.append(f'{where}: {WORDS[key]} {value:g} mm, {fab["label"]} makes {limits[key]:g} mm or more')

    rules = (given or {}).get('rules') or {}
    for key, value in rules.items():
        if key in WORDS:                       # an unknown key is refused by Board.setup
            below(value, key, 'rules')
    for name, (track, clearance, via, drill) in ((given or {}).get('netclasses') or {}).items():
        where = f'net class {name}'
        below(track, 'min_track', where)
        below(clearance, 'min_clearance', where)
        below(via, 'min_via', where)
        below(drill, 'min_drill', where)
        ring = (via - drill) / 2
        if ring < limits.get('via_ring', 0) - EPS:
            found.append(f'{where}: a {via:g}/{drill:g} mm via has a {ring:g} mm ring, '
                         f'{fab["label"]} makes {limits["via_ring"]:g} mm or more')
    return found


def custom_rules(fab, own=None):
    """The board's custom rules file: the script's own rules, then the fab's, which win where both speak (KiCad takes
    the last rule that matches). Holes too close to each other become errors here."""
    limits, pads, label = fab['limits'], fab.get('pads', {}), fab['label']
    rules = []

    def rule(what, constraint, mm, condition, severity='error', layer=None):
        rules.append(f'(rule "{label}: {what}"\n    (severity {severity})\n' + (f'    (layer {layer})\n' if layer else '')
                     + f'    (condition "{condition}")\n    (constraint {constraint} (min {mm:g}mm)))')

    via, pad, plated = "A.Type == 'Via'", "A.Type == 'Pad'", "A.Type == 'Pad' && A.Pad_Type == 'Through-hole'"
    if 'hole_to_hole' in limits:
        rule('hole to hole', 'hole_to_hole', limits['hole_to_hole'], f"{via} || B.Type == 'Via'")
    if 'hole_to_hole' in pads:
        rule('pad hole to pad hole', 'hole_to_hole', pads['hole_to_hole'], f"{pad} && B.Type == 'Pad'")
    if limits.get('via_ring'):
        rule('ring of a via', 'annular_width', limits['via_ring'], via)
    if 'ring' in pads:
        rule('ring of a plated pad', 'annular_width', pads['ring'], plated)
    if 'hole_clearance' in pads:
        rule('plated pad hole to copper', 'hole_clearance', pads['hole_clearance'], plated)
    if 'hole_clearance_inner' in pads:
        rule('plated pad hole to inner copper', 'hole_clearance', pads['hole_clearance_inner'], plated, layer='inner')
    rule('silkscreen text height', 'text_height', fab['silk']['height'],
         "A.Layer == 'F.Silkscreen' || A.Layer == 'B.Silkscreen'", severity='warning')
    text = (own or '(version 1)').rstrip('\n')
    return text + f'\n\n# {label}, from {", ".join(fab.get("source", []))} ({fab.get("checked", "no date")})\n' + '\n'.join(rules) + '\n'


def extra_cost(fab, vias):
    """What the fab charges more for, as text lines. `vias` is [(diameter, hole, count)] in mm."""
    found = []
    for case in fab.get('extra_cost', []):
        hit = [(d, h, n) for d, h, n in vias if h < case.get('drill_below', 1e9) - EPS and d < case.get('via_below', 1e9) - EPS]
        if hit:
            found.append(f'{fab["label"]} charges extra for {case["why"]}: {sum(n for _, _, n in hit)} vias ('
                         + ', '.join(f'{d:g}/{h:g} mm' for d, h, _ in hit) + ')')
    return found


def formats(fab):
    """How the fab wants its files, from Copper's profile with the fab's own settings on top."""
    from . import copper
    p = copper.fab_profile(fab['profile'])
    placement = {'columns': p['placement'].get('columns') if p['placement'].get('format') == 'columns' else None,
                 'layer_names': p['placement'].get('layer_names') or {'top': 'top', 'bottom': 'bottom'},
                 'rotations': bool((p['placement'].get('rotation') or {}).get('table')), 'smd_only': False}
    return {'assembles': bool(p['assembly'].get('offered')), 'part_field': p['bom'].get('part_field'),
            'part_label': p['bom'].get('part_label') or 'part number',
            'bom': fab.get('bom') or p['bom']['columns'], 'placement': {**placement, **fab.get('placement', {})},
            'gerber': {'subtract_soldermask': bool(p['gerber'].get('subtract_soldermask')), **fab.get('gerber', {})},
            'drill': {'separate': bool(p['drill'].get('separate_th')), **fab.get('drill', {})}}

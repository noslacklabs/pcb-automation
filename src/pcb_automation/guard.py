"""Guard: nobody takes the judge's rules away quietly.

KiCad decides, by rules that are stored in files next to the board: how severe each kind of finding is, which findings are
excluded, the smallest track, the custom rules of the fab. A layout script is ordinary Python with KiCad's API in its hands,
and anything can edit a file between two stages. So two things are looked after here:

- `problems`: the stored rules are compared with the ones this engine writes. Anything weaker fails the gate.
- `relaxed`: what a board script may leave out of a check by design (parts nobody fits, allowed overlaps, ratings it vouches
  for) is legitimate and is listed in the report, so that a person sees it.
"""

import hashlib
import json
import re
from pathlib import Path

from . import ampacity, fabs

SEVERITIES = Path(__file__).resolve().parent / 'data' / 'severities.json'
RANK = {'ignore': 0, 'warning': 1, 'error': 2}
# SETUP's words for the rules of KiCad's board setup, as the project file names them
STORED = {'min_track': 'min_track_width', 'min_clearance': 'min_clearance', 'min_via': 'min_via_diameter',
          'min_drill': 'min_through_hole_diameter', 'copper_edge': 'min_copper_edge_clearance',
          'hole_to_hole': 'min_hole_to_hole', 'hole_clearance': 'min_hole_clearance'}
_RULE = re.compile(r'\(rule\s+(?:"((?:[^"\\]|\\.)*)"|([^\s()]+))')
_OFF = re.compile(r'\(\s*severity\s+(ignore|exclusion|warning)\s*\)')


def problems(project, rules=None, dru=None):
    """What in a KiCad project is weaker than this engine wrote it, as text lines. `project` is the .kicad_pro; `rules` the
    design rules of the board's setup in mm, `dru` the text its custom rules file must have."""
    project, found = Path(project), []
    data = json.loads(project.read_text(encoding='utf-8')) if project.is_file() else {}
    design = (data.get('board') or {}).get('design_settings') or {}
    now = design.get('rule_severities') or {}
    for kind, was in json.loads(SEVERITIES.read_text(encoding='utf-8'))['drc'].items():
        if RANK.get(now.get(kind, was), 2) < RANK[was]:
            found.append(f"KiCad's DRC was told to treat {kind} as {now[kind]} (it is {'an' if was == 'error' else 'a'} {was})")
    if design.get('drc_exclusions'):
        found.append(f"{len(design['drc_exclusions'])} DRC findings are excluded in the project file")
    erc = data.get('erc') or {}
    if erc.get('erc_exclusions'):
        found.append(f"{len(erc['erc_exclusions'])} ERC findings are excluded in the project file")
    if erc.get('rule_severities'):
        found.append('the project file has ERC severities of its own')
    stored = design.get('rules') or {}
    for key, mm in (rules or {}).items():
        have = stored.get(STORED.get(key))
        if have is not None and have < mm - fabs.EPS:
            found.append(f'the board rule for {fabs.WORDS[key]} is {have:g} mm, it was set to {mm:g} mm')
    if dru is not None:
        file = project.with_suffix('.kicad_dru')
        if not file.is_file() or file.read_text(encoding='utf-8').strip() != dru.strip():
            found.append('the custom rules file is not the one this engine wrote')
    return [f'{line}: a check may not be weakened; change the board' for line in found]


def fingerprint(file):
    """SHA-256 of a file, None when it is not there: whether the board that was judged is the one that is used."""
    return hashlib.sha256(Path(file).read_bytes()).hexdigest() if Path(file).is_file() else None


def rules_off(dru):
    """The names of a script's own custom rules that make a finding less than an error."""
    out = []
    starts = [m.start() for m in _RULE.finditer(dru or '')] + [len(dru or '')]
    for a, b in zip(starts, starts[1:]):
        if _OFF.search(dru[a:b]):
            m = _RULE.match(dru, a)
            out.append(m.group(1) or m.group(2))
    return out


def rule_names(dru):
    return [a or b for a, b in _RULE.findall(dru or '')]


def looser_fab(fab):
    """What a fab file of the board's own puts below the fab it starts from, as text lines."""
    if fab['name'] == fab['profile']:
        return []
    base, out = fabs.load(fab['profile'], layers=fab.get('layers', 2)), []
    for group in ('limits', 'pads'):
        for key, mm in base.get(group, {}).items():
            have = (fab.get(group) or {}).get(key)
            if isinstance(mm, (int, float)) and isinstance(have, (int, float)) and have < mm - fabs.EPS:
                out.append(f"{fabs.WORDS.get(key, key.replace('_', ' '))} {have:g} mm ({base['label']}: {mm:g} mm)")
    return out


def relaxed(design, fab, dru=None, currents=None, model=True):
    """What a board script leaves out of the checks or vouches for itself, as text lines for the report."""
    out = []
    if design.unassembled:
        out.append('Not fitted by the fab, so not in the BOM and not checked for a part number: ' + ', '.join(sorted(design.unassembled)) + '.')
    if design.consigned:
        out.append("Fitted without the fab's own part number (`consign`): " + ', '.join(sorted(design.consigned)) + '.')
    own = sorted({f"{n['ref']} ({n['quantity']} {n['rated']:g}, from {n['source']})" for n in design.needs if n['rated'] is not None})
    if own:
        out.append('Ratings that are the script\'s own word, unless the parts table states them: ' + '; '.join(own) + '.')
    lower = looser_fab(fab)
    if lower:
        out.append(f"{fab['label']} is the board's own fab file, and it allows less than the fab it starts from: " + '; '.join(lower)
                   + '. Check these numbers on the fab\'s page.')
    names = rule_names(dru)
    if names:
        out.append("Custom DRC rules of the script's own: " + ', '.join(names) + '.')
    thick = [f'{side} copper {currents[side]:g} um' for side, usual in (('outer', ampacity.OUTER), ('inner', ampacity.INNER))
             if isinstance((currents or {}).get(side), (int, float)) and currents[side] > usual]
    if isinstance((currents or {}).get('rise'), (int, float)) and currents['rise'] > 20:
        thick.append(f"{currents['rise']:g} degrees of heating")
    if thick:
        out.append('The current check assumes ' + ' and '.join(thick) + '.')
    if not model:
        out.append('No enclosure model: whether the board fits a box was not checked.')
    return out

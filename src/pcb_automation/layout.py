"""Layout stage: schematic -> unrouted board with the mechanics on it, the parts placed and the hand-laid copper locked.

    report = layout.build(sch, constraints, script='examples/usb_led/board.py:layout', setup={...})

The work is done in KiCad's Python (worker.py), in this order:

1. one footprint per schematic part, linked to its symbol, every pad on its net (board.Board.new);
2. stack-up, rules and net classes (`setup`, the keyword arguments of Board.setup);
3. the mechanical constraints: outline, holes, fixed parts, keep-outs (mech.apply);
4. the board's own layout script `script(board)`: it places the remaining parts and lays the recipes.

Then KiCad judges the result. The gate ('ok'): every part placed, no problem reported, no DRC
error, no difference from the schematic, and the rules KiCad judged by are the ones set here (guard.py: the layout script
runs with KiCad's API in its hands). Open connections are expected here; the route stage
closes them.
"""

import fnmatch
import json
import shutil
from pathlib import Path

from . import fabs, guard, kicad, mech, worker

REPORT = 'layout.json'


def unrouted_copy(pcb):
    """Where the layout stage keeps the unrouted board: routing/<name>.unrouted.kicad_pcb next to it."""
    pcb = Path(pcb)
    return pcb.parent / 'routing' / f'{pcb.stem}.unrouted.kicad_pcb'


def unpoured(board, planes):
    """The layers SETUP reserves for a plane on which the layout script poured nothing. A router stays off such a layer,
    and every net that counts on it stays open or gets tracks there."""
    from .board import layer_id
    zones = [z for z in board.b.Zones() if not z.GetIsRuleArea()]
    return [f"{name} is declared as a plane in SETUP and layout() pours nothing on it: board.pour(net, '{name}')"
            for name in planes if not any(z.IsOnLayer(layer_id(name)) for z in zones)]


def _build(sch, pcb, constraints, script=None, setup=None, dru=None, fab_refs=(), silk=(0.8, 0.15)):
    """The worker's side of `build`. Runs in KiCad's Python."""
    from .board import Board
    c = mech.validate(constraints)
    parts = kicad.board_parts(sch)
    on_fab = (lambda lib, name: any(fnmatch.fnmatch(f'{lib}:{name}', pattern) for pattern in fab_refs)) if fab_refs else None
    board = Board.new(pcb, parts, mech.frame(c), on_fab, silk)
    board.setup(thickness=c['thickness'], **(setup or {}))
    report = {'mech': mech.apply(board, c)}
    if script:
        report['script'] = worker.resolve(script)(board)
    for ref in board.unplaced():
        board.problems.append(f'{ref} is not placed')
    board.problems += unpoured(board, (setup or {}).get('planes') or ())
    board.save(dru)
    return {**report, **board.summary(), 'hand_laid': list(getattr(board, 'hand_laid', []))}


def build(sch, constraints, script=None, setup=None, dru=None, fab_refs=(), fab=None, log=None, timeout=900):
    """Build the unrouted board next to the schematic `sch` and judge it. Returns the report (also written as layout.json).

    `constraints` is a mech constraints file or dict; `script` a `file.py:function` or
    `module:function` called with the board; `setup` the arguments of Board.setup; `dru` the text
    of a custom rules file; `fab_refs` patterns of footprints ('Resistor_SMD:*') whose reference
    stays off the silkscreen; `fab` the board house (fabs.load): its design rules where `setup` gives none, its
    limits as custom rules, its silkscreen text.
    """
    sch = Path(sch).resolve()
    pcb = sch.with_suffix('.kicad_pcb')
    c = constraints if isinstance(constraints, dict) else mech.load(constraints)
    fab = fab or fabs.load(layers=(setup or {}).get('layers', 2))
    below = fabs.problems(setup, fab)
    if below:
        raise fabs.FabError('; '.join(below))
    setup, dru = fabs.setup(setup, fab), fabs.custom_rules(fab, dru)
    silk = [fab['silk']['height'], fab['silk']['line']]
    report = worker.call('pcb_automation.layout:_build', sch=str(sch), pcb=str(pcb), constraints=c, script=script,
                         setup=setup, dru=dru, fab_refs=list(fab_refs), silk=silk, log=log, timeout=timeout)
    report['pcb'] = str(pcb)
    report['fab'] = {'name': fab['name'], 'vias': fab['vias'], 'silk': silk}
    unrouted_copy(pcb).parent.mkdir(exist_ok=True)
    shutil.copyfile(pcb, unrouted_copy(pcb))               # the route stage can start again from here
    report['drc'] = kicad.drc(pcb)
    report['problems'] += guard.problems(pcb.with_suffix('.kicad_pro'), setup['rules'], dru)
    report['ok'] = not report['problems'] and report['drc']['errors'] == 0 and report['drc']['parity'] == 0
    (pcb.parent / REPORT).write_text(json.dumps(report, indent=1), encoding='utf-8')
    return report


def _report(pcb):
    path = Path(pcb).parent / REPORT
    return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}


def hand_laid(pcb):
    """The nets the layout stage laid in full, from its report next to the board."""
    return _report(pcb).get('hand_laid', [])


def fab_sizes(pcb):
    """The via sizes and the silkscreen text of the fab the layout stage worked for; {} when there is no report."""
    return {k: v for k, v in (_report(pcb).get('fab') or {}).items() if k in ('vias', 'silk')}

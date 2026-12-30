"""Interference stage: the board STEP inside the enclosure's CAD model, judged by the CAD kernel.

    report = interference.check(step, pos, 'examples/usb_led/enclosure.py:model', outline_box=[...])

The board STEP and the placement files come from the fab stage, in the enclosure frame (the drill
origin is the enclosure corner). The board's CAD model is a function, `model(board, **params)`, that
runs in a Python with build123d (`[cad] python` in local.toml, or the running one when it has
build123d). It gets a `BoardModel`: the board body and one body per part, matched to its reference
by position, and by side where two parts sit back to back. It returns one of

    {'items': [(label, shape), ...], 'allowed': [(a, b), ...], 'stand_ins': ['J1']}
    {'overlaps': [(a, b, mm3), ...], 'items': n, 'stand_ins': [...]}

In the first form this module looks for overlaps between every pair of items (`overlaps`); in the
second the model ran a check of its own (ic-tester's model does) and reports what it found.
`allowed` names pairs that may overlap by design (a pin in its housing): a pair is skipped when one
label contains `a` and the other `b`. `stand_ins` are the parts whose missing KiCad model the model
replaced with a body of its own.

The gate ('ok'):
- no overlap above `min_volume` (0.01 mm3) between two items that are not allowed to touch;
- the board body sits where the outline says, in the enclosure frame (a STEP exported without the
  drill origin is somewhere else, and would overlap nothing);
- every part of the placement file has a body in the STEP or a stand-in (an invisible part cannot collide);
- every body in the STEP belongs to a part in the placement file.
"""

import csv
import itertools
import time
from pathlib import Path

from . import config, worker

MIN_VOLUME = 0.01           # mm3; below this two solids only touch
MATCH = 0.02                # mm between a STEP body's origin and its part's position
PLACE = 0.1                 # mm between the board body's box and the outline's box


class BoardModel:
    """The board STEP as solids: `pcb`, the board body, and `parts`, {reference: shape}. Bottom face at z = 0."""

    def __init__(self, step, pos, assembled=None):
        from build123d import Compound, import_step
        self.step, self.pos = Path(step), Path(pos)
        self._assembled = None if assembled is None else set(assembled)
        self.rows = list(csv.DictReader(self.pos.open(encoding='utf-8')))
        self.pcb, self.parts, self.unmatched = None, {}, []
        found, bodies = {}, []
        for child in import_step(self.step).children:
            if child.label.endswith('_PCB'):
                self.pcb = Compound(child.solids()) if len(child.solids()) > 1 else child.solids()[0]
            else:
                bodies.append(child)
        for child in bodies:
            p = child.location.position
            row = self._row(p)
            if row is None:
                self.unmatched.append(f'{child.label} at ({p.X:.2f}, {p.Y:.2f})')
                continue
            found.setdefault(row['Ref'], []).extend(child.solids())
        for ref, solids in found.items():
            self.parts[ref] = solids[0] if len(solids) == 1 else Compound(solids)
        self.values = {r['Ref']: r['Val'] for r in self.rows}

    def _row(self, p):
        """The placement-file row of a body at `p`: the part at that position, and of two parts back to back the
        one on the body's side of the board."""
        def off(row):
            return abs(float(row['PosX']) - p.X) + abs(float(row['PosY']) - p.Y)

        near = sorted((r for r in self.rows if off(r) <= MATCH), key=off)
        if len({r['Side'] for r in near}) > 1 and self.pcb is not None:
            bb = self.pcb.bounding_box()
            side = 'top' if p.Z > (bb.min.Z + bb.max.Z) / 2 else 'bottom'
            near = [r for r in near if r['Side'] == side]
        return near[0] if near else None

    def assembled(self):
        """The references that are fitted (the fab stage's list), or every part when there is no list."""
        return set(self.values) if self._assembled is None else set(self._assembled)

    def items(self, z=0.0, board_label='Main PCB'):
        """The board and its parts as (label, shape), moved up by `z`. A part's label is 'ref value'."""
        from build123d import Pos
        up = Pos(0, 0, z)
        out = [(board_label, up * self.pcb)] if self.pcb is not None else []
        out += [(f'{ref} {self.values.get(ref, "")}'.strip(), up * shape) for ref, shape in sorted(self.parts.items())]
        return out

    def box(self):
        bb = self.pcb.bounding_box()
        return [round(v, 4) for v in (bb.min.X, bb.min.Y, bb.max.X, bb.max.Y)]


def boxes_meet(a, b, tolerance=1e-6):
    """True when two build123d bounding boxes share any volume, also when one contains the other.

    Not BoundBox.overlaps: in build123d 0.13 that is False when one box contains the other, which
    would skip every part against the enclosure (whose box contains them all).
    """
    return (a.min.X < b.max.X - tolerance and b.min.X < a.max.X - tolerance and a.min.Y < b.max.Y - tolerance
            and b.min.Y < a.max.Y - tolerance and a.min.Z < b.max.Z - tolerance and b.min.Z < a.max.Z - tolerance)


def overlaps(items, allowed=(), min_volume=MIN_VOLUME):
    """[(label a, label b, mm3)] for every pair of items whose solids share more than `min_volume`."""
    boxed = [(label, shape, shape.bounding_box()) for label, shape in items]
    hits = []
    for (na, a, ba), (nb, b, bb) in itertools.combinations(boxed, 2):
        if not boxes_meet(ba, bb):
            continue
        if any((p in na and q in nb) or (p in nb and q in na) for p, q in allowed):
            continue
        try:
            common = a & b
        except Exception as error:      # a kernel failure is not a pass
            raise RuntimeError(f'cannot intersect {na} with {nb}: {error}') from error
        volume = common.volume if common is not None else 0.0
        if volume > min_volume:
            hits.append((na, nb, round(volume, 3)))
    return hits


def _check(step, pos, model, assembled=None, outline_box=None, no_model=(), params=None, min_volume=MIN_VOLUME):
    """Worker job (CAD Python): load the board, run the board's model, judge. See the module's description."""
    t0 = time.time()
    board = BoardModel(step, pos, assembled)
    out = {'step': str(step), 'model': model, 'parts_with_body': len(board.parts), 'unmatched_bodies': board.unmatched}
    problems = []
    if board.pcb is None:
        problems.append('no board body in the STEP')
    else:
        out['board_box'] = board.box()
        if outline_box and any(abs(a - b) > PLACE for a, b in zip(board.box(), outline_box)):
            problems.append(f'the board body {board.box()} is not where the outline is ({outline_box}): '
                            'was the STEP exported from the drill origin?')
    result = worker.resolve(model)(board, **(params or {}))
    stand_ins = list(result.get('stand_ins', []))
    if 'overlaps' in result:
        hits, out['items'] = [tuple(h) for h in result['overlaps']], result.get('items')
    else:
        hits = overlaps(result['items'], result.get('allowed', ()), min_volume)
        out['items'] = len(result['items'])
    out['overlaps'] = [{'a': a, 'b': b, 'mm3': round(v, 3)} for a, b, v in hits]
    out['stand_ins'] = stand_ins
    out['allowed'] = [list(pair) for pair in result.get('allowed', ())]
    out['without_body'] = sorted((set(no_model) | set(board.values) - set(board.parts)) - set(stand_ins))
    if hits:
        problems.append(f'{len(hits)} overlaps: ' + '; '.join(f'{a} <-> {b} ({v:.2f} mm3)' for a, b, v in hits[:10]))
    if out['without_body']:
        problems.append('parts without a 3D body (none in the STEP, no stand-in): ' + ', '.join(out['without_body']))
    if board.unmatched:
        problems.append('STEP bodies that belong to no placed part: ' + ', '.join(board.unmatched[:10]))
    out.update({'problems': problems, 'ok': not problems, 'seconds': round(time.time() - t0, 1)})
    return out


def check(step, pos, model, assembled=None, outline_box=None, no_model=(), params=None, log=None, timeout=1800):
    """The interference gate, run in the CAD Python. Returns the report; 'ok' is the gate."""
    return worker.call('pcb_automation.interference:_check', python=config.cad_python(), step=str(step), pos=str(pos),
                       assembled=assembled, model=model, outline_box=outline_box, no_model=list(no_model),
                       params=params, log=log, timeout=timeout)

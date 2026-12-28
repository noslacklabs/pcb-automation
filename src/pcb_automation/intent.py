"""Design intent as code: parts and the net of every pin, declared in Python.

One declaration gives two things: the ops that write the schematic (Copper's `sch_apply` schema,
one batch per sheet) and the expected netlist that KiCad's export is compared with afterwards
(see parity.py).

A net name means one net in the whole design, whichever sheets it appears on. A design is either a
single sheet (parts declared on the Design) or a hierarchy (parts declared on its sheets; the root
then holds only the sheet symbols). Between sheets a net travels by name: a supply rail as a power
symbol, any other net as a global label. Copper cannot add sheet pins (docs/evaluation.md, part D).

A repeated circuit is a Python function called once per instance (`block`), the style of ic-tester's
build_schematic.py: 28 channels come from one loop there.
"""

import json
from dataclasses import dataclass, field
from pathlib import Path


class IntentError(ValueError):
    pass


@dataclass
class Part:
    ref: str
    lib_id: str
    value: str
    footprint: str
    pins: dict                      # pin number (str) -> net name, or None for a deliberate no-connect
    fields: dict = field(default_factory=dict)
    sheet: object = None            # the Sheet it is drawn on; None on a single-sheet design
    block: str = None               # the block instance it belongs to, if any


class _Scope:
    """What a Design, a Sheet and a Block share: declaring parts and instantiating blocks."""

    design = None
    _sheet = None
    _block = None

    def part(self, ref, lib_id, value, footprint, pins, **fields):
        """Declare a part. `pins` maps every pin number to its net name, or to None for no-connect."""
        return self.design._add(self._sheet, self._block, ref, lib_id, value, footprint, pins, fields)

    def block(self, name, build, **params):
        """One instance of a repeated circuit: calls `build(block, **params)`, which declares its parts."""
        if self._block is not None:
            raise IntentError(f'block {name}: a block inside block {self._block} is not supported')
        if name in self.design.blocks:
            raise IntentError(f'block {name} is declared twice')
        self.design.blocks[name] = []
        b = Block(self.design, self._sheet, name)
        build(b, **params)
        if not self.design.blocks[name]:
            raise IntentError(f'block {name} declares no part')
        return b


class Block(_Scope):
    """One instance of a repeated circuit. Its name keeps the instance's private nets apart."""

    def __init__(self, design, sheet, name):
        self.design, self._sheet, self._block, self.name = design, sheet, name, name

    def net(self, local):
        """A net private to this instance: `LED2` + `A` -> `LED2_A`."""
        return f'{self.name}_{local}'

    def ref(self, prefix):
        """The next free reference with this prefix, design-wide."""
        return self.design.next(prefix)


class Sheet(_Scope):
    def __init__(self, design, name, file, title):
        self.design, self._sheet, self.name, self.file, self.title = design, self, name, file, title

    def parts(self):
        return [p for p in self.design.parts.values() if p.sheet is self]


class Design(_Scope):
    def __init__(self, name, title=''):
        self.name, self.title = name, title
        self.design = self
        self.parts = {}
        self.sheets = []
        self.blocks = {}                # block instance -> [refs], in declaration order
        self.power_flags = []
        self.rails = []
        self.unassembled = []
        self.consigned = []
        self.working_volts = {}         # net -> its highest working voltage
        self.needs = []                 # what single parts have to stand (ratings.py)
        self._counters = {}

    def sheet(self, name, file=None, title=''):
        """Add a sheet to the hierarchy. `file` defaults to the name in lower case with underscores."""
        file = file or ''.join(c if c.isalnum() else '_' for c in name.lower()) + '.kicad_sch'
        if not file.endswith('.kicad_sch') or '/' in file or '\\' in file:
            raise IntentError(f'sheet {name}: the file must be a plain name ending in .kicad_sch, not {file!r}')
        if file == f'{self.name}.kicad_sch':
            raise IntentError(f'sheet {name}: {file} is the root sheet')
        for s in self.sheets:
            if s.name == name or s.file == file:
                raise IntentError(f'sheet {name} ({file}) is declared twice')
        self.sheets.append(Sheet(self, name, file, title or name))
        return self.sheets[-1]

    def next(self, prefix):
        """The next free reference with this prefix: R1, R2, ... skipping the ones already declared."""
        while True:
            self._counters[prefix] = self._counters.get(prefix, 0) + 1
            ref = f'{prefix}{self._counters[prefix]}'
            if ref not in self.parts:
                return ref

    def _add(self, sheet, block, ref, lib_id, value, footprint, pins, fields):
        if ref in self.parts:
            raise IntentError(f'{ref} is declared twice')
        named = {}
        for pin, net in pins.items():
            if str(pin) in named:
                raise IntentError(f'{ref}.{pin} is given twice')
            if net is not None and not (isinstance(net, str) and net.strip()):
                raise IntentError(f'{ref}.{pin}: a net name or None is needed, not {net!r}')
            named[str(pin)] = net
        self.parts[ref] = Part(ref, lib_id, value, footprint, named, dict(fields), sheet, block)
        if block is not None:
            self.blocks[block].append(ref)
        return self.parts[ref]

    def power_flag(self, *nets):
        """Nets fed from outside the board (a connector): KiCad's ERC needs a PWR_FLAG on them."""
        self.power_flags += [n for n in nets if n not in self.power_flags]

    def rail(self, *nets):
        """Supply nets, drawn with power symbols. A power symbol joins its net on every sheet."""
        self.rails += [n for n in nets if n not in self.rails]

    def not_assembled(self, *refs):
        """Parts nobody fits at the fab (a hole, a test pad, a header soldered by hand when needed).

        They need no LCSC number and are marked DNP on the schematic, so KiCad leaves them out of
        the BOM and the placement file; the board STEP still shows them.
        """
        self.unassembled += [r for r in refs if r not in self.unassembled]

    def consign(self, *refs):
        """Parts the assembler fits from parts we send (not stocked by the fab): no LCSC number, still in BOM and CPL."""
        self.consigned += [r for r in refs if r not in self.consigned]

    def volts(self, **nets):
        """The highest working voltage of nets, to ground: `d.volts(VBUS=5.5, **{'+12V': 16})`. Capacitors and resistors
        between such nets are then compared with their ratings (ratings.py). GND is 0."""
        for net, value in nets.items():
            if not isinstance(value, (int, float)):
                raise IntentError(f'volts: {net} needs a number, not {value!r}')
        self.working_volts.update(nets)

    def need(self, ref, quantity, at_least=None, at_most=None, rated=None, source=None, why=''):
        """What one part has to stand, and its rating where the parts table does not state it: `rated`, read in `source`
        (document, revision, page). `quantity`: volts, watts, ripple (A r.m.s.) or esr (ohm). See ratings.py."""
        from .ratings import QUANTITIES
        if quantity not in QUANTITIES:
            raise IntentError(f'need {ref}: unknown quantity {quantity!r}; known: {", ".join(QUANTITIES)}')
        if at_least is None and at_most is None:
            raise IntentError(f'need {ref} {quantity}: give at_least or at_most')
        if rated is not None and not source:
            raise IntentError(f'need {ref} {quantity}: a rating needs the source it was read in')
        self.needs.append({'ref': ref, 'quantity': quantity, 'at_least': at_least, 'at_most': at_most, 'rated': rated,
                           'source': source, 'why': why})

    def nets(self):
        """{net: [(ref, pin)]} in declaration order."""
        nets = {}
        for part in self.parts.values():
            for pin, net in part.pins.items():
                if net is not None:
                    nets.setdefault(net, []).append((part.ref, pin))
        return nets

    def net_sheets(self):
        """{net: [sheets it appears on]} in declaration order; [None] on a single-sheet design."""
        where = {}
        for part in self.parts.values():
            for net in part.pins.values():
                if net is not None and part.sheet not in where.setdefault(net, []):
                    where[net].append(part.sheet)
        return where

    def no_connects(self):
        return [(part.ref, pin) for part in self.parts.values() for pin, net in part.pins.items() if net is None]

    def validate(self):
        """Checks that need no KiCad. A net with a single pin is almost always a misspelt net name."""
        nets = self.nets()
        single = sorted(f'{net} ({pins[0][0]}.{pins[0][1]})' for net, pins in nets.items() if len(pins) == 1)
        if single:
            raise IntentError('nets with a single pin: ' + ', '.join(single))
        for what, names in (('power flag', self.power_flags), ('rail', self.rails), ('volts', self.working_volts)):
            unknown = [n for n in names if n not in nets]
            if unknown:
                raise IntentError(f'{what} on undeclared nets: ' + ', '.join(unknown))
        for what, refs in (('not_assembled', self.unassembled), ('consign', self.consigned),
                           ('need', [n['ref'] for n in self.needs])):
            unknown = [r for r in refs if r not in self.parts]
            if unknown:
                raise IntentError(f'{what} names undeclared parts: ' + ', '.join(unknown))
        both = sorted(set(self.unassembled) & set(self.consigned))
        if both:
            raise IntentError('declared both not assembled and consigned: ' + ', '.join(both))
        if self.sheets:
            on_root = sorted(p.ref for p in self.parts.values() if p.sheet is None)
            if on_root:
                raise IntentError('a design with sheets keeps its parts on the sheets; declared on the root: '
                                  + ', '.join(on_root))
            empty = [s.name for s in self.sheets if not s.parts()]
            if empty:
                raise IntentError('sheets without a part: ' + ', '.join(empty))
        return self

    def expected_nets(self):
        """The declared netlist, in the expected_nets.json form: {net: sorted [[ref, pin]]}."""
        return {net: [list(p) for p in sorted(pins)] for net, pins in sorted(self.nets().items())}

    def write_expected(self, path):
        """Write expected_nets.json with one net per line, so that a changed net is one changed line."""
        lines = [f' {json.dumps(net)}: {json.dumps(pins)}' for net, pins in self.expected_nets().items()]
        Path(path).write_text('{\n' + ',\n'.join(lines) + '\n}\n', encoding='utf-8')

    def _batch(self, sheet, where):
        """The ops of one sheet: place, connect, no_connect, pwr_flag."""
        parts = [p for p in self.parts.values() if p.sheet is sheet]
        ops = []
        for p in parts:
            op = {'op': 'place', 'lib_id': p.lib_id, 'ref': p.ref, 'value': p.value, 'footprint': p.footprint}
            if p.fields:
                op['fields'] = dict(p.fields)
            if p.ref in self.unassembled:
                op['dnp'] = True
            ops.append(op)
        here = {}
        for p in parts:
            for pin, net in p.pins.items():
                if net is not None:
                    here.setdefault(net, []).append(f'{p.ref}.{pin}')
        for net, pins in here.items():
            if net in self.rails:
                ops.append({'op': 'power', 'pins': pins, 'net': net})
            elif len(where[net]) > 1:
                ops.append({'op': 'connect', 'pins': pins, 'net': net, 'kind': 'global'})
            else:
                ops.append({'op': 'connect', 'pins': pins, 'net': net})
        nc = [f'{p.ref}.{pin}' for p in parts for pin, net in p.pins.items() if net is None]
        if nc:
            ops.append({'op': 'no_connect', 'pins': nc})
        ops += [{'op': 'pwr_flag', 'net': n} for n in self.power_flags if where[n][0] is sheet]
        return ops

    def sheet_ops(self):
        """[(sheet file, ops)]: one batch of Copper ops per sheet. The file is None for the root sheet."""
        self.validate()
        where = self.net_sheets()
        if not self.sheets:
            return [(None, self._batch(None, where))]
        return [(s.file, self._batch(s, where)) for s in self.sheets]

    def ops(self):
        """The one batch of a single-sheet design."""
        if self.sheets:
            raise IntentError('this design has sheets: use sheet_ops(), one batch per sheet')
        return self.sheet_ops()[0][1]

    def block_hints(self, sheet=None):
        """Copper's `sch_tidy` block hints for one sheet: each block instance is drawn as one titled block."""
        hints = []
        for name, refs in self.blocks.items():
            if self.parts[refs[0]].sheet is sheet:
                hints.append({'id': refs[0], 'title': name, 'members': list(refs)})
        return hints

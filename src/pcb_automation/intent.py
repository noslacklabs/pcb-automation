"""Design intent as code: parts and the net of every pin, declared in Python.

One declaration gives two things: the ops that write the schematic (Copper's `sch_apply` schema)
and the expected netlist that KiCad's export is compared with afterwards (see parity.py).

This is the single-sheet core. Hierarchical sheets and repeated blocks come in phase 2.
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


class Design:
    def __init__(self, name, title=''):
        self.name, self.title = name, title
        self.parts = {}
        self.power_flags = []

    def part(self, ref, lib_id, value, footprint, pins, **fields):
        """Declare a part. `pins` maps every pin number to its net name, or to None for no-connect."""
        if ref in self.parts:
            raise IntentError(f'{ref} is declared twice')
        named = {}
        for pin, net in pins.items():
            if str(pin) in named:
                raise IntentError(f'{ref}.{pin} is given twice')
            if net is not None and not (isinstance(net, str) and net.strip()):
                raise IntentError(f'{ref}.{pin}: a net name or None is needed, not {net!r}')
            named[str(pin)] = net
        self.parts[ref] = Part(ref, lib_id, value, footprint, named, dict(fields))
        return self.parts[ref]

    def power_flag(self, *nets):
        """Nets fed from outside the board (a connector): KiCad's ERC needs a PWR_FLAG on them."""
        self.power_flags += [n for n in nets if n not in self.power_flags]

    def nets(self):
        """{net: [(ref, pin)]} in declaration order."""
        nets = {}
        for part in self.parts.values():
            for pin, net in part.pins.items():
                if net is not None:
                    nets.setdefault(net, []).append((part.ref, pin))
        return nets

    def no_connects(self):
        return [(part.ref, pin) for part in self.parts.values() for pin, net in part.pins.items() if net is None]

    def validate(self):
        """Checks that need no KiCad. A net with a single pin is almost always a misspelt net name."""
        nets = self.nets()
        single = sorted(f'{net} ({pins[0][0]}.{pins[0][1]})' for net, pins in nets.items() if len(pins) == 1)
        if single:
            raise IntentError('nets with a single pin: ' + ', '.join(single))
        unknown = [n for n in self.power_flags if n not in nets]
        if unknown:
            raise IntentError('power flag on undeclared nets: ' + ', '.join(unknown))
        return self

    def expected_nets(self):
        """The declared netlist, in the expected_nets.json form: {net: sorted [[ref, pin]]}."""
        return {net: [list(p) for p in sorted(pins)] for net, pins in sorted(self.nets().items())}

    def write_expected(self, path):
        """Write expected_nets.json with one net per line, so that a changed net is one changed line."""
        lines = [f' {json.dumps(net)}: {json.dumps(pins)}' for net, pins in self.expected_nets().items()]
        Path(path).write_text('{\n' + ',\n'.join(lines) + '\n}\n', encoding='utf-8')

    def ops(self):
        """One batch of Copper ops for the whole sheet: place, connect, no_connect, pwr_flag."""
        self.validate()
        ops = []
        for p in self.parts.values():
            op = {'op': 'place', 'lib_id': p.lib_id, 'ref': p.ref, 'value': p.value, 'footprint': p.footprint}
            if p.fields:
                op['fields'] = dict(p.fields)
            ops.append(op)
        ops += [{'op': 'connect', 'pins': [f'{r}.{p}' for r, p in pins], 'net': net} for net, pins in self.nets().items()]
        nc = self.no_connects()
        if nc:
            ops.append({'op': 'no_connect', 'pins': [f'{r}.{p}' for r, p in nc]})
        ops += [{'op': 'pwr_flag', 'net': n} for n in self.power_flags]
        return ops

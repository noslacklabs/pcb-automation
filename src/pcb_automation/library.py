"""Look-ups for declaring a part: a symbol's pins from KiCad's own libraries, and parts from the fab's table.

    pcba part Regulator_Linear:AP2112K-3.3 --footprint Package_TO_SOT_SMD:SOT-23-5
    pcba parts "10k 0603"

A design names every pin by its number, so the numbers have to come from the symbol KiCad will
place, not from a datasheet's pin-out (KiCad's symbol for a part can number its pins differently).
`symbol_pins` reads them from KiCad's stock symbol library, following `extends` to the parent
symbol. `compare` puts them next to a footprint's pads: a pin without a pad cannot connect.

`search` asks Copper's bundled JLCPCB table (offline; Basic parts first). A part it does not hold
may still exist: look it up at the fab, and say so in the design.
"""

import os
import re
from pathlib import Path

from . import config, kicad

_PIN = re.compile(r'\(pin\s+(\w+)\s+\w+.*?\(name\s+"((?:[^"\\]|\\.)*)".*?\(number\s+"((?:[^"\\]|\\.)*)"', re.S)
_EXTENDS = re.compile(r'^\s*\(extends\s+"([^"]+)"\)', re.M)


class LibraryError(LookupError):
    pass


def symbol_dir():
    if os.environ.get('KICAD10_SYMBOL_DIR'):
        return Path(os.environ['KICAD10_SYMBOL_DIR'])
    return config.kicad_cli().parent.parent / 'share' / 'kicad' / 'symbols'


def _block(text, start):
    """The balanced (...) expression that starts at `start`."""
    depth, i, quoted = 0, start, False
    while i < len(text):
        c = text[i]
        if quoted:
            if c == '\\':
                i += 1
            elif c == '"':
                quoted = False
        elif c == '"':
            quoted = True
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    raise LibraryError('unbalanced symbol library')


def _symbol(text, name):
    m = re.search(r'^\t\(symbol\s+"' + re.escape(name) + r'"', text, re.M)
    return _block(text, m.start() + 1) if m else None


def symbol_pins(lib_id, library=None):
    """[{'number', 'name', 'type'}] of a stock symbol 'Library:Name', in number order."""
    lib, _, name = lib_id.partition(':')
    path = Path(library) if library else symbol_dir() / f'{lib}.kicad_sym'
    if not path.is_file():
        raise LibraryError(f'no symbol library {lib} at {path}')
    text = path.read_text(encoding='utf-8')
    seen = set()
    while True:
        block = _symbol(text, name)
        if block is None:
            raise LibraryError(f'{lib_id}: no symbol {name} in {path.name}')
        parent = _EXTENDS.search(block)
        if not parent:
            break
        if name in seen:
            raise LibraryError(f'{lib_id}: extends itself')
        seen.add(name)
        name = parent.group(1)
    pins, numbers = [], set()
    for kind, pin_name, number in _PIN.findall(block):
        if number not in numbers:                         # a pin repeated in several body styles counts once
            numbers.add(number)
            pins.append({'number': number, 'name': pin_name, 'type': kind})
    return sorted(pins, key=lambda p: (len(p['number']), p['number']))


def compare(pins, pads):
    """Pin numbers without a pad, and named pads without a pin."""
    numbers = {p['number'] for p in pins}
    return {'pins_without_pad': sorted(numbers - set(pads), key=lambda n: (len(n), n)),
            'pads_without_pin': sorted(set(pads) - numbers, key=lambda n: (len(n), n))}


def describe(lib_id, footprint=None):
    """Text lines for `pcba part`."""
    pins = symbol_pins(lib_id)
    lines = [f'{lib_id}: {len(pins)} pins'] + [f"  {p['number']:>4}  {p['name']:<16} {p['type']}" for p in pins]
    if footprint:
        diff = compare(pins, kicad.footprint_pads(footprint))
        lines.append(f'{footprint}: ' + ('every pin has a pad' if not diff['pins_without_pad'] else
                                         'pins without a pad: ' + ', '.join(diff['pins_without_pad'])))
        if diff['pads_without_pin']:
            lines.append('  pads without a pin: ' + ', '.join(diff['pads_without_pin']))
        if kicad.footprint_model(footprint) is None:
            lines.append('  no 3D model in KiCad: the enclosure model needs a stand-in body for this part')
    return lines


def search(spec, limit=8):
    """Parts of Copper's bundled JLCPCB table that match `spec` ('10k 0603', 'AP2112K-3.3'), best first."""
    from . import copper
    copper.prepare()
    from copper_kicad.parts import basic
    return [{'lcsc': r.get('lcsc'), 'mpn': r.get('mfr') or '', 'package': r.get('package') or '',
             'class': r.get('class') or '', 'description': (r.get('description') or '')[:70]}
            for r in basic.candidates(spec, limit=limit)]

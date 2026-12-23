"""Look-ups for declaring a part: a symbol's pins from KiCad's own libraries, and parts from the fab's table.

    pcba part Regulator_Linear:AP2112K-3.3 --footprint Package_TO_SOT_SMD:SOT-23-5
    pcba parts "10k 0603"
    pcba parts C25804

A design names every pin by its number, so the numbers have to come from the symbol KiCad will
place, not from a datasheet's pin-out (KiCad's symbol for a part can number its pins differently).
`symbol_pins` reads them from KiCad's stock symbol library, following `extends` to the parent
symbol. `compare` puts them next to a footprint's pads: a pin without a pad cannot connect. `geometry` gives the
pads' places and the courtyard, for copper laid by hand.

`search` asks Copper's bundled JLCPCB table (offline; Basic parts first), by number or by words. A part it does
not hold may still exist: look it up at the fab, and say so in the design.
"""

import os
import re
from pathlib import Path

from . import config, kicad

_PIN = re.compile(r'\(pin\s+(\w+)\s+\w+.*?\(name\s+"((?:[^"\\]|\\.)*)".*?\(number\s+"((?:[^"\\]|\\.)*)"', re.S)
_XY = r'(-?[\d.]+)\s+(-?[\d.]+)'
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


def geometry(text):
    """{'courtyard': [x0, y0, x1, y1] or None, 'pads': {number: [{'x', 'y', 'w', 'h', 'hole'}]}} of a .kicad_mod file.

    From the footprint's origin at rotation 0, in mm, with Y up as in the board's frame (in the file it runs down).
    Turned by 90 degrees, (x, y) is at (-y, x). Pads without a number (paste, mechanics) are left out.
    """
    corners, pads = [], {}
    for m in re.finditer(r'\((pad|fp_line|fp_rect|fp_poly|fp_circle|fp_arc)\b', text):
        block = _block(text, m.start())
        if m.group(1) != 'pad':
            if '.CrtYd"' in block:
                points = [(float(x), float(y)) for x, y in re.findall(r'\((?:start|end|mid|xy|center)\s+' + _XY, block)]
                if m.group(1) == 'fp_circle':
                    (cx, cy), (ex, ey) = points[:2]
                    r = ((cx - ex) ** 2 + (cy - ey) ** 2) ** 0.5
                    points = [(cx - r, cy - r), (cx + r, cy + r)]
                corners += points
            continue
        number = re.match(r'\(pad\s+"([^"]*)"', block).group(1)
        at, size = re.search(r'\(at\s+' + _XY + r'(?:\s+(-?[\d.]+))?', block), re.search(r'\(size\s+' + _XY, block)
        if not number or not at or not size:
            continue
        w, h = float(size.group(1)), float(size.group(2))
        if round(float(at.group(3) or 0) / 90) % 2:
            w, h = h, w
        drill = re.search(r'\(drill\s+(?:oval\s+)?([\d.]+)', block)
        pads.setdefault(number, []).append({'x': float(at.group(1)), 'y': 0.0 - float(at.group(2)), 'w': w, 'h': h,
                                            'hole': float(drill.group(1)) if drill else None})
    box = [f(p[i] for p in corners) for f in (min, max) for i in (0, 1)] if corners else None
    return {'courtyard': [box[0], 0.0 - box[3], box[2], 0.0 - box[1]] if box else None, 'pads': pads}


def _place(pads):
    p = pads[0]
    return (f"pad ({p['x']:.2f}, {p['y']:.2f}) {p['w']:g} x {p['h']:g}" + (f", hole {p['hole']:g}" if p['hole'] else '')
            + (f' and {len(pads) - 1} more' if len(pads) > 1 else ''))


def describe(lib_id, footprint=None):
    """Text lines for `pcba part`."""
    pins = symbol_pins(lib_id)
    place = geometry(kicad.footprint_text(footprint)) if footprint else {'pads': {}}
    lines = [f'{lib_id}: {len(pins)} pins']
    lines += [f"  {p['number']:>4}  {p['name']:<16} {p['type']:<14} "
              + (_place(place['pads'][p['number']]) if p['number'] in place['pads'] else '') for p in pins]
    lines = [line.rstrip() for line in lines]
    if footprint:
        if place['courtyard']:
            x0, y0, x1, y1 = place['courtyard']
            lines.append(f'  courtyard ({x0:.2f}, {y0:.2f}) to ({x1:.2f}, {y1:.2f}); all from the origin at rotation 0, Y up; '
                         'turned by 90, (x, y) is at (-y, x)')
        diff = compare(pins, kicad.footprint_pads(footprint))
        lines.append(f'{footprint}: ' + ('every pin has a pad' if not diff['pins_without_pad'] else
                                         'pins without a pad: ' + ', '.join(diff['pins_without_pad'])))
        if diff['pads_without_pin']:
            lines.append('  pads without a pin: ' + ', '.join(diff['pads_without_pin']))
        if kicad.footprint_model(footprint) is None:
            lines.append('  no 3D model in KiCad: the enclosure model needs a stand-in body for this part')
    return lines


def _words(record):
    return ' '.join(str(record.get(k) or '') for k in ('mfr', 'package', 'category', 'subcategory', 'description')).lower()


def search(spec, limit=8):
    """Parts of Copper's bundled JLCPCB table that match `spec` ('10k 0603', 'AP2112K-3.3', 'C25804'), best first.

    Copper reads the values, packages and kinds in a spec and sets aside the words it does not know (`keywords`). A
    part that has none of those is no answer: "screw terminal 5.08" is not a 5.1 ohm resistor. When nothing is left,
    the words alone decide.
    """
    from . import copper
    copper.prepare()
    from copper_kicad.parts import basic
    if is_number(spec):
        found = [r for r in [basic.by_lcsc(spec.strip().upper())] if r]
    else:
        read = basic.parse_spec(spec)
        words = [w.lower() for w in read.get('keywords') or ()]
        known = words + [str(read['mpn']).lower()] if words and read.get('mpn') else words
        found = [r for r in basic.candidates(spec) if not words or any(w in _words(r) for w in known)]
        if not found and words:
            found = [r for r in basic.all_parts() if all(w in _words(r) for w in words)]
    return [{'lcsc': r.get('lcsc'), 'mpn': r.get('mfr') or '', 'package': r.get('package') or '',
             'class': r.get('class') or '', 'description': (r.get('description') or '')[:70]} for r in found[:limit]]


def is_number(spec):
    """True for an LCSC number: C and digits."""
    return bool(re.fullmatch(r'\s*[Cc]\d+\s*', spec))

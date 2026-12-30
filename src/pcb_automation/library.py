"""Look-ups for declaring a part: a symbol's pins from KiCad's own libraries, and parts from the fab's table.

    pcba part Regulator_Linear:AP2112K-3.3 --footprint Package_TO_SOT_SMD:SOT-23-5
    pcba parts "10k 0603"
    pcba parts C25804
    pcba find "ldo 3.3 sot-23-5"

A design names every pin by its number, so the numbers have to come from the symbol KiCad will
place, not from a datasheet's pin-out (KiCad's symbol for a part can number its pins differently).
`symbol_pins` reads them from KiCad's stock symbol library, following `extends` to the parent
symbol. `compare` puts them next to a footprint's pads: a pin without a pad cannot connect. `geometry` gives the
pads' places and the courtyard, for copper laid by hand.

`find` looks for symbols and footprints in KiCad's stock libraries by words.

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
    return config.kicad_share() / 'symbols'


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


def facts(lib_id, footprint=None):
    """What `pcba part` tells, as data: the symbol's pins, and with a footprint its pads, courtyard and 3D model."""
    pins = symbol_pins(lib_id)
    out = {'symbol': lib_id, 'pins': pins}
    if footprint:
        out.update(footprint=footprint, **geometry(kicad.footprint_text(footprint)), **compare(pins, kicad.footprint_pads(footprint)),
                   has_3d_model=kicad.footprint_model(footprint) is not None)
        out['every_pin_has_a_pad'] = not out['pins_without_pad']
    return out


def describe(lib_id, footprint=None):
    """Text lines for `pcba part`."""
    f = facts(lib_id, footprint)
    pins, pads = f['pins'], f.get('pads', {})
    lines = [f'{lib_id}: {len(pins)} pins']
    lines += [f"  {p['number']:>4}  {p['name']:<16} {p['type']:<14} "
              + (_place(pads[p['number']]) if p['number'] in pads else '') for p in pins]
    lines = [line.rstrip() for line in lines]
    if footprint:
        if f['courtyard']:
            x0, y0, x1, y1 = f['courtyard']
            lines.append(f'  courtyard ({x0:.2f}, {y0:.2f}) to ({x1:.2f}, {y1:.2f}); all from the origin at rotation 0, Y up; '
                         'turned by 90, (x, y) is at (-y, x)')
        lines.append(f'{footprint}: ' + ('every pin has a pad' if f['every_pin_has_a_pad'] else
                                         'pins without a pad: ' + ', '.join(f['pins_without_pad'])))
        if f['pads_without_pin']:
            lines.append('  pads without a pin: ' + ', '.join(f['pads_without_pin']))
        if not f['has_3d_model']:
            lines.append('  no 3D model in KiCad: the enclosure model needs a stand-in body for this part')
    return lines


_NAME = re.compile(r'^\t\(symbol\s+"((?:[^"\\]|\\.)*)"', re.M)
_PROP = r'^\t\t\(property\s+"%s"\s+"((?:[^"\\]|\\.)*)"'
_ABOUT, _KEYS, _FOOTPRINT = (re.compile(_PROP % name, re.M) for name in ('Description', 'ki_keywords', 'Footprint'))
_DESCR = re.compile(r'\((?:descr|tags)\s+"((?:[^"\\]|\\.)*)"')


def _score(words, name, about):
    """How well a library entry answers the words: every word has to be in it; the name counts most, a short one more. None: not at all."""
    name, about = name.lower(), about.lower()
    if not all(w in name or w in about for w in words):
        return None
    return sum(w in name for w in words) * 10 - len(name) / 100


def find(text, limit=12, symbols=None, footprints=None):
    """KiCad's stock symbols and footprints that hold every word of `text`, best first:
    {'symbols': [{'id', 'description', 'footprint'}], 'footprints': [{'id', 'description'}]}."""
    words = text.lower().split()
    if not words:
        raise LibraryError('give one or more words to look for')
    found = []
    for path in sorted(Path(symbols or symbol_dir()).glob('*.kicad_sym')):
        source = path.read_text(encoding='utf-8')
        starts = list(_NAME.finditer(source))
        for m, end in zip(starts, [n.start() for n in starts[1:]] + [len(source)]):
            block = source[m.end():min(end, m.end() + 6000)]          # the properties stand before the drawing
            about, keys, land = (r.group(1) if (r := p.search(block)) else '' for p in (_ABOUT, _KEYS, _FOOTPRINT))
            score = _score(words, f'{path.stem}:{m.group(1)}', f'{about} {keys}')
            if score is not None:
                found.append((-score, {'id': f'{path.stem}:{m.group(1)}', 'description': about, 'footprint': land}))
    lands = []
    for path in sorted(Path(footprints or kicad.footprint_dir()).glob('*.pretty/*.kicad_mod')):
        with path.open(encoding='utf-8') as f:
            about = ' '.join(_DESCR.findall(f.read(1200)))
        score = _score(words, f'{path.parent.stem}:{path.stem}', about)
        if score is not None:
            lands.append((-score, {'id': f'{path.parent.stem}:{path.stem}', 'description': about}))
    first = lambda rows: [r for _, r in sorted(rows, key=lambda row: (row[0], row[1]['id']))[:limit]]  # noqa: E731
    return {'symbols': first(found), 'footprints': first(lands), 'symbols_found': len(found), 'footprints_found': len(lands)}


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

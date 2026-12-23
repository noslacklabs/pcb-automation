"""Parts: every part the fab fits from its stock carries an LCSC number, and the number is checked against a parts table.

The table is whatever `lookup` reads; the schematic stage passes Copper's bundled JLCPCB snapshot
(copper.lcsc), which works offline. A number the table does not hold is reported as `unknown`: it
could not be checked, which is not the same as wrong. What is compared for a number that is found:

- the value of a resistor, capacitor or inductor (5.1k against the table's 5100 ohm),
- the chip size (0603 in the table against the footprint's name),
- the manufacturer part number, when the part declares one (field `MPN`).

Other package names are not compared: the fab's names and KiCad's footprint names differ too much
(SOP-8 and SOIC-8 are the same body) for a comparison that would not cry wolf.
"""

import re

_SI = {'p': 1e-12, 'n': 1e-9, 'u': 1e-6, 'µ': 1e-6, 'm': 1e-3, 'R': 1.0, 'k': 1e3, 'K': 1e3, 'M': 1e6, 'G': 1e9}
_VALUE = re.compile(r'^(\d+(?:\.\d+)?)([pnuµmRkKMG]?)(\d*)\s*(?:F|H|Ω|ohm|Ohm)?(?:\s|$)')
_CHIP = re.compile(r'^\d{4}$')


def si(text):
    """'5.1k' -> 5100.0, '100nF' -> 1e-07, '4R7' -> 4.7, '110R 1%' -> 110.0; None when the text is not a value."""
    m = _VALUE.match(str(text).strip())
    if not m:
        return None
    whole, prefix, rest = m.groups()
    if rest and '.' in whole:
        return None
    return float(f'{whole}.{rest}' if rest else whole) * _SI.get(prefix, 1.0)


def _alnum(text):
    return re.sub(r'[^A-Z0-9]', '', str(text).upper())


def problems(part, record):
    """What disagrees between a declared part and the table's record for its LCSC number."""
    found = []
    want, have = si(part.value), record.get('value')
    if have is not None and want is not None and abs(want - have) > 0.01 * abs(have):
        found.append(f'value {part.value} is declared, {record["lcsc"]} is {have:g}')
    package = record.get('package') or ''
    if _CHIP.match(package) and f'_{package}_' not in part.footprint:
        found.append(f'{record["lcsc"]} is a {package} part, the footprint is {part.footprint}')
    mpn, theirs = _alnum(part.fields.get('MPN', '')), _alnum(record.get('mpn', ''))
    if mpn and theirs and not (mpn.startswith(theirs) or theirs.startswith(mpn)):
        found.append(f'MPN {part.fields["MPN"]} is declared, {record["lcsc"]} is {record["mpn"]}')
    return found


def check(design, lookup=None):
    """Check the LCSC numbers of a design. `lookup(number)` returns a record or None; without it nothing is verified.

    A record is {'lcsc', 'mpn', 'package', 'class', 'value'} with `value` in ohm, farad or henry
    (None for other parts). 'ok' is the gate: no assembled part without a number, and no mismatch.
    """
    out = {'parts': len(design.parts), 'verified': [], 'unknown': [], 'missing': [], 'mismatches': [],
           'not_assembled': sorted(design.unassembled), 'consigned': sorted(design.consigned), 'classes': {}}
    for part in design.parts.values():
        if part.ref in design.unassembled or part.ref in design.consigned:
            continue
        number = part.fields.get('LCSC')
        if not number:
            out['missing'].append(part.ref)
            continue
        record = lookup(number) if lookup else None
        if record is None:
            out['unknown'].append(part.ref)
            continue
        if record.get('snapshot'):
            out['table'] = record['snapshot']
        wrong = problems(part, record)
        if wrong:
            out['mismatches'].append({'ref': part.ref, 'lcsc': number, 'problems': wrong})
        else:
            out['verified'].append(part.ref)
            out['classes'][record.get('class') or '?'] = out['classes'].get(record.get('class') or '?', 0) + 1
    out['ok'] = not out['missing'] and not out['mismatches']
    return out

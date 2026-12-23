"""Parts: every part the fab fits carries the number the fab orders by, and LCSC numbers are checked against a table.

Which number that is comes from the fab (fabs.formats): the `LCSC` field for JLCPCB, the `MPN` field (manufacturer part
number) for PCBWay, none for a fab that only makes bare boards.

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


def check(design, lookup=None, field='LCSC', label='LCSC number'):
    """Check the part numbers of a design. `lookup(number)` returns a record or None; without it nothing is verified.

    `field` is the part field the fab orders by (None: it fits no parts, nothing is checked). A part with an LCSC
    number is compared with the table whatever the field is; `hints` says what the table knows of a missing number.

    A record is {'lcsc', 'mpn', 'package', 'class', 'value'} with `value` in ohm, farad or henry
    (None for other parts). 'ok' is the gate: no assembled part without a number, and no mismatch.
    """
    out = {'parts': len(design.parts), 'verified': [], 'unknown': [], 'missing': [], 'mismatches': [],
           'not_assembled': sorted(design.unassembled), 'consigned': sorted(design.consigned), 'classes': {},
           'field': field, 'label': label, 'hints': {}}
    if field is None:
        return {**out, 'ok': True, 'checked': False}
    for part in design.parts.values():
        if part.ref in design.unassembled or part.ref in design.consigned:
            continue
        number = part.fields.get('LCSC')
        record = lookup(number) if lookup and number else None
        if not part.fields.get(field):
            out['missing'].append(part.ref)
            if record and field == 'MPN' and record.get('mpn'):
                out['hints'][part.ref] = f'{number} is {record["mpn"]}'
            continue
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

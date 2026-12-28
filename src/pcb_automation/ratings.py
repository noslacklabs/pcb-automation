"""Ratings: is each part made for what the circuit asks of it?

A value and a size can match while the part is still wrong: a 16 V capacitor on a 24 V rail, a bulk capacitor that overheats
from the ripple of a motor's PWM, a crystal the oscillator cannot start. Two things are compared:

- `d.volts(**{'+12V': 16})` declares the highest working voltage of a net (GND is 0). Every capacitor between two such nets
  needs at least that rating, and every resistor there has to stand the power.
- `d.need('C1', 'ripple', at_least=0.75, rated=2.3, source='EEH-ZA, 13-Dec-19')` declares what one part has to do, and where
  its rating was read.

The rating is read from the description in the parts table, when the table has the part's number and states the quantity: a
changed number is then caught. Otherwise the declared `rated` counts. A need with neither is not verified, and the report names
it. A rating is the maker's limit; a margin has to be put into the need.
"""

import re

from .parts import si

QUANTITIES = {'volts': 'V', 'watts': 'W', 'ripple': 'A', 'esr': 'ohm'}
_NUMBER = r'(?<![\w.~])(\d+(?:\.\d+)?)'
_READ = {'volts': re.compile(_NUMBER + r'(k?)V(?![\w~@])'),
         'watts': re.compile(_NUMBER + r'(m?)W(?![\w@])'),
         'ripple': re.compile(_NUMBER + r'(m?)A@\d+(?:\.\d+)?k?Hz'),
         'esr': re.compile(_NUMBER + r'(m?)Ω')}
_SCALE = {'': 1.0, 'm': 1e-3, 'k': 1e3}
# a resistor's own ohms are no ESR, and its volts belong to the size and not to the circuit
_STATED = {'capacitor': ('volts', 'esr', 'ripple'), 'electrolytic': ('volts', 'esr', 'ripple'), 'crystal': ('esr',),
           'resistor': ('watts',)}


def stated(record):
    """{quantity: rating} that a record of the parts table states in its description."""
    out = {}
    for quantity in _STATED.get((record or {}).get('kind'), ()):
        found = _READ[quantity].search(record.get('description') or '')
        if found:
            out[quantity] = float(found.group(1)) * _SCALE[found.group(2)]
    return out


def _between(part, volts):
    """The highest voltage across a part of two pins, or None when a net's voltage is not declared."""
    nets = list(part.pins.values())
    if len(nets) != 2 or any(n not in volts for n in nets):
        return None
    return abs(volts[nets[0]] - volts[nets[1]])


def check(design, lookup=None):
    """Every declared need and every capacitor and resistor between nets of known voltage. `lookup(LCSC number)` as in parts.check.

    Returns {'ok', 'checked', 'problems', 'unrated'}; 'unrated' names what neither the table nor the script gives a rating for.
    """
    volts, problems, unrated, checked = {'GND': 0.0, **design.working_volts}, [], [], 0
    records = {}

    def rating(part, quantity):
        number = part.fields.get('LCSC')
        if number not in records:
            records[number] = stated(lookup(number)) if lookup and number else {}
        return records[number].get(quantity)

    fitted = [p for p in design.parts.values() if p.ref not in design.unassembled]
    given = {(n['ref'], n['quantity']): n for n in design.needs if n['rated'] is not None}
    for part in fitted:
        across = _between(part, volts)
        if not across or part.lib_id.partition(':')[0] != 'Device':
            continue
        symbol = part.lib_id.partition(':')[2]
        if symbol == 'C' or symbol.startswith('C_'):
            quantity, need = 'volts', across
        elif symbol == 'R' and si(part.value):
            quantity, need = 'watts', across ** 2 / si(part.value)
        else:
            continue
        have = rating(part, quantity) or (given.get((part.ref, quantity)) or {}).get('rated')
        if have is None:
            unrated.append(f'{part.ref} ({quantity})')
            continue
        checked += 1
        if have < need:
            problems.append(f'{part.ref}: {need:.3g} {QUANTITIES[quantity]} between {" and ".join(part.pins.values())}, '
                            f'the part is rated {have:g} {QUANTITIES[quantity]}')
    for n in design.needs:
        part, quantity, unit = design.parts[n['ref']], n['quantity'], QUANTITIES[n['quantity']]
        have = rating(part, quantity)
        have = n['rated'] if have is None else have
        if have is None:
            unrated.append(f"{part.ref} ({quantity})")
            continue
        checked += 1
        why = f" ({n['why']})" if n['why'] else ''
        if n['at_least'] is not None and have < n['at_least']:
            problems.append(f"{part.ref}: needs {quantity} of {n['at_least']:g} {unit} or more{why}, the part is rated {have:g} {unit}")
        if n['at_most'] is not None and have > n['at_most']:
            problems.append(f"{part.ref}: needs {quantity} of {n['at_most']:g} {unit} or less{why}, the part has {have:g} {unit}")
    return {'ok': not problems, 'checked': checked, 'problems': problems, 'unrated': sorted(set(unrated))}

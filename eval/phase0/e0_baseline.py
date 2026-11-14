"""Experiment 0: what KiCad itself says about the untouched scratch copy.

ERC, DRC with schematic parity, and the pin-for-pin netlist comparison with expected_nets.json.
Then the comparison is run on a copy with one net deliberately corrupted, to show it can fail.
"""

import re

from common import NAME, drc, erc, fresh_copy, parity, save, show


def corrupt_one_net(project):
    """Rename the first local label found on the control sheet: its pin leaves its net."""
    sheet = project / 'control.kicad_sch'
    text = sheet.read_text(encoding='utf-8')
    m = re.search(r'\(label "([^"]+)"', text)
    sheet.write_text(text[:m.start(1)] + m.group(1) + '_BROKEN' + text[m.end(1):], encoding='utf-8')
    return m.group(1)


def main():
    project = fresh_copy('baseline')
    result = {'erc': erc(project), 'drc': drc(project), 'parity': parity(project)}
    pcb = (project / f'{NAME}.kicad_pcb').read_text(encoding='utf-8')
    result['board'] = {'footprints': len(re.findall(r'^\t\(footprint ', pcb, re.M)),
                       'segments': len(re.findall(r'^\t\(segment', pcb, re.M)),
                       'vias': len(re.findall(r'^\t\(via', pcb, re.M)),
                       'zones': len(re.findall(r'^\t\(zone', pcb, re.M))}

    broken = fresh_copy('baseline-mutated')
    label = corrupt_one_net(broken)
    mutated = parity(broken)
    result['mutation'] = {'renamed_label': label, 'differences': mutated['differences'], 'diffs': mutated['diffs'][:4],
                          'caught': mutated['differences'] > 0}
    show('baseline', result)
    save('e0_baseline', result)
    assert result['parity']['differences'] == 0, 'the untouched copy must match its declared netlist'
    assert result['mutation']['caught'], 'the parity check did not notice a corrupted net'


if __name__ == '__main__':
    main()

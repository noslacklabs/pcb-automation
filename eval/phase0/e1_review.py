"""Experiment 1: Copper's read-only checks on the scratch copy.

verify (ERC + DRC), design_review (all heuristics) and sch_read, compared with what KiCad reports
directly (e0_baseline). Also records which files the "read-only" tools touched.
"""

import hashlib
import re

from common import NAME, drc, erc, fresh_copy, netlist, save, show, tool


def hashes(project):
    return {str(p.relative_to(project)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(project.rglob('*')) if p.is_file()}


def changed(before, after):
    return {'modified': sorted(k for k in before if k in after and before[k] != after[k]),
            'added': sorted(k for k in after if k not in before),
            'removed': sorted(k for k in before if k not in after)}


def brief(findings, n=60):
    rows = []
    for f in findings[:n]:
        rows.append({k: f[k] for k in ('severity', 'code', 'type', 'check', 'message', 'count', 'refs', 'net', 'fix')
                     if k in f and f[k] not in (None, '', [])})
    return rows


def set_value(project, sheet, ref, value):
    """Change one symbol's Value in the sheet text (the symbol block is found by its Reference)."""
    path = project / sheet
    text = path.read_text(encoding='utf-8')
    at = text.index(f'(property "Reference" "{ref}"')
    m = re.compile(r'\(property "Value" "([^"]*)"').search(text, at)
    path.write_text(text[:m.start(1)] + value + text[m.end(1):], encoding='utf-8')
    return m.group(1)


def review_mutations():
    """design_review must notice a broken design. Each case breaks one thing in a fresh copy."""
    cases = [('feedback divider: R1 of the buck-boost (475k) changed to 300k', 'power.kicad_sch', 'top FB resistor', '475k 1%', '300k 1%'),
             ('USB-C CC pull-down changed from 5.1k to 51k', 'power.kicad_sch', 'CC resistor', '5.1k', '51k')]
    out = []
    for title, sheet, _, old, new in cases:
        project = fresh_copy('review-mutated')
        text = (project / sheet).read_text(encoding='utf-8')
        m = re.search(r'\(property "Reference" "(R\d+)"[^\n]*\n(?:(?!\(property "Reference")[\s\S])*?\(property "Value" "'
                      + re.escape(old) + '"', text)
        ref = m.group(1)
        was = set_value(project, sheet, ref, new)
        ok, r, secs = tool('design_review', project=str(project), limit=100)
        errors_warnings = [f for f in r.get('findings', []) if f.get('type') not in ('missing_lcsc', 'extended_parts')]
        out.append({'case': title, 'ref': ref, 'was': was, 'now': new, 'ok': ok,
                    'new_findings': [{k: f.get(k) for k in ('severity', 'type', 'message')} for f in errors_warnings],
                    'caught': bool(errors_warnings)})
    return out


def main():
    project = fresh_copy('review')
    path = str(project)
    before = hashes(project)
    out = {'kicad': {'erc': erc(project), 'drc': drc(project)}}

    ok, v, secs = tool('verify', project=path, what=['erc', 'drc'], limit=60)
    out['verify'] = {'ok': ok, 'seconds': secs,
                     'erc': {k: v.get('erc', {}).get(k) for k in ('errors', 'warnings')},
                     'drc': {k: v.get('drc', {}).get(k) for k in ('errors', 'warnings', 'unconnected', 'parity')},
                     'drc_findings': brief(v.get('drc', {}).get('violations', v.get('drc', {}).get('findings', []))),
                     'keys': sorted(v), 'drc_keys': sorted(v.get('drc', {})) if isinstance(v.get('drc'), dict) else None}
    save('e1_verify_raw', v)

    ok, r, secs = tool('design_review', project=path, limit=400)
    findings = r.get('findings', [])
    by_check = {}
    for f in findings:
        key = f"{f.get('severity')}:{f.get('check') or f.get('code')}"
        by_check[key] = by_check.get(key, 0) + (f.get('count') or 1)
    out['design_review'] = {'ok': ok, 'seconds': secs, 'keys': sorted(r), 'entries': len(findings),
                            'by_check': by_check, 'summary': {k: r[k] for k in r if k not in ('findings',)},
                            'findings': brief(findings, 400)}
    save('e1_design_review_raw', r)

    reads = {}
    ok, s, secs = tool('sch_read', project=path, query='summary')
    reads['summary'] = {'ok': ok, 'seconds': secs, 'data': s}
    ok, n, secs = tool('sch_read', project=path, query='nets', limit=100000)
    copper_nets = n.get('nets', {})
    kicad_nets = netlist(project)
    # Copper writes a pin as 'REF.NUMBER' or 'REF.NUMBER(name)'
    as_pins = {name: sorted((p.split('.', 1)[0], p.split('.', 1)[1].split('(', 1)[0]) for p in pins)
               for name, pins in copper_nets.items()}
    reads['nets'] = {'ok': ok, 'seconds': secs, 'copper_nets': len(copper_nets), 'kicad_nets': len(kicad_nets),
                     'identical_to_kicad_netlist': as_pins == {k: sorted(v) for k, v in kicad_nets.items()},
                     'only_in_copper': sorted(set(as_pins) - set(kicad_nets))[:10],
                     'only_in_kicad': sorted(set(kicad_nets) - set(as_pins))[:10],
                     'other_keys': {k: n[k] for k in n if k != 'nets'}}
    ok, p, secs = tool('sch_read', project=path, query='pins', ref='U19', sheet='power.kicad_sch')
    reads['pins_U19'] = {'ok': ok, 'seconds': secs, 'data': p}
    readability = {}
    for sheet in sorted(project.glob('*.kicad_sch')):
        ok, q, secs = tool('sch_read', project=path, query='readability', sheet=sheet.name)
        readability[sheet.name] = {'ok': ok, 'seconds': secs, 'data': q}
    reads['readability'] = readability
    out['sch_read'] = reads

    out['files_touched_by_read_only_tools'] = changed(before, hashes(project))
    out['design_review_mutations'] = review_mutations()
    show('design_review on broken copies', out['design_review_mutations'])
    show('review', {k: out[k] for k in ('kicad', 'verify', 'files_touched_by_read_only_tools')})
    show('design_review', {k: out['design_review'][k] for k in ('ok', 'seconds', 'entries', 'by_check')})
    show('sch_read', {k: reads[k] for k in ('summary', 'nets')})
    save('e1_review', out)


if __name__ == '__main__':
    main()

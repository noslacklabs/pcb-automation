"""Experiment 2: sch_tidy on generated sheets, with our own parity check as the witness.

For each sheet: KiCad's netlist, ERC and the pin-for-pin parity with expected_nets.json before
and after, Copper's own report (style used, fallbacks), which files changed, and before/after
pictures in the results folder.

    python eval/phase0/e2_tidy.py [sheet ...]      default: one channel sheet and the five other sheets
"""

import hashlib
import shutil
import sys

from common import RESULTS, erc, fresh_copy, kicad_cli, netlist, parity, save, show, tool

SHEETS = sys.argv[1:] or ['channels_01_04.kicad_sch', 'power.kicad_sch', 'mcu.kicad_sch', 'control.kicad_sch',
                          'sense.kicad_sch', 'socket.kicad_sch']


def hashes(project):
    return {str(p.relative_to(project)).replace('\\', '/'): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(project.rglob('*')) if p.is_file() and '.copper' not in p.parts}


def picture(project, sheet, tag):
    """SVG of one sheet from kicad-cli (it plots every sheet; keep the one asked for)."""
    out = RESULTS / 'e2_svg' / tag
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    kicad_cli('sch', 'export', 'svg', '-o', out, project / 'ic-tester.kicad_sch')
    return str(out)


def main():
    results = {}
    for sheet in SHEETS:
        project = fresh_copy('tidy')
        before = {'nets': netlist(project), 'erc': erc(project), 'parity': parity(project), 'files': hashes(project)}
        ok, rd, _ = tool('sch_read', project=str(project), query='readability', sheet=sheet)
        svg_before = picture(project, sheet, f'{sheet}-before')

        # Without force Copper leaves a sheet it takes for hand-wired alone; record that, then force it.
        _, kept, _ = tool('sch_tidy', project=str(project), sheet=sheet)
        default_style = kept.get('style_used')
        ok, t, secs = tool('sch_tidy', project=str(project), sheet=sheet, force=True)
        after = {'nets': netlist(project), 'erc': erc(project), 'parity': parity(project), 'files': hashes(project)}
        ok2, rd2, _ = tool('sch_read', project=str(project), query='readability', sheet=sheet)
        svg_after = picture(project, sheet, f'{sheet}-after')
        keys = ('score', 'overlaps', 'wire_crossings', 'labels', 'labels_per_signal_net', 'wired_local_ratio',
                'wire_through_text_or_body', 'paper', 'paper_fill')
        results[sheet] = {
            'style_used_without_force': default_style, 'tidy_ok': ok, 'seconds': secs,
            'copper_report': {k: t.get(k) for k in ('style_used', 'fallback', 'fallbacks', 'connectivity', 'written',
                                                    'paper', 'hard', 'error', 'message', 'fix', 'blocks', 'notes')
                              if k in t},
            'witness': {
                'kicad_netlist_identical': before['nets'] == after['nets'],
                'nets_before': len(before['nets']), 'nets_after': len(after['nets']),
                'parity_differences_before': before['parity']['differences'],
                'parity_differences_after': after['parity']['differences'],
                'erc_before': before['erc'], 'erc_after': after['erc'],
                'files_changed': sorted(k for k in after['files'] if before['files'].get(k) != after['files'][k]),
            },
            'readability_before': {k: rd.get(k) for k in keys if k in rd},
            'readability_after': {k: rd2.get(k) for k in keys if k in rd2},
            'svg_before': svg_before, 'svg_after': svg_after,
        }
        save(f'e2_tidy_raw_{sheet}', t)
        shutil.copy(project / sheet, RESULTS / f'e2_after_{sheet}')
        preview = project / 'copper-out' / 'preview' / sheet.replace('.kicad_sch', '.png')
        if preview.exists():
            shutil.copy(preview, RESULTS / f'e2_after_{preview.name}')
    show('sch_tidy', results)
    save('e2_tidy', results)


if __name__ == '__main__':
    main()

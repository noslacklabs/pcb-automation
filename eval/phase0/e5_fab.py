"""Extra experiment: Copper's fab_export on the scratch copy, compared with ic-tester's own fab pack.

Offline (no stock check). Looks at what blocks the export, which files come out, and how the
placement file relates to ic-tester's CPL, which is in the enclosure frame (drill origin = enclosure
corner). The ic-tester fab pack is only read.
"""

import csv
import io
import zipfile
from collections import Counter

from common import save, show, source_project, fresh_copy, tool


def read_csv(text):
    return list(csv.DictReader(io.StringIO(text)))


def main():
    project = fresh_copy('fab')
    ok0, blocked, secs0 = tool('fab_export', project=str(project), check_stock=False)
    out = {'first_call': {'ok': ok0, 'seconds': secs0,
                          'blockers': blocked.get('blockers') or {k: blocked.get(k) for k in ('error', 'message', 'fix')}}}
    ok, r, secs = tool('fab_export', project=str(project), check_stock=False, waive=['parts'])
    out['waived_parts'] = {'ok': ok, 'seconds': secs, 'keys': sorted(r),
                           'summary': r.get('summary'), 'files': r.get('files'), 'warnings': r.get('warnings'),
                           'error': {k: r.get(k) for k in ('error', 'message', 'fix') if k in r}}
    save('e5_fab_raw', r)

    fab = project / 'copper-out' / 'fab'
    produced = sorted(str(p.relative_to(fab)).replace('\\', '/') for p in fab.rglob('*') if p.is_file()) if fab.exists() else []
    out['produced'] = produced
    for z in fab.glob('*.zip') if fab.exists() else []:
        out['zip'] = {'name': z.name, 'members': sorted(zipfile.ZipFile(z).namelist())}

    ours = source_project() / 'out' / 'fab' / 'ic-tester-cpl.csv'
    theirs = next((p for p in fab.rglob('*.csv') if 'cpl' in p.name.lower() or 'pos' in p.name.lower()
                   or 'place' in p.name.lower()), None) if fab.exists() else None
    if ours.exists() and theirs:
        a = {row['Ref']: row for row in read_csv(ours.read_text(encoding='utf-8'))}
        rows = read_csv(theirs.read_text(encoding='utf-8-sig'))
        b = {row['Designator']: row for row in rows}
        dx, dy, drot = Counter(), Counter(), Counter()
        for ref in sorted(set(a) & set(b)):
            bx = float(b[ref]['Mid X'].rstrip('m'))
            by = float(b[ref]['Mid Y'].rstrip('m'))
            dx[round(bx - float(a[ref]['PosX']), 2)] += 1
            dy[round(by - float(a[ref]['PosY']), 2)] += 1
            drot[round((float(b[ref]['Rotation']) - float(a[ref]['Rot'])) % 360, 1)] += 1
        out['placement'] = {'copper_file': theirs.name, 'columns': list(rows[0]) if rows else None,
                            'refs_ic_tester': len(a), 'refs_copper': len(b), 'common': len(set(a) & set(b)),
                            'only_ic_tester': sorted(set(a) - set(b))[:10], 'only_copper': sorted(set(b) - set(a))[:10],
                            'x_offset_mm (copper - ic_tester): count': dx.most_common(4),
                            'y_offset_mm: count': dy.most_common(4),
                            'rotation_difference_deg: count': drot.most_common(8)}
    show('fab_export', out)
    save('e5_fab', out)


if __name__ == '__main__':
    main()

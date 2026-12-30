"""Fab stage: what the board house needs, and the board STEP, all from KiCad and all in the enclosure frame.

    report = fab.export(pcb, house=fabs.load('jlcpcb'), outline=mech.outline_box(constraints))   # <project>/fab/

The board's drill origin is the enclosure corner (mech.py), and every file here is plotted from it,
so the gerbers, the placement file and the STEP drop into the CAD model without an offset. The board house's
wishes (columns, drill files, mask subtraction) come from fabs.formats. Files:

- `<name>-gerbers.zip`: one gerber per copper, paste, silkscreen and mask layer and the outline, and the drill
  files (plated and unplated apart, or in one file, as the fab wants) with a drill map. The loose files stay in
  `gerbers/`.
- `<name>-bom.csv`: the fab's columns, one line per value, footprint and part number, from KiCad's schematic. DNP
  parts are left out by KiCad.
- `<name>-cpl.csv`: the assembled parts in the fab's columns, or as KiCad writes them when the fab asks for
  that. Rotations carry the fab's per-package corrections when Copper has a table for it (`corrected` lists them);
  the table is the community's, so the fab's own preview has the last word.
- `<name>-pos.csv`: KiCad's own placement file of every part, DNP ones included and never corrected: what the CAD
  model matches the STEP's bodies against (interference.py).
- `<name>-board.step`: the board with every component model KiCad can find. Parts whose model
  file is missing are listed (`no_model`); the interference stage decides what that means.

A fab that only makes bare boards gets no BOM and no placement file.

The gate ('ok') checks the pack itself, not the design (ERC, DRC and parity came earlier):

- a gerber for every layer of the stack and the plated drill file, none of them empty;
- the BOM and the placement file name the same parts (the surface-mount ones, for a fab that lists only those);
- the board's outline is where the constraints put it (`outline`), and every placed part lies inside
  it, in the drill-origin frame. The expected outline has to come from outside the board file: a
  board without its drill origin puts its outline and its parts where they sit on the KiCad page,
  and the two still agree with each other;
- every BOM line has the part number the fab orders by, except the parts named in `consigned`;
- the STEP was written.
"""

import csv
import io
import re
import shutil
import time
import zipfile
from pathlib import Path

from . import copper, fabs, geometry, kicad, worker

TECH_LAYERS = ['F.Paste', 'B.Paste', 'F.Silkscreen', 'B.Silkscreen', 'F.Mask', 'B.Mask', 'Edge.Cuts']
BOM_FIELDS = ('Value', 'Reference', 'Footprint', 'LCSC', 'MPN', 'Manufacturer', 'Notes', '${QUANTITY}')
MOUNT = {'SMD': 'Surface mount', 'THT': 'Thru-hole'}
_NO_MODEL = re.compile(r'Could not add 3D model for (\S+?)\.?$', re.M)
TOLERANCE = 0.01
EDGE = 0.1                  # mm between the outline's box (KiCad's includes half the edge line) and the expected one


class FabError(RuntimeError):
    pass


def _board_frame(pcb):
    """Worker job: the copper layers in stack order, the outline's box in the drill-origin frame (Y up), the via sizes,
    and what the placement file does not say about each part."""
    import pcbnew
    b = pcbnew.LoadBoard(str(pcb))
    aux = b.GetDesignSettings().GetAuxOrigin()
    box = b.GetBoardEdgesBoundingBox()
    mm = pcbnew.ToMM
    x0, x1 = mm(box.GetLeft() - aux.x), mm(box.GetRight() - aux.x)
    y0, y1 = -mm(box.GetBottom() - aux.y), -mm(box.GetTop() - aux.y)     # page Y runs down, the frame's up
    stack = b.GetEnabledLayers().CuStack()
    vias, parts = {}, {}
    for t in b.GetTracks():
        if t.Type() == pcbnew.PCB_VIA_T:
            size = (round(mm(t.GetWidth(pcbnew.F_Cu)), 4), round(mm(t.GetDrillValue()), 4))
            vias[size] = vias.get(size, 0) + 1
    for fp in b.GetFootprints():
        a, pads = fp.GetAttributes(), [p.GetPosition() for p in fp.Pads()]
        x, y = ([sum(f(c.x if i == 0 else c.y for c in pads) for f in (min, max)) / 2 for i in (0, 1)] if pads
                else [fp.GetPosition().x, fp.GetPosition().y])
        parts[fp.GetReference()] = {
            'lib': str(fp.GetFPID().GetLibNickname()), 'rot': fp.GetOrientationDegrees() % 360,
            'mount': 'SMD' if a & pcbnew.FP_SMD else 'THT' if a & pcbnew.FP_THROUGH_HOLE else '',
            'fields': {str(f.GetName()): str(f.GetText()) for f in fp.GetFields() if f.GetText()},
            'pads_off_mm': round(((x - fp.GetPosition().x) ** 2 + (y - fp.GetPosition().y) ** 2) ** 0.5 / 1e6, 3)}
    edge = pcbnew.SHAPE_POLY_SET()
    b.GetBoardPolygonOutlines(edge, False)
    line = edge.Outline(0) if edge.OutlineCount() else None
    def points(chain):
        return [[round(mm(p.x - aux.x), 4), round(-mm(p.y - aux.y), 4)] for p in (chain.CPoint(i) for i in range(chain.PointCount()))]
    return {'copper_layers': [str(b.GetStandardLayerName(layer)) for layer in stack],
            'layer_names': {str(b.GetStandardLayerName(layer)): str(b.GetLayerName(layer)) for layer in stack},
            'corners': points(line) if line else [],
            'cutouts': [points(edge.Hole(0, i)) for i in range(edge.HoleCount(0))] if line else [],
            'outline_box': [round(v, 4) for v in (x0, y0, x1, y1)], 'drill_origin': [mm(aux.x), mm(aux.y)],
            'vias': [[d, h, n] for (d, h), n in sorted(vias.items())], 'parts': parts}


def parse_bom(text):
    """kicad-cli's BOM (BOM_FIELDS) -> [{'value', 'refs', 'footprint', 'lcsc', 'mpn', 'manufacturer', 'notes', 'qty'}]."""
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        refs = [r.strip() for r in row['Reference'].split(',') if r.strip()]
        rows.append({'value': row['Value'], 'refs': refs, 'footprint': row['Footprint'], 'lcsc': row['LCSC'].strip(),
                     'mpn': row['MPN'].strip(), 'manufacturer': row['Manufacturer'].strip(), 'notes': (row.get('Notes') or '').strip(),
                     'qty': int(row['${QUANTITY}'] or len(refs))})
    return rows


def parse_pos(text):
    """kicad-cli's placement file (csv, mm) -> [{'ref', 'value', 'package', 'x', 'y', 'rot', 'side'}]."""
    return [{'ref': r['Ref'], 'value': r['Val'], 'package': r['Package'], 'x': float(r['PosX']), 'y': float(r['PosY']),
             'rot': float(r['Rot']), 'side': r['Side']} for r in csv.DictReader(io.StringIO(text))]


def table(columns, rows, quote=False):
    """Rows as a CSV file with the fab's columns, [(header, template)]: '{ref}' and the like name a row's values."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n', quoting=csv.QUOTE_ALL if quote else csv.QUOTE_MINIMAL)
    w.writerow([header for header, _ in columns])
    for row in rows:
        try:
            w.writerow([template.format(**row) for _, template in columns])
        except (KeyError, IndexError) as error:
            raise FabError(f'the fab asks for a column this tool does not know: {error}') from error
    return out.getvalue()


def bom_table(bom, formats, parts=None, consigned=()):
    """The BOM in the fab's columns. `parts` is _board_frame's, for how a part is mounted."""
    number = (formats['part_field'] or 'MPN').lower()
    rows = []
    for i, line in enumerate(bom, 1):
        mounts = sorted({MOUNT[m] for r in line['refs'] if (m := (parts or {}).get(r, {}).get('mount'))})
        sent = all(r in set(consigned) for r in line['refs'])
        value = line['value']           # without the fab's number, the manufacturer's is all there is to go by
        if not line.get(number) and line['mpn'] and line['mpn'] not in value:
            value = f"{value}, {line['mpn']}"
        rows.append({**line, 'value': value, 'item': i, 'refs': ','.join(line['refs']), 'part': line.get(number, ''), 'supplier': line['lcsc'],
                     'mount': ', '.join(mounts), 'supplier_notes': '; '.join(filter(None, ['supplied by the customer' if sent else '', line.get('notes')]))})
    return table(formats['bom'], rows, quote=True)


def cpl_table(rows, formats):
    """Placement rows in the fab's columns, rotations from 0 to 360."""
    names = formats['placement']['layer_names']
    return table(formats['placement']['columns'],
                 [{**r, 'layer': names[r['side']], 'rotation': r['rot'] % 360} for r in rows])


def no_model(text):
    """The references kicad-cli's STEP export could not find a model file for."""
    return sorted(set(_NO_MODEL.findall(text)))


def _off_outline(points, outline):
    """The points that are not on the closed line through `outline`."""
    edges = list(zip(outline, outline[1:] + outline[:1]))
    return [p for p in points if not any(geometry.seg_point_dist(*a, *b, *p) <= EDGE for a, b in edges)]


def _same_line(a, b):
    """True when two closed lines run along each other."""
    return not _off_outline(a, b) and not _off_outline(b, a)


def check(layers, gerbers, bom, cpl, box, step, consigned=(), outline=None, field='LCSC', label='LCSC number', unlisted=(),
          corners=None, wanted=None, cutouts=None, wanted_cutouts=None):
    """The pack's gate, on plain data. Returns {'ok', 'problems', ...}. See the module's description.

    `bom` is None for a fab that makes bare boards. `field` is the part field the fab orders by, `label` its name in
    words; `unlisted` are the assembled parts the fab wants in the BOM only (through-hole parts).
    `box` is the outline's box as the board has it, `outline` the box the constraints give; `corners` and `wanted` are
    the two outlines' corners, `cutouts` and `wanted_cutouts` those of every cut-out.
    """
    problems = []
    missing = [layer for layer in layers if not gerbers.get(layer)]
    if missing:
        problems.append('no gerber (or an empty one) for ' + ', '.join(missing))
    if not gerbers.get('PTH'):
        problems.append('no plated drill file')
    in_bom = sorted(r for line in bom or [] for r in line['refs'] if r not in set(unlisted))
    in_cpl = sorted(r['ref'] for r in cpl)
    if bom is not None and in_bom != in_cpl:
        only_bom, only_cpl = sorted(set(in_bom) - set(in_cpl)), sorted(set(in_cpl) - set(in_bom))
        problems.append('BOM and placement file differ: ' + '; '.join(
            filter(None, [only_bom and 'only in the BOM ' + ', '.join(only_bom),
                          only_cpl and 'only in the placement file ' + ', '.join(only_cpl)])))
    if outline and any(abs(a - b) > EDGE for a, b in zip(box, outline)):
        problems.append(f'the board outline is at {box}, the constraints put it at {outline} (from the drill origin): '
                        'the drill origin is missing or moved, or the layout is older than the constraints')
    elif corners is not None and wanted and (off := _off_outline(corners, wanted) + _off_outline(wanted, corners)):
        problems.append('the board outline has another shape than the constraints give it, at '
                        + ', '.join(f'({x:g}, {y:g})' for x, y in off[:6]))
    if cutouts is not None and wanted_cutouts is not None:
        lost = [w for w in wanted_cutouts if not any(_same_line(w, c) for c in cutouts)]
        extra = [c for c in cutouts if not any(_same_line(w, c) for w in wanted_cutouts)]
        for what, where in (('the constraints ask for a cut-out that the board has not', lost), ('the board has a cut-out that the constraints do not ask for', extra)):
            problems += [f'{what}, around ({(min(xs) + max(xs)) / 2:.2f}, {(min(ys) + max(ys)) / 2:.2f})' for xs, ys in (zip(*p) for p in where)]
    x0, y0, x1, y1 = outline or box
    outside = [r['ref'] for r in cpl if not (x0 - TOLERANCE <= r['x'] <= x1 + TOLERANCE
                                             and y0 - TOLERANCE <= r['y'] <= y1 + TOLERANCE)]
    if outside:
        problems.append(f'{len(outside)} placed parts outside the outline {outline or box} in the drill-origin frame: '
                        + ', '.join(outside[:10]))
    bare = sorted(r for line in bom or [] if not line[(field or 'mpn').lower()] for r in line['refs'])
    unexpected = [r for r in bare if r not in set(consigned)]
    if unexpected:
        problems.append(f'BOM lines without a number ({label}): ' + ', '.join(unexpected))
    if not step:
        problems.append('no board STEP')
    return {'ok': not problems, 'problems': problems, 'bom_lines': len(bom or []), 'placed': len(cpl),
            'without_number': bare, 'mpn_of': {r: line['mpn'] for line in bom or [] for r in line['refs'] if r in bare},
            'part_label': label, 'outside_outline': outside}


def export(pcb, out=None, consigned=(), step=True, outline=None, house=None, corners=None, cutouts=None):
    """Write the fab pack and the board STEP of `pcb` into `out` (default: <project>/fab) and check them.

    `house`: the board house (fabs.load; default JLCPCB). `consigned`: references that may have no part number (parts
    sent to the assembler). `outline`: the outline's box from the constraints (mech.outline_box), `corners` its corners (mech.outline_points), `cutouts` those of the cut-outs (mech.cutout_points); without them the pack
    is only checked against the board itself, which does not show a missing drill origin. The schematic is the
    .kicad_sch next to the board. Returns the report.
    """
    pcb = Path(pcb).resolve()
    sch = pcb.with_suffix('.kicad_sch')
    if not sch.is_file():
        raise FabError(f'no schematic next to {pcb.name}: the BOM comes from {sch.name}')
    out = Path(out) if out else pcb.parent / 'fab'
    if out.exists():
        shutil.rmtree(out)
    gerb = out / 'gerbers'
    gerb.mkdir(parents=True)
    name, t0 = pcb.stem, time.time()
    frame = worker.call('pcb_automation.fab:_board_frame', pcb=str(pcb))
    layers = frame['copper_layers'] + TECH_LAYERS

    house = house or fabs.load(layers=len(frame['copper_layers']))
    formats = fabs.formats(house)
    kicad.run('pcb', 'export', 'gerbers', '--layers', ','.join(layers), '--use-drill-file-origin',
              *(['--subtract-soldermask'] if formats['gerber']['subtract_soldermask'] else []), '-o', str(gerb), pcb)
    kicad.run('pcb', 'export', 'drill', '--drill-origin', 'plot', *(['--excellon-separate-th'] if formats['drill']['separate'] else []),
              '--generate-map', '--map-format', 'gerberx2', '-o', str(gerb) + '/', pcb)
    written = {}
    for layer in layers:              # Protel extensions (.gtl, .g1, .gm1); a file is named after the layer's own name
        own = frame['layer_names'].get(layer, layer)
        found = [f for f in gerb.glob(f"{name}-{own.replace('.', '_')}.*") if not f.name.endswith('.gbrjob')]
        written[layer] = len(found) == 1 and found[0].stat().st_size > 0
    for kind, f in ((('PTH', gerb / f'{name}-PTH.drl'), ('NPTH', gerb / f'{name}-NPTH.drl')) if formats['drill']['separate']
                    else (('PTH', gerb / f'{name}.drl'),)):
        written[kind] = f.is_file() and f.stat().st_size > 0
    zipped = out / f'{name}-gerbers.zip'
    with zipfile.ZipFile(zipped, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(gerb.iterdir()):
            z.write(f, f.name)

    raw, files = out / 'raw.csv', {'gerbers': str(zipped), 'bom': None, 'cpl': None}
    pos = ['pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'both', '--use-drill-file-origin']
    pos_file = out / f'{name}-pos.csv'
    kicad.run(*pos, '-o', pos_file, pcb)
    every = parse_pos(pos_file.read_text(encoding='utf-8'))
    kicad.run(*pos, '--exclude-dnp', '-o', raw, pcb)
    fitted = cpl = parse_pos(raw.read_text(encoding='utf-8'))
    bom, unlisted, corrected, off_centre = None, [], {}, []
    if formats['assembles']:
        number = formats['part_field'] or 'MPN'
        kicad.run('sch', 'export', 'bom', '--fields', ','.join(BOM_FIELDS), '--labels', ','.join(BOM_FIELDS), '--group-by',
                  f'Value,Footprint,{number}', '--ref-range-delimiter', '', '--exclude-dnp', '-o', raw, sch)
        bom = parse_bom(raw.read_text(encoding='utf-8'))
        files['bom'], files['cpl'] = str(out / f'{name}-bom.csv'), str(out / f'{name}-cpl.csv')
        Path(files['bom']).write_text(bom_table(bom, formats, frame['parts'], consigned), encoding='utf-8', newline='\n')
        if formats['placement']['smd_only']:
            unlisted = [r['ref'] for r in cpl if frame['parts'][r['ref']]['mount'] != 'SMD']
            cpl = [r for r in cpl if r['ref'] not in set(unlisted)]
        if formats['placement']['columns']:
            rows = [{**r, 'lib': frame['parts'][r['ref']]['lib'], 'rot': frame['parts'][r['ref']]['rot'],
                     'fields': frame['parts'][r['ref']]['fields']} for r in cpl]
            if formats['placement']['rotations']:
                rows = copper.fab_rotations(house['profile'], rows)
                corrected = {r['ref']: r['corrected'] for r in rows if r['corrected']}
                off_centre = sorted(r['ref'] for r in rows if frame['parts'][r['ref']]['pads_off_mm'] > 0.1)
            Path(files['cpl']).write_text(cpl_table(rows, formats), encoding='utf-8', newline='\n')
        else:                               # KiCad's own placement file, as KiCad writes it
            kicad.run(*pos, '--exclude-dnp', *(['--smd-only'] if formats['placement']['smd_only'] else []), '-o', files['cpl'], pcb)
            cpl = parse_pos(Path(files['cpl']).read_text(encoding='utf-8'))
    raw.unlink()

    report = {'out': str(out), 'copper_layers': frame['copper_layers'], 'outline_box': frame['outline_box'],
              'outline_expected': outline, 'drill_origin': frame['drill_origin'],
              'fab': house['label'], 'files': {**files, 'pos': str(pos_file)}, 'assembled': sorted(r['ref'] for r in fitted),
              'corrected': corrected, 'off_centre': off_centre, 'extra_cost': fabs.extra_cost(house, frame['vias']),
              'notes': house.get('notes', []), 'not_in_placement': sorted(unlisted),
              'gerber_files': len(list(gerb.iterdir())), 'parts': len(every)}
    step_file = None
    if step:
        step_file = out / f'{name}-board.step'
        r = kicad.run('pcb', 'export', 'step', '--drill-origin', '--subst-models', '--force', '-o', step_file, pcb)
        step_file = step_file if step_file.is_file() and step_file.stat().st_size > 0 else None
        report['files']['step'] = str(step_file) if step_file else None
        report['no_model'] = no_model(r.stdout + r.stderr)
    report.update(check(layers, written, bom, cpl, frame['outline_box'], step_file or not step, consigned, outline,
                        formats['part_field'], formats['part_label'], unlisted, frame['corners'], corners, frame['cutouts'], cutouts))
    report['seconds'] = round(time.time() - t0, 1)
    return report

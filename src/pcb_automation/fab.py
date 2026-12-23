"""Fab stage: what the board house needs, and the board STEP, all from KiCad and all in the enclosure frame.

    report = fab.export(pcb, outline=mech.outline_box(constraints))      # writes <project>/fab/

The board's drill origin is the enclosure corner (mech.py), and every file here is plotted from it,
so the gerbers, the placement file and the STEP drop into the CAD model without an offset. Files:

- `<name>-gerbers.zip`: one gerber per copper, paste, silkscreen and mask layer and the outline,
  plotted with the mask subtracted from the silkscreen, and the drill files (plated and unplated
  apart) with a drill map. The loose files stay in `gerbers/`.
- `<name>-bom.csv`: JLCPCB's columns (Comment, Designator, Footprint, LCSC Part #), one line per
  value, footprint and LCSC number, from KiCad's schematic. DNP parts are left out by KiCad.
- `<name>-cpl.csv`: JLCPCB's columns (Designator, Mid X, Mid Y, Layer, Rotation), the assembled parts.
  KiCad's rotations, without the fab's per-package corrections: check them in the fab's viewer.
- `<name>-pos.csv`: KiCad's own placement file of every part, DNP ones included: what the CAD
  model matches the STEP's bodies against (interference.py).
- `<name>-board.step`: the board with every component model KiCad can find. Parts whose model
  file is missing are listed (`no_model`); the interference stage decides what that means.

The gate ('ok') checks the pack itself, not the design (ERC, DRC and parity came earlier):

- a gerber for every layer of the stack and the plated drill file, none of them empty;
- the BOM and the placement file name the same parts;
- the board's outline is where the constraints put it (`outline`), and every placed part lies inside
  it, in the drill-origin frame. The expected outline has to come from outside the board file: a
  board without its drill origin puts its outline and its parts where they sit on the KiCad page,
  and the two still agree with each other;
- every BOM line has an LCSC number, except the parts named in `consigned`;
- the STEP was written.
"""

import csv
import io
import re
import shutil
import time
import zipfile
from pathlib import Path

from . import kicad, worker

TECH_LAYERS = ['F.Paste', 'B.Paste', 'F.Silkscreen', 'B.Silkscreen', 'F.Mask', 'B.Mask', 'Edge.Cuts']
BOM_FIELDS = 'Value,Reference,Footprint,LCSC,${QUANTITY}'
BOM_LABELS = 'Comment,Designator,Footprint,LCSC Part #,Quantity'
_NO_MODEL = re.compile(r'Could not add 3D model for (\S+?)\.?$', re.M)
TOLERANCE = 0.01
EDGE = 0.1                  # mm between the outline's box (KiCad's includes half the edge line) and the expected one


class FabError(RuntimeError):
    pass


def _board_frame(pcb):
    """Worker job: the copper layers in stack order and the outline's box in the drill-origin frame (Y up)."""
    import pcbnew
    b = pcbnew.LoadBoard(str(pcb))
    aux = b.GetDesignSettings().GetAuxOrigin()
    box = b.GetBoardEdgesBoundingBox()
    mm = pcbnew.ToMM
    x0, x1 = mm(box.GetLeft() - aux.x), mm(box.GetRight() - aux.x)
    y0, y1 = -mm(box.GetBottom() - aux.y), -mm(box.GetTop() - aux.y)     # page Y runs down, the frame's up
    stack = b.GetEnabledLayers().CuStack()
    return {'copper_layers': [str(b.GetStandardLayerName(layer)) for layer in stack],
            'layer_names': {str(b.GetStandardLayerName(layer)): str(b.GetLayerName(layer)) for layer in stack},
            'outline_box': [round(v, 4) for v in (x0, y0, x1, y1)], 'drill_origin': [mm(aux.x), mm(aux.y)]}


def parse_bom(text):
    """kicad-cli's BOM in JLCPCB's columns -> [{'comment', 'refs', 'footprint', 'lcsc', 'qty'}]."""
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        refs = [r.strip() for r in row['Designator'].split(',') if r.strip()]
        rows.append({'comment': row['Comment'], 'refs': refs, 'footprint': row['Footprint'],
                     'lcsc': row['LCSC Part #'].strip(), 'qty': int(row['Quantity'] or len(refs))})
    return rows


def parse_pos(text):
    """kicad-cli's placement file (csv, mm) -> [{'ref', 'value', 'package', 'x', 'y', 'rot', 'side'}]."""
    return [{'ref': r['Ref'], 'value': r['Val'], 'package': r['Package'], 'x': float(r['PosX']), 'y': float(r['PosY']),
             'rot': float(r['Rot']), 'side': r['Side']} for r in csv.DictReader(io.StringIO(text))]


def jlc_cpl(rows):
    """Placement rows as JLCPCB's CPL (Designator, Mid X, Mid Y, Layer, Rotation)."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator='\n')
    w.writerow(['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
    for r in rows:
        rot = r['rot'] % 360
        w.writerow([r['ref'], f"{r['x']:.4f}mm", f"{r['y']:.4f}mm", 'Top' if r['side'] == 'top' else 'Bottom',
                    f'{rot:g}'])
    return out.getvalue()


def no_model(text):
    """The references kicad-cli's STEP export could not find a model file for."""
    return sorted(set(_NO_MODEL.findall(text)))


def check(layers, gerbers, bom, cpl, box, step, consigned=(), outline=None):
    """The pack's gate, on plain data. Returns {'ok', 'problems', ...}. See the module's description.

    `box` is the outline's box as the board has it, `outline` the box the constraints give.
    """
    problems = []
    missing = [layer for layer in layers if not gerbers.get(layer)]
    if missing:
        problems.append('no gerber (or an empty one) for ' + ', '.join(missing))
    if not gerbers.get('PTH'):
        problems.append('no plated drill file')
    in_bom = sorted(r for line in bom for r in line['refs'])
    in_cpl = sorted(r['ref'] for r in cpl)
    if in_bom != in_cpl:
        only_bom, only_cpl = sorted(set(in_bom) - set(in_cpl)), sorted(set(in_cpl) - set(in_bom))
        problems.append('BOM and placement file differ: ' + '; '.join(
            filter(None, [only_bom and 'only in the BOM ' + ', '.join(only_bom),
                          only_cpl and 'only in the placement file ' + ', '.join(only_cpl)])))
    if outline and any(abs(a - b) > EDGE for a, b in zip(box, outline)):
        problems.append(f'the board outline is at {box}, the constraints put it at {outline} (from the drill origin): '
                        'the drill origin is missing or moved, or the layout is older than the constraints')
    x0, y0, x1, y1 = outline or box
    outside = [r['ref'] for r in cpl if not (x0 - TOLERANCE <= r['x'] <= x1 + TOLERANCE
                                             and y0 - TOLERANCE <= r['y'] <= y1 + TOLERANCE)]
    if outside:
        problems.append(f'{len(outside)} placed parts outside the outline {outline or box} in the drill-origin frame: '
                        + ', '.join(outside[:10]))
    bare = sorted(r for line in bom if not line['lcsc'] for r in line['refs'])
    unexpected = [r for r in bare if r not in set(consigned)]
    if unexpected:
        problems.append('BOM lines without an LCSC number: ' + ', '.join(unexpected))
    if not step:
        problems.append('no board STEP')
    return {'ok': not problems, 'problems': problems, 'bom_lines': len(bom), 'placed': len(cpl),
            'without_lcsc': bare, 'outside_outline': outside}


def export(pcb, out=None, consigned=(), step=True, outline=None):
    """Write the fab pack and the board STEP of `pcb` into `out` (default: <project>/fab) and check them.

    `consigned`: references that may have no LCSC number (parts sent to the assembler). `outline`:
    the outline's box from the constraints (mech.outline_box); without it the pack is only checked
    against the board itself, which does not show a missing drill origin. The schematic is the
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

    kicad.run('pcb', 'export', 'gerbers', '--layers', ','.join(layers), '--use-drill-file-origin',
              '--subtract-soldermask', '-o', str(gerb), pcb)
    kicad.run('pcb', 'export', 'drill', '--drill-origin', 'plot', '--excellon-separate-th', '--generate-map',
              '--map-format', 'gerberx2', '-o', str(gerb) + '/', pcb)
    written = {}
    for layer in layers:              # Protel extensions (.gtl, .g1, .gm1); a file is named after the layer's own name
        own = frame['layer_names'].get(layer, layer)
        found = [f for f in gerb.glob(f"{name}-{own.replace('.', '_')}.*") if not f.name.endswith('.gbrjob')]
        written[layer] = len(found) == 1 and found[0].stat().st_size > 0
    for kind in ('PTH', 'NPTH'):
        f = gerb / f'{name}-{kind}.drl'
        written[kind] = f.is_file() and f.stat().st_size > 0
    zipped = out / f'{name}-gerbers.zip'
    with zipfile.ZipFile(zipped, 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(gerb.iterdir()):
            z.write(f, f.name)

    bom_file = out / f'{name}-bom.csv'
    kicad.run('sch', 'export', 'bom', '--fields', BOM_FIELDS, '--labels', BOM_LABELS, '--group-by', 'Value,Footprint,LCSC',
              '--ref-range-delimiter', '', '--exclude-dnp', '-o', bom_file, sch)
    bom = parse_bom(bom_file.read_text(encoding='utf-8'))
    pos_file, cpl_file = out / f'{name}-pos.csv', out / f'{name}-cpl.csv'
    kicad.run('pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'both', '--use-drill-file-origin',
              '-o', pos_file, pcb)
    every = parse_pos(pos_file.read_text(encoding='utf-8'))
    tmp = out / 'assembled-pos.csv'
    kicad.run('pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'both', '--use-drill-file-origin',
              '--exclude-dnp', '-o', tmp, pcb)
    cpl = parse_pos(tmp.read_text(encoding='utf-8'))
    tmp.unlink()
    cpl_file.write_text(jlc_cpl(cpl), encoding='utf-8', newline='\n')

    report = {'out': str(out), 'copper_layers': frame['copper_layers'], 'outline_box': frame['outline_box'],
              'outline_expected': outline, 'drill_origin': frame['drill_origin'],
              'files': {'gerbers': str(zipped), 'bom': str(bom_file), 'cpl': str(cpl_file), 'pos': str(pos_file)},
              'gerber_files': len(list(gerb.iterdir())), 'parts': len(every)}
    step_file = None
    if step:
        step_file = out / f'{name}-board.step'
        r = kicad.run('pcb', 'export', 'step', '--drill-origin', '--subst-models', '--force', '-o', step_file, pcb)
        step_file = step_file if step_file.is_file() and step_file.stat().st_size > 0 else None
        report['files']['step'] = str(step_file) if step_file else None
        report['no_model'] = no_model(r.stdout + r.stderr)
    report.update(check(layers, written, bom, cpl, frame['outline_box'], step_file or not step, consigned, outline))
    report['seconds'] = round(time.time() - t0, 1)
    return report

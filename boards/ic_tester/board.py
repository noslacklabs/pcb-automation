"""The ic-tester Rev A board (28-channel IC tester, 436 parts, 4 layers, 190 x 120 mm), built with pcb-automation.

The design itself is not in this repository. It is read from an ic-tester checkout, whose path
comes from local.toml ([boards.ic_tester] repo) or IC_TESTER_REPO, and nothing is ever written there:

- the circuit:    hardware/gen/build_schematic.py  (every part and the net of every pin)
- the enclosure:  cad/ic_tester_model.py           (its constants give the mechanical constraints)
- the placement:  hardware/gen/build_pcb.py        (`place`, `power_stage`, `place_satellites`, rules)
- project symbols and footprints: hardware/ic-tester/ic-tester.kicad_sym, ic-tester.pretty, ic-tester.3dshapes

What this file adds is the glue: the description becomes a pcb_automation Design, the CAD constants
become a constraints file, ic-tester's placement functions run against pcb_automation's Board, and
the hand-laid blocks (USB pair, Kelvin pair, the two ground links) are laid with recipes.

    python -m pcb_automation build boards/ic_tester/board.py     every stage, stopping at the first failed gate
    python boards/ic_tester/board.py                             the same
    python boards/ic_tester/board.py route [engines]             one stage (schematic, layout, route, fab,
                                                                 interference) on what the earlier ones left
    python boards/ic_tester/board.py route freerouting+copper --reuse    route again on Freerouting's last session

Routing is Freerouting, then Copper's router on what Freerouting left open, and a second attempt from
the unrouted board when connections are still open (Freerouting's result varies from run to run).
The interference stage runs ic-tester's own enclosure model (cad/ic_tester_model.py) around this
board's STEP, in a Python with build123d.

Output goes to <scratch>/boards/ic-tester/.
"""

import importlib
import json
import sys
from pathlib import Path

from pcb_automation import config
from pcb_automation.intent import Design

NAME = 'ic-tester'
HAND_LAID = ['USB_DP', 'USB_DM', '/Power/SHUNT_P', '/Power/SHUNT_N']
CONSIGNED = ['L1', 'U20']             # the inductor and the ESP32 module


def repo():
    return Path(config.board('ic_tester', 'repo'))


def out_dir():
    return config.scratch_dir() / 'boards'


def _gen(name):
    """A module of ic-tester's hardware/gen, loaded from the checkout without leaving bytecode there."""
    import os
    sys.dont_write_bytecode = True
    gen = str(repo() / 'hardware' / 'gen')
    if gen not in sys.path:
        sys.path.insert(0, gen)
    os.environ.setdefault('KICAD_BIN', str(config.kicad_cli().parent))
    os.environ.setdefault('KICAD_SYMBOL_DIR', str(config.kicad_cli().parent.parent / 'share' / 'kicad' / 'symbols'))
    return importlib.import_module(name)


# ---------------------------------------------------------------------------------- circuit
def design():
    """ic-tester's description (build_schematic.py) as a pcb_automation Design."""
    bs, schgen = _gen('build_schematic'), _gen('schgen')
    d = Design(NAME, title='IC tester Rev A')
    d.rail(*schgen.POWER)                              # the nets ic-tester draws with power symbols
    for s in bs.P.sheets:
        sheet = d.sheet(s.name, s.file, s.title)
        for part in s.parts():
            if part.ref.startswith('#FLG'):
                d.power_flag(*[n for n in part.net.values() if n])
                continue
            sheet.part(part.ref, part.lib_id, part.value, part.footprint, dict(part.net), **part.fields)
    # no LCSC number: the two parts ic-tester consigns (hardware/README.md: JLCPCB stocks neither), and the
    # board features nobody fits (holes, test pads)
    d.consign(*CONSIGNED)
    d.not_assembled(*[ref for ref, p in d.parts.items() if 'LCSC' not in p.fields and ref not in CONSIGNED])
    return d.validate()


def project_files():
    """The project's own symbol and footprint libraries, copied into the generated project."""
    src = repo() / 'hardware' / NAME
    return [src / f'{NAME}.kicad_sym', src / f'{NAME}.pretty', src / f'{NAME}.3dshapes', src / 'sym-lib-table',
            src / 'fp-lib-table']


files = project_files


def reference_nets():
    """ic-tester's own expected_nets.json: the netlist its generator declares."""
    return json.loads((repo() / 'hardware' / NAME / 'expected_nets.json').read_text(encoding='utf-8'))


def check_schematic(d, report=None):
    """An extra schematic gate: the port is faithful when the Design declares exactly ic-tester's own netlist."""
    from pcb_automation import parity
    same = parity.compare(reference_nets(), {net: pins for net, pins in d.expected_nets().items()})
    return {'against': 'ic-tester expected_nets.json', 'ok': same['differences'] == 0,
            **{k: same[k] for k in ('expected_nets', 'differences')}}


# ---------------------------------------------------------------------------------- mechanics
M3_HOLE = 'MountingHole:MountingHole_3.2mm_M3'


def constraints():
    """The mechanical constraints, computed from the enclosure model's constants (cad/ic_tester_model.py).

    The same arithmetic as the mechanical part of `place()` in ic-tester's build_pcb.py; that function
    still runs afterwards, and the board refuses any fixed part it would put somewhere else.
    """
    from pcb_automation import mech
    K = mech.constants_of(repo() / 'cad' / 'ic_tester_model.py')
    pcb = mech.constants_of(repo() / 'hardware' / 'gen' / 'build_pcb.py')
    x0, y0, x1, y1 = K['PCB_X0'], K['PCB_Y0'], K['PCB_X1'], K['PCB_Y1']
    n = K['PCB_NOTCH'] - x0
    zx, zy = K['ZIF_C']
    half, rows = 19 * K['ZIF_PITCH'] / 2, K['ZIF_ROWS'] / 2

    def tft(u, v):
        return [K['TFT_X0'] + v, K['TFT_Y0'] + u]
    kx = K['KP_X0'] + K['KP_L'] / 2
    hdr = tft(K['TFT_HDR_U0'], K['TFT_HDR_V'])
    sd = [K['TFT_X0'] + K['TFT_PCB_L'] - 53.0 - 1.0, K['TFT_Y0'] + 22.0 - 1.0,
          K['TFT_X0'] + K['TFT_PCB_L'] - 39.0 + 1.0, K['TFT_Y0'] + 37.0 + 1.0]
    return mech.validate({
        'units': 'mm', 'source': 'cad/ic_tester_model.py (ic-tester)',
        'frame': {'origin': [pcb['OX'], pcb['OY']], 'y': 'up'},
        'thickness': K['PCB_T'],
        'outline': [[x0 + n, y0], [x1 - n, y0], [x1 - n, y0 + n], [x1, y0 + n], [x1, y1 - n], [x1 - n, y1 - n],
                    [x1 - n, y1], [x0 + n, y1], [x0 + n, y1 - n], [x0, y1 - n], [x0, y0 + n], [x0 + n, y0 + n]],
        'holes': [{'ref': f'H{i}', 'at': list(xy)} for i, xy in enumerate(K['PCB_HOLES'], start=1)]
        + [{'ref': f'H{i}', 'at': tft(u, v), 'footprint': M3_HOLE, 'value': 'TFT dowel 3 mm'}
           for i, (u, v) in enumerate(((u, v) for u in K['TFT_HOLE_U'] for v in K['TFT_HOLE_V']), start=5)],
        'fixed': [
            # the DIP-40 the ZIF plugs into: contact 1 at the lever end of the front row
            {'ref': 'J1', 'at': [zx - half, zy - rows], 'rot': 90, 'anchor': 'pad:1',
             'check': [{'pad': '40', 'at': [zx - half, zy + rows]}, {'pad': '20', 'at': [zx + half, zy - rows]}]},
            {'ref': 'J3', 'at': hdr, 'rot': 180, 'anchor': 'pad:1',
             'check': [{'pad': '14', 'at': [hdr[0], hdr[1] + 13 * 2.54]}]},
            {'ref': 'J4', 'at': [kx - 3.5 * 2.54, K['KP_HDR_Y']], 'rot': 90, 'anchor': 'pad:1',
             'check': [{'pad': '8', 'at': [kx + 3.5 * 2.54, K['KP_HDR_Y']]}]},
            {'ref': 'U20', 'at': [K['MOD_X0'] + K['MOD_W'] / 2, K['MOD_Y1'] - K['MOD_L'] / 2]},
            {'ref': 'J2', 'at': [K['USB_X'], K['USB_FACE_Y'] - 3.70], 'rot': 180},     # front edge 3.65 mm from the origin
            {'ref': 'D3', 'at': list(K['LED_XY'])},
            {'ref': 'BZ1', 'at': list(K['BUZZER_XY'])},
        ],
        'keepouts': [{'name': 'No parts: TFT microSD socket above', 'rect': sd, 'no': ['footprints']}],
    })


def setup():
    """Stack-up, rules and net classes: the constants of ic-tester's build_pcb.py."""
    from pcb_automation import mech
    pcb = mech.constants_of(repo() / 'hardware' / 'gen' / 'build_pcb.py')
    return {'layers': 4, 'planes': ['In1.Cu'], 'layer_names': {'In1.Cu': 'In1.GND', 'In2.Cu': 'In2.Sig'},
            'rules': pcb['RULES'], 'netclasses': pcb['NETCLASSES'], 'class_nets': {n: 'Power' for n in pcb['POWER_NETS']},
            'title': {'title': 'IC tester Rev A: main PCB', 'rev': 'A',
                      'comments': ['Generated by pcb-automation from the ic-tester description',
                                   'Positions in enclosure coordinates; origin = enclosure corner']}}


def dru():
    """ic-tester's custom design rules (build_pcb.py)."""
    from pcb_automation import mech
    return mech.constants_of(repo() / 'hardware' / 'gen' / 'build_pcb.py')['DRU']


# references kept off the silkscreen until the finish finds room for them: the small parts of a dense board
FAB_REFS = ['Resistor_SMD:*', 'Capacitor_SMD:*', 'LED_SMD:*', 'Fuse:*', 'MountingHole:*', '*:SOT-23', '*:SOT-23-5',
            '*:SOT-23-6', '*:USON*']


class _Placer:
    """pcb_automation's Board with the few extra names ic-tester's `place()` calls."""

    def __init__(self, board):
        self._board = board

    def __getattr__(self, name):
        return getattr(self._board, name)

    def board_only_hole(self, ref, x, y):
        if ref in self._board.fixed:                    # already there from the constraints: only compare
            return self._board.put(ref, x, y, at='origin')
        return self._board.hole(ref, x, y, footprint=M3_HOLE, value='TFT dowel 3 mm')

    def rule_area(self, name, *args, **kwargs):
        if any(z.GetIsRuleArea() and z.GetZoneName() == name for z in self._board.b.Zones()):
            if kwargs.get('block', True):               # same keep-out as in the constraints: only block the packer
                self._board.blocked.append(tuple(args[:4]))
            return None
        return self._board.rule_area(name, *args, **kwargs)


def layout(board, copper_edge=0.4):
    """Placement and hand-laid copper. Runs in KiCad's Python, after the mechanical constraints are on the board.

    The placement is ic-tester's own (`place`, `place_satellites` of build_pcb.py), the ground plane
    and the edge strips as there. Then, as in route_pcb.py before the router runs: the ground
    fan-out, the USB-C crossover, the USB pair, the Kelvin pair and the two ground links, all locked.
    """
    from pcb_automation import recipes
    bp, rp = _gen('build_pcb'), _gen('route_pcb')
    B = _Placer(board)
    bp.place(B)
    bp.place_satellites(B)
    board.edge_strips(copper_edge, layers=('F_Cu', 'In2_Cu', 'B_Cu'))
    board.pour('GND', 'In1_Cu')                          # the solid ground plane under everything

    report = {'gnd_fanout': recipes.gnd_fanout(board)}
    recipes.usb_c_crossover(board, 'J2')
    report['usb_pair'] = bool(rp.usb_pair(board.b))      # the pair's path through U33 to the module is ic-tester's
    recipes.kelvin_pair(board, 'R11', ('2', '3'), 'U17', ('10', '9'))
    rp.bb_ground(board.b)                                # U19 pin 7 to its exposed pad
    recipes.stub_via(board, 'U17', '7')                  # INA226 ground pin, boxed in by its neighbours
    if not report['usb_pair']:
        raise recipes.RecipeError('the USB pair does not clear other copper')
    board.hand_laid = list(HAND_LAID)
    return report


GROUND = {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 4.0, 'pads': 'thermal'}
# Freerouting first, Copper's router on what it leaves open; a second attempt when connections are still open
ROUTE = {'engine': ['freerouting', 'copper'], 'hand_laid': HAND_LAID, 'ground': GROUND, 'passes': 30, 'budget': 600,
         'time_limit': 3 * 3600, 'attempts': 2}
OUTPUT = 'boards'
MODEL = 'cad_model'                  # below: ic-tester's own enclosure model


# ---------------------------------------------------------------------------------- interference
def cad_model(board):
    """ic-tester's enclosure model (cad/ic_tester_model.py) around this board's STEP, and ic-tester's own check.

    Runs in a Python with build123d (pcb_automation.interference). The model is loaded from the
    checkout without writing there: `build()` only builds, the exports are in its `main()`. Its
    board comes from the module's BOARD_STEP and BOARD_CPL, pointed here at this build's files;
    BOARD_CPL is the placement of the assembled parts, as in ic-tester's own fab folder.

    One change, in this process only: build123d 0.13's BoundBox.overlaps is False when one box
    contains the other, so ic-tester's `interference_report`, which uses it to skip pairs that
    cannot meet, never compares a part with the enclosure or with any item whose box contains it.
    Here it is a plain box intersection test (interference.boxes_meet), so every pair that can
    meet is intersected.
    """
    import csv
    import tempfile
    from build123d import BoundBox
    from pcb_automation import interference
    sys.dont_write_bytecode = True
    cad = str(repo() / 'cad')
    if cad not in sys.path:
        sys.path.insert(0, cad)
    m = importlib.import_module('ic_tester_model')
    assembled = board.assembled()
    tmp = Path(tempfile.mkdtemp(prefix='pcba-ict-')) / 'cpl.csv'
    with tmp.open('w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=list(board.rows[0]))
        w.writeheader()
        w.writerows(r for r in board.rows if r['Ref'] in assembled)
    m.BOARD_STEP, m.BOARD_CPL = Path(board.step), tmp
    BoundBox.overlaps = lambda self, other, tolerance=1e-6: interference.boxes_meet(self, other)
    asm, _, _ = m.build()
    hits = m.interference_report(asm)
    return {'overlaps': [(a, b, v) for a, b, v in hits], 'items': sum(1 for _ in m.leaves(asm)), 'stand_ins': []}


# ---------------------------------------------------------------------------------- command line
def project():
    return out_dir() / NAME


def build_route(engine='freerouting+copper', reuse=False):
    """Route the board, always from the unrouted board the layout stage left (a rerun starts afresh)."""
    from pcb_automation import route
    opts = {k: v for k, v in ROUTE.items() if k != 'attempts'}
    opts['engine'] = engine.split('+')
    return route.route(project() / f'{NAME}.kicad_pcb', reuse=reuse, restart=True, **opts)


if __name__ == '__main__':
    from pcb_automation import pipeline
    args = [a for a in sys.argv[1:] if not a.startswith('-')]
    stage = args[0] if args else 'all'
    engine = args[1] if len(args) > 1 else None
    if stage == 'route' and '--reuse' in sys.argv:
        report = build_route(engine or 'freerouting+copper', reuse=True)
        print(json.dumps(report, indent=1, default=str))
        sys.exit(0 if report['ok'] else 1)
    if stage != 'all' and stage not in pipeline.STAGES:
        sys.exit(__doc__)
    report = pipeline.run(__file__, stages=None if stage == 'all' else [stage], engine=engine,
                          redraw='--no-redraw' not in sys.argv)
    print(pipeline.summary(report))
    sys.exit(0 if report['ok'] else 1)

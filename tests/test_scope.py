"""The check stage: every refused feature and every kind of slip in a board script is named, without KiCad or Copper."""

import textwrap

import pytest

from pcb_automation import __main__ as cli
from pcb_automation import pipeline, scope

R0603 = 'Resistor_SMD:R_0603_1608Metric'
GOOD = {
    'design': """
        d = Design('tiny')
        d.rail('GND', '+5V')
        d.part('J1', 'Connector_Generic:Conn_01x02', '5V', 'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical', {1: '+5V', 2: 'GND'})
        d.part('R1', 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: '+5V', 2: 'LED'}, LCSC='C21190')
        d.part('D1', 'Device:LED', 'red', 'LED_SMD:LED_0603_1608Metric', {1: 'GND', 2: 'LED'}, LCSC='C2286')
        """,
    'CONSTRAINTS': "{'outline': [[0, 0], [20, 0], [20, 10], [0, 10]], 'fixed': [{'ref': 'J1', 'at': [3, 5]}]}",
    'SETUP': "{'layers': 2, 'netclasses': {'Default': (0.2, 0.15, 0.6, 0.3), 'Power': (0.3, 0.15, 0.8, 0.4)}, 'class_nets': {'GND': 'Power'}}",
    'ROUTE': "{'engine': 'copper', 'ground': {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 5.0, 'pads': 'solid_smd'}}",
}


@pytest.fixture
def judge(tmp_path):
    """judge(NAME='text', ...) -> the check stage's report for the good script with those names changed; None drops one."""
    count = [0]

    def run(stages=pipeline.STAGES, fab=None, extra='', **changes):
        parts = {**GOOD, **changes}
        body = ['from pcb_automation.intent import Design', 'def design():', textwrap.indent(textwrap.dedent(parts.pop('design')), '    '),
                '    return d.validate()', 'def layout(board):', '    pass']
        body += [f'{name} = {text}' for name, text in parts.items() if text is not None]
        count[0] += 1
        script = tmp_path / f'board{count[0]}.py'
        script.write_text('\n'.join(body) + '\n' + extra, encoding='utf-8')
        return scope.check(pipeline.Board(script, tmp_path, fab), stages)
    return run


def test_a_sound_script_passes_without_a_word(judge):
    report = judge()
    assert report['ok'] and report['problems'] == report['unproven'] == report['notes'] == []
    assert (report['parts'], report['nets'], report['layers'], report['fab']) == (3, 3, 2, 'JLCPCB')


OUTLINE = "{'outline': [[0, 0], [20, 0], [20, 10], [0, 10]], %s}"
REFUSED = [
    # features the engine does not have
    ({'CONSTRAINTS': OUTLINE % "'slots': []"}, "unknown key 'slots', did you mean 'cutouts'?"),
    ({'CONSTRAINTS': OUTLINE % "'corner_radius': 3"}, "unknown key 'corner_radius', did you mean 'outline'?"),
    # cut-outs nobody can make, or that are none
    ({'CONSTRAINTS': OUTLINE % "'cutouts': [[[5, 5], [8, 5], [8, 8]]]"}, 'has square corners, at (5, 5), (8, 5), (8, 8)'),
    ({'CONSTRAINTS': OUTLINE % "'cutouts': [{'slot': [[8, 5], [14, 5]], 'width': 0.8}]"}, 'is 0.8 mm wide, JLCPCB makes 1 mm or more'),
    ({'CONSTRAINTS': OUTLINE % "'cutouts': [{'circle': [19, 5], 'diameter': 4}]"}, 'is not inside the outline'),
    ({'CONSTRAINTS': OUTLINE % "'cutouts': [{'circle': [10, 5], 'diameter': 4}, {'circle': [13, 5], 'diameter': 4}]"}, 'cutouts[1] meets cutouts[0]'),
    ({'CONSTRAINTS': OUTLINE % "'cutouts': [{'circle': [10, 5], 'diameter': 4}, {'circle': [10, 5], 'diameter': 2}]"}, 'cutouts[1] meets cutouts[0]'),
    ({'CONSTRAINTS': OUTLINE % "'cutouts': [{'circle': [10, 5], 'diameter': 4}], 'holes': [{'ref': 'H1', 'at': [10, 5], 'footprint': 'x:y'}]"},
     'takes away the place of hole H1'),
    ({'CONSTRAINTS': "{'outline': {'rect': [0, 0, 20, 10], 'radius': 6}}"}, 'the radius is too large for the edge'),
    ({'ROUTE': "{'blind_vias': True}"}, 'blind or buried vias are not supported'),
    ({'SETUP': "{'layers': 1}"}, '1 copper layers are not supported'),
    ({'SETUP': "{'layers': 3}"}, '3 copper layers are not supported'),
    ({'SETUP': "{'layers': 8}"}, '8 copper layers are not supported'),
    # slips of the pen
    ({'ROUTE': "{'pases': 30}"}, "ROUTE: unknown key 'pases', did you mean 'passes'?"),
    ({'ROUTE': "{'engine': 'cooper'}"}, "ROUTE: unknown engine 'cooper'"),
    ({'ROUTE': "{'ground': {'net': 'GND', 'stich': 4}}"}, "ROUTE ground: unknown key 'stich', did you mean 'stitch'?"),
    ({'ROUTE': "{'ground': {'net': 'GDN'}}"}, "ground pours 'GDN', which is no net"),
    ({'ROUTE': "{'ground': {'net': 'GND', 'layers': ['In1.Cu']}}"}, "names layer 'In1.Cu', which the board has not"),
    ({'ROUTE': "{'ground': {'net': 'GND', 'pads': 'soild'}}"}, 'ground pads must be one of'),
    # two grounds share the board
    ({'ROUTE': "{'ground': [{'net': 'GND'}, {'net': 'LED'}]}"}, 'ground LED needs an `area`'),
    ({'ROUTE': "{'ground': {'net': 'GND', 'area': [[0, 0], [5, 0], [5, 5]]}}"}, 'the first ground, GND, is poured over the whole board'),
    ({'ROUTE': "{'ground': [{'net': 'GND'}, {'net': 'LED', 'area': {'rect': [0, 0, 9, 9]}}, {'net': '+5V', 'area': {'rect': [2, 2, 5, 5]}}]}"},
     'the areas of +5V and LED overlap'),
    ({'ROUTE': "{'ground': [{'net': 'GND'}, {'net': 'LED', 'area': {'rect': [40, 0, 49, 9]}}]}"}, 'the area of LED is not on the board'),
    ({'ROUTE': "{'ground': [{'net': 'GND'}, {'net': 'LED', 'area': {'rect': [0, 0, 9]}}]}"}, 'the area of LED: '),
    ({'ROUTE': "{'ground': ['GND']}"}, 'ground must be a dict, or a list of them'),
    ({'ROUTE': "{'hand_laid': ['USB_DP']}"}, "hand_laid names 'USB_DP', which is no net"),
    ({'SETUP': "{'layer': 2}"}, "SETUP: unknown key 'layer', did you mean 'layers'?"),
    ({'SETUP': "{'rules': {'min_trak': 0.2}}"}, "SETUP rules: unknown key 'min_trak', did you mean 'min_track'?"),
    ({'SETUP': "{'layers': 2, 'planes': ['In1.Cu']}"}, "plane 'In1.Cu' is not an inner layer of 2"),
    ({'SETUP': "{'layer_names': {'In1.Cu': 'GND'}}"}, "layer_names names 'In1.Cu'"),
    ({'SETUP': "{'netclasses': {'Default': (0.2, 0.15)}}"}, 'net class Default needs (track, clearance, via diameter, via drill)'),
    ({'SETUP': "{'netclasses': {'Default': (0.2, 0.15, 0.3, 0.6)}}"}, 'a 0.6 mm hole does not fit a 0.3 mm via'),
    ({'SETUP': "{'class_nets': {'GND': 'Pwr'}}"}, "net class 'Pwr', which is not declared"),
    ({'CONSTRAINTS': "{'outline': [[0, 0], [20, 10], [20, 0], [0, 14]]}"}, 'the outline crosses itself'),
    ({'CONSTRAINTS': "{'outline': [[0, 0], [20, 0]]}"}, 'outline: a polygon of at least three points'),
    ({'CONSTRAINTS': OUTLINE % "'fixed': [{'ref': 'J9', 'at': [3, 5]}]"}, 'J9 is fixed and is no part of the design'),
    ({'CONSTRAINTS': OUTLINE % "'holes': [{'ref': 'H1', 'at': [3, 5]}]"}, 'hole H1 is no part of the design and names no footprint'),
    ({'CONSTRAINTS': "'nowhere.json'"}, 'nowhere.json'),
    ({'CONSTRAINTS': None}, 'defines no CONSTRAINTS'),
    ({'ROUTE': None, 'ROUTES': '{}'}, 'ROUTES is not a name the pipeline reads: did you mean ROUTE?'),
    ({'MODEL': "'enclosure.py:model'"}, 'MODEL: no file enclosure.py'),
    ({'MODEL': "'modle'"}, 'has no function modle'),
    ({'FILES': "['nowhere.kicad_sym']"}, 'nowhere.kicad_sym does not exist'),
    ({'design': "d = Design('tiny')\nd.part('R1', 'Device:R', '1k', 'x:y', {1: 'A', 2: 'B'})"}, 'design(): nets with a single pin'),
    # the wrong kind of thing
    ({'SETUP': "[1]"}, 'SETUP must be a dict, not [1]'),
    ({'SETUP': "{'layers': '4'}"}, "'4' copper layers are not supported"),
    ({'SETUP': "{'rules': {'min_track': 'x'}}"}, "min_track must be a size in mm, not 'x'"),
    ({'ROUTE': "'copper'"}, "ROUTE must be a dict, not 'copper'"),
    ({'CONSTRAINTS': "7"}, 'CONSTRAINTS must be a dict or a file name, not 7'),
    ({'SETUP': None, 'extra': 'def setup():\n    return 1 / 0\n'}, 'setup(): ZeroDivisionError'),
    ({'CONSTRAINTS': OUTLINE % "'holes': [{'ref': 'H1', 'at': [30, 5], 'footprint': 'a:b'}]"}, 'hole H1 at (30, 5) is outside the outline'),
    # what the fab does not make
    ({'SETUP': "{'netclasses': {'Default': (0.08, 0.15, 0.6, 0.3)}}"}, 'track width 0.08 mm, JLCPCB makes 0.1 mm or more'),
]


@pytest.mark.parametrize('changes, reason', REFUSED, ids=[r[:40] for _, r in REFUSED])
def test_what_cannot_be_built_is_refused_with_the_reason(judge, changes, reason):
    """Mutation: one thing wrong at a time."""
    report = judge(**changes)
    assert not report['ok'] and any(reason in p for p in report['problems']), report['problems']


def test_the_fab_decides_what_is_too_small(judge):
    setup = "{'netclasses': {'Default': (0.12, 0.15, 0.6, 0.3)}}"
    assert judge(SETUP=setup)['ok'] and not judge(SETUP=setup, fab='oshpark')['ok']


@pytest.mark.parametrize('changes, what', [
    ({'design': GOOD['design'].replace(R0603, 'Package_DFN_QFN:QFN-48-1EP_5x5mm_P0.35mm_EP3.7x3.7mm')}, 'lead pitch under 0.4 mm: R1'),
    ({'design': GOOD['design'].replace(R0603, 'Package_BGA:Alliance_TFBGA-54_8x8mm_Layout9x9_P0.8mm')}, 'ball-grid parts: R1'),
    ({'design': GOOD['design'].replace("2: 'LED'}", "2: 'AGND'}")}, 'more than one ground net, and no copper for AGND: ROUTE takes a list'),
])
def test_what_no_board_has_shown_is_listed_and_does_not_stop_the_build(judge, changes, what):
    report = judge(**changes)
    assert report['ok'], report['problems']
    assert any(what in u for u in report['unproven'])


def test_corners_cut_at_45_degrees_are_supported(judge):
    """The example board has them."""
    assert judge(CONSTRAINTS="{'outline': [[0, 0], [20, 0], [20, 8], [18, 10], [0, 10]]}")['unproven'] == []


def test_a_pattern_that_matches_no_net_is_a_note(judge):
    report = judge(SETUP="{'netclasses': {'Power': (0.3, 0.15, 0.8, 0.4)}, 'class_nets': {'+3V3': 'Power', '+*': 'Power'}}")
    assert report['ok'] and report['notes'] == ["SETUP: class_nets pattern '+3V3' matches no net"]


def test_a_part_fixed_outside_the_board_is_a_note(judge):
    report = judge(CONSTRAINTS=OUTLINE % "'fixed': [{'ref': 'J1', 'at': [40, 5]}]")
    assert report['ok'] and report['notes'] == ['CONSTRAINTS: J1 is fixed at (40, 5), outside the outline']


@pytest.mark.kicad
def test_a_footprint_kicad_does_not_have_is_refused(judge):
    """Mutation: a misspelt footprint of a stock library. It used to surface in the layout stage."""
    report = judge(design=GOOD['design'].replace('R_0603_1608Metric', 'R_0603_1608Metrik'))
    assert not report['ok'] and report['problems'] == [
        'R1: KiCad has no footprint Resistor_SMD:R_0603_1608Metrik, did you mean R_0603_1608Metric?']


@pytest.mark.kicad
def test_a_part_without_a_3d_model_that_the_enclosure_does_not_name_is_a_note(judge, tmp_path):
    """The interference stage fails on it, after everything else has run."""
    fuse = GOOD['design'].replace(R0603, 'Fuse:Fuse_Littelfuse-NANO2-451_453').replace("'R1'", "'F1'")
    (tmp_path / 'box.py').write_text('def model(board):\n    return {}\n', encoding='utf-8')
    report = judge(design=fuse, MODEL="'box.py:model'")
    assert report['ok'] and report['notes'] == ['KiCad has no 3D model for F1, and box.py does not name it: '
                                                'the interference stage needs a stand-in body']
    (tmp_path / 'box.py').write_text("def model(board):\n    return {'stand_ins': ['F1']}\n", encoding='utf-8')
    assert judge(design=fuse, MODEL="'box.py:model'")['notes'] == []
    assert judge(design=fuse)['notes'] == []                                    # no enclosure, nothing to check


def test_a_script_that_does_not_load_names_the_line(judge, tmp_path, capsys):
    for text, reason in (('def (', 'SyntaxError'), ('x = 1\ny = x / 0\n', 'ZeroDivisionError: division by zero (line 2)')):
        script = tmp_path / f'broken{len(text)}.py'
        script.write_text(text, encoding='utf-8')
        assert cli.main(['check', str(script)]) != 0
        out = capsys.readouterr()
        assert reason in out.out + out.err


def test_a_script_may_stop_at_the_schematic(judge):
    assert judge(stages=['check', 'schematic'], CONSTRAINTS=None, ROUTE=None)['ok']
    assert judge(stages=['check', 'layout', 'route', 'fab'], MODEL="'enclosure.py:model'")['ok']       # not needed yet


def test_the_known_keys_are_the_ones_the_stages_take():
    pcbnew = pytest.importorskip('pcbnew')
    import inspect
    from pcb_automation import board, cleanup, fabs
    assert pcbnew and set(scope.SETUP) == set(inspect.signature(board.Board.setup).parameters) - {'self', 'thickness'}
    assert set(fabs.WORDS) == set(board.RULE_KEYS) and set(scope.PADS) == set(cleanup.PAD_CONNECTIONS)
    assert scope.MAX_LAYERS == len(board.INNER) + 2


def test_the_command_reads_a_script_and_builds_nothing(tmp_path, capsys):
    from conftest import ROOT
    assert cli.main(['check', str(ROOT / 'examples' / 'usb_led' / 'board.py')]) == 0
    assert capsys.readouterr().out.startswith('board.py: ok\n- left out of the checks: Not fitted by the fab')

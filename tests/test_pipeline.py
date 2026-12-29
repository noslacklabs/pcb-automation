"""The pipeline's order, its stop at the first failed gate and its report, with stand-in stages (no KiCad needed).

The real stages on the real example board are tested in test_example_board.py.
"""

import json

import pytest

from pcb_automation import __main__ as cli
from pcb_automation import fabs, pipeline

SCRIPT = '''
from pcb_automation.intent import Design

CONSTRAINTS = 'constraints.json'
SETUP = {'layers': 2}
MODEL = 'enclosure.py:model'


def route():
    return {'engine': 'copper', 'attempts': 2}


def design():
    d = Design('tiny')
    d.part('R1', 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: 'A', 2: 'B'}, LCSC='C21190')
    d.part('R2', 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: 'A', 2: 'B'}, LCSC='C21190')
    return d.validate()


def layout(board):
    pass
'''


@pytest.fixture
def script(tmp_path):
    path = tmp_path / 'tiny' / 'board.py'
    path.parent.mkdir()
    path.write_text(SCRIPT, encoding='utf-8')
    return path


@pytest.fixture
def stages(monkeypatch):
    """Stand-in stages that record their calls; `fail` names the stage whose gate fails, `boom` one that raises."""
    calls, setting = [], {'fail': None, 'boom': None}

    def make(name):
        def stage(b, done, **kwargs):
            calls.append(name)
            if setting['boom'] == name:
                raise RuntimeError(f'{name} could not run')
            return {'ok': setting['fail'] != name, 'problems': [f'{name} is broken'] if setting['fail'] == name else []}
        return stage

    monkeypatch.setattr(pipeline, '_RUN', {name: make(name) for name in pipeline.STAGES})
    monkeypatch.setattr(pipeline, '_versions', lambda: {'pcb-automation': 'test', 'kicad': '10.0.3'})
    return calls, setting


def test_the_stages_run_in_order_and_the_report_is_written(script, tmp_path, stages):
    calls, _ = stages
    (tmp_path / 'out' / 'tiny').mkdir(parents=True)
    report = pipeline.run(script, out=tmp_path / 'out')
    assert calls == list(pipeline.STAGES) and report['ok'] and report['stopped_at'] is None
    saved = json.loads((tmp_path / 'out' / 'tiny' / pipeline.REPORT).read_text(encoding='utf-8'))
    assert saved['ran'] == list(pipeline.STAGES) and saved['ok']
    assert (tmp_path / 'out' / 'tiny' / pipeline.SUMMARY).read_text(encoding='utf-8').startswith('# tiny: PASS')


# Mutation: a failed gate must stop the run, and the report must say where and why.
def test_the_run_stops_at_the_first_failed_gate(script, tmp_path, stages):
    calls, setting = stages
    setting['fail'] = 'layout'
    report = pipeline.run(script, out=tmp_path)
    assert calls == ['check', 'schematic', 'layout'] and report['stopped_at'] == 'layout' and not report['ok']
    assert 'route' not in report['stages']
    text = pipeline.summary(report)
    assert text.startswith('# tiny: FAIL') and 'Stopped at **layout**' in text and '- layout is broken' in text
    assert '| route | not run |' in text


def test_a_run_of_some_stages_is_not_headed_pass(script, tmp_path, stages):
    (tmp_path / 'out' / 'tiny').mkdir(parents=True)
    report = pipeline.run(script, out=tmp_path / 'out', stages=['schematic', 'layout'])
    assert report['ok']                                                       # the command still succeeds
    head = pipeline.summary(report).splitlines()[0]
    assert head == '# tiny: PASS so far, not finished (route, fab, interference not run)'
    report = pipeline.run(script, out=tmp_path / 'out', stages=['route', 'fab', 'interference'])
    assert pipeline.summary(report).splitlines()[0] == '# tiny: PASS'         # with the earlier stages' results
    del report['ok']                                                          # as written between two stages
    assert pipeline.summary(report).splitlines()[0] == '# tiny: NOT FINISHED'


def test_a_failed_drc_is_reported_in_kicads_words():
    """KiCad rates most parity differences as warnings; the report once named none of them ("DRC: ")."""
    lines = ['parity net_conflict: Pad 6 of J2', 'unrouted unconnected_items: Pad 1 of C5 / Pad 4 of U2']
    drc = {'errors': 0, 'parity': 1, 'unrouted': 1, 'by_type': {'warning:net_conflict': 1}, 'lines': lines}
    assert pipeline._problems('layout', {'drc': drc}) == ['DRC ' + lines[0]]       # open connections are expected there
    assert pipeline._problems('route', {'drc': drc}) == ['DRC ' + line for line in lines]


def test_the_report_names_what_a_person_has_to_verify():
    report = {'board': 'b', 'started': '', 'versions': {}, 'project': '.', 'ran': [], 'ok': True, 'stages': {
        'schematic': {'ok': True, 'part_numbers': {'label': 'MPN', 'unknown': ['U1', 'BT1']}},
        'interference': {'ok': True, 'stand_ins': ['U2']},
        'fab': {'ok': True, 'fab': 'PCBWay', 'files': {'bom': 'x.csv'}, 'not_in_placement': ['J1']}}}
    text = pipeline.summary(report)
    assert 'MPN not verified (not in the offline table): U1, BT1.' in text and "stand-in, not the maker's: U2." in text
    assert 'not in the placement file, as PCBWay asks for through-hole parts: J1.' in text


def test_the_report_gives_names_and_not_only_counts():
    """The motor driver's report counted what a person has to look at; the names were in pipeline.json."""
    report = {'board': 'b', 'started': '', 'versions': {}, 'project': '.', 'ran': [], 'ok': True, 'stages': {
        'route': {'ok': True, 'finish': {'vias_in_pads': ['Q1.2']}, 'drc': {'warnings': 2, 'warning_lines': ['silk_edge_clearance (2): J1']}},
        'fab': {'ok': True, 'fab': 'JLCPCB', 'files': {'bom': 'x.csv'}, 'corrected': {'U3': 'rule', 'C1': 'rule'},
                'part_label': 'LCSC number', 'without_number': ['F1', 'U1'], 'mpn_of': {'F1': '0451005.MRL', 'U1': ''}}}}
    text = pipeline.summary(report)
    assert 'KiCad warns of silk_edge_clearance (2): J1.' in text
    assert 'A via had to go into a solder pad: Q1.2.' in text
    assert 'C1, U3 are turned or moved' in text
    assert 'No LCSC number: F1 (0451005.MRL), U1 (no MPN either).' in text


def test_a_track_on_a_plane_layer_is_given_as_the_reason():
    """The route gate fails on it, and the report once said only "see pipeline.json"."""
    r = {'ok': False, 'drc': {'errors': 0, 'lines': []}, 'tracks_on_plane_layers': {
        'layers': ['In1.GND', 'In2.3V3'], 'segments': 79, 'nets': 2, 'by_net': {'GPIO1': [70, 60.0], 'RUN': [9, 4.0]}}}
    assert pipeline._problems('route', r) == ['79 tracks on the plane layers In1.GND, In2.3V3, of 2 nets: GPIO1, RUN']


def test_a_stage_that_cannot_run_is_a_failed_gate_with_its_reason(script, tmp_path, stages):
    calls, setting = stages
    setting['boom'] = 'route'
    report = pipeline.run(script, out=tmp_path)
    assert calls == ['check', 'schematic', 'layout', 'route'] and report['stopped_at'] == 'route'
    assert report['stages']['route']['error'] == 'RuntimeError: route could not run'


def test_a_later_stage_starts_from_the_earlier_ones_and_redoes_the_rest(script, tmp_path, stages):
    calls, setting = stages
    (tmp_path / 'out' / 'tiny').mkdir(parents=True)
    pipeline.run(script, out=tmp_path / 'out')
    calls.clear()
    setting['fail'] = 'route'
    report = pipeline.run(script, out=tmp_path / 'out', stages=['route', 'fab'])
    assert calls == ['check', 'route'] and report['ran'] == ['check', 'route']                # the script may have changed
    assert set(report['stages']) == {'check', 'schematic', 'layout', 'route'}       # the old fab result is not kept
    lines = pipeline.summary(report).splitlines()
    assert '(earlier run)' not in lines[6] and '(earlier run)' in lines[7] and '(earlier run)' in lines[8]


def test_a_failed_check_stops_the_build_and_the_check_alone_leaves_the_last_report(script, tmp_path, stages):
    calls, setting = stages
    (tmp_path / 'out' / 'tiny').mkdir(parents=True)
    pipeline.run(script, out=tmp_path / 'out')
    saved = tmp_path / 'out' / 'tiny' / pipeline.REPORT
    before = saved.read_text(encoding='utf-8')
    setting['fail'] = 'check'
    calls.clear()
    assert not pipeline.run(script, out=tmp_path / 'out', stages=['check'])['ok'] and calls == ['check']
    assert saved.read_text(encoding='utf-8') == before
    calls.clear()
    report = pipeline.run(script, out=tmp_path / 'out')
    assert calls == ['check'] and report['stopped_at'] == 'check'
    assert pipeline.summary(report).startswith('# tiny: FAIL') and '| schematic | not run |' in pipeline.summary(report)


def test_the_fab_comes_from_the_script_or_the_command_and_cannot_change_halfway(script, tmp_path, stages):
    (tmp_path / 'out' / 'tiny').mkdir(parents=True)
    assert pipeline.run(script, out=tmp_path / 'out')['fab'] == 'jlcpcb'                  # the default
    report = pipeline.run(script, out=tmp_path / 'out', fab='pcbway')
    assert report['fab'] == 'pcbway' and 'For PCBWay.' in pipeline.summary(report)
    with pytest.raises(pipeline.PipelineError, match='built for pcbway, not for oshpark'):
        pipeline.run(script, out=tmp_path / 'out', stages=['fab'], fab='oshpark')
    with pytest.raises(fabs.FabError, match='unknown fab'):
        pipeline.run(script, out=tmp_path / 'out', fab='nobody')


def test_unknown_stages_and_scripts_without_a_design_are_refused(script, tmp_path):
    with pytest.raises(pipeline.PipelineError, match='unknown stage wire'):
        pipeline.run(script, out=tmp_path, stages=['wire'])
    empty = tmp_path / 'empty.py'
    empty.write_text('X = 1\n', encoding='utf-8')
    with pytest.raises(pipeline.PipelineError, match='defines no design'):
        pipeline.Board(empty)
    assert cli.main(['build', str(tmp_path / 'missing.py')]) == 2


def test_a_scripts_names_are_read_as_constants_or_functions(script):
    b = pipeline.Board(script)
    assert pipeline._get(b.m, 'setup') == {'layers': 2}
    assert pipeline._get(b.m, 'route') == {'engine': 'copper', 'attempts': 2}
    assert pipeline._get(b.m, 'dru') is None and b.constraints() == script.parent / 'constraints.json'
    assert b.target('model') == f'{script.parent / "enclosure.py"}:model'
    b.m.MODEL = 'pcb_automation.interference:overlaps'
    assert b.target('model') == 'pcb_automation.interference:overlaps'
    b.m.MODEL = 'cad_model'
    assert b.target('model') == f'{script}:cad_model'


def test_a_board_without_a_cad_model_is_not_checked_and_says_so(script, tmp_path):
    b = pipeline.Board(script, tmp_path)
    del b.m.MODEL
    result = pipeline._interference(b, {})
    assert result['ok'] and not result['checked'] and 'no MODEL' in result['reason']
    assert 'not checked' in pipeline._line('interference', result)


def test_a_script_changed_within_a_second_is_read_as_it_is(tmp_path):
    """Mutation: Python's cached copy would still count as fresh, with the same size and the same second."""
    import os
    import subprocess
    import sys
    file = tmp_path / 'board.py'
    seen = []
    for word in ('one', 'two'):
        file.write_text(f'WORD = {word!r}\ndef design():\n    pass\n', encoding='utf-8')
        os.utime(file, (1_700_000_000, 1_700_000_000))
        seen.append(subprocess.run([sys.executable, '-c', 'import sys; from pcb_automation import pipeline; print(pipeline.load(sys.argv[1]).WORD)', str(file)],
                                   capture_output=True, text=True, env={**os.environ, 'PYTHONDONTWRITEBYTECODE': ''}).stdout.strip())
    assert seen == ['one', 'two']

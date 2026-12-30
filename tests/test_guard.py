"""The guard: a weaker rule than the engine wrote fails, whoever changed it, and what a script leaves out is named."""

import json

import pytest

from pcb_automation import fabs, guard, pipeline, scope, start
from pcb_automation.intent import Design

DEFAULTS = json.loads(guard.SEVERITIES.read_text(encoding='utf-8'))['drc']
RULES = {'min_track': 0.127, 'min_clearance': 0.127, 'copper_edge': 0.3}


@pytest.fixture
def project(tmp_path):
    """project(**changes to design_settings) -> the .kicad_pro of a board as the layout stage leaves it, with those changes."""
    def write(severities=(), erc=None, **changes):
        settings = {'rule_severities': {**DEFAULTS, **dict(severities)}, 'drc_exclusions': [],
                    'rules': {'min_track_width': 0.127, 'min_clearance': 0.127, 'min_copper_edge_clearance': 0.3}, **changes}
        file = tmp_path / 'b.kicad_pro'
        file.write_text(json.dumps({'board': {'design_settings': settings}, **({'erc': erc} if erc else {})}), encoding='utf-8')
        (tmp_path / 'b.kicad_dru').write_text('(version 1)\n(rule "x")\n', encoding='utf-8')
        return file
    return write


def test_an_untouched_project_has_no_problem(project):
    assert guard.problems(project(), RULES, '(version 1)\n(rule "x")') == []
    assert guard.problems(project({'clearance': 'error', 'silk_overlap': 'error'}), RULES) == []      # stricter is fine
    assert guard.problems(project().with_name('none.kicad_pro')) == []


@pytest.mark.parametrize('changes, says', [
    ({'severities': {'clearance': 'ignore'}}, 'treat clearance as ignore'),
    ({'severities': {'unconnected_items': 'warning'}}, 'treat unconnected_items as warning'),
    ({'severities': {'silk_overlap': 'ignore'}}, 'treat silk_overlap as ignore'),
    ({'drc_exclusions': ['clearance|1|2']}, '1 DRC findings are excluded'),
    ({'erc': {'erc_exclusions': [['pin_not_driven', '']]}}, '1 ERC findings are excluded'),
    ({'erc': {'rule_severities': {'pin_not_driven': 'ignore'}}}, 'ERC severities of its own'),
    ({'rules': {'min_track_width': 0.05}}, 'the board rule for track width is 0.05 mm, it was set to 0.127 mm'),
])
def test_anything_weaker_is_a_problem(project, changes, says):
    found = guard.problems(project(**changes), RULES)
    assert len(found) == 1 and says in found[0] and 'may not be weakened' in found[0]


def test_an_edited_custom_rules_file_is_a_problem(project):
    assert 'custom rules file is not the one' in guard.problems(project(), RULES, '(version 1)\n(rule "x" (severity error))')[0]


def test_a_custom_rule_that_switches_a_finding_off_is_found_by_name():
    dru = '(version 1)\n(rule "quiet one"\n (severity ignore)\n (constraint clearance (min 0mm)))\n(rule loud (severity error))\n(rule w (severity warning))'
    assert guard.rules_off(dru) == ['quiet one', 'w'] and guard.rule_names(dru) == ['quiet one', 'loud', 'w']
    assert guard.rules_off('') == guard.rules_off(None) == []
    assert guard.rules_off(fabs.custom_rules(fabs.load('jlcpcb'))) == ['JLCPCB: silkscreen text height']


def test_the_check_stage_refuses_a_script_with_such_a_rule(tmp_path):
    start.create('a', tmp_path)
    script = tmp_path / 'a' / 'board.py'
    with script.open('a', encoding='utf-8') as f:
        f.write('DRU = \'(version 1)\\n(rule "off" (severity ignore) (constraint clearance (min 0mm)))\'\n')
    report = scope.check(pipeline.Board(script, tmp_path), pipeline.STAGES)
    assert not report['ok'] and "the rule 'off' makes a finding less than an error" in report['problems'][0]
    assert any("rules of the script's own: off" in line for line in report['relaxed'])


def test_what_a_script_leaves_out_is_named(tmp_path):
    d = Design('t')
    for ref in ('R1', 'R2', 'R3'):
        d.part(ref, 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: 'A', 2: 'B'})
    d.not_assembled('R1')
    d.consign('R2')
    d.need('R3', 'watts', at_least=0.1, rated=0.25, source='a datasheet')
    (tmp_path / 'house.json').write_text('{"extends": "jlcpcb", "label": "House", "limits": {"min_track": 0.05, "min_via": 0.5}}', encoding='utf-8')
    lines = guard.relaxed(d, fabs.load('house.json', tmp_path), '(rule mine (severity error))', {'outer': 70, 'rise': 40, 'paths': []}, model=False)
    text = '\n'.join(lines)
    for words in ('part number: R1.', '(`consign`): R2.', 'R3 (watts 0.25, from a datasheet)', 'track width 0.05 mm (JLCPCB: 0.1 mm)',
                  "script's own: mine.", 'outer copper 70 um and 40 degrees', 'No enclosure model'):
        assert words in text
    assert 'via diameter' not in text                      # stricter than the fab: nothing to say
    assert guard.relaxed(Design('t'), fabs.load('jlcpcb')) == []


def test_the_report_lists_it():
    report = {'board': 'b', 'project': 'p', 'versions': {}, 'started': '', 'ran': ['check'], 'ok': True, 'stages': {
        'check': {'ok': True, 'relaxed': ['Not fitted: J1.']}, 'interference': {'ok': True, 'checked': True, 'allowed': [['pipe', 'lid']]}}}
    text = pipeline.summary(report)
    assert "Left out of the checks by the board's script" in text and '- Not fitted: J1.' in text and 'pipe with lid' in text
    assert pipeline.digest(report)['left_out_of_the_checks'] == ['Not fitted: J1.', 'Overlaps the enclosure model allows: pipe with lid.']


# Mutation, on real boards: the layout script takes a rule away with KiCad's own API.
@pytest.mark.copper
@pytest.mark.parametrize('line, says', [
    ("board.b.GetDesignSettings().m_TrackMinWidth = 1000", 'the board rule for track width'),
    ("board.b.GetDesignSettings().m_CopperEdgeClearance = 0", 'the board rule for copper to board edge'),
])
def test_a_layout_script_cannot_loosen_the_board_rules(tmp_path, line, says):
    start.create('sly', tmp_path, plain=True)
    script = tmp_path / 'sly' / 'board.py'
    text = script.read_text(encoding='utf-8')
    script.write_text(text.replace("    board.put('J1'", f"    {line}\n    board.put('J1'"), encoding='utf-8')
    report = pipeline.run(script, out=tmp_path / 'out', stages=['schematic', 'layout'], redraw=False)
    assert report['stopped_at'] == 'layout' and any(says in p for p in report['stages']['layout']['problems'])

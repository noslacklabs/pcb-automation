"""The template boards (`pcba new`) build through every stage: a new board copied from it starts from a passing board."""

from pathlib import Path

import pytest

from pcb_automation import mech, pipeline

pytestmark = pytest.mark.copper
TEMPLATE = Path(__file__).resolve().parents[1] / 'src' / 'pcb_automation' / 'templates' / 'boxed'
PLAIN = TEMPLATE.parent / 'plain'


def test_the_templates_constraints_file_is_what_its_enclosure_writes():
    import importlib.util
    spec = importlib.util.spec_from_file_location('template_enclosure', TEMPLATE / 'enclosure.py')
    enclosure = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(enclosure)
    assert mech.load(TEMPLATE / 'constraints.json') == mech.validate(enclosure.constraints())


def test_the_template_passes_every_gate(tmp_path):
    report = pipeline.run(TEMPLATE / 'board.py', out=tmp_path)
    assert report['ok'], pipeline.summary(report)
    assert report['ran'] == list(pipeline.STAGES)
    assert report['stages']['fab']['without_number'] == []                    # J1 is DNP: not in the BOM
    assert report['stages']['interference']['overlaps'] == []


def test_the_template_without_an_enclosure_passes_and_says_what_was_not_checked(tmp_path):
    report = pipeline.run(PLAIN / 'board.py', out=tmp_path)
    assert report['ok'], pipeline.summary(report)
    assert not report['stages']['interference']['checked'] and 'No enclosure model' in pipeline.summary(report)


def test_a_board_that_was_changed_after_it_was_judged_gets_no_fab_pack(tmp_path):
    """Mutation: one byte more in the routed board."""
    report = pipeline.run(PLAIN / 'board.py', out=tmp_path)
    board = Path(report['project']) / 'template_plain.kicad_pcb'
    board.write_text(board.read_text(encoding='utf-8') + '\n', encoding='utf-8')
    again = pipeline.run(PLAIN / 'board.py', out=tmp_path, stages=['fab', 'interference'])
    assert again['stopped_at'] == 'fab' and 'is not the board the route stage judged' in again['stages']['fab']['error']

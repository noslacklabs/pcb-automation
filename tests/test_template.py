"""The skill's template board builds through every stage: a new board copied from it starts from a passing board."""

from pathlib import Path

import pytest

from pcb_automation import mech, pipeline

pytestmark = pytest.mark.copper
TEMPLATE = Path(__file__).resolve().parents[1] / '.claude' / 'skills' / 'pcb-design' / 'template'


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

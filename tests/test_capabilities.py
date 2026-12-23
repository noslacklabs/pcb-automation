"""What the engine supports, one small board per feature, each through the whole pipeline.

docs/supported-boards.md calls a feature supported when a board here, or an acceptance board, covers it.
"""

import csv
import json
from pathlib import Path

import pytest

from pcb_automation import pipeline

pytestmark = [pytest.mark.copper, pytest.mark.cad]
BOARDS = Path(__file__).resolve().parent / 'boards'


def build(name, folder):
    result = pipeline.run(BOARDS / f'{name}.py', out=folder, redraw=False)
    assert result['ok'], json.dumps(result.get('problems') or result, default=str)[:2000]
    return result['stages'], next(Path(folder).rglob('pipeline.json')).parent


def test_parts_on_both_sides(tmp_path):
    stages, out = build('two_side', tmp_path)
    assert stages['interference']['parts_with_body'] == 6 and stages['interference']['items'] == 7
    cpl = {r['Designator']: r['Layer'] for r in csv.DictReader((out / 'fab' / 'two_side-cpl.csv').open(encoding='utf-8'))}
    assert cpl == {'C1': 'Bottom', 'R2': 'Bottom', 'D2': 'Bottom', 'R1': 'Top', 'D1': 'Top'}
    assert stages['route']['finish']['silk_refs_moved'] >= 4              # the back's references are on its silkscreen


def test_a_symbol_of_several_units(tmp_path):
    stages, _ = build('quad', tmp_path)
    assert stages['route']['drc']['errors'] == 0 and stages['schematic']['parity']['differences'] == 0


def test_two_planes_on_four_layers(tmp_path):
    stages, _ = build('planes4', tmp_path)
    assert stages['route']['drc']['errors'] == 0 and stages['fab']['ok']

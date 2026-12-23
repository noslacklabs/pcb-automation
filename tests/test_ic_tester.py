"""The ic-tester board script (boards/ic_tester/board.py) against an ic-tester checkout.

Skipped unless [boards.ic_tester] repo is configured. These tests read the checkout and never write to it;
the full build (schematic, layout, routing: about an hour) is not part of the suite, see
docs/status-phase3.md for its measured result.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

from pcb_automation import config, geometry, mech, parity

pytestmark = pytest.mark.kicad
ROOT = Path(__file__).resolve().parents[1]


def _repo():
    path = config.board('ic_tester', 'repo', required=False)
    return Path(path) if path and (Path(path) / 'hardware' / 'gen' / 'build_schematic.py').is_file() else None


@pytest.fixture(scope='module')
def ict():
    if _repo() is None:
        pytest.skip('no ic-tester checkout configured ([boards.ic_tester] repo in local.toml)')
    spec = importlib.util.spec_from_file_location('ic_tester_board', ROOT / 'boards' / 'ic_tester' / 'board.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope='module')
def design(ict):
    return ict.design()


def _git_status(repo):
    r = subprocess.run(['git', '-C', str(repo), 'status', '--porcelain'], capture_output=True, text=True,
                       stdin=subprocess.DEVNULL)
    return r.stdout if r.returncode == 0 else None


def test_the_design_declares_exactly_the_netlist_ic_tester_declares(ict, design):
    result = parity.compare(ict.reference_nets(), design.expected_nets())
    assert result['expected_nets'] == 306 and result['differences'] == 0
    assert len(design.parts) == 436 and len(design.sheets) == 12
    assert design.rails == ['GND', '+5V', '+3V3', 'VBUS'] and design.power_flags == ['VBUS', 'GND', 'VBUS_SW']


def test_a_changed_description_no_longer_matches_ic_testers_netlist(ict, design):
    """Mutation: one pin of the port moved to another net."""
    part = design.parts['R101']
    old = dict(part.pins)
    try:
        part.pins['1'] = 'GND'
        result = parity.compare(ict.reference_nets(), design.expected_nets())
        assert result['differences'] == 2 and {d['net'] for d in result['diffs']} == {'GND', old['1'].rsplit('/', 1)[-1]}
    finally:
        part.pins.update(old)


def test_every_part_without_an_lcsc_number_is_consigned_or_not_assembled(design):
    bare = sorted(ref for ref, p in design.parts.items() if 'LCSC' not in p.fields)
    assert bare == sorted(design.unassembled + design.consigned) and len(bare) == 22
    assert design.consigned == ['L1', 'U20']                                           # fitted from parts we send
    assert {ref.rstrip('0123456789') for ref in design.unassembled} == {'H', 'TP'}    # holes and test pads: DNP


def test_one_batch_of_ops_per_sheet(design):
    batches = design.sheet_ops()
    assert [file for file, _ in batches][:3] == ['power.kicad_sch', 'mcu.kicad_sch', 'control.kicad_sch']
    assert len(batches) == 12 and sum(len(ops) for _, ops in batches) == 986
    assert sum(op['op'] == 'place' for _, ops in batches for op in ops) == 436


def test_the_constraints_come_from_the_enclosure_model_and_fit_the_board(ict):
    c = ict.constraints()
    assert c['frame'] == {'origin': [20.0, 150.0], 'y': 'up'} and c['thickness'] == 1.6
    xs, ys = [p[0] for p in c['outline']], [p[1] for p in c['outline']]
    assert (max(xs) - min(xs), max(ys) - min(ys)) == (190.0, 120.0) and len(c['outline']) == 12     # notched corners
    assert [h['ref'] for h in c['holes']] == [f'H{i}' for i in range(1, 9)]
    assert [bool(h['footprint']) for h in c['holes']] == [False] * 4 + [True] * 4                   # 4 parts, 4 board-only
    assert [f['ref'] for f in c['fixed']] == ['J1', 'J3', 'J4', 'U20', 'J2', 'D3', 'BZ1']
    outline = [tuple(p) for p in c['outline']]
    assert all(geometry.point_in_polygon(*h['at'], outline) for h in c['holes'])
    assert all(geometry.point_in_polygon(*f['at'], outline) for f in c['fixed'])
    # the DIP-40's cross-check pads: 0.6 inch between the rows, 19 pitches along a row
    j1 = c['fixed'][0]
    (p40, p20) = (k['at'] for k in j1['check'])
    assert p40[1] - j1['at'][1] == pytest.approx(15.24) and p20[0] - j1['at'][0] == pytest.approx(19 * 2.54)
    assert mech.validate(c) == c


def test_rules_and_net_classes_are_ic_testers(ict):
    stack, dru = ict.setup(), ict.dru()
    assert stack['layers'] == 4 and stack['planes'] == ['In1.Cu'] and stack['layer_names']['In1.Cu'] == 'In1.GND'
    assert stack['netclasses']['Default'][0] == 0.15 and stack['netclasses']['Power'][0] == 0.3
    assert stack['class_nets']['GND'] == 'Power' and stack['rules']['copper_edge'] == 0.4
    assert dru.startswith('(version 1)') and 'Buck-boost power stage' in dru


def test_reading_the_checkout_leaves_it_untouched(ict, design):
    """Nothing is written to the ic-tester repository: no bytecode, no generated file."""
    repo = _repo()
    ict.constraints()
    ict.setup()
    ict.dru()
    assert not (repo / 'hardware' / 'gen' / '__pycache__').exists()
    status = _git_status(repo)
    if status is None:
        pytest.skip('the checkout is not a git repository')
    assert not any('hardware/gen' in line or 'hardware/ic-tester' in line or 'cad/' in line for line in status.splitlines()), status

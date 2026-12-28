"""Copper against current: IPC-2221's numbers, the check of what a script declares, and boards with a known narrowest place."""

from pathlib import Path

import pytest

from pcb_automation import ampacity, pipeline, worker
from pcb_automation.intent import Design

JOBS = Path(__file__).resolve().parent / 'pcb_jobs.py'


def test_the_widths_are_those_of_ipc_2221():
    """35 um on an outer layer, 10 degrees: the table every calculator gives."""
    assert [round(ampacity.width(a), 2) for a in (1, 2, 3, 5)] == [0.3, 0.78, 1.37, 2.77]
    assert ampacity.width(3, inner=True, thickness=35) == pytest.approx(3.56, abs=0.02)       # inside it cools worse
    assert ampacity.width(3, rise=20) < ampacity.width(3)
    assert 0.7 < ampacity.via_amps(0.3) < 1.0 < ampacity.via_amps(0.5)


def design():
    d = Design('x')
    d.part('J1', 'Connector_Generic:Conn_01x02', 'in', 'f', {1: 'VIN', 2: 'GND'})
    d.part('F1', 'Device:Fuse', '5A', 'f', {1: 'VIN', 2: 'OUT'})
    d.part('U1', 'x:y', 'z', 'f', {1: 'OUT', 2: 'GND'})
    return d


def test_a_path_that_names_what_is_there_is_fine():
    assert ampacity.problems({'rise': 20, 'paths': [('VIN', 3.0, 'J1', 'F1.1'), ('GND', 3, 'U1', 'J1')]}, design()) == []


@pytest.mark.parametrize('currents, word', [
    ({'path': []}, "unknown key 'path'"),
    ({'rise': 0, 'paths': []}, 'rise must be a number above 0'),
    ({'paths': [('VIN', 3.0, 'J1')]}, 'a path is'),
    ({'paths': [('VIN', 300, 'J1', 'F1')]}, 'amperes up to 40'),
    ({'paths': [('VINN', 3.0, 'J1', 'F1')]}, "'VINN' is no net"),
    ({'paths': [('VIN', 3.0, 'J1', 'U1')]}, 'U1 is not on VIN'),
    ({'paths': [('VIN', 3.0, 'J1', 'F1.2')]}, 'F1.2 is not on VIN'),
    ({'paths': [('VIN', 3.0, 'J1', 'J1')]}, 'starts and ends at J1')])
def test_a_path_that_does_not_fit_the_design_is_refused(currents, word):
    found = ampacity.problems(currents, design())
    assert len(found) == 1 and word in found[0]


def test_the_report_says_where_the_copper_is_too_narrow():
    row = {'net': 'GND', 'amps': 3.0, 'from': 'U1', 'to': 'J1', 'carries': 1.23, 'ok': False, 'width': 0.4, 'needs': 1.37}
    r = {'ok': False, 'currents': {'ok': False, 'rise': 10.0, 'paths': [row, {**row, 'ok': True}]}}
    assert pipeline._problems('route', r) == ['GND from U1 to J1: the copper carries 1.23 A at 10 degrees more, 3 A are declared '
                                              '(outer copper 1.37 mm wide, or vias)']
    assert '1/2 current paths wide enough' in pipeline._line('route', r)


# ---------------------------------------------------------------------- real copper, measured in KiCad's Python
def carries(tmp_path, kind, start='R1.2', end='R2', amps=3.0):
    got = worker.call(f'{JOBS}:current_path', pcb=str(tmp_path / 'b.kicad_pcb'), kind=kind, currents={'paths': [('N', amps, start, end)]})
    assert got['ok'] == got['paths'][0]['ok'] == (got['paths'][0]['carries'] >= amps)
    return got['paths'][0]


@pytest.mark.kicad
@pytest.mark.parametrize('kind, width', [('wide', 2.0), ('neck', 0.4)])
def test_the_narrowest_place_of_a_track_decides(tmp_path, kind, width):
    path = carries(tmp_path, kind)
    assert path['width'] == pytest.approx(width, rel=0.05) and path['ok'] == (kind == 'wide')


@pytest.mark.kicad
def test_copper_that_does_not_lead_there_carries_nothing(tmp_path):
    assert carries(tmp_path, 'open')['carries'] == 0


@pytest.mark.kicad
@pytest.mark.parametrize('kind, number', [('1 vias', 1), ('4 vias', 4)])
def test_a_change_of_layer_carries_what_its_vias_carry(tmp_path, kind, number):
    """One 0.3 mm via under a 2 mm track is the narrow place; four of them pass 3 A."""
    path = carries(tmp_path, kind)
    assert path['carries'] == pytest.approx(number * ampacity.via_amps(0.3), rel=0.03) and path['ok'] == (number == 4)


@pytest.mark.kicad
def test_the_spokes_of_a_thermal_relief_add_up(tmp_path):
    """A header pin in a pour hangs on four spokes on each side. One of them alone would carry about 1 A."""
    path = carries(tmp_path, 'pour thermal', 'J1', 'R1.2')
    assert path['ok'] and path['carries'] < 12
    assert carries(tmp_path, 'pour solid', 'J1', 'R1.2')['ok']

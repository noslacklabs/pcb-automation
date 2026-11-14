import json

import pytest

from pcb_automation.intent import Design, IntentError


def divider():
    d = Design('divider')
    d.part('J1', 'Connector_Generic:Conn_01x02', 'IN', 'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical',
           {1: 'VIN', 2: 'GND'})
    d.part('R1', 'Device:R', '10k', 'Resistor_SMD:R_0603_1608Metric', {1: 'VIN', 2: 'MID'})
    d.part('R2', 'Device:R', '10k', 'Resistor_SMD:R_0603_1608Metric', {1: 'MID', 2: 'GND'}, MPN='RC0603FR-0710KL')
    d.part('TP1', 'Connector:TestPoint', 'spare', 'TestPoint:TestPoint_Pad_D1.0mm', {1: None})
    d.power_flag('VIN', 'GND')
    return d


def test_expected_nets_are_sorted_and_use_string_pins():
    assert divider().expected_nets() == {'GND': [['J1', '2'], ['R2', '2']], 'MID': [['R1', '2'], ['R2', '1']],
                                         'VIN': [['J1', '1'], ['R1', '1']]}


def test_ops_place_connect_no_connect_and_flag():
    ops = divider().ops()
    assert [op['op'] for op in ops] == ['place'] * 4 + ['connect'] * 3 + ['no_connect'] + ['pwr_flag'] * 2
    assert ops[2] == {'op': 'place', 'lib_id': 'Device:R', 'ref': 'R2', 'value': '10k',
                      'footprint': 'Resistor_SMD:R_0603_1608Metric', 'fields': {'MPN': 'RC0603FR-0710KL'}}
    assert 'fields' not in ops[1]
    assert {'op': 'connect', 'pins': ['R1.2', 'R2.1'], 'net': 'MID'} in ops
    assert {'op': 'no_connect', 'pins': ['TP1.1']} in ops
    assert ops[-2:] == [{'op': 'pwr_flag', 'net': 'VIN'}, {'op': 'pwr_flag', 'net': 'GND'}]


def test_ops_and_expected_nets_describe_the_same_connections():
    d = divider()
    from_ops = {op['net']: sorted(pin.split('.') for pin in op['pins']) for op in d.ops() if op['op'] == 'connect'}
    assert from_ops == d.expected_nets()


def test_expected_file_has_one_net_per_line(tmp_path):
    d = divider()
    d.write_expected(tmp_path / 'expected_nets.json')
    text = (tmp_path / 'expected_nets.json').read_text(encoding='utf-8')
    assert json.loads(text) == d.expected_nets()
    assert len(text.splitlines()) == len(d.expected_nets()) + 2


def test_a_ref_declared_twice_is_refused():
    d = divider()
    with pytest.raises(IntentError, match='R1 is declared twice'):
        d.part('R1', 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: 'VIN', 2: 'GND'})


def test_a_pin_given_twice_is_refused():
    with pytest.raises(IntentError, match='given twice'):
        Design('x').part('R1', 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: 'A', '1': 'B'})


def test_an_empty_net_name_is_refused():
    with pytest.raises(IntentError, match='net name or None'):
        Design('x').part('R1', 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: '', 2: 'B'})


def test_a_misspelt_net_name_is_caught_as_a_single_pin_net():
    d = divider()
    d.part('C1', 'Device:C', '100nF', 'Capacitor_SMD:C_0603_1608Metric', {1: 'MID', 2: 'GDN'})
    with pytest.raises(IntentError, match=r'GDN \(C1\.2\)'):
        d.ops()


def test_a_power_flag_on_an_unknown_net_is_refused():
    d = divider()
    d.power_flag('VBUS')
    with pytest.raises(IntentError, match='VBUS'):
        d.validate()

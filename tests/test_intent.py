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


# ---------------------------------------------------------------- sheets, rails and repeated blocks

R, LED = 'Resistor_SMD:R_0603_1608Metric', 'LED_SMD:LED_0603_1608Metric'


def lamp(b, drive):
    b.part(b.ref('R'), 'Device:R', '1k', R, {1: drive, 2: b.net('A')})
    b.part(b.ref('D'), 'Device:LED', 'red', LED, {1: 'GND', 2: b.net('A')})


def two_sheets():
    """A supply sheet and a lamp sheet: VIN and GND are rails, EN crosses the sheets, MID stays on one."""
    d = Design('lamps')
    d.rail('VIN', 'GND')
    supply = d.sheet('Supply')
    supply.part('J1', 'Connector_Generic:Conn_01x03', 'IN', 'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical',
                {1: 'VIN', 2: 'GND', 3: 'EN'})
    supply.part('R1', 'Device:R', '10k', R, {1: 'VIN', 2: 'MID'})
    supply.part('R2', 'Device:R', '10k', R, {1: 'MID', 2: 'GND'})
    lamps = d.sheet('Lamps', 'lamps_sheet.kicad_sch', 'Two lamps')
    lamps.block('L1', lamp, drive='EN')
    lamps.block('L2', lamp, drive='VIN')
    d.power_flag('VIN', 'GND')
    return d


def test_a_sheet_gets_a_file_name_and_a_title():
    d = two_sheets()
    assert [(s.name, s.file, s.title) for s in d.sheets] == [('Supply', 'supply.kicad_sch', 'Supply'),
                                                             ('Lamps', 'lamps_sheet.kicad_sch', 'Two lamps')]
    assert [p.ref for p in d.sheets[0].parts()] == ['J1', 'R1', 'R2']


def test_a_block_numbers_its_parts_and_keeps_its_nets_apart():
    d = two_sheets()
    assert d.blocks == {'L1': ['R3', 'D1'], 'L2': ['R4', 'D2']}
    nets = d.expected_nets()
    assert nets['L1_A'] == [['D1', '2'], ['R3', '2']] and nets['L2_A'] == [['D2', '2'], ['R4', '2']]
    assert d.parts['D2'].block == 'L2' and d.parts['D2'].sheet is d.sheets[1] and d.parts['R1'].block is None


def test_one_batch_per_sheet_and_the_expected_netlist_covers_them_all():
    d = two_sheets()
    batches = d.sheet_ops()
    assert [file for file, _ in batches] == ['supply.kicad_sch', 'lamps_sheet.kicad_sch']
    placed = [[op['ref'] for op in ops if op['op'] == 'place'] for _, ops in batches]
    assert placed == [['J1', 'R1', 'R2'], ['R3', 'D1', 'R4', 'D2']]
    pins = {}
    for _, ops in batches:
        for op in ops:
            if op['op'] in ('connect', 'power'):
                pins.setdefault(op['net'], []).extend(pin.split('.') for pin in op['pins'])
    assert {net: sorted(p) for net, p in pins.items()} == d.expected_nets()


def test_a_net_on_two_sheets_is_a_global_label_and_a_rail_is_a_power_symbol():
    supply, lamps = (ops for _, ops in two_sheets().sheet_ops())
    assert {'op': 'connect', 'pins': ['J1.3'], 'net': 'EN', 'kind': 'global'} in supply
    assert {'op': 'connect', 'pins': ['R3.1'], 'net': 'EN', 'kind': 'global'} in lamps
    assert {'op': 'connect', 'pins': ['R1.2', 'R2.1'], 'net': 'MID'} in supply          # one sheet: a local label
    assert {'op': 'power', 'pins': ['J1.1', 'R1.1'], 'net': 'VIN'} in supply
    assert {'op': 'power', 'pins': ['D1.1', 'D2.1'], 'net': 'GND'} in lamps


def test_a_power_flag_goes_on_the_first_sheet_of_its_net_only():
    supply, lamps = (ops for _, ops in two_sheets().sheet_ops())
    assert [op['net'] for op in supply if op['op'] == 'pwr_flag'] == ['VIN', 'GND']
    assert not [op for op in lamps if op['op'] == 'pwr_flag']


def test_ops_is_for_a_single_sheet_only():
    with pytest.raises(IntentError, match='sheet_ops'):
        two_sheets().ops()
    assert divider().sheet_ops() == [(None, divider().ops())]


def test_block_hints_name_the_parts_of_each_instance():
    d = two_sheets()
    assert d.block_hints(d.sheets[0]) == []
    assert d.block_hints(d.sheets[1]) == [{'id': 'R3', 'title': 'L1', 'members': ['R3', 'D1']},
                                          {'id': 'R4', 'title': 'L2', 'members': ['R4', 'D2']}]


def test_next_skips_references_already_declared():
    d = Design('x')
    d.part('R2', 'Device:R', '1k', R, {1: 'A', 2: 'B'})
    assert [d.next('R'), d.next('R'), d.next('C')] == ['R1', 'R3', 'C1']


def test_a_part_on_the_root_of_a_design_with_sheets_is_refused():
    d = two_sheets()
    d.part('R9', 'Device:R', '1k', R, {1: 'VIN', 2: 'GND'})
    with pytest.raises(IntentError, match='declared on the root: R9'):
        d.sheet_ops()


def test_an_empty_sheet_is_refused():
    d = two_sheets()
    d.sheet('Spare')
    with pytest.raises(IntentError, match='sheets without a part: Spare'):
        d.validate()


@pytest.mark.parametrize('name, file, message', [
    ('Supply', None, 'declared twice'), ('Other', 'supply.kicad_sch', 'declared twice'),
    ('Other', 'lamps.kicad_sch', 'is the root sheet'), ('Other', 'sub/other.kicad_sch', 'plain name'),
    ('Other', 'other.sch', 'plain name')])
def test_a_bad_sheet_declaration_is_refused(name, file, message):
    with pytest.raises(IntentError, match=message):
        two_sheets().sheet(name, file)


def test_a_block_declared_twice_or_empty_or_nested_is_refused():
    d = two_sheets()
    with pytest.raises(IntentError, match='block L1 is declared twice'):
        d.sheets[1].block('L1', lamp, drive='EN')
    with pytest.raises(IntentError, match='declares no part'):
        d.sheets[1].block('L3', lambda b: None)
    with pytest.raises(IntentError, match='inside block L4'):
        d.sheets[1].block('L4', lambda b: b.block('L5', lamp, drive='EN'))


def test_a_rail_or_an_unassembled_part_that_is_not_declared_is_refused():
    d = two_sheets()
    d.rail('+5V')
    with pytest.raises(IntentError, match=r'rail on undeclared nets: \+5V'):
        d.validate()
    d = two_sheets()
    d.not_assembled('J7')
    with pytest.raises(IntentError, match='J7'):
        d.validate()
    d = two_sheets()
    d.consign('J7')
    with pytest.raises(IntentError, match='consign names undeclared parts: J7'):
        d.validate()


def test_a_part_not_assembled_is_placed_as_dnp_and_a_consigned_part_is_not():
    d = two_sheets()
    first, second = list(d.parts)[:2]
    d.not_assembled(first)
    d.consign(second)
    places = {op['ref']: op for _, ops in d.sheet_ops() for op in ops if op['op'] == 'place'}
    assert places[first].get('dnp') is True
    assert 'dnp' not in places[second] and not any(op.get('dnp') for ref, op in places.items() if ref != first)


def test_a_part_cannot_be_both_consigned_and_not_assembled():
    d = two_sheets()
    ref = list(d.parts)[0]
    d.not_assembled(ref)
    d.consign(ref)
    with pytest.raises(IntentError, match=f'both not assembled and consigned: {ref}'):
        d.validate()

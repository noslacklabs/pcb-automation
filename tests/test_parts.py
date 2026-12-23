"""The LCSC check on plain data. The same check against Copper's bundled table is in test_example_build.py."""

import pytest

from pcb_automation import parts
from pcb_automation.intent import Design

R0603, C0805 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0805_2012Metric'
TABLE = {
    'C1': {'lcsc': 'C1', 'mpn': '0603WAF5101T5E', 'package': '0603', 'class': 'Basic', 'value': 5100.0, 'snapshot': '2026-11-09'},
    'C2': {'lcsc': 'C2', 'mpn': '0603WAF1002T5E', 'package': '0603', 'class': 'Basic', 'value': 10000.0, 'snapshot': '2026-11-09'},
    'C3': {'lcsc': 'C3', 'mpn': 'CL21A106KAYNNNE', 'package': '0805', 'class': 'Basic', 'value': 1e-5, 'snapshot': '2026-11-09'},
    'C4': {'lcsc': 'C4', 'mpn': 'AP2112K-3.3TRG1', 'package': 'SOT-23-5', 'class': 'Extended', 'value': None, 'snapshot': '2026-11-09'},
}


def board(**changes):
    d = Design('x')
    d.part('R1', 'Device:R', '5.1k', R0603, {1: 'A', 2: 'B'}, LCSC=changes.get('R1', 'C1'))
    d.part('C1', 'Device:C', '10uF', changes.get('C1_footprint', C0805), {1: 'A', 2: 'B'}, LCSC='C3')
    d.part('U1', 'Regulator_Linear:AP2112K-3.3', 'AP2112K-3.3', 'Package_TO_SOT_SMD:SOT-23-5', {1: 'A', 2: 'B'},
           MPN=changes.get('U1_mpn', 'AP2112K-3.3TRG1'), LCSC='C4')
    d.part('U2', 'MCU_ST_STM32F0:STM32F042F6Px', 'STM32F042F6P6', 'Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm', {1: 'A', 2: 'B'},
           LCSC='C81000')
    return d


@pytest.mark.parametrize('text, value', [
    ('5.1k', 5100.0), ('100nF', 1e-7), ('1uF', 1e-6), ('4R7', 4.7), ('2k2', 2200.0), ('470R', 470.0), ('10M', 1e7),
    ('110R 1%', 110.0), ('10', 10.0), ('22pF', 22e-12), ('4.7uH', 4.7e-6),
    ('red', None), ('AP2112K-3.3', None), ('1N4148', None), ('STM32F042F6P6', None), ('', None)])
def test_values_are_read_the_way_they_are_written_on_a_schematic(text, value):
    assert parts.si(text) == pytest.approx(value) if value is not None else parts.si(text) is None


def test_numbers_that_agree_with_the_table_are_verified_and_counted_by_class():
    result = parts.check(board(), TABLE.get)
    assert result['verified'] == ['R1', 'C1', 'U1'] and result['classes'] == {'Basic': 2, 'Extended': 1}
    assert result['unknown'] == ['U2']                    # not in the table: could not be checked, not wrong
    assert result['table'] == '2026-11-09' and result['ok']


def test_the_number_of_another_value_is_a_mismatch():
    """Mutation: the 5.1 k resistor carries the number of the 10 k one."""
    result = parts.check(board(R1='C2'), TABLE.get)
    assert not result['ok'] and result['verified'] == ['C1', 'U1']
    assert result['mismatches'] == [{'ref': 'R1', 'lcsc': 'C2', 'problems': ['value 5.1k is declared, C2 is 10000']}]


def test_the_number_of_another_chip_size_is_a_mismatch():
    result = parts.check(board(C1_footprint='Capacitor_SMD:C_0603_1608Metric'), TABLE.get)
    assert [m['ref'] for m in result['mismatches']] == ['C1'] and '0805' in result['mismatches'][0]['problems'][0]


def test_the_number_of_another_manufacturer_part_is_a_mismatch():
    result = parts.check(board(U1_mpn='MCP1700T-3302E/TT'), TABLE.get)
    assert [m['ref'] for m in result['mismatches']] == ['U1'] and not result['ok']
    assert parts.check(board(U1_mpn='AP2112K-3.3'), TABLE.get)['ok']        # an order code prefix is the same part


def test_a_part_without_a_number_fails_unless_it_is_not_assembled():
    d = board()
    d.part('J1', 'Connector_Generic:Conn_01x02', 'SWD', 'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical',
           {1: 'A', 2: 'B'})
    result = parts.check(d, TABLE.get)
    assert result['missing'] == ['J1'] and not result['ok']
    d.not_assembled('J1')
    result = parts.check(d, TABLE.get)
    assert result['missing'] == [] and result['not_assembled'] == ['J1'] and result['ok']


def test_a_consigned_part_needs_no_number_either():
    d = board()
    d.part('L1', 'Device:L', '1uH', 'Inductor_SMD:L_1210_3225Metric', {1: 'A', 2: 'B'})
    assert parts.check(d, TABLE.get)['missing'] == ['L1']
    d.consign('L1')
    result = parts.check(d, TABLE.get)
    assert result['missing'] == [] and result['consigned'] == ['L1'] and result['ok']


def test_without_a_table_nothing_is_verified():
    result = parts.check(board())
    assert result['verified'] == [] and result['unknown'] == ['R1', 'C1', 'U1', 'U2'] and result['ok']


def test_a_fab_that_orders_by_manufacturer_number_needs_it_and_the_table_helps():
    result = parts.check(board(), TABLE.get, field='MPN', label='MPN')
    assert not result['ok'] and 'R1' in result['missing'] and result['hints']['R1'] == 'C1 is 0603WAF5101T5E'
    bare = parts.check(board(), TABLE.get, field=None)
    assert bare['ok'] and bare['checked'] is False

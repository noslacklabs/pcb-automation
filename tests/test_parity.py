"""The comparison itself, on plain data. The same check against real KiCad output is in test_example_build.py."""

from pcb_automation.parity import compare

EXPECTED = {'GND': [['J1', '2'], ['R2', '2']], 'MID': [['R1', '2'], ['R2', '1']], 'VIN': [['J1', '1'], ['R1', '1']]}


def exported():
    """What KiCad exports for EXPECTED: local nets carry a sheet path, power symbols sit on the supply nets."""
    return {'GND': [('#PWR01', '1'), ('J1', '2'), ('R2', '2')], '/MID': [('R1', '2'), ('R2', '1')],
            'VIN': [('#FLG01', '1'), ('J1', '1'), ('R1', '1')]}


def test_identical_netlists_have_no_difference():
    result = compare(EXPECTED, exported())
    assert result == {'expected_nets': 3, 'exported_nets': 3, 'differences': 0, 'diffs': []}


def test_a_pin_on_the_wrong_net_is_reported_on_both_nets():
    got = exported()
    got['/MID'].remove(('R2', '1'))
    got['VIN'].append(('R2', '1'))                                  # R2.1 wired to VIN instead of MID
    result = compare(EXPECTED, got)
    assert result['differences'] == 2
    assert result['diffs'] == [{'net': 'MID', 'missing': [('R2', '1')], 'extra': [], 'split': []},
                               {'net': 'VIN', 'missing': [], 'extra': [('R2', '1')], 'split': []}]


def test_a_renamed_net_is_reported_as_one_missing_and_one_unexpected_net():
    got = exported()
    got['/MIDDLE'] = got.pop('/MID')
    result = compare(EXPECTED, got)
    assert [d['net'] for d in result['diffs']] == ['MID', 'MIDDLE']
    assert result['diffs'][0]['missing'] == [('R1', '2'), ('R2', '1')]
    assert result['diffs'][1]['extra'] == [('R1', '2'), ('R2', '1')]


def test_an_undeclared_part_on_a_declared_net_is_reported():
    got = exported()
    got['GND'].append(('TP9', '1'))
    assert compare(EXPECTED, got)['diffs'] == [{'net': 'GND', 'missing': [], 'extra': [('TP9', '1')], 'split': []}]


def test_a_net_split_over_two_sheets_is_not_accepted_as_one_net():
    """Two local nets of the same name in different sheets are not connected, whatever their pins add up to."""
    got = exported()
    del got['/MID']
    got['/a/MID'] = [('R1', '2')]
    got['/b/MID'] = [('R2', '1')]
    result = compare(EXPECTED, got)
    assert result['differences'] == 1
    assert result['diffs'][0] == {'net': 'MID', 'missing': [], 'extra': [], 'split': ['/a/MID', '/b/MID']}

"""The comparison itself, on plain data. The same check against real KiCad output is in test_example_build.py."""

import pytest

from pcb_automation.parity import compare, corrupt, describe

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


def test_the_text_report_names_every_pin_that_differs():
    got = exported()
    got['/MID'].remove(('R2', '1'))
    got['VIN'].append(('R2', '1'))
    got['/a/X'], got['/b/X'] = [('R8', '1')], [('R9', '1')]
    assert describe(compare(EXPECTED, got)) == [
        "3 declared nets, 5 in KiCad's netlist, 3 differ",
        '  MID  KiCad lacks R2.1',
        '  VIN  KiCad adds R2.1',
        '  X    KiCad adds R8.1 R9.1; one net declared, KiCad has /a/X and /b/X']
    assert describe(compare(EXPECTED, exported())) == ["3 declared nets, 3 in KiCad's netlist, 0 differ"]


def project(folder):
    """A stand-in for a KiCad project folder: only the texts `corrupt` looks at."""
    (folder / 'sub').mkdir(parents=True)
    (folder / 'demo.kicad_sch').write_text('(kicad_sch\n\t(sheet\n\t)\n)\n', encoding='utf-8')
    (folder / 'sub' / 'io.kicad_sch').write_text(
        '(kicad_sch\n\t(label "MID"\n\t\t(at 1 2 0)\n\t)\n\t(global_label "EN"\n\t)\n\t(label "MID"\n\t)\n)\n', encoding='utf-8')
    (folder / 'demo.kicad_pro').write_text('{}', encoding='utf-8')
    (folder / 'demo-backups').mkdir()
    (folder / 'demo-backups' / 'old.kicad_sch').write_text('(label "OLD")', encoding='utf-8')
    (folder / '.copper').mkdir()
    (folder / '.copper' / 'erc.json').write_text('{}', encoding='utf-8')
    (folder / 'notes.txt').write_text('mine', encoding='utf-8')
    return folder / 'demo.kicad_sch'


def test_corrupt_renames_one_label_in_a_copy_and_leaves_the_source_alone(tmp_path):
    sch = project(tmp_path / 'src')
    before = {p: p.read_bytes() for p in (tmp_path / 'src').rglob('*') if p.is_file()}
    copy, change = corrupt(sch, tmp_path / 'work')
    assert copy == tmp_path / 'work' / 'demo.kicad_sch'
    assert change['label'] == 'MID' and change['renamed_to'] == 'MID_CORRUPTED' and change['file'].endswith('io.kicad_sch')
    text = (tmp_path / 'work' / 'sub' / 'io.kicad_sch').read_text(encoding='utf-8')
    assert text.count('(label "MID_CORRUPTED"') == 1 and text.count('(label "MID"\n') == 1 and '(global_label "EN"' in text
    assert {p: p.read_bytes() for p in (tmp_path / 'src').rglob('*') if p.is_file()} == before
    copied = sorted(str(p.relative_to(tmp_path / 'work')).replace('\\', '/') for p in (tmp_path / 'work').rglob('*') if p.is_file())
    assert copied == ['demo.kicad_pro', 'demo.kicad_sch', 'sub/io.kicad_sch']          # no backups, no tool folders


def test_corrupt_refuses_a_schematic_without_a_label(tmp_path):
    (tmp_path / 'src').mkdir()
    (tmp_path / 'src' / 'demo.kicad_sch').write_text('(kicad_sch\n)\n', encoding='utf-8')
    with pytest.raises(ValueError, match='no net label'):
        corrupt(tmp_path / 'src' / 'demo.kicad_sch', tmp_path / 'work')

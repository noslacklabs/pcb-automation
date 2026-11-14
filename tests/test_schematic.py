"""The hierarchy writer and the redraw witness on plain data. KiCad judges the real thing in test_example_build.py."""

import re

import pytest

from pcb_automation import copper, schematic
from pcb_automation.intent import Design

BLANK = ('(kicad_sch\n\t(version 20260306)\n\t(generator "eeschema")\n\t(generator_version "10.0")\n'
         '\t(uuid "430098b5-29d2-4ba2-b374-a7beb1c65606")\n\t(paper "A4")\n'
         '\t(title_block\n\t\t(title "demo")\n\t\t(date "2026-11-14")\n\t\t(rev "1")\n\t)\n\t(lib_symbols)\n'
         '\t(sheet_instances\n\t\t(path "/"\n\t\t\t(page "1")\n\t\t)\n\t)\n)\n')
R = 'Resistor_SMD:R_0603_1608Metric'


def demo():
    d = Design('demo', title='A "quoted" title')
    for name in ('Supply', 'Lamps', 'Drivers', 'Sense', 'Spare I/O'):
        d.sheet(name).part(d.next('R'), 'Device:R', '1k', R, {1: 'A', 2: 'B'})
    return d


def balanced(text):
    depth = 0
    for c in re.sub(r'"(?:[^"\\]|\\.)*"', '""', text):
        depth += (c == '(') - (c == ')')
        assert depth >= 0
    return depth == 0


def test_the_root_gets_one_sheet_symbol_per_sheet(tmp_path):
    sch = tmp_path / 'demo.kicad_sch'
    sch.write_text(BLANK, encoding='utf-8')
    schematic.write_hierarchy(demo(), sch)
    root = sch.read_text(encoding='utf-8')
    assert balanced(root) and root.count('\t(sheet\n') == 5
    assert re.findall(r'^\t\t\(property "Sheetfile" "([^"]+)"', root, re.M) == [
        'supply.kicad_sch', 'lamps.kicad_sch', 'drivers.kicad_sch', 'sense.kicad_sch', 'spare_i_o.kicad_sch']
    assert re.findall(r'^\t\t\(property "Sheetname" "([^"]+)"', root, re.M)[-1] == 'Spare I/O'
    assert re.findall(r'\(page "(\d+)"\)', root) == ['2', '3', '4', '5', '6', '1']     # the root's own page list stays last
    assert root.count('(path "/430098b5-29d2-4ba2-b374-a7beb1c65606"') == 5
    assert '(title "A \\"quoted\\" title")' in root
    assert len(set(re.findall(r'^\t\t\(at ([\d.]+ [\d.]+)\)', root, re.M))) == 5       # no symbol on top of another


def test_every_sheet_file_is_a_blank_sheet_with_its_own_identifier(tmp_path):
    sch = tmp_path / 'demo.kicad_sch'
    sch.write_text(BLANK, encoding='utf-8')
    schematic.write_hierarchy(demo(), sch)
    seen = {'430098b5-29d2-4ba2-b374-a7beb1c65606'}
    seen |= set(re.findall(r'^\t\t\(uuid "([^"]+)"\)', sch.read_text(encoding='utf-8'), re.M))
    for sheet in demo().sheets:
        text = (tmp_path / sheet.file).read_text(encoding='utf-8')
        assert balanced(text) and '(sheet_instances' not in text and '(version 20260306)' in text
        assert f'(title "{sheet.title}")' in text and '(lib_symbols)' in text
        (own,) = re.findall(r'^\t\(uuid "([^"]+)"\)', text, re.M)
        assert own not in seen
        seen.add(own)
    assert len(seen) == 11                                  # the root, five sheet symbols, five files


def test_the_same_design_gets_the_same_identifiers_again(tmp_path):
    for folder in ('a', 'b'):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / 'demo.kicad_sch').write_text(BLANK, encoding='utf-8')
        schematic.write_hierarchy(demo(), tmp_path / folder / 'demo.kicad_sch')
    for name in ('demo.kicad_sch', 'lamps.kicad_sch'):
        assert (tmp_path / 'a' / name).read_bytes() == (tmp_path / 'b' / name).read_bytes()


def test_a_root_sheet_of_another_shape_is_refused_and_left_alone(tmp_path):
    sch = tmp_path / 'demo.kicad_sch'
    sch.write_text('(kicad_sch (version 20260306) (uuid "x") (sheet_instances (path "/" (page "1"))))', encoding='utf-8')
    with pytest.raises(schematic.SchematicError, match='blank root sheet'):
        schematic.write_hierarchy(demo(), sch)
    assert list(tmp_path.iterdir()) == [sch]


# --- the redraw witness, with stand-ins for Copper's tidy and for KiCad's netlist

def stage(tmp_path, monkeypatch, redraw):
    """A two-sheet project on disk; `redraw(file)` plays Copper's tidy; KiCad's netlist is the files' text."""
    d = Design('demo')
    for name in ('Supply', 'Lamps'):
        d.sheet(name).part(d.next('R'), 'Device:R', '1k', R, {1: 'A', 2: 'B'})
    sch = tmp_path / 'demo.kicad_sch'
    sch.write_text('root', encoding='utf-8')
    for sheet in d.sheets:
        (tmp_path / sheet.file).write_text(f'nets of {sheet.name}; drawing 1', encoding='utf-8')
    monkeypatch.setattr(schematic, '_picture', lambda sch: sorted(
        p.read_text(encoding='utf-8').split(';')[0] for p in tmp_path.glob('*.kicad_sch')))
    monkeypatch.setattr(copper, 'tidy', lambda project, sheet, blocks: redraw(tmp_path / sheet))
    return d, sch


def test_a_redraw_that_keeps_the_netlist_is_accepted(tmp_path, monkeypatch):
    def redraw(file):
        file.write_text(file.read_text(encoding='utf-8').replace('drawing 1', 'drawing 2'), encoding='utf-8')
        return {'style_used': 'pro2', 'paper': 'A4', 'readability': {'before': 25, 'after': 80}}
    d, sch = stage(tmp_path, monkeypatch, redraw)
    report = schematic.tidy(d, sch)
    assert [(t['sheet'], t['style_used'], t['written'], t['netlist_identical']) for t in report] == [
        ('supply.kicad_sch', 'pro2', True, True), ('lamps.kicad_sch', 'pro2', True, True)]
    assert 'restored' not in report[0] and (tmp_path / 'lamps.kicad_sch').read_text(encoding='utf-8').endswith('drawing 2')


def test_a_redraw_that_changes_the_netlist_is_caught_and_undone(tmp_path, monkeypatch):
    """Mutation: a tidy that moves a connection on one sheet. The witness must see it and put the files back."""
    def redraw(file):
        text = file.read_text(encoding='utf-8')
        file.write_text(text.replace('nets of Lamps', 'other nets').replace('drawing 1', 'drawing 2'), encoding='utf-8')
        return {'style_used': 'pro2'}
    d, sch = stage(tmp_path, monkeypatch, redraw)
    report = schematic.tidy(d, sch)
    assert report[0]['netlist_identical'] and 'restored' not in report[0]
    assert report[1]['netlist_identical'] is False and report[1]['restored'] is True
    assert (tmp_path / 'lamps.kicad_sch').read_text(encoding='utf-8') == 'nets of Lamps; drawing 1'
    assert (tmp_path / 'supply.kicad_sch').read_text(encoding='utf-8') == 'nets of Supply; drawing 2'


def test_a_sheet_copper_refuses_is_reported_and_is_not_a_failure(tmp_path, monkeypatch):
    def redraw(file):
        raise copper.CopperError('sch_tidy failed: buses', code='TIDY_UNSUPPORTED')
    d, sch = stage(tmp_path, monkeypatch, redraw)
    report = schematic.tidy(d, sch)
    assert all(t['style_used'] == 'refused' and not t['written'] and t['netlist_identical'] for t in report)
    assert report[0]['reason'] == 'TIDY_UNSUPPORTED: sch_tidy failed: buses'

"""The example board through Copper, judged by KiCad: ERC, the netlist against the declaration, the redraw, the parts.

Every check here is also run on a deliberately broken input (the tests marked "Mutation").
"""

import copy
import json
import shutil
from pathlib import Path

import pytest

from pcb_automation import __main__ as cli
from pcb_automation import copper, kicad, parity, parts, schematic
from pcb_automation.intent import Design

pytestmark = pytest.mark.copper


@pytest.fixture(scope='module')
def board():
    from conftest import load_example
    return load_example('usb_led')


@pytest.fixture(scope='module')
def built(board, tmp_path_factory):
    """The example as the build command leaves it: generated, redrawn, judged."""
    report = schematic.build(board.design(), tmp_path_factory.mktemp('build'))
    return Path(report['project']), report


@pytest.fixture(scope='module')
def plain(board, tmp_path_factory):
    """The example as Copper's ops leave it, before any redraw."""
    return schematic.generate(board.design(), tmp_path_factory.mktemp('plain'))


def test_erc_is_clean_and_the_netlist_is_the_declared_one(built):
    out, report = built
    assert report['erc'] == {'errors': 0, 'warnings': 0, 'by_type': {}}
    assert report['parity']['differences'] == 0 and report['parity']['expected_nets'] == 17
    assert report['sheets'] == ['power.kicad_sch', 'mcu.kicad_sch'] and report['ok']


def test_kicad_sees_every_part_on_its_sheet_with_its_footprint_and_fields(board, built):
    out, _ = built
    comps = kicad.components(out / 'usb_led.kicad_sch')
    declared = board.design().parts
    assert sorted(comps) == sorted(declared)
    for ref, part in declared.items():
        assert (comps[ref]['lib_id'], comps[ref]['value'], comps[ref]['footprint']) == (part.lib_id, part.value, part.footprint)
        assert comps[ref]['sheet'] == f'/{part.sheet.name}/'
        assert comps[ref]['fields'].get('LCSC') == part.fields.get('LCSC')
    assert comps['U2']['fields']['MPN'] == 'STM32F042F6P6'


def test_every_pin_is_on_a_declared_net_or_a_declared_no_connect(board, built):
    out, _ = built
    design = board.design()
    nets = kicad.netlist(out / 'usb_led.kicad_sch', unconnected=True)
    open_pins = sorted(pin for name, pins in nets.items() if name.startswith('unconnected-') for pin in pins)
    assert open_pins == sorted(design.no_connects())
    real = sum(1 for pins in nets.values() for ref, _ in pins if not ref.startswith('#'))
    assert real == sum(len(part.pins) for part in design.parts.values())


def test_nets_between_sheets_are_global_and_nets_of_one_sheet_stay_local(built):
    out, _ = built
    names = set(kicad.netlist(out / 'usb_led.kicad_sch'))
    assert {'USB_DP', 'USB_DM', 'GND', '+3V3', 'VBUS'} <= names
    assert {'/Power/CC1', '/Power/CC2', '/MCU/NRST', '/MCU/LED1', '/MCU/LED2_A', '/MCU/SWDIO'} <= names


def test_the_redraw_wrote_both_sheets_and_kept_the_netlist(built, plain):
    out, report = built
    assert [(t['sheet'], t['written'], t['netlist_identical']) for t in report['tidy']] == [
        ('power.kicad_sch', True, True), ('mcu.kicad_sch', True, True)]
    assert all(t['style_used'].startswith('pro') and 'restored' not in t for t in report['tidy'])
    for t in report['tidy']:
        assert t['readability']['after'] > t['readability']['before']
        assert (out / t['sheet']).read_bytes() != (plain.parent / t['sheet']).read_bytes()
    assert kicad.netlist(out / 'usb_led.kicad_sch', unconnected=True) == kicad.netlist(plain, unconnected=True)


def test_the_parts_are_checked_against_coppers_table(built):
    _, report = built
    lcsc = report['part_numbers']
    assert lcsc['ok'] and lcsc['missing'] == [] and lcsc['mismatches'] == [] and lcsc['not_assembled'] == ['J2']
    assert lcsc['unknown'] == ['U1', 'U2']                  # the two ICs are not in the bundled table
    assert len(lcsc['verified']) == 15 and lcsc['classes'] == {'Basic': 14, 'Extended': 1}


def test_a_wrong_lcsc_number_is_caught_by_coppers_table(board):
    """Mutation: R1 (5.1 k) with the number of the 10 k resistor, D1 declared as another LED than its number."""
    wrong = board.design()
    wrong.parts['R1'].fields['LCSC'] = 'C25804'
    wrong.parts['D1'].fields['MPN'] = 'KT-0603G'
    result = parts.check(wrong, copper.lcsc)
    assert not result['ok'] and [m['ref'] for m in result['mismatches']] == ['R1', 'D1']
    assert 'value 5.1k' in result['mismatches'][0]['problems'][0] and 'KT-0603R' in result['mismatches'][1]['problems'][0]


def test_the_build_refuses_to_delete_a_folder_it_did_not_write(board, tmp_path):
    (tmp_path / 'usb_led').mkdir()
    (tmp_path / 'usb_led' / 'notes.txt').write_text('mine', encoding='utf-8')
    with pytest.raises(FileExistsError):
        schematic.build(board.design(), tmp_path)
    assert (tmp_path / 'usb_led' / 'notes.txt').read_text(encoding='utf-8') == 'mine'


def test_a_wrong_connection_fails_parity(board, tmp_path):
    """Mutation: one LED drawn the wrong way round. ERC cannot see it; the declared netlist must no longer match."""
    wrong = board.design()
    wrong.parts['D2'].pins.update({'1': 'LED2_A', '2': 'GND'})
    sch = schematic.generate(wrong, tmp_path)
    assert kicad.erc(sch)['errors'] == 0
    result = parity.check(sch, board.design().expected_nets())
    assert result['differences'] == 2
    assert result['diffs'] == [{'net': 'GND', 'missing': [('D2', '1')], 'extra': [('D2', '2')], 'split': []},
                               {'net': 'LED2_A', 'missing': [('D2', '2')], 'extra': [('D2', '1')], 'split': []}]


def test_a_net_left_local_on_two_sheets_fails_parity(board, tmp_path):
    """Mutation: the USB D+ net drawn with local labels. Each sheet then has its own USB_DP and the pair is open."""
    design = board.design()
    batches = copy.deepcopy(design.sheet_ops())
    for _, ops in batches:
        for op in ops:
            if op.get('net') == 'USB_DP':
                del op['kind']
    sch = schematic.generate(design, tmp_path, batches)
    result = parity.check(sch, design.expected_nets())
    assert result['diffs'] == [{'net': 'USB_DP', 'missing': [], 'extra': [], 'split': ['/MCU/USB_DP', '/Power/USB_DP']}]


def test_a_missing_power_flag_fails_erc(board, tmp_path):
    """Mutation: without the PWR_FLAGs KiCad's ERC must report the undriven supply pins."""
    wrong = board.design()
    wrong.power_flags.clear()
    erc = kicad.erc(schematic.generate(wrong, tmp_path))
    assert erc['errors'] > 0 and 'power_pin_not_driven' in erc['by_type']


def test_a_bad_batch_is_refused_and_writes_nothing(tmp_path):
    sch = copper.create_project(tmp_path, 'atomic')
    before = sch.read_bytes()
    with pytest.raises(copper.CopperError) as error:
        copper.apply(sch.parent, [{'op': 'place', 'lib_id': 'Device:R', 'ref': 'R9', 'value': '10k'},
                                  {'op': 'connect', 'pin': 'U9.1', 'net': 'X2'}])
    assert error.value.code == 'REF_NOT_FOUND'
    assert sch.read_bytes() == before


def test_a_redraw_that_moves_a_connection_is_caught_by_kicads_netlist_and_undone(board, plain, tmp_path, monkeypatch):
    """Mutation: a tidy that renames one label while it redraws. The witness is KiCad's own netlist export."""
    shutil.copytree(plain.parent, tmp_path / 'usb_led')
    sch = tmp_path / 'usb_led' / plain.name
    before = {p.name: p.read_bytes() for p in sch.parent.glob('*.kicad_sch')}

    def bad_tidy(project, sheet, blocks):
        if sheet == 'mcu.kicad_sch':
            file = Path(project) / sheet
            data = file.read_bytes()
            assert data.count(b'(label "NRST"') >= 1
            file.write_bytes(data.replace(b'(label "NRST"', b'(label "NRST_X"', 1))
        return {'style_used': 'pro2'}

    monkeypatch.setattr(copper, 'tidy', bad_tidy)
    report = schematic.tidy(board.design(), sch)
    assert [(t['sheet'], t['netlist_identical'], t.get('restored', False)) for t in report] == [
        ('power.kicad_sch', True, False), ('mcu.kicad_sch', False, True)]
    assert {p.name: p.read_bytes() for p in sch.parent.glob('*.kicad_sch')} == before


def test_a_single_sheet_design_with_a_block_builds_on_the_root_sheet(tmp_path):
    def lamp(b, drive):
        b.part(b.ref('R'), 'Device:R', '1k', 'Resistor_SMD:R_0603_1608Metric', {1: drive, 2: b.net('A')}, LCSC='C21190')
        b.part(b.ref('D'), 'Device:LED', 'red', 'LED_SMD:LED_0603_1608Metric', {1: 'GND', 2: b.net('A')}, LCSC='C2286')
    d = Design('lamps')
    d.part('J1', 'Connector_Generic:Conn_01x03', 'IN', 'Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical',
           {1: 'GND', 2: 'ON1', 3: 'ON2'})
    d.not_assembled('J1')
    d.block('L1', lamp, drive='ON1')
    d.block('L2', lamp, drive='ON2')
    d.power_flag('GND')
    report = schematic.build(d, tmp_path)
    assert report['ok'] and report['sheets'] == [] and report['erc']['errors'] == 0
    assert report['parity']['expected_nets'] == 5 and report['parity']['differences'] == 0
    assert [(t['sheet'], t['netlist_identical']) for t in report['tidy']] == [('lamps.kicad_sch', True)]
    assert sorted(kicad.components(Path(report['project']) / 'lamps.kicad_sch')) == ['D1', 'D2', 'J1', 'R1', 'R2']


def test_a_projects_own_footprint_library_is_copied_in_and_used_by_the_board(tmp_path):
    """`files` brings a project library into the generated project; the board loads footprints from it."""
    from pcb_automation import worker
    stock = kicad.footprint_dir() / 'Resistor_SMD.pretty' / 'R_0603_1608Metric.kicad_mod'
    lib = tmp_path / 'src' / 'mine.pretty'
    lib.mkdir(parents=True)
    (lib / 'R_Mine.kicad_mod').write_text(stock.read_text(encoding='utf-8').replace('R_0603_1608Metric', 'R_Mine', 1),
                                         encoding='utf-8')
    table = tmp_path / 'src' / 'fp-lib-table'
    table.write_text('(fp_lib_table\n\t(version 7)\n\t(lib (name "mine") (type "KiCad") (uri "${KIPRJMOD}/mine.pretty") '
                     '(options "") (descr ""))\n)\n', encoding='utf-8')
    d = Design('own')
    d.part('J1', 'Connector_Generic:Conn_01x02', 'IN', 'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical',
           {1: 'A', 2: 'B'})
    d.part('R1', 'Device:R', '1k', 'mine:R_Mine', {1: 'A', 2: 'B'}, LCSC='C21190')
    d.not_assembled('J1')
    sch = schematic.generate(d, tmp_path / 'out', files=[lib, table])
    assert (sch.parent / 'mine.pretty' / 'R_Mine.kicad_mod').is_file() and (sch.parent / 'fp-lib-table').is_file()
    out = worker.call(f'{Path(__file__).resolve().parent / "pcb_jobs.py"}:board_from_schematic', sch=str(sch),
                      pcb=str(sch.with_suffix('.kicad_pcb')))
    assert out['problems'] == [] and out['footprints']['R1'] == 'mine:R_Mine' and out['pads']['R1'] == ['1', '2']


# ------------------------------------------------------------------------------- the parity command

def test_the_parity_command_passes_on_the_built_example_and_its_mutation_test_bites(built, capsys):
    out, _ = built
    assert cli.main(['parity', str(out / 'usb_led.kicad_sch'), '--mutation']) == 0
    said = capsys.readouterr().out
    assert "17 declared nets, 17 in KiCad's netlist, 0 differ" in said
    assert 'mutation test: label' in said and 'caught' in said and 'NOT caught' not in said


def test_the_parity_command_fails_on_another_netlist_and_names_the_pins(board, built, tmp_path, capsys):
    """Mutation on the declared side: the committed netlist with R3 moved from BOOT0 to NRST."""
    out, _ = built
    nets = board.design().expected_nets()
    nets['BOOT0'].remove(['R3', '1'])
    nets['NRST'].append(['R3', '1'])
    (tmp_path / 'other.json').write_text(json.dumps(nets), encoding='utf-8')
    assert cli.main(['parity', str(out / 'usb_led.kicad_sch'), str(tmp_path / 'other.json')]) == 1
    said = capsys.readouterr().out
    assert '2 differ' in said and 'BOOT0  KiCad adds R3.1' in said and 'NRST   KiCad lacks R3.1' in said


def test_the_parity_command_reports_a_missing_file(built, tmp_path, capsys):
    out, _ = built
    assert cli.main(['parity', str(tmp_path / 'none.kicad_sch')]) == 2
    assert cli.main(['parity', str(out / 'usb_led.kicad_sch'), str(tmp_path / 'none.json')]) == 2
    assert 'does not exist' in capsys.readouterr().out


def test_the_mutation_test_reports_what_it_renamed(built):
    out, _ = built
    test = parity.mutation_test(out / 'usb_led.kicad_sch', out / 'expected_nets.json')
    assert test['caught'] and test['differences'] >= 1 and test['renamed_to'] == test['label'] + '_CORRUPTED'
    assert parity.check(out / 'usb_led.kicad_sch', out / 'expected_nets.json')['differences'] == 0    # the source is intact

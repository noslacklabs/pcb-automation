"""The example board through Copper, judged by KiCad: ERC, and the netlist against the declaration."""

from pathlib import Path

import pytest

from pcb_automation import copper, kicad, parity, schematic

pytestmark = pytest.mark.copper


@pytest.fixture(scope='module')
def built(tmp_path_factory):
    from conftest import load_example
    board = load_example('usb_led')
    report = schematic.build(board.design(), tmp_path_factory.mktemp('build'))
    return board, Path(report['project']), report


def test_erc_is_clean_and_the_netlist_is_the_declared_one(built):
    board, out, report = built
    assert report['erc'] == {'errors': 0, 'warnings': 0, 'by_type': {}}
    assert report['parity']['differences'] == 0 and report['parity']['expected_nets'] == 13
    assert report['ok']


def test_kicad_sees_every_part_with_its_footprint_and_fields(built):
    board, out, _ = built
    comps = kicad.components(out / 'usb_led.kicad_sch')
    declared = board.design().parts
    assert sorted(comps) == sorted(declared)
    for ref, part in declared.items():
        assert (comps[ref]['lib_id'], comps[ref]['value'], comps[ref]['footprint']) == (part.lib_id, part.value, part.footprint)
    assert comps['U2']['fields']['MPN'] == 'STM32F042F6P6'


def test_every_pin_is_on_a_declared_net_or_a_declared_no_connect(built):
    board, out, _ = built
    design = board.design()
    nets = kicad.netlist(out / 'usb_led.kicad_sch', unconnected=True)
    open_pins = sorted(pin for name, pins in nets.items() if name.startswith('unconnected-') for pin in pins)
    assert open_pins == sorted(design.no_connects())
    assert sum(len(pins) for pins in nets.values()) == sum(len(part.pins) for part in design.parts.values())


def test_the_build_refuses_to_delete_a_folder_it_did_not_write(built, tmp_path):
    board, _, _ = built
    (tmp_path / 'usb_led').mkdir()
    (tmp_path / 'usb_led' / 'notes.txt').write_text('mine', encoding='utf-8')
    with pytest.raises(FileExistsError):
        schematic.build(board.design(), tmp_path)
    assert (tmp_path / 'usb_led' / 'notes.txt').read_text(encoding='utf-8') == 'mine'


def test_a_wrong_connection_fails_parity(built, tmp_path):
    """Mutation: the LED drawn the wrong way round. ERC cannot see it; the declared netlist must no longer match."""
    board, _, _ = built
    wrong = board.design()
    wrong.parts['D1'].pins.update({'1': 'LED_A', '2': 'GND'})
    sch = copper.create_project(tmp_path, wrong.name)
    copper.apply(sch.parent, wrong.ops())
    assert kicad.erc(sch)['errors'] == 0
    result = parity.check(sch, board.design().expected_nets())
    assert result['differences'] == 2
    assert result['diffs'] == [{'net': 'GND', 'missing': [('D1', '1')], 'extra': [('D1', '2')], 'split': []},
                               {'net': 'LED_A', 'missing': [('D1', '2')], 'extra': [('D1', '1')], 'split': []}]


def test_a_missing_power_flag_fails_erc(built, tmp_path):
    """Mutation: without the PWR_FLAGs KiCad's ERC must report the undriven supply pins."""
    board, _, _ = built
    wrong = board.design()
    wrong.power_flags.clear()
    sch = copper.create_project(tmp_path, wrong.name)
    copper.apply(sch.parent, wrong.ops())
    erc = kicad.erc(sch)
    assert erc['errors'] > 0 and 'power_pin_not_driven' in erc['by_type']


def test_a_bad_batch_is_refused_and_writes_nothing(built, tmp_path):
    sch = copper.create_project(tmp_path, 'atomic')
    before = sch.read_bytes()
    with pytest.raises(copper.CopperError) as error:
        copper.apply(sch.parent, [{'op': 'place', 'lib_id': 'Device:R', 'ref': 'R9', 'value': '10k'},
                                  {'op': 'connect', 'pin': 'U9.1', 'net': 'X2'}])
    assert error.value.code == 'REF_NOT_FOUND'
    assert sch.read_bytes() == before

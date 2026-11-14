"""The example board's declaration. The first tests need only Python; the `kicad` ones read KiCad's libraries."""

import json

import pytest

from pcb_automation import kicad


def test_the_declaration_is_valid(usb_led):
    d = usb_led.design()
    assert len(d.parts) == 18 and len(d.nets()) == 17 and len(d.no_connects()) == 11
    assert all(part.footprint for part in d.parts.values())


def test_two_sheets_and_three_instances_of_the_led_block(usb_led):
    d = usb_led.design()
    assert [(s.name, sorted(p.ref for p in s.parts())) for s in d.sheets] == [
        ('Power', ['C1', 'C2', 'J1', 'R1', 'R2', 'U1']),
        ('MCU', ['C3', 'C4', 'C5', 'D1', 'D2', 'D3', 'J2', 'R3', 'R4', 'R5', 'R6', 'U2'])]
    assert d.blocks == {'LED1': ['R4', 'D1'], 'LED2': ['R5', 'D2'], 'LED3': ['R6', 'D3']}
    nets = d.expected_nets()
    for n, pin in ((1, '6'), (2, '7'), (3, '8')):
        assert nets[f'LED{n}'] == [[f'R{n + 3}', '1'], ['U2', pin]]
        assert nets[f'LED{n}_A'] == [[f'D{n}', '2'], [f'R{n + 3}', '2']]


def test_the_committed_expected_netlist_is_the_declared_one(usb_led):
    """expected_nets.json is generated (`board.py --expected`); a change of the netlist must show in git."""
    committed = json.loads((usb_led.HERE / 'expected_nets.json').read_text(encoding='utf-8'))
    assert committed == usb_led.design().expected_nets()


def test_usb_and_supply_nets(usb_led):
    nets = usb_led.design().expected_nets()
    assert nets['USB_DP'] == [['J1', 'A6'], ['J1', 'B6'], ['U2', '18']]
    assert nets['USB_DM'] == [['J1', 'A7'], ['J1', 'B7'], ['U2', '17']]
    assert ['U1', '5'] in nets['+3V3'] and ['U1', '1'] in nets['VBUS']


def test_the_usb_pair_crosses_the_sheets_as_global_labels(usb_led):
    power, mcu = (ops for _, ops in usb_led.design().sheet_ops())
    for ops in (power, mcu):
        kinds = {op['net']: op.get('kind') for op in ops if op['op'] == 'connect'}
        assert kinds['USB_DP'] == kinds['USB_DM'] == 'global'
        assert {op['net'] for op in ops if op['op'] == 'power'} >= {'GND', '+3V3'}
    assert {op['net']: op.get('kind') for op in power if op['op'] == 'connect'}['CC1'] is None


def test_every_assembled_part_has_an_lcsc_number(usb_led):
    d = usb_led.design()
    assert d.unassembled == ['J2']
    assert sorted(p.ref for p in d.parts.values() if not p.fields.get('LCSC')) == ['J2']
    assert {p.fields['LCSC'] for p in d.parts.values() if p.value == '1k'} == {'C21190'}


@pytest.mark.kicad
def test_every_declared_pin_has_a_pad_on_its_footprint(usb_led):
    for part in usb_led.design().parts.values():
        pads = kicad.footprint_pads(part.footprint)
        assert set(part.pins) == pads, f'{part.ref}: pins {sorted(set(part.pins) ^ pads)} differ from {part.footprint}'


@pytest.mark.kicad
def test_a_wrong_pad_name_is_caught(usb_led):
    """The check above is not vacuous: KiCad 10 names the USB-C shield pad SH, older libraries used S1."""
    pads = kicad.footprint_pads(usb_led.design().parts['J1'].footprint)
    assert 'SH' in pads and 'S1' not in pads
    with pytest.raises(kicad.KiCadError, match='not found'):
        kicad.footprint_pads('Connector_USB:No_Such_Footprint')

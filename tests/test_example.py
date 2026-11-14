"""The example board's declaration. The first tests need only Python; the `kicad` one reads KiCad's libraries."""

import json

import pytest

from pcb_automation import kicad


def test_the_declaration_is_valid(usb_led):
    d = usb_led.design()
    assert len(d.parts) == 14 and len(d.nets()) == 13
    assert all(part.footprint for part in d.parts.values())


def test_the_committed_expected_netlist_is_the_declared_one(usb_led):
    """expected_nets.json is generated (`board.py --expected`); a change of the netlist must show in git."""
    committed = json.loads((usb_led.HERE / 'expected_nets.json').read_text(encoding='utf-8'))
    assert committed == usb_led.design().expected_nets()


def test_usb_and_supply_nets(usb_led):
    nets = usb_led.design().expected_nets()
    assert nets['USB_DP'] == [['J1', 'A6'], ['J1', 'B6'], ['U2', '18']]
    assert nets['USB_DM'] == [['J1', 'A7'], ['J1', 'B7'], ['U2', '17']]
    assert ['U1', '5'] in nets['+3V3'] and ['U1', '1'] in nets['VBUS']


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

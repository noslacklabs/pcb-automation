"""Pin look-ups from symbol libraries (plain: a small library written here; kicad: KiCad's stock library)."""

import pytest

from pcb_automation import __main__ as cli
from pcb_automation import library

LIB = '''(kicad_symbol_lib
\t(version 20241209)
\t(symbol "REG"
\t\t(symbol "REG_1_1"
\t\t\t(pin power_in line (at 0 0 0) (length 2.54) (name "VIN" (effects (font (size 1.27 1.27)))) (number "1" (effects (font (size 1.27 1.27)))))
\t\t\t(pin power_out line (at 0 0 0) (length 2.54) (name "VOUT" (effects (font (size 1.27 1.27)))) (number "3" (effects (font (size 1.27 1.27)))))
\t\t\t(pin power_in line (at 0 0 0) (length 2.54) (name "GND" (effects (font (size 1.27 1.27)))) (number "2" (effects (font (size 1.27 1.27)))))
\t\t)
\t)
\t(symbol "REG-5V"
\t\t(extends "REG")
\t\t(property "Value" "REG-5V" (at 0 0 0))
\t)
)
'''


@pytest.fixture
def lib(tmp_path):
    path = tmp_path / 'Test.kicad_sym'
    path.write_text(LIB, encoding='utf-8')
    return path


def test_the_pins_of_a_symbol_are_read_in_number_order(lib):
    pins = library.symbol_pins('Test:REG', lib)
    assert [(p['number'], p['name'], p['type']) for p in pins] == [('1', 'VIN', 'power_in'), ('2', 'GND', 'power_in'),
                                                                  ('3', 'VOUT', 'power_out')]


def test_a_derived_symbol_has_its_parents_pins(lib):
    assert [p['name'] for p in library.symbol_pins('Test:REG-5V', lib)] == ['VIN', 'GND', 'VOUT']


def test_an_unknown_symbol_is_an_error(lib):
    with pytest.raises(library.LibraryError, match='no symbol NOPE'):
        library.symbol_pins('Test:NOPE', lib)


# Mutation: a footprint that lacks a pad for a pin.
def test_pins_without_pads_and_pads_without_pins_are_listed(lib):
    pins = library.symbol_pins('Test:REG', lib)
    assert library.compare(pins, {'1', '2', '3'}) == {'pins_without_pad': [], 'pads_without_pin': []}
    assert library.compare(pins, {'1', '2', '4'}) == {'pins_without_pad': ['3'], 'pads_without_pin': ['4']}


@pytest.mark.kicad
def test_kicads_own_symbol_and_footprint_agree_for_the_examples_regulator(capsys):
    assert cli.main(['part', 'Regulator_Linear:AP2112K-3.3', '--footprint', 'Package_TO_SOT_SMD:SOT-23-5']) == 0
    out = capsys.readouterr().out
    assert '5 pins' in out and 'VOUT' in out and 'every pin has a pad' in out
    assert cli.main(['part', 'Regulator_Linear:NOT_A_PART']) == 1


@pytest.mark.kicad
def test_a_footprint_with_fewer_pads_is_reported(capsys):
    cli.main(['part', 'Regulator_Linear:AP2112K-3.3', '--footprint', 'Package_TO_SOT_SMD:SOT-23'])
    assert 'pins without a pad: 4, 5' in capsys.readouterr().out


@pytest.mark.kicad
def test_a_footprint_without_a_3d_model_is_named(capsys):
    """The interference stage would fail on it after a whole build."""
    for footprint, missing in (('Package_TO_SOT_SMD:SOT-23-5', False), ('Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12', True)):
        cli.main(['part', 'Regulator_Linear:AP2112K-3.3', '--footprint', footprint])
        assert ('no 3D model in KiCad' in capsys.readouterr().out) is missing


@pytest.mark.copper
def test_the_parts_table_is_searched_offline(capsys):
    assert cli.main(['parts', '10k 0603']) == 0
    assert capsys.readouterr().out.startswith('C25804')
    assert cli.main(['parts', 'no such part xyz123']) == 1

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


FOOTPRINT = '''(footprint "T"
	(attr through_hole)
	(fp_rect (start -3.5 -4.5) (end 8 4.31) (layer "F.CrtYd"))
	(fp_line (start -99 0) (end 99 0) (layer "F.SilkS"))
	(pad "1" thru_hole rect (at 0 0) (size 2.5 2) (drill 1.3) (layers "*.Cu"))
	(pad "2" thru_hole circle (at 5 1.5 90) (size 2.5 2) (drill oval 1.3 1) (layers "*.Cu"))
	(pad "2" smd rect (at 9 0) (size 1 1) (layers "F.Cu"))
	(pad "" smd rect (at 1 1) (size 1 1) (layers "F.Paste"))
)'''


def test_pad_positions_are_given_with_y_up():
    """What hand-laid copper starts from. In the file Y runs down; in the board's frame it runs up."""
    g = library.geometry(FOOTPRINT)
    assert g['courtyard'] == [-3.5, -4.31, 8.0, 4.5]
    assert g['pads']['1'] == [{'x': 0.0, 'y': 0.0, 'w': 2.5, 'h': 2.0, 'hole': 1.3}]
    assert g['pads']['2'][0] == {'x': 5.0, 'y': -1.5, 'w': 2.0, 'h': 2.5, 'hole': 1.3} and len(g['pads']['2']) == 2
    assert set(g['pads']) == {'1', '2'}


@pytest.mark.kicad
def test_the_command_prints_where_each_pin_lands(capsys):
    cli.main(['part', 'Connector_Generic:Conn_01x02', '--footprint', 'Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical'])
    out = capsys.readouterr().out
    assert 'pad (0.00, -2.54) 1.7 x 1.7, hole 1' in out and 'courtyard (-1.77, -4.32) to (1.77, 1.77)' in out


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


@pytest.mark.copper
@pytest.mark.parametrize('spec, first, never', [
    ('C2040', 'C2040', None),                                    # by its number, as the schematic stage verifies it
    ('screw terminal 5.08', 'C474881', 'Resistor'),              # 5.08 was read as ohms, and 5.1 ohm resistors came back
    ('CR2032 holder', 'C70377', None),
    ('10k resistor 0603', 'C25804', None),
])
def test_a_search_finds_what_its_words_say(capsys, spec, first, never):
    assert cli.main(['parts', spec]) == 0
    out = capsys.readouterr().out
    assert out.startswith(first + ' ') and (never is None or never not in out)


@pytest.mark.copper
def test_a_number_the_table_does_not_hold_is_said_to_be_missing(capsys):
    assert cli.main(['parts', 'C999999999']) == 1
    assert "the bundled JLCPCB table has no part C999999999" in capsys.readouterr().out


def test_symbols_and_footprints_are_found_by_all_of_the_words(tmp_path):
    (tmp_path / 'Reg.kicad_sym').write_text("""(kicad_symbol_lib
\t(symbol "AB12-3.3"
\t\t(property "Footprint" "Package_TO_SOT_SMD:SOT-23-5"
\t\t)
\t\t(property "Description" "600mA low dropout regulator, 3.3V"
\t\t)
\t\t(property "ki_keywords" "linear ldo"
\t\t)
\t)
\t(symbol "AB12-5.0"
\t\t(property "Description" "600mA low dropout regulator, 5V"
\t\t)
\t)
)
""", encoding='utf-8')
    (tmp_path / 'Pkg.pretty').mkdir()
    (tmp_path / 'Pkg.pretty' / 'SOT-23-5.kicad_mod').write_text('(footprint "SOT-23-5"\n\t(descr "SOT, 5 Pin")\n\t(tags "TO_SOT"))', encoding='utf-8')

    def find(text):
        return library.find(text, symbols=tmp_path, footprints=tmp_path)
    assert find('ldo 3.3')['symbols'] == [{'id': 'Reg:AB12-3.3', 'description': '600mA low dropout regulator, 3.3V', 'footprint': 'Package_TO_SOT_SMD:SOT-23-5'}]
    assert [s['id'] for s in find('dropout')['symbols']] == ['Reg:AB12-3.3', 'Reg:AB12-5.0']
    assert find('5 pin')['footprints'] == [{'id': 'Pkg:SOT-23-5', 'description': 'SOT, 5 Pin TO_SOT'}]
    assert find('ldo 99')['symbols'] == find('ldo 99')['footprints'] == []
    with pytest.raises(library.LibraryError):
        find('  ')


@pytest.mark.kicad
def test_kicads_own_parts_are_found(capsys):
    assert cli.main(['find', 'usb_c', 'receptacle', '16p']) == 0
    assert 'Connector:USB_C_Receptacle_USB2.0_16P' in capsys.readouterr().out
    assert cli.main(['find', 'no-such-thing-xyz']) == 1

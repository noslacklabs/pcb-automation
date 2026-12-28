"""Ratings: what the table's descriptions state, and parts that match in value and size and are still wrong."""

from pathlib import Path

import pytest

from pcb_automation import copper, pipeline, ratings
from pcb_automation.intent import Design, IntentError

BOARDS = Path(__file__).resolve().parents[1] / 'boards'
TABLE = {
    'C1': {'kind': 'capacitor', 'description': '10uF 16V X5R ±10% 0805 Multilayer Ceramic Capacitors'},
    'C2': {'kind': 'electrolytic', 'description': '-40℃~+105℃ 2000hrs@105℃ 230mA@120Hz 25V 470uF 8mm ±20% SMD'},
    'C3': {'kind': 'electrolytic', 'description': '-40℃~+105℃ 100mA@100kHz 10uF 11mm 25V 2mm 3.3Ω@100kHz 5mm'},
    'C4': {'kind': 'resistor', 'description': '-55℃~+155℃ 100mW 10kΩ 75V Thick Film Resistor ±1% 0603'},
    'C5': {'kind': 'crystal', 'description': '-40℃~+85℃ 12MHz 20pF 80Ω Crystal Oscillator ±10ppm SMD3225-4P'},
    'C6': {'kind': 'ldo', 'description': '10uA 3.3V 320mV@(600mA) 5.5V 600mA Fixed'},
}


def test_ratings_are_read_from_the_tables_descriptions():
    assert ratings.stated(TABLE['C1']) == {'volts': 16.0}
    assert ratings.stated(TABLE['C2']) == {'volts': 25.0, 'ripple': 0.23}
    assert ratings.stated(TABLE['C3']) == {'volts': 25.0, 'ripple': 0.1, 'esr': 3.3}
    assert ratings.stated(TABLE['C4']) == {'watts': 0.1}                      # its 75 V belong to the size, its ohms are no ESR
    assert ratings.stated(TABLE['C5']) == {'esr': 80.0}
    assert ratings.stated(TABLE['C6']) == {} == ratings.stated(None)          # an output voltage is no rating


def board(volts=12, r='10k', c='C1'):
    d = Design('x')
    d.part('C1', 'Device:C', '10uF', 'f', {1: 'VIN', 2: 'GND'}, LCSC=c)
    d.part('R1', 'Device:R', r, 'f', {1: 'VIN', 2: 'GND'}, LCSC='C4')
    d.part('R2', 'Device:R', '10', 'f', {1: 'VIN', 2: 'OUT'}, LCSC='C4')      # OUT has no declared voltage: nothing to compare
    d.part('U1', 'x:y', 'z', 'f', {1: 'OUT', 2: 'GND'})
    d.volts(VIN=volts)
    return d


def test_parts_inside_their_ratings_pass():
    assert ratings.check(board(), TABLE.get) == {'ok': True, 'checked': 2, 'problems': [], 'unrated': []}


def test_a_capacitor_below_the_voltage_of_its_net_fails():
    """Mutation: the 16 V capacitor on a 24 V rail. Value, size and part number all agree."""
    result = ratings.check(board(volts=24), TABLE.get)
    assert not result['ok'] and result['problems'] == ['C1: 24 V between VIN and GND, the part is rated 16 V']


def test_a_resistor_that_gets_too_hot_fails():
    result = ratings.check(board(r='470'), TABLE.get)                         # 12 V across 470 ohm: 0.31 W in an 0603
    assert result['problems'] == ['R1: 0.306 W between VIN and GND, the part is rated 0.1 W']


def test_a_part_nobody_gives_a_rating_for_is_named_and_not_passed_in_silence():
    result = ratings.check(board(c='C999'), TABLE.get)
    assert result['ok'] and result['unrated'] == ['C1 (volts)'] and result['checked'] == 1
    assert ratings.check(board())['unrated'] == ['C1 (volts)', 'R1 (watts)']                       # without a table


def test_the_table_wins_over_a_rating_from_the_script():
    """The script's rating belongs to the part it was read for. When the number is changed, the table's one counts."""
    d = board(c='C999')
    d.need('C1', 'ripple', at_least=0.75, rated=2.3, source='a datasheet', why='the PWM')
    assert ratings.check(d, TABLE.get)['ok']
    d.parts['C1'].fields['LCSC'] = 'C2'
    assert ratings.check(d, TABLE.get)['problems'] == ['C1: needs ripple of 0.75 A or more (the PWM), the part is rated 0.23 A']


def test_a_need_has_to_make_sense():
    d = board()
    with pytest.raises(IntentError, match='unknown quantity'):
        d.need('C1', 'colour', at_least=1)
    with pytest.raises(IntentError, match='at_least or at_most'):
        d.need('C1', 'esr')
    with pytest.raises(IntentError, match='needs the source'):
        d.need('C1', 'esr', at_most=1, rated=0.5)
    with pytest.raises(IntentError, match='volts: VIN needs a number'):
        d.volts(VIN='12 V')
    d.need('C9', 'esr', at_most=1)
    with pytest.raises(IntentError, match='need names undeclared parts: C9'):
        d.validate()


def test_the_report_names_a_part_without_a_rating():
    s = {'schematic': {'ok': True, 'ratings': {'checked': 3, 'problems': [], 'unrated': ['C1 (volts)']}}}
    assert any('C1 (volts)' in line for line in pipeline._to_verify(s))
    assert '3 ratings checked' in pipeline._line('schematic', s['schematic'])


# ---------------------------------------------------------------------- what the datasheets showed on two boards
@pytest.mark.copper
@pytest.mark.parametrize('name, ref, was, word', [
    ('motor_driver', 'C1', 'C48935394', 'ripple of 0.75 A or more'),          # 230 mA, for 750 mA
    ('rp2040_board', 'Y1', 'C9002', 'esr of 50 ohm or less')])                # 80 ohm, for 50 ohm
def test_the_parts_the_boards_had_before_the_datasheets_were_read_do_not_pass(name, ref, was, word):
    """Mutation: the earlier part back in its place. Pins, values and sizes agreed, and every gate passed."""
    d = pipeline.Board(BOARDS / name / 'board.py').m.design()
    assert ratings.check(d, copper.lcsc)['problems'] == []
    d.parts[ref].fields['LCSC'] = was
    found = ratings.check(d, copper.lcsc)['problems']
    assert len(found) == 1 and found[0].startswith(ref) and word in found[0]

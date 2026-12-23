"""The fabs: their numbers against a board's, the custom rules, a fab file of the board's own. No KiCad, no Copper."""

import json

import pytest

from pcb_automation import fabs


@pytest.mark.parametrize('name', fabs.names())
@pytest.mark.parametrize('layers', [2, 4])
def test_what_a_board_gets_without_rules_is_within_the_fabs_limits(name, layers):
    fab = fabs.load(name, layers=layers)
    assert fabs.problems({'rules': fab['rules'], 'netclasses': {'Default': (0.2, 0.16, *fab['vias'][0]), 'Small': (0.2, 0.16, *fab['vias'][1])}},
                         fab) == []
    assert fab['rules']['min_via'] <= fab['vias'][-1][0] + 1e-9 and fab['rules']['min_drill'] <= fab['vias'][-1][1] + 1e-9
    assert fabs.extra_cost(fab, [(d, h, 1) for d, h in fab['vias']]) == []
    assert fab['source'] and fab['checked']                                # every number has a page and a date


def test_an_unknown_fab_names_the_known_ones():
    with pytest.raises(fabs.FabError, match='jlcpcb, oshpark, pcbway'):
        fabs.load('jlc')


def test_multilayer_boards_get_the_multilayer_numbers():
    two, four = fabs.load('oshpark'), fabs.load('oshpark', layers=4)
    assert two['limits']['min_track'] == 0.1524 and four['limits']['min_track'] == 0.127
    assert four['limits']['copper_edge'] == two['limits']['copper_edge'] == 0.381


def test_numbers_below_the_fabs_are_named():
    """Mutation: a rule and a net class the fab cannot make."""
    way = fabs.load('pcbway')
    assert fabs.problems({'rules': {'hole_to_hole': 0.25}}, way) == ['rules: hole to hole 0.25 mm, PCBWay makes 0.28 mm or more']
    found = fabs.problems({'netclasses': {'Default': (0.08, 0.15, 0.45, 0.2)}}, way)
    assert len(found) == 2 and 'track width 0.08 mm' in found[0] and '0.125 mm ring' in found[1]
    assert fabs.problems({'netclasses': {'Default': (0.2, 0.15, 0.45, 0.2)}}, fabs.load('jlcpcb')) == []


def test_a_board_keeps_its_stricter_rules_and_gets_the_fabs_others():
    s = fabs.setup({'layers': 2, 'rules': {'min_track': 0.2}}, fabs.load('jlcpcb'))
    assert s['rules']['min_track'] == 0.2 and s['rules']['min_via'] == 0.45 and s['layers'] == 2


def test_the_custom_rules_follow_the_boards_own():
    text = fabs.custom_rules(fabs.load('jlcpcb'), '(version 1)\n(rule "mine" (constraint clearance (min 1mm)))\n')
    assert text.count('(version 1)') == 1 and text.index('"mine"') < text.index('"JLCPCB: pad hole to pad hole"')
    assert text.count('(') == text.count(')') and '(layer inner)' not in text
    assert '(layer inner)' in fabs.custom_rules(fabs.load('jlcpcb', layers=4))


def test_vias_the_fab_charges_extra_for_are_named():
    jlc = fabs.load('jlcpcb')
    assert fabs.extra_cost(jlc, [(0.45, 0.2, 9), (0.6, 0.3, 4)]) == []       # 0.45 mm is not under 0.45 mm
    assert fabs.extra_cost(jlc, [(0.4, 0.2, 3)]) == [
        'JLCPCB charges extra for via holes under 0.3 mm in a via under 0.45 mm: 3 vias (0.4/0.2 mm)']


def test_a_board_may_bring_its_own_fab(tmp_path):
    def write(**keys):
        (tmp_path / 'mine.json').write_text(json.dumps(keys), encoding='utf-8')

    write(extends='pcbway', label='My fab', limits={'min_track': 0.2})
    fab = fabs.load('mine.json', tmp_path)
    assert (fab['name'], fab['profile'], fab['label']) == ('mine', 'pcbway', 'My fab')
    assert fab['limits']['min_track'] == 0.2 and fab['limits']['min_clearance'] == 0.1
    for keys, reason in (({}, 'extends'), ({'extends': 'nobody'}, 'extends'), ({'extends': 'pcbway', 'limit': {}}, 'unknown keys: limit')):
        write(**keys)
        with pytest.raises(fabs.FabError, match=reason):
            fabs.load('mine.json', tmp_path)
    with pytest.raises(fabs.FabError, match='no fab file'):
        fabs.load('other.json', tmp_path)

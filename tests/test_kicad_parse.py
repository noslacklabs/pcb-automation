"""Parsing of kicad-cli's reports. The samples are cut down from real KiCad 10.0.3 output."""

import xml.etree.ElementTree as ET

from pcb_automation import kicad

NETLIST = ET.fromstring('''<?xml version="1.0" encoding="UTF-8"?>
<export version="E">
  <components>
    <comp ref="U1">
      <value>AP2112K-3.3</value>
      <footprint>Package_TO_SOT_SMD:SOT-23-5</footprint>
      <fields>
        <field name="MPN">AP2112K-3.3TRG1</field>
        <field name="Footprint">Package_TO_SOT_SMD:SOT-23-5</field>
      </fields>
      <libsource lib="Regulator_Linear" part="AP2112K-3.3" description="LDO"/>
      <sheetpath names="/" tstamps="/"/>
    </comp>
    <comp ref="R3">
      <value>10k</value>
      <footprint>Resistor_SMD:R_0603_1608Metric</footprint>
      <libsource lib="Device" part="R" description="Resistor"/>
      <sheetpath names="/Power/" tstamps="/1234/"/>
    </comp>
  </components>
  <nets>
    <net code="1" name="+3V3" class="Default">
      <node ref="U1" pin="5" pinfunction="VOUT_5" pintype="power_out"/>
      <node ref="C2" pin="1" pintype="passive"/>
    </net>
    <net code="2" name="/BOOT0" class="Default">
      <node ref="R3" pin="1" pintype="passive"/>
      <node ref="U2" pin="1" pinfunction="PB8_1" pintype="bidirectional"/>
    </net>
    <net code="14" name="unconnected-(J1-SBU1-PadA8)" class="Default">
      <node ref="J1" pin="A8" pinfunction="SBU1_A8" pintype="bidirectional+no_connect"/>
    </net>
  </nets>
</export>''')

ERC = {'$schema': 'https://schemas.kicad.org/erc.v1.json', 'kicad_version': '10.0.3', 'sheets': [
    {'path': '/', 'violations': [
        {'description': 'Input Power pin not driven by any Output Power pins', 'severity': 'error', 'type': 'power_pin_not_driven'},
        {'description': 'Pin not connected', 'severity': 'error', 'type': 'pin_not_connected'},
        {'description': 'Pin not connected', 'severity': 'error', 'type': 'pin_not_connected'}]},
    {'path': '/Power/', 'violations': [
        {'description': 'Label not connected to anything', 'severity': 'warning', 'type': 'label_dangling'}]}]}


def test_nets_keep_full_names_and_sort_their_pins():
    assert kicad.parse_nets(NETLIST) == {'+3V3': [('C2', '1'), ('U1', '5')], '/BOOT0': [('R3', '1'), ('U2', '1')]}


def test_unconnected_nets_are_returned_only_on_request():
    assert 'unconnected-(J1-SBU1-PadA8)' not in kicad.parse_nets(NETLIST)
    assert kicad.parse_nets(NETLIST, unconnected=True)['unconnected-(J1-SBU1-PadA8)'] == [('J1', 'A8')]


def test_components():
    comps = kicad.parse_components(NETLIST)
    assert comps['U1'] == {'lib_id': 'Regulator_Linear:AP2112K-3.3', 'value': 'AP2112K-3.3',
                           'footprint': 'Package_TO_SOT_SMD:SOT-23-5', 'sheet': '/',
                           'fields': {'MPN': 'AP2112K-3.3TRG1', 'Footprint': 'Package_TO_SOT_SMD:SOT-23-5'}}
    assert comps['R3']['sheet'] == '/Power/' and comps['R3']['fields'] == {}


def test_erc_counts_all_sheets_by_severity_and_type():
    assert kicad.parse_erc(ERC) == {'errors': 3, 'warnings': 1, 'by_type': {
        'power_pin_not_driven': 1, 'pin_not_connected': 2, 'label_dangling': 1}}


def test_a_clean_erc_report():
    assert kicad.parse_erc({'sheets': [{'path': '/', 'violations': []}]}) == {'errors': 0, 'warnings': 0, 'by_type': {}}


def test_the_library_table_of_a_build_does_not_depend_on_the_users(tmp_path, monkeypatch):
    """KiCad 10 may give a new user a table of one row that refers to its own one: the board's libraries are found all the same."""
    row = '\t(lib (name "{0}") (type "KiCad") (uri "{1}/{0}") (options "") (descr ""))\n'
    share, user = tmp_path / 'share', tmp_path / 'user'
    for where, rows in ((share / 'template', [('Device', 'stock'), ('Diode', 'stock')]),
                        (user / '10.0', [('Device', 'mine'), ('Own', 'mine')])):
        where.mkdir(parents=True)
        for name in ('sym-lib-table', 'fp-lib-table'):
            (where / name).write_text('(lib_table\n\t(version 7)\n' + ''.join(row.format(*r) for r in rows) + ')\n', encoding='utf-8')
    monkeypatch.setenv('KICAD_CONFIG_HOME', str(user))
    monkeypatch.setattr(kicad.config, 'kicad_share', lambda: share)
    with kicad.only_libraries(['Device', 'Own'], ['Device'], folder=tmp_path / 'slim'):
        table = (kicad.config_dir() / 'sym-lib-table').read_text(encoding='utf-8')
        assert 'stock/Device' in table and 'mine/Own' in table and 'mine/Device' not in table and 'Diode' not in table
        assert table.count('(') == table.count(')')
    assert kicad.config_dir() == user / '10.0'

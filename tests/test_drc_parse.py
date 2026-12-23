"""Parsing of kicad-cli's board reports, and what a board takes from the netlist. No KiCad needed.

The samples are cut down from real KiCad 10.0.3 output.
"""

import xml.etree.ElementTree as ET

from pcb_automation import freerouting, kicad, route

CLEAN = {'violations': [{'type': 'silk_over_copper', 'severity': 'warning', 'items': []}], 'schematic_parity': [],
         'unconnected_items': []}
BROKEN = {
    'violations': [
        {'type': 'shorting_items', 'severity': 'error', 'description': 'Items shorting two nets',
         'items': [{'description': 'Track [USB_DP] on F.Cu, length 1.2000 mm', 'uuid': 'a'},
                   {'description': 'Pad 2 [GND] of R1 on F.Cu', 'uuid': 'b'}]},
        {'type': 'clearance', 'severity': 'error', 'items': [{'description': 'Via [GND] on F.Cu - B.Cu'}]},
        {'type': 'silk_over_copper', 'severity': 'warning', 'items': []},
    ],
    # KiCad rates a footprint that is missing from the board as a warning
    'schematic_parity': [{'type': 'missing_footprint', 'severity': 'warning', 'description': 'Missing footprint R3 (10k)',
                          'items': []}],
    'unconnected_items': [{'type': 'unconnected_items', 'severity': 'error',
                           'items': [{'description': 'Pad 1 [/MCU/NRST] of C5 on F.Cu', 'pos': {'x': 1, 'y': 2}},
                                     {'description': 'Pad 4 [/MCU/NRST] of U2 on F.Cu', 'pos': {'x': 3, 'y': 4}}]}],
}


def test_a_clean_report_passes_the_gate_whatever_its_warnings():
    assert kicad.parse_drc(CLEAN) == {'errors': 0, 'warnings': 1, 'unrouted': 0, 'parity': 0,
                                      'by_type': {'warning:silk_over_copper': 1}, 'ok': True}
    assert kicad.parse_drc({})['ok']
    assert kicad.describe_drc(CLEAN) == []


def test_errors_open_connections_and_parity_differences_each_fail_the_gate():
    r = kicad.parse_drc(BROKEN)
    assert (r['errors'], r['warnings'], r['unrouted'], r['parity'], r['ok']) == (2, 1, 1, 1, False)
    assert r['by_type'] == {'error:clearance': 1, 'error:shorting_items': 1, 'warning:missing_footprint': 1,
                            'warning:silk_over_copper': 1}
    for key in ('violations', 'schematic_parity', 'unconnected_items'):
        alone = {**CLEAN, key: BROKEN[key]}
        assert not kicad.parse_drc(alone)['ok'], key


def test_a_parity_difference_fails_the_gate_even_as_a_warning():
    """Mutation of the gate itself: counting only errors would let a board with a missing footprint pass."""
    r = kicad.parse_drc({**CLEAN, 'schematic_parity': BROKEN['schematic_parity']})
    assert r['errors'] == 0 and r['parity'] == 1 and not r['ok']


def test_the_report_is_described_line_by_line():
    assert kicad.describe_drc(BROKEN) == [
        'error shorting_items: Track [USB_DP] on F.Cu, length 1.2000 mm / Pad 2 [GND] of R1 on F.Cu',
        'error clearance: Via [GND] on F.Cu - B.Cu',
        'parity missing_footprint: Missing footprint R3 (10k)',
        'unrouted unconnected_items: Pad 1 [/MCU/NRST] of C5 on F.Cu / Pad 4 [/MCU/NRST] of U2 on F.Cu']
    edge = {'type': 'silk_edge_clearance', 'severity': 'warning', 'items': [{'description': 'Segment of J1 on F.Silkscreen'}]}
    assert kicad.describe_warnings({'violations': [edge, *BROKEN['violations'], edge, edge, edge, edge]}) == [
        'silk_edge_clearance (5): Segment of J1 on F.Silkscreen', 'silk_over_copper (1)']      # each item once, no errors
    many = {'violations': [BROKEN['violations'][1]] * 5}
    assert kicad.describe_drc(many, limit=2)[-1] == 'error: 3 more'


NETLIST = ET.fromstring('''<?xml version="1.0" encoding="UTF-8"?>
<export version="E">
  <components>
    <comp ref="U1">
      <value>AP2112K-3.3</value>
      <footprint>Package_TO_SOT_SMD:SOT-23-5</footprint>
      <fields>
        <field name="MPN">AP2112K-3.3TRG1</field>
        <field name="Footprint">Package_TO_SOT_SMD:SOT-23-5</field>
        <field name="Datasheet"/>
      </fields>
      <libsource lib="Regulator_Linear" part="AP2112K-3.3" description="LDO"/>
      <property name="MPN" value="AP2112K-3.3TRG1"/>
      <property name="Sheetname" value="Power"/>
      <property name="Sheetfile" value="power.kicad_sch"/>
      <sheetpath names="/Power/" tstamps="/bec20fdf/"/>
      <tstamps>d9861179</tstamps>
    </comp>
    <comp ref="H1">
      <value>M3</value>
      <footprint>MountingHole:MountingHole_3.2mm_M3</footprint>
      <libsource lib="Mechanical" part="MountingHole" description=""/>
      <property name="Sheetname" value="Socket"/>
      <property name="Sheetfile" value="socket.kicad_sch"/>
      <property name="exclude_from_bom"/>
      <property name="dnp"/>
      <sheetpath names="/Socket/" tstamps="/fcaeed43/"/>
      <tstamps>6c263fca</tstamps>
    </comp>
    <comp ref="#PWR01">
      <value>GND</value>
      <libsource lib="power" part="GND" description=""/>
      <sheetpath names="/Power/" tstamps="/bec20fdf/"/>
      <tstamps>00000001</tstamps>
    </comp>
  </components>
  <nets>
    <net code="1" name="+3V3" class="Default">
      <node ref="U1" pin="5" pintype="power_out"/>
    </net>
    <net code="2" name="/Power/EN" class="Default">
      <node ref="U1" pin="3" pintype="input"/>
    </net>
    <net code="3" name="GND" class="Default">
      <node ref="U1" pin="2" pintype="power_in"/>
      <node ref="#PWR01" pin="1" pintype="power_in"/>
    </net>
    <net code="4" name="unconnected-(U1-NC-Pad4)" class="Default">
      <node ref="U1" pin="4" pintype="no_connect"/>
    </net>
  </nets>
</export>''')


def test_a_board_part_carries_its_symbol_link_its_nets_and_its_attributes():
    parts = kicad.parse_board_parts(NETLIST)
    assert sorted(parts) == ['H1', 'U1']                                  # the power symbol has no footprint
    u1 = parts['U1']
    assert u1['path'] == '/bec20fdf/d9861179' and (u1['sheetname'], u1['sheetfile']) == ('Power', 'power.kicad_sch')
    assert u1['footprint'] == 'Package_TO_SOT_SMD:SOT-23-5' and u1['fields']['MPN'] == 'AP2112K-3.3TRG1'
    # every pad gets KiCad's full net name, the open pin's own "unconnected" net included: parity compares them all
    assert u1['pins'] == {'5': '+3V3', '3': '/Power/EN', '2': 'GND', '4': 'unconnected-(U1-NC-Pad4)'}
    assert (u1['exclude_from_bom'], u1['dnp']) == (False, False)
    assert (parts['H1']['exclude_from_bom'], parts['H1']['dnp'], parts['H1']['pins']) == (True, True, {})


def test_project_footprint_libraries_are_read_from_the_library_table(tmp_path):
    assert kicad.footprint_libraries(tmp_path) == {}
    (tmp_path / 'fp-lib-table').write_text(
        '(fp_lib_table\n\t(version 7)\n'
        '\t(lib (name "mine") (type "KiCad") (uri "${KIPRJMOD}/mine.pretty") (options "") (descr "project parts"))\n'
        '\t(lib (name "shared") (type "KiCad") (uri "/opt/lib/shared.pretty") (options "") (descr ""))\n)\n', encoding='utf-8')
    libs = kicad.footprint_libraries(tmp_path)
    assert libs['mine'] == tmp_path / 'mine.pretty' and str(libs['shared']).replace('\\', '/') == '/opt/lib/shared.pretty'


# ---------------------------------------------------------------------------------- route stage, without a router
def test_an_unknown_engine_is_refused_before_anything_runs(tmp_path):
    import pytest
    with pytest.raises(route.RouteError, match='unknown engine'):
        route.route(tmp_path / 'none.kicad_pcb', engine='magic')
    with pytest.raises(route.RouteError, match='unknown engine'):
        route.route(tmp_path / 'none.kicad_pcb', engine=['copper', 'magic'])


def test_freerouting_is_reported_missing_when_it_is_not_configured(tmp_path, monkeypatch):
    for name in ('FREEROUTING_JAR', 'FREEROUTING_JAVA'):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / 'local.toml').write_text('', encoding='utf-8')
    monkeypatch.setenv('PCBA_LOCAL', str(tmp_path / 'local.toml'))
    assert not freerouting.available()
    monkeypatch.setenv('FREEROUTING_JAR', str(tmp_path / 'missing.jar'))
    monkeypatch.setenv('FREEROUTING_JAVA', str(tmp_path / 'java'))
    assert not freerouting.available()                                    # set, but the files are not there
    (tmp_path / 'missing.jar').write_text('', encoding='utf-8')
    (tmp_path / 'java').write_text('', encoding='utf-8')
    assert freerouting.available()


def test_the_analytics_switch_is_set_and_other_settings_are_kept(tmp_path, monkeypatch):
    import json
    import tempfile
    monkeypatch.setattr(tempfile, 'gettempdir', lambda: str(tmp_path))
    (tmp_path / 'freerouting.json').write_text('{"disable_analytics": false, "max_passes": 7}', encoding='utf-8')
    freerouting.disable_analytics()
    assert json.loads((tmp_path / 'freerouting.json').read_text(encoding='utf-8')) == {'disable_analytics': True, 'max_passes': 7}
    (tmp_path / 'freerouting.json').write_text('not json', encoding='utf-8')
    freerouting.disable_analytics()
    assert json.loads((tmp_path / 'freerouting.json').read_text(encoding='utf-8')) == {'disable_analytics': True}


COMPLETE = """2026-11-01 00:00:26.794 [Thread-1] INFO  Starting auto-routing...
2026-11-01 00:30:17.195 [Thread-1] INFO  Auto-routing was completed in 29 minute(s) 50.40 seconds.
2026-11-01 00:30:17.305 [Thread-1] INFO  Starting route optimization on 1 thread...
2026-11-01 00:36:20.919 [Thread-1] INFO  Route optimization was completed in 6 minute(s) 3.61 seconds.
"""
# the same board, the router's window clicked after 25 minutes: Freerouting stops and saves what it has
CLICKED = """2026-11-16 02:01:24.390 [Thread-1] INFO  Starting auto-routing...
2026-11-16 02:26:46.352 [AWT-EventQueue-0] ERROR Cannot invoke "FloatPoint.rotate(double, FloatPoint)" because "p_point" is null
2026-11-16 02:26:50.818 [Thread-1] INFO  Auto-routing was completed in 25 minute(s) 26.43 seconds.
2026-11-16 02:26:50.922 [Thread-1] INFO  Starting route optimization on 1 thread...
2026-11-16 02:26:50.925 [Thread-1] INFO  Route optimization was completed in 0.00 seconds.
"""


def test_freeroutings_log_tells_a_finished_run_from_an_interrupted_one():
    """Mutation: an interrupted run ends with a session file and exit code 0, exactly like a finished one."""
    done = freerouting.read_log(COMPLETE)
    assert done == {'routing_seconds': 1790.4, 'optimiser_seconds': 363.6, 'gui_errors': 0, 'interrupted': False}
    stopped = freerouting.read_log(CLICKED)
    assert stopped == {'routing_seconds': 1526.4, 'optimiser_seconds': 0.0, 'gui_errors': 1, 'interrupted': True}
    # a tiny board routes in under a second and its optimiser may be as quick: not an interruption
    tiny = COMPLETE.replace('29 minute(s) 50.40', '0.61').replace('6 minute(s) 3.61', '0.20')
    assert freerouting.read_log(tiny)['interrupted'] is False
    assert freerouting.read_log('')['interrupted'] is False and freerouting.read_log('')['routing_seconds'] is None

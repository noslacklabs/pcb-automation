"""The fab pack's own checks, on plain data. The pack of the real example board is tested in test_example_board.py."""

import pytest

from pcb_automation import fab, fabs

BOM = '''"Value","Reference","Footprint","LCSC","MPN","Manufacturer","${QUANTITY}"
"1uF","C1,C2","Capacitor_SMD:C_0603_1608Metric","C15849","","","2"
"USB-C","J1","Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12","C165948","TYPE-C-31-M-12","HRO","1"
"1.0uH","L1","Inductor_SMD:L_1210","","","","1"
'''
POS = '''Ref,Val,Package,PosX,PosY,Rot,Side
"C1","1uF","C_0603_1608Metric",6.049999,15.362500,90.000000,top
"C2","1uF","C_0603_1608Metric",6.049999,19.137501,-90.000000,top
"J1","USB-C","USB_C_Receptacle_HRO_TYPE-C-31-M-12",19.000000,5.700000,0.000000,top
"L1","1.0uH","L_1210",10.0,10.0,180.000000,bottom
'''
# what fabs.formats gives for the two fabs that assemble, without asking Copper
JLC = {'part_field': 'LCSC', 'bom': fabs.load('jlcpcb')['bom'],
       'placement': {**fabs.load('jlcpcb')['placement'], 'layer_names': {'top': 'Top', 'bottom': 'Bottom'}}}
WAY = {'part_field': 'MPN', 'bom': [['Item #', '{item}'], ['Designator', '{refs}'], ['Mfg Part #', '{mpn}'], ['Type', '{mount}'],
                                    ['Notes', '{supplier_notes}']]}
LAYERS = ['F.Cu', 'B.Cu', 'Edge.Cuts']
WRITTEN = {'F.Cu': True, 'B.Cu': True, 'Edge.Cuts': True, 'PTH': True, 'NPTH': True}
BOX = [2.45, 2.45, 35.55, 43.55]


def pack(**changes):
    args = {'layers': LAYERS, 'gerbers': dict(WRITTEN), 'bom': fab.parse_bom(BOM), 'cpl': fab.parse_pos(POS), 'box': BOX,
            'step': 'board.step', 'consigned': ['L1']}
    args.update(changes)
    return fab.check(**args)


def test_kicads_bom_and_placement_file_are_read():
    bom, pos = fab.parse_bom(BOM), fab.parse_pos(POS)
    assert bom[0] == {'value': '1uF', 'refs': ['C1', 'C2'], 'footprint': 'Capacitor_SMD:C_0603_1608Metric',
                      'lcsc': 'C15849', 'mpn': '', 'manufacturer': '', 'notes': '', 'qty': 2}
    assert bom[2]['lcsc'] == '' and [p['ref'] for p in pos] == ['C1', 'C2', 'J1', 'L1']
    assert pos[2]['x'] == 19.0 and pos[2]['y'] == 5.7 and pos[3]['side'] == 'bottom'


def test_the_cpl_has_jlcpcbs_columns_and_rotations_from_0_to_360():
    lines = fab.cpl_table(fab.parse_pos(POS), JLC).splitlines()
    assert lines[0] == 'Designator,Mid X,Mid Y,Layer,Rotation'
    assert lines[2] == 'C2,6.0500mm,19.1375mm,Top,270' and lines[4] == 'L1,10.0000mm,10.0000mm,Bottom,180'


def test_a_complete_pack_passes():
    result = pack()
    assert result['ok'] and result['problems'] == [] and result['without_number'] == ['L1']


def test_the_references_without_a_model_are_read_from_kicads_step_export():
    out = 'Could not add 3D model for J1.\nFile not found: x.step\nCould not add 3D model for U7.\nSTEP file created.'
    assert fab.no_model(out) == ['J1', 'U7']


# Mutation: each broken pack fails, and says why.
def test_a_missing_or_empty_gerber_fails():
    result = pack(gerbers={**WRITTEN, 'B.Cu': False})
    assert not result['ok'] and 'B.Cu' in result['problems'][0]
    assert not pack(gerbers={**WRITTEN, 'PTH': False})['ok']


def test_a_part_in_the_bom_without_a_placement_fails():
    result = pack(cpl=fab.parse_pos(POS)[:-1])
    assert not result['ok'] and 'only in the BOM L1' in result['problems'][0]


def test_placements_outside_the_outline_fail_as_when_the_drill_origin_is_missing():
    on_the_page = [{**p, 'x': p['x'] + 100.0, 'y': p['y'] - 120.0} for p in fab.parse_pos(POS)]
    result = pack(cpl=on_the_page)
    assert not result['ok'] and result['outside_outline'] == ['C1', 'C2', 'J1', 'L1']


def test_a_board_that_is_off_as_a_whole_fails_against_the_constraints_outline():
    """Without a drill origin the outline and the parts move together, so they agree with each other."""
    parts = [{**p, 'x': p['x'] + 100.0, 'y': p['y'] - 120.0} for p in fab.parse_pos(POS)]
    box = [102.45, -117.55, 135.55, -76.45]
    assert pack(cpl=parts, box=box)['ok']                                    # all that the board alone can show
    result = pack(cpl=parts, box=box, outline=[2.5, 2.5, 35.5, 43.5])
    assert not result['ok'] and 'the constraints put it at' in result['problems'][0]
    assert result['outside_outline'] == ['C1', 'C2', 'J1', 'L1']
    assert pack(outline=[2.5, 2.5, 35.5, 43.5])['ok']                        # half the edge line's width is no difference


def test_an_outline_that_lost_its_cut_corner_fails():
    """Mutation: the box is the same, the shape is not. A point more on a straight edge is no difference."""
    want = [[2.5, 2.5], [35.5, 2.5], [35.5, 40.5], [32.5, 43.5], [2.5, 43.5]]
    box = [2.5, 2.5, 35.5, 43.5]
    assert pack(outline=box, wanted=want, corners=[*want, [2.5, 20.0]])['ok']
    result = pack(outline=box, wanted=want, corners=[[2.5, 2.5], [35.5, 2.5], [35.5, 43.5], [2.5, 43.5]])
    assert not result['ok'] and 'another shape' in result['problems'][0] and '(35.5, 43.5)' in result['problems'][0]


def test_a_bom_line_without_an_lcsc_number_fails_unless_the_part_is_consigned():
    result = pack(consigned=[])
    assert not result['ok'] and result['problems'] == ['BOM lines without a number (LCSC number): L1']


def test_the_bom_has_the_fabs_columns():
    bom = fab.parse_bom(BOM)
    assert fab.bom_table(bom, JLC).splitlines()[:2] == [
        '"Comment","Designator","Footprint","LCSC Part #","Quantity"', '"1uF","C1,C2","Capacitor_SMD:C_0603_1608Metric","C15849","2"']
    parts = {'C1': {'mount': 'SMD'}, 'C2': {'mount': 'SMD'}, 'J1': {'mount': 'THT'}, 'L1': {'mount': ''}}
    assert fab.bom_table(bom, WAY, parts, consigned=['L1']).splitlines()[1:] == [
        '"1","C1,C2","","Surface mount",""', '"2","J1","TYPE-C-31-M-12","Thru-hole",""', '"3","L1","","","supplied by the customer"']
    noted = [{**line, 'notes': 'do not wash'} for line in bom]
    assert fab.bom_table(noted, WAY, parts, consigned=['L1']).splitlines()[3].endswith('"supplied by the customer; do not wash"')
    with pytest.raises(fab.FabError, match='price'):
        fab.bom_table(bom, {**WAY, 'bom': [['Price', '{price}']]})


def test_a_part_without_the_fabs_number_carries_its_manufacturer_number_in_the_bom():
    """JLCPCB's BOM has no column for it, and a line with neither says only "20mR"."""
    bom = [{**line, 'mpn': 'WSK2512R0200FEA'} if line['refs'] == ['L1'] else line for line in fab.parse_bom(BOM)]
    lines = fab.bom_table(bom, JLC, consigned=['L1']).splitlines()
    assert lines[3].startswith('"1.0uH, WSK2512R0200FEA","L1"') and lines[2].startswith('"USB-C","J1"')
    named = [{**bom[2], 'value': '20mR WSK2512R0200FEA'}]
    assert fab.bom_table(named, JLC, consigned=['L1']).splitlines()[1].startswith('"20mR WSK2512R0200FEA","L1"')
    assert pack(bom=bom)['mpn_of'] == {'L1': 'WSK2512R0200FEA'}


def test_a_fab_that_orders_by_manufacturer_number_needs_that_number():
    """Mutation: a BOM that is complete for JLCPCB and not for PCBWay."""
    result = pack(field='MPN', label='MPN')
    assert not result['ok'] and result['problems'] == ['BOM lines without a number (MPN): C1, C2']


def test_through_hole_parts_may_be_in_the_bom_only_when_the_fab_wants_it_so():
    smd = [r for r in fab.parse_pos(POS) if r['ref'] != 'J1']
    assert not pack(cpl=smd)['ok'] and pack(cpl=smd, unlisted=['J1'])['ok']


def test_a_bare_board_needs_no_bom():
    assert pack(bom=None, consigned=[])['ok']


def test_no_step_fails():
    assert pack(step=None)['problems'] == ['no board STEP']

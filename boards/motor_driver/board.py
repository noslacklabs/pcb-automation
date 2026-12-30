"""Motor driver: 12 V in, one brushed DC motor of up to 3 A out, both directions, PWM, current reading.

    J1 (12 V) -> F1 5 A fuse -> Q1 reverse polarity -> VPROT (D1 clamp) -> Q2 soft start -> +12V (C1..C5)
    +12V -> U1 VNH5019A full bridge
    U1 OUTA -> R1 20 mOhm four-terminal shunt -> J2 M+,  U1 OUTB -> J2 M-
    U2 INA240A1 across R1: ISENSE = 1.65 V + 0.4 V/A (signed; +3 A = 2.85 V, -3 A = 0.45 V), 16 kHz filter

    J3: 1 +3V3 in, 2 GND, 3 ISENSE, 4 GND, 5 INA, 6 ENA, 7 PWM, 8 ENB, 9 INB, 10 GND

- The shunt is in the motor lead, not in the ground lead, so the reading has a sign and stays valid while the
  motor current freewheels between PWM pulses. The INA240 is made for that place (it rejects the PWM edges).
- ENA / ENB are the bridge's EN/DIAG pins: pulled up here, pulled low by the bridge on a fault, and by the
  controller to switch a half bridge off. INA, INB and PWM are pulled down: no controller, no motion.
- PWM from 1 to 20 kHz: below 1 kHz C1 and C2 stand less ripple than 3 A makes. The bridge itself only limits at tens of
  amperes: F1 is what protects 3 A copper.
- C1 and C2 carry the ripple of the PWM: half the motor current, 1.5 A r.m.s., at half duty. That takes low-ESR capacitors; a
  general-purpose electrolytic of this size is made for about a quarter of an ampere.
- Q2 fills C1 and C2 slowly: about 3 A for a few milliseconds, 15 to 40 ms after 12 V arrives. Without it a battery or a stiff
  supply plugged in live would push 100 A and more through Q1, which is made for 56 A. After switching off, wait until the
  12 V side is empty (some seconds) before plugging in again: until then Q2 is still on.
- Checked against the datasheets: docs/datasheets.md.

    python -m pcb_automation build boards/motor_driver/board.py
"""

from pathlib import Path

from pcb_automation.intent import Design

HERE = Path(__file__).resolve().parent
R0603, C0603 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric'
C0805, C1206 = 'Capacitor_SMD:C_0805_2012Metric', 'Capacitor_SMD:C_1206_3216Metric'
SOIC8 = 'Package_SO:SOIC-8_3.9x4.9mm_P1.27mm'
TERMINAL = 'TerminalBlock:TerminalBlock_MaiXu_MX126-5.0-02P_1x02_P5.00mm'      # the KF301's pins: 5 mm, 1.3 mm holes
LCSC = {'1k': 'C21190', '10k': 'C25804', '10nF': 'C57112', '100nF': 'C14663'}

HEADER = {1: '+3V3', 2: 'GND', 3: 'ISENSE', 4: 'GND', 5: 'INA', 6: 'ENA', 7: 'PWM', 8: 'ENB', 9: 'INB', 10: 'GND'}
LABEL = {1: '3V3', 2: 'GND', 3: 'ISEN', 4: 'GND', 5: 'INA', 6: 'ENA', 7: 'PWM', 8: 'ENB', 9: 'INB', 10: 'GND'}


def design():
    d = Design('motor_driver', title='12 V brushed DC motor driver, 3 A, with current sense')
    d.rail('GND', '+12V', '+3V3')

    def R(ref, value, a, b):
        d.part(ref, 'Device:R', value, R0603, {1: a, 2: b}, LCSC=LCSC[value])

    def C(ref, value, a, footprint=C0603, lcsc=None, b='GND', symbol='Device:C'):
        d.part(ref, symbol, value, footprint, {1: a, 2: b}, LCSC=lcsc or LCSC[value])

    # ------------------------------------------------------------------ 12 V input
    d.part('J1', 'Connector_Generic:Conn_01x02', 'KF301-5.0-2P', TERMINAL, {1: 'VIN', 2: 'GND'},
           MPN='KF301-5.0-2P', LCSC='C474881')
    d.part('F1', 'Device:Fuse', '5A fast 0451005.MRL', 'Fuse:Fuse_Littelfuse-NANO2-451_453', {1: 'VIN', 2: 'VIN_F'},
           MPN='0451005.MRL', Manufacturer='Littelfuse', LCSC='C48467')
    # Two P-FETs, source to source, on one gate. Q1 blocks a reversed supply; Q2 blocks until its gate is charged. The divider
    # holds the gates 6 V below the sources, and C9 makes that take its time: 5k and 10 uF. D1 sits between them, where the
    # leads would ring when 12 V is plugged in while Q2 is still off; a braking motor reaches it through Q2.
    d.part('Q1', 'Transistor_FET:IRF7404', 'AO4407A', SOIC8,
           {1: 'VPROT', 2: 'VPROT', 3: 'VPROT', 4: 'Q1_G', 5: 'VIN_F', 6: 'VIN_F', 7: 'VIN_F', 8: 'VIN_F'},
           MPN='AO4407A', LCSC='C2841482')
    d.part('Q2', 'Transistor_FET:IRF7404', 'AO4407A', SOIC8,
           {1: 'VPROT', 2: 'VPROT', 3: 'VPROT', 4: 'Q1_G', 5: '+12V', 6: '+12V', 7: '+12V', 8: '+12V'},
           MPN='AO4407A', LCSC='C2841482')
    R('R2', '10k', 'Q1_G', 'GND')
    R('R3', '10k', 'VPROT', 'Q1_G')
    C('C9', '10uF', 'VPROT', C0805, 'C15850', b='Q1_G')
    d.need('C9', 'volts', at_least=13, why='half of the 26 V at which D1 clamps')
    d.part('D1', 'Device:D_Zener', 'SMBJ16A', 'Diode_SMD:D_SMB', {1: 'VPROT', 2: 'GND'}, MPN='SMBJ16A', LCSC='C19077571')
    # ST asks for 500 uF per 10 A of load, so 150 uF or more here; what sets the type is the ripple current
    for ref in ('C1', 'C2'):
        d.part(ref, 'Device:C_Polarized', '220uF', 'Capacitor_SMD:CP_Elec_8x10.5', {1: '+12V', 2: 'GND'},
               MPN='EEHZA1E221P', Manufacturer='Panasonic', LCSC='C341198')
        d.need(ref, 'ripple', at_least=0.75, why='half of 1.5 A r.m.s., the PWM ripple at 3 A and half duty', rated=1.03,
               source='Panasonic EEH-ZA series, 13-Dec-19, characteristics list: 2.3 A at 100 kHz; x 0.45 from 1 kHz, x 0.85 at 20 kHz')
        d.need(ref, 'volts', at_least=20, why='D1 holds the rail near 20 V when the motor brakes', rated=25,
               source='Panasonic EEH-ZA series, 13-Dec-19, characteristics list')
    for ref in ('C3', 'C4'):
        C(ref, '10uF', '+12V', C1206, 'C13585')
    C('C5', '100nF', '+12V')

    # ------------------------------------------------------------------ the bridge
    # its own current-sense output (CS) is switched off by CS_DIS: the shunt does the measuring. CS must not be left open, though
    # (datasheet, table 1): 1k to ground
    # VBAT and CP serve an N-FET for reverse polarity; Q1 does that here, so VBAT sits on the supply and CP is open
    d.part('U1', 'Driver_Motor:VNH5019A-E', 'VNH5019ATR-E', 'Package_SO:ST_MultiPowerSO-30',
           {1: 'OUTA', 25: 'OUTA', 30: 'OUTA', 33: 'OUTA', 15: 'OUTB', 16: 'OUTB', 21: 'OUTB', 32: 'OUTB',
            3: '+12V', 12: '+12V', 13: '+12V', 23: '+12V', 31: '+12V',
            18: 'GND', 19: 'GND', 20: 'GND', 26: 'GND', 27: 'GND', 28: 'GND',
            4: 'U1_INA', 5: 'U1_ENA', 6: 'U1_CSDIS', 7: 'U1_PWM', 9: 'U1_ENB', 10: 'U1_INB', 8: 'U1_CS', 11: None,
            2: None, 14: None, 17: None, 22: None, 24: None, 29: None},
           MPN='VNH5019ATR-E', Manufacturer='STMicroelectronics', LCSC='C2653552')
    for ref, name in (('R4', 'INA'), ('R5', 'ENA'), ('R6', 'PWM'), ('R7', 'ENB'), ('R8', 'INB')):
        R(ref, '1k', name, f'U1_{name}')
    for ref, name in (('R9', 'INA'), ('R10', 'PWM'), ('R11', 'INB')):
        R(ref, '10k', f'U1_{name}', 'GND')
    for ref, name in (('R12', 'ENA'), ('R13', 'ENB'), ('R14', 'CSDIS')):
        R(ref, '10k', '+3V3', f'U1_{name}')
    R('R16', '1k', 'U1_CS', 'GND')

    # ------------------------------------------------------------------ motor and current sense
    d.part('R1', 'Device:R_Shunt', '20mR 1% WSK2512R0200FEA', 'Resistor_SMD:R_Shunt_Vishay_WSK2512_6332Metric_T1.19mm',
           {1: 'OUTA', 2: 'SENSE_P', 3: 'SENSE_N', 4: 'MOTOR'}, MPN='WSK2512R0200FEA', Manufacturer='Vishay Dale',
           LCSC='C1517429')
    d.need('R1', 'watts', at_least=0.36, why='twice the 0.18 W at 3 A', rated=1.0, source='Vishay 30108, 04-Apr-2022, 70 degrees')
    d.part('J2', 'Connector_Generic:Conn_01x02', 'KF301-5.0-2P', TERMINAL, {1: 'OUTB', 2: 'MOTOR'},
           MPN='KF301-5.0-2P', LCSC='C474881')
    # REF1 on the supply and REF2 on ground: zero current reads half the supply
    d.part('U2', 'Amplifier_Current:INA240A1PW', 'INA240A1PWR', 'Package_SO:TSSOP-8_4.4x3mm_P0.65mm',
           {1: 'GND', 2: 'SENSE_P', 3: 'SENSE_N', 4: 'GND', 5: '+3V3', 6: 'GND', 7: '+3V3', 8: 'U2_OUT'},
           MPN='INA240A1PWR', Manufacturer='Texas Instruments', LCSC='C93965')
    C('C6', '100nF', '+3V3')
    R('R15', '1k', 'U2_OUT', 'ISENSE')
    C('C8', '10nF', 'ISENSE')

    # ------------------------------------------------------------------ control header
    d.part('J3', 'Connector_Generic:Conn_01x10', 'Pin header 1x10 2.54mm', 'Connector_PinHeader_2.54mm:PinHeader_1x10_P2.54mm_Vertical',
           HEADER, MPN='2.54-1*10P', LCSC='C57369')
    C('C7', '10uF', '+3V3', C0805, 'C15850')

    d.power_flag('+12V', '+3V3', 'GND')
    # the numbers of C1, C2, F1, R1, U1 and U2 are from LCSC's pages (docs/datasheets.md): the offline table has none of them
    d.volts(VIN=16, VIN_F=16, VPROT=16, **{'+12V': 16, '+3V3': 3.6})     # 16 V: what D1 stands off
    return d.validate()


# ---------------------------------------------------------------------------------- board
FAB = 'jlcpcb'
POWER = ('VIN', 'VIN_F', 'VPROT', '+12V', 'OUTA', 'OUTB', 'MOTOR')
SETUP = {
    'layers': 2,
    'netclasses': {'Default': (0.25, 0.2, 0.6, 0.3), 'Supply': (0.4, 0.2, 0.6, 0.3), 'Power': (0.5, 0.2, 0.8, 0.4)},
    'class_nets': {'GND': 'Supply', '+3V3': 'Supply', **{n: 'Power' for n in POWER}},
    'title': {'title': '12 V brushed DC motor driver, 3 A', 'rev': '1', 'comments': ['Generated by boards/motor_driver/board.py']},
}
GROUND = {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 4.2, 'pads': 'solid_smd'}
FAB_REFS = ['Resistor_SMD:*', 'Capacitor_SMD:C_*', 'MountingHole:*']


PULL_UP = ('R12', 'R13', 'R14')


def layout(board):
    """Places what the box does not fix and lays the whole 3 A path by hand. Runs in KiCad's Python.

    Points are given from the board's front-left corner. The current path is laid twice: as locked wide tracks,
    which no router can cut, and as copper areas over them, which carry the heat and the rest of the current.
    """
    import pcbnew

    from pcb_automation import recipes

    x0, y0 = min(x for x, _ in board.poly), min(y for _, y in board.poly)

    def at(u, v):
        return x0 + u, y0 + v

    def put(ref, u, v, rot=0, anchor='center'):
        board.put(ref, *at(u, v), rot=rot, at=anchor)

    def lay(net, *pts, width, layer='F.Cu'):
        recipes.lay(board, net, [at(*p) for p in pts], layer=layer, width=width)

    def via(net, *pts):
        for p in pts:
            recipes.via(board, net, at(*p))

    def area(net, *pts, layer='F.Cu'):
        board.copper_zone(str(board.find_net(net).GetNetname()), [at(*p) for p in pts], layer=layer)

    # the power path, front to back: terminal, fuse, the two FETs, capacitors, bridge, shunt, terminal
    put('U1', 27.0, 27.5, 0, 'origin')
    put('F1', 15.6, 11.0, 0, 'origin')
    put('Q1', 25.0, 4.6, 270, 'origin')           # drains to the front, where the fuse's copper comes in; sources to Q2
    put('Q2', 25.0, 12.7, 90, 'origin')           # sources to Q1, drains towards the bridge
    put('D1', 18.4, 15.5, 180, 'origin')
    put('C1', 34.6, 11.0, 270, 'origin')          # + towards the bridge
    put('C2', 43.7, 11.0, 270, 'origin')
    put('C3', 39.8, 17.0, 0, 'origin')
    put('C4', 30.2, 17.0, 0, 'origin')
    put('C5', 15.2, 22.5, 180, 'origin')
    put('R1', 41.5, 37.0, 0, 'origin')
    put('U2', 41.5, 42.95, 90, 'origin')          # its inputs face the shunt

    # small parts, in two columns beside the bridge's logic pins: a pull-up or pull-down by each pin, and the series
    # resistors in the gaps between them, so that every signal runs straight from column to column
    for ref, v in (('R9', 33.2), ('R12', 31.4), ('R14', 29.6), ('R10', 27.8), ('R13', 26.0), ('R11', 24.2)):
        put(ref, 14.875, v, 0 if ref in PULL_UP else 180, 'origin')      # the bridge's side is its right pad
    for ref, v in (('R4', 32.3), ('R5', 30.5), ('R6', 28.7), ('R7', 26.9), ('R8', 25.1)):
        put(ref, 10.6, v, 0, 'origin')
    put('R16', 13.4, 20.2, 180, 'origin')         # CS sits between PWM and ENB: down through a via beside its pin
    put('C7', 10.6, 37.4, 0, 'origin')
    put('C8', 10.6, 34.3, 180, 'origin')          # ISENSE filter
    put('R15', 14.875, 35.2, 180, 'origin')
    put('R3', 28.95, 10.9, 270, 'origin')         # the FETs' gate: divider and capacitor in a column beside them
    put('C9', 28.95, 7.3, 90, 'origin')
    put('R2', 28.95, 3.7, 270, 'origin')
    board.place_near('C6', *board.pad_xy('U2', 5), gap=0.2)

    # ------------------------------------------------------------------ 3 A path: locked tracks
    lay('VIN', (11.5, 4.15), (11.5, 11.0), (13.145, 11.0), width=2.5)
    lay('VIN_F', (18.055, 11.0), (20.6, 8.0), (20.6, 2.2), (26.9, 2.2), width=2.0)
    lay('VPROT', (25.75, 7.0), (24.8, 10.2), width=2.0)
    lay('VPROT', (24.0, 10.2), (23.2, 12.0), (20.55, 15.4), width=1.4)
    lay('VPROT', (26.9, 6.35), (28.95, 6.35), width=0.5)
    lay('VPROT', (24.2, 12.2), (28.2, 12.2), (28.95, 11.725), width=0.4)
    lay('+12V', (25.0, 15.0), (24.7, 19.5), (24.0, 24.0), width=2.4)
    lay('+12V', (25.6, 14.9), (27.9, 14.05), (42.4, 14.05), (43.7, 14.7), width=1.6)
    lay('+12V', (28.725, 14.05), (28.725, 17.0), width=0.8)
    lay('+12V', (38.325, 14.05), (38.325, 17.0), width=0.8)
    lay('OUTA', (30.05, 31.665), (30.05, 37.6), (38.515, 37.6), width=2.4)
    lay('MOTOR', (44.485, 36.3), (47.6, 36.3), (49.85, 33.6), (49.85, 29.5), width=2.4)
    lay('OUTB', (30.05, 23.335), (30.05, 19.4), (45.6, 19.4), (45.6, 24.5), (49.85, 24.5), width=2.2)
    # the bridge's other pins of the same nets, to its slugs
    lay('+12V', (17.875, 32.5), (23.0, 32.0), width=0.6)
    lay('+12V', (17.875, 23.5), (23.0, 23.5), width=0.6)
    lay('+12V', (15.975, 22.5), (17.875, 22.5), (23.0, 23.0), width=0.6)
    lay('+12V', (24.0, 27.5), (36.125, 27.5), width=0.8)
    lay('OUTA', (17.875, 34.5), (30.05, 34.5), (36.125, 34.5), width=0.6)
    lay('OUTA', (30.05, 29.5), (36.125, 29.5), width=0.6)
    lay('OUTB', (30.05, 25.5), (36.125, 25.5), width=0.6)
    via('OUTB', (19.6, 20.5), (28.7, 19.2))       # pin 15 passes under the supply on the bottom layer
    lay('OUTB', (17.875, 20.5), (19.6, 20.5), width=0.6)
    lay('OUTB', (19.6, 20.5), (27.4, 20.5), (28.7, 19.2), width=0.6, layer='B.Cu')
    # the bridge's ground pins straight into the bottom pour
    for v in (30.5, 31.5, 32.5, 22.5, 23.5, 24.5):
        via('GND', (37.75, v), (38.85, v))
        lay('GND', (36.125, v), (38.85, v), width=0.6)
    # the other ground pads: a via beside each, never in it
    for pad, *vias in (((31.675, 17.0), (31.3, 15.5), (32.3, 15.5)), ((41.275, 17.0), (40.7, 15.5), (41.7, 15.5)),
                       ((14.425, 22.5), (13.2, 22.5)), ((16.25, 15.5), (14.2, 14.9), (14.2, 16.1)),
                       ((34.6, 7.3), (36.5, 6.6), (36.5, 8.0)), ((43.7, 7.3), (45.6, 6.6), (45.6, 8.0)),
                       ((28.95, 2.875), (30.2, 2.4)),
                       ((11.55, 37.4), (12.9, 37.4)), ((14.05, 33.2), (12.9, 33.2)), ((14.05, 27.8), (12.9, 27.8)),
                       ((14.05, 24.2), (12.9, 24.2))):
        for v in vias:
            via('GND', v)
            lay('GND', pad, v, width=0.4)
    via('GND', (24.0, 42.0), (31.0, 43.0))        # keeps the pour beside the amplifier's long tracks
    # the FETs' gate
    via('Q1_G', (23.1, 8.65), (27.95, 8.65))
    lay('Q1_G', (23.1, 7.075), (23.1, 8.65), width=0.25)
    lay('Q1_G', (23.1, 8.65), (27.95, 8.65), width=0.25, layer='B.Cu')
    lay('Q1_G', (27.95, 8.65), (28.95, 8.25), (30.05, 7.6), (30.05, 5.4), (28.95, 4.525), width=0.25)
    lay('Q1_G', (26.905, 10.225), (28.95, 10.075), (28.95, 8.25), width=0.25)
    # 3.3 V to the pull-ups: a bus on the bottom layer
    via('+3V3', (9.65, 35.8), *((12.9, v) for v in (31.4, 29.6, 26.0)))
    lay('+3V3', (9.65, 37.4), (9.65, 35.8), width=0.4)
    lay('+3V3', (9.65, 35.8), (12.1, 33.35), (12.1, 26.0), width=0.4, layer='B.Cu')
    for v in (31.4, 29.6, 26.0):
        lay('+3V3', (12.1, v), (12.9, v), width=0.4, layer='B.Cu')
        lay('+3V3', (12.9, v), (14.05, v), width=0.4)

    via('U1_CS', (16.65, 27.15), (15.3, 20.2))
    lay('U1_CS', (17.875, 27.5), (16.65, 27.15), width=0.25)
    lay('U1_CS', (16.65, 27.15), (16.65, 21.55), (15.3, 20.2), width=0.25, layer='B.Cu')
    lay('U1_CS', (15.3, 20.2), (14.225, 20.2), width=0.25)

    # ------------------------------------------------------------------ and copper areas over it
    area('VIN', (10.1, 2.7), (13.6, 2.7), (13.6, 8.6), (14.4, 9.2), (14.4, 12.9), (10.1, 12.9))
    area('VIN_F', (16.8, 12.9), (16.8, 7.2), (19.2, 7.2), (19.2, 1.0), (27.7, 1.0), (27.7, 3.4), (22.4, 3.4), (22.4, 8.6),
         (20.9, 8.9), (20.9, 12.2), (20.2, 12.9))
    area('VPROT', (19.1, 16.8), (19.1, 14.0), (19.9, 13.4), (21.3, 12.6), (21.3, 9.2), (23.7, 9.2), (23.7, 5.9), (29.6, 5.9),
         (29.6, 6.9), (27.6, 6.9), (27.6, 9.0), (26.3, 9.0), (26.3, 11.5), (29.8, 11.5), (29.8, 12.7), (26.5, 12.7), (26.5, 13.5),
         (22.15, 13.5), (22.15, 16.8))
    area('+12V', (21.2, 32.7), (21.2, 18.4), (22.5, 17.2), (22.5, 13.9), (28.0, 13.9), (28.0, 13.1), (45.2, 13.1), (45.2, 17.9),
         (26.8, 17.9), (26.8, 32.7))
    area('OUTA', (27.2, 28.4), (33.3, 28.4), (33.3, 34.0), (37.2, 34.0), (39.9, 36.3), (39.9, 39.2), (27.2, 39.2))
    area('OUTB', (27.2, 26.6), (27.2, 18.2), (51.8, 18.2), (51.8, 26.4), (42.6, 26.4), (42.6, 21.0), (33.3, 21.0), (33.3, 26.6))
    area('MOTOR', (43.1, 37.7), (43.1, 32.0), (47.2, 27.6), (52.6, 27.6), (52.6, 37.7))

    # the shunt's sense pair, and then nothing else may touch the nets laid in full
    recipes.kelvin_pair(board, 'R1', ('2', '3'), 'U2', ('2', '3'))
    board.hand_laid = [str(board.find_net(n).GetNetname())
                       for n in ('VIN', 'VIN_F', 'VPROT', 'Q1_G', 'OUTA', 'OUTB', 'MOTOR', 'SENSE_P', 'SENSE_N')]

    # ------------------------------------------------------------------ what goes where, on the silkscreen
    def text(words, u, v, size=1.0, left=False):
        t = pcbnew.PCB_TEXT(board.b)
        t.SetText(words)
        t.SetLayer(pcbnew.F_SilkS)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
        t.SetTextThickness(pcbnew.FromMM(0.15))
        t.SetHorizJustify(pcbnew.GR_TEXT_H_ALIGN_LEFT if left else pcbnew.GR_TEXT_H_ALIGN_CENTER)
        t.SetPosition(board.frame.P(*at(u, v)))
        board.b.Add(t)

    for n, words in LABEL.items():
        text(words, 5.6, board.pad_xy('J3', n)[1] - y0, left=True)
    text('12V IN', 7.9, 11.4)
    text('+', 9.4, 8.9)
    text('-', 20.3, 8.9)
    text('M+', 44.2, 29.5)
    text('M-', 44.2, 24.5)
    text('MOTOR 3A', 47.2, 19.4)
    for ref, u, v in (('J1', 6.9, 9.3), ('F1', 15.6, 11.0), ('D1', 13.0, 17.4), ('Q1', 21.4, 4.6), ('Q2', 21.4, 11.4),
                      ('C1', 34.6, 3.9), ('C2', 43.7, 3.9)):
        board.fp[ref].Reference().SetPosition(board.frame.P(*at(u, v)))


CONSTRAINTS = 'constraints.json'
CURRENTS = {'rise': 10, 'paths': [         # the motor's 3 A, there and back, and each bulk capacitor's share of the ripple
    ('VIN', 3.0, 'J1', 'F1'), ('VIN_F', 3.0, 'F1', 'Q1'), ('VPROT', 3.0, 'Q1', 'Q2'), ('+12V', 3.0, 'Q2', 'U1'), ('OUTA', 3.0, 'U1', 'R1'),
    ('MOTOR', 3.0, 'R1', 'J2'), ('OUTB', 3.0, 'U1', 'J2'), ('GND', 3.0, 'U1', 'J1'),
    ('+12V', 1.5, 'C1', 'U1'), ('+12V', 1.5, 'C2', 'U1'), ('GND', 1.5, 'C1', 'U1'), ('GND', 1.5, 'C2', 'U1')]}
ROUTE = {'engine': 'copper', 'ground': GROUND, 'gap_track': (0.25, 0.2)}
MODEL = 'enclosure.py:model'
OUTPUT = 'boards'

"""RP2040 board: USB-C, 3.3 V, 16 MB of QSPI flash, 12 MHz crystal, BOOTSEL and RESET, one LED, SWD, all GPIOs on headers.

    sheet "Power":    USB-C (5 V, USB full speed) -> ESD protection -> AP2112K-3.3 regulator
    sheet "MCU":      RP2040, W25Q128 flash, crystal, the two buttons
    sheet "Headers":  30 GPIOs, RUN, 5V, 3V3 and ground on two 1x20 headers; SWD; the LED on GPIO25

The circuit follows Raspberry Pi's minimal design ("Hardware design with RP2040"); differences are commented, and
docs/datasheets.md has the comparison. The header's 5V pin is the USB supply itself, like VBUS on a Pico: take 5 V from it, and feed
the board through it only while no USB cable is plugged in.
Four layers: signals and ground pour, ground plane, 3.3 V plane, signals and ground pour. The box (enclosure.py)
fixes the outline, the holes, the connectors, the buttons and the LED.

    python -m pcb_automation build boards/rp2040_board/board.py
"""

from pcb_automation.intent import Design

R0402, C0402 = 'Resistor_SMD:R_0402_1005Metric', 'Capacitor_SMD:C_0402_1005Metric'
R0603, C0603 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric'
HEADER = 'Connector_PinHeader_2.54mm:PinHeader_1x{:02d}_P2.54mm_Vertical'

# LCSC numbers from the JLCPCB table of this repository (`pcba parts`)
R_LCSC = {'5.1k': (R0402, 'C25905'), '10k': (R0402, 'C25744'), '1k': (R0402, 'C11702'),
          '27': (R0603, 'C25190')}
C_LCSC = {'100nF': (C0402, 'C1525'), '1uF': (C0402, 'C52923'), '15pF': (C0402, 'C1548'), '4.7uF': (C0603, 'C19666'),
          '10uF': (C0603, 'C19702')}


def R(scope, ref, value, a, b):
    fp, lcsc = R_LCSC[value]
    scope.part(ref, 'Device:R', value, fp, {1: a, 2: b}, LCSC=lcsc)


def C(scope, ref, value, a, b='GND'):
    fp, lcsc = C_LCSC[value]
    scope.part(ref, 'Device:C', value, fp, {1: a, 2: b}, LCSC=lcsc)


def G(*numbers):
    return [f'GPIO{n}' for n in numbers]


# the headers from the USB end to the back: the MCU's GPIOs in the order they leave the chip, so few tracks cross
LEFT = ['VBUS', 'GND', '+3V3', *G(29, 28, 27, 26), 'GND', *G(25, 24, 23, 22), 'GND', *G(21, 20, 19, 18, 17, 16), 'RUN']
RIGHT = [*G(0, 1), 'GND', *G(2, 3, 4, 5), 'GND', *G(6, 7, 8, 9), 'GND', *G(10, 11, 12, 13), 'GND', *G(14, 15)]


def design():
    d = Design('rp2040_board', title='RP2040 board with USB-C and 30 GPIOs')
    d.rail('GND', 'VBUS', '+3V3')

    # ------------------------------------------------------------------ power
    pw = d.sheet('Power', 'power.kicad_sch', 'USB-C input, ESD protection and 3.3 V regulator')
    pw.part('J1', 'Connector:USB_C_Receptacle_USB2.0_16P', 'USB-C', 'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12',
            {'A4': 'VBUS', 'A9': 'VBUS', 'B4': 'VBUS', 'B9': 'VBUS',
             'A1': 'GND', 'A12': 'GND', 'B1': 'GND', 'B12': 'GND', 'SH': 'GND', 'A5': 'CC1', 'B5': 'CC2',
             'A6': 'USB_DP', 'B6': 'USB_DP', 'A7': 'USB_DM', 'B7': 'USB_DM', 'A8': None, 'B8': None},
            MPN='TYPE-C-31-M-12', LCSC='C165948')
    R(pw, 'R1', '5.1k', 'CC1', 'GND')                 # a device that takes 5 V: 5.1k on each CC pin
    R(pw, 'R2', '5.1k', 'CC2', 'GND')
    pw.part('U4', 'Power_Protection:USBLC6-2SC6', 'USBLC6-2SC6', 'Package_TO_SOT_SMD:SOT-23-6',
            {1: 'USB_DM', 2: 'GND', 3: 'USB_DP', 4: 'USB_DP', 5: 'VBUS', 6: 'USB_DM'}, MPN='USBLC6-2SC6', LCSC='C2687116')
    pw.part('U3', 'Regulator_Linear:AP2112K-3.3', 'AP2112K-3.3', 'Package_TO_SOT_SMD:SOT-23-5',
            {1: 'VBUS', 2: 'GND', 3: 'VBUS', 4: None, 5: '+3V3'}, MPN='AP2112K-3.3TRG1',
            Manufacturer='Diodes Incorporated', LCSC='C51118')      # not the copy C23380830: that one ends at 5.5 V, where USB does
    C(pw, 'C1', '4.7uF', 'VBUS')                      # USB allows 10 uF at most on VBUS
    C(pw, 'C2', '10uF', '+3V3')

    # -------------------------------------------------------------------- MCU
    mc = d.sheet('MCU', 'mcu.kicad_sch', 'RP2040, flash, crystal and buttons')
    pins = {1: '+3V3', 10: '+3V3', 22: '+3V3', 33: '+3V3', 42: '+3V3', 49: '+3V3',       # IOVDD
            43: '+3V3', 44: '+3V3', 48: '+3V3',                                          # ADC_AVDD, VREG_VIN, USB_VDD
            45: '+1V1', 23: '+1V1', 50: '+1V1', 57: 'GND', 19: 'GND',                    # VREG_VOUT, DVDD; pad, TESTEN
            20: 'XIN', 21: 'XOUT', 24: 'SWCLK', 25: 'SWDIO', 26: 'RUN', 46: 'MCU_DM', 47: 'MCU_DP',
            51: 'QSPI_SD3', 52: 'QSPI_SCLK', 53: 'QSPI_SD0', 54: 'QSPI_SD2', 55: 'QSPI_SD1', 56: 'QSPI_SS'}
    gpio = [*range(2, 10), *range(11, 19), *range(27, 33), *range(34, 42)]                # GPIO0 ... GPIO29 by pin number
    pins.update({pin: f'GPIO{n}' for n, pin in enumerate(gpio)})
    mc.part('U1', 'MCU_RaspberryPi:RP2040', 'RP2040', 'Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm', pins,
            MPN='RP2040', LCSC='C2040')
    C(mc, 'C3', '1uF', '+3V3')                        # VREG_VIN (pin 44)
    C(mc, 'C4', '1uF', '+1V1')                        # VREG_VOUT (45)
    C(mc, 'C5', '100nF', '+3V3')                      # ADC_AVDD (43)
    C(mc, 'C6', '100nF', '+3V3')                      # USB_VDD and IOVDD (48, 49)
    C(mc, 'C7', '100nF', '+1V1')                      # DVDD (50)
    C(mc, 'C8', '100nF', '+1V1')                      # DVDD (23)
    for ref in ('C9', 'C10', 'C11', 'C12', 'C13'):    # IOVDD: pins 22, 1, 10, 33, 42
        C(mc, ref, '100nF', '+3V3')
    R(mc, 'R3', '27', 'USB_DM', 'MCU_DM')             # USB series resistors
    R(mc, 'R4', '27', 'USB_DP', 'MCU_DP')

    # flash: 16 MB, the most the RP2040 addresses, and a Basic part
    mc.part('U2', 'Memory_Flash:W25Q128JVS', 'W25Q128JVSIQ', 'Package_SO:SOIC-8_5.3x5.3mm_P1.27mm',
            {1: 'QSPI_SS', 2: 'QSPI_SD1', 3: 'QSPI_SD2', 4: 'GND', 5: 'QSPI_SD0', 6: 'QSPI_SCLK', 7: 'QSPI_SD3', 8: '+3V3'},
            MPN='W25Q128JVSIQ', LCSC='C97521')
    C(mc, 'C14', '100nF', '+3V3')
    R(mc, 'R6', '10k', 'QSPI_SS', '+3V3')             # keeps the flash off until the RP2040 drives the line
    R(mc, 'R7', '1k', 'QSPI_SS', 'USB_BOOT')          # BOOTSEL pulls the line low at reset

    # Crystal: the one Raspberry Pi tuned the RP2040's oscillator for, with its values: 10 pF load (15 pF / 2 and about 3 pF
    # of stray), 1k in series against overdriving. The oscillator is specified for 50 ohm of ESR at most.
    mc.part('Y1', 'Device:Crystal_GND24', '12MHz', 'Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm',
            {1: 'XIN', 2: 'GND', 3: 'XTAL_OUT', 4: 'GND'}, MPN='ABM8-272-T3',
            Manufacturer='Abracon', LCSC='C20625731')
    d.need('Y1', 'esr', at_most=50, why='Hardware design with RP2040, release 2, 2.3', rated=50,
           source='Abracon drawing 456603, revision B')
    R(mc, 'R5', '1k', 'XOUT', 'XTAL_OUT')
    C(mc, 'C15', '15pF', 'XIN')
    C(mc, 'C16', '15pF', 'XTAL_OUT')

    for ref, value, net in (('SW1', 'BOOTSEL', 'USB_BOOT'), ('SW2', 'RESET', 'RUN')):
        mc.part(ref, 'Switch:SW_Push', value, 'Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A', {1: net, 2: 'GND'},
                MPN='TS-1187A-B-A-B', LCSC='C318884')
    R(mc, 'R8', '10k', 'RUN', '+3V3')

    # ---------------------------------------------------------------- headers
    io = d.sheet('Headers', 'headers.kicad_sch', 'GPIO headers, SWD and the LED')
    for ref, value, nets in (('J2', 'GPIO left', LEFT), ('J3', 'GPIO right', RIGHT), ('J4', 'SWD', ['+3V3', 'SWDIO', 'SWCLK', 'GND'])):
        io.part(ref, f'Connector_Generic:Conn_01x{len(nets):02d}', value, HEADER.format(len(nets)), dict(enumerate(nets, start=1)))
    d.not_assembled('J2', 'J3', 'J4')                 # pin headers, soldered by hand
    R(io, 'R9', '1k', 'GPIO25', 'LED_A')              # about 1.3 mA
    io.part('D1', 'Device:LED', 'red', 'LED_SMD:LED_0603_1608Metric', {1: 'GND', 2: 'LED_A'}, MPN='KT-0603R', LCSC='C2286')

    d.power_flag('VBUS', 'GND')
    d.volts(VBUS=5.5, **{'+3V3': 3.4, '+1V1': 1.2})
    return d.validate()


# ---------------------------------------------------------------------------------- board
FAB = 'jlcpcb'
SIGNAL, POWER = (0.15, 0.15, 0.45, 0.2), (0.3, 0.15, 0.6, 0.3)       # track, clearance, via, hole
SETUP = {
    'layers': 4,
    'planes': ['In1.Cu', 'In2.Cu'],
    'layer_names': {'In1.Cu': 'In1.GND', 'In2.Cu': 'In2.3V3'},
    'netclasses': {'Default': SIGNAL, 'Power': POWER},
    'class_nets': {'GND': 'Power', 'VBUS': 'Power', '+3V3': 'Power', '+1V1': 'Power'},
    'title': {'title': 'RP2040 board with USB-C and 30 GPIOs', 'rev': '1',
              'comments': ['Generated from board.py', 'Positions in the enclosure frame (enclosure.py)']},
}
GROUND = {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 5.0, 'pads': 'solid_smd'}
FAB_REFS = ['Resistor_SMD:*', 'Capacitor_SMD:*', 'Crystal:*', 'Package_*']
CX, CY = 19.5, 32.4                   # the MCU's centre, on the board's centre line


def bend(pts, c=0.3):
    """A path with its right-angled corners cut at 45 degrees."""
    out = [pts[0]]
    for a, b, d in zip(pts, pts[1:], pts[2:]):
        for q in (a, d):
            length = ((q[0] - b[0]) ** 2 + (q[1] - b[1]) ** 2) ** 0.5
            f = min(c, length / 2) / length
            out.append((b[0] + (q[0] - b[0]) * f, b[1] + (q[1] - b[1]) * f))
    return out + [pts[-1]]


def layout(board):
    """Place what the box does not fix; lay the USB pair, the flash bus, the crystal, VBUS and 1.1 V; tie every
    supply and ground pad to its plane. The GPIOs, SWD, RUN and BOOTSEL are the router's. Runs in KiCad's Python."""
    from pcb_automation import recipes
    board.pour('GND', 'In1_Cu')
    board.pour('+3V3', 'In2_Cu')

    def at(x, y):
        """A point given from the MCU's centre."""
        return CX + x, CY + y

    def pad(ref, n):
        return board.pad_xy(ref, n)

    def lay(net, *pts, w=0.15, layer='F.Cu', c=0.15):
        recipes.lay(board, net, list(pts), layer=layer, width=w, clearance=c)

    def via(net, p, small=True):
        d, hole = (0.45, 0.2) if small else (0.6, 0.3)
        recipes.via(board, net, p, d=d, hole=hole)

    # ---- placement: the MCU turned so that USB and flash face the front, GPIO0-15 the right header, GPIO16-29 the left
    board.put('U1', *at(0, 0), rot=180, at='origin')
    board.put('U2', CX + 4.7, 21.4, rot=90, at='origin')
    board.put('U4', CX, 14.54, rot=90, at='origin')
    board.put('U3', 13.9, 14.2, rot=90, at='origin')
    board.put('Y1', *at(2.6, 8.6), rot=90, at='origin')
    for ref, x, y, rot in (
            ('C1', 11.3, 12.2, 90), ('C2', 13.2, 17.2, 180),                              # the regulator's
            ('R1', CX - 2.35, 12.9, 90), ('R2', CX + 2.35, 12.9, 90),                     # CC pull-downs
            ('R3', CX - 2.0, 22.2, 90), ('R4', CX - 0.4, 22.2, 90),                       # USB series resistors
            ('C14', CX + 1.2, 22.9, 270), ('R6', CX + 9.9, 21.8, 0), ('R7', CX + 9.9, 19.26, 0)):      # flash
        board.put(ref, x, y, rot, at='origin')
    for ref, x, y, rot in (                                                               # around the MCU, pad 1 to its pin
            ('C3', -3.04, -5.4, 270), ('C4', -2.0, -5.5, 270), ('C5', -4.1, -5.4, 270), ('C6', -0.4, -5.2, 270),
            ('C7', 0.4, -7.2, 270), ('C8', -0.45, 5.3, 90), ('C9', -0.85, 7.3, 90), ('C10', 5.3, -2.9, 0),
            ('C11', 5.6, 1.0, 0), ('C12', -5.6, 1.0, 180), ('C13', -5.3, -2.9, 180),
            ('R5', 0.25, 7.3, 90), ('C15', 5.4, 7.5, 0), ('C16', -0.2, 9.7, 180)):
        board.put(ref, *at(x, y), rot, at='origin')
    board.put('R9', CX + 2.3, 57.0, 180, at='origin')                                      # beside the LED's anode
    board.put('R8', 14.9, 56.3, at='origin')                                              # above the RESET button

    # ---- USB: from the receptacle through the ESD protection and the series resistors to pins 46 and 47
    x = recipes.usb_c_crossover(board, 'J1')
    dp, dm = x['dp_net'], x['dm_net']
    start = x['dp_ends'][1]
    lay(dp, start, (start[0], 12.0), (pad('U4', 3)[0], 12.4), pad('U4', 3), w=0.2)
    lay(dp, pad('U4', 3), pad('U4', 4), w=0.2)
    lay(dp, pad('U4', 4), (CX + 0.95, 16.9), (CX - 0.4, 18.25), pad('R4', 1), w=0.2)
    up = (CX - 0.6, 12.0)
    lay(dm, x['dm_via'], (CX, 11.4), up, w=0.2, layer='B.Cu')
    via(dm, up, small=False)
    lay(dm, up, (pad('U4', 1)[0], 12.5), pad('U4', 1), w=0.2)
    lay(dm, pad('U4', 1), pad('U4', 6), w=0.2)
    lay(dm, pad('U4', 6), (CX - 0.95, 17.3), (CX - 2.0, 18.35), pad('R3', 1), w=0.2)
    for net, r, pin in (('MCU_DM', 'R3', 46), ('MCU_DP', 'R4', 47)):
        a, b = pad(r, 2), pad('U1', pin)
        lay(net, a, (a[0], 23.9), (b[0], 23.9 + abs(a[0] - b[0])), b, w=0.2)

    # ---- VBUS: both sides of the receptacle, the protection, the regulator and the header's 5V pin
    y = 11.0
    left, right = pad('J1', 'A4'), pad('J1', 'A9')
    lay('VBUS', left, (left[0], y), (pad('C1', 1)[0], y), (6.2, y), pad('J2', 1), w=0.6)
    for n in (1, 3):
        lay('VBUS', pad('U3', n), (pad('U3', n)[0], y), w=0.5)
    a, b = (CX + 3.6, 11.9), (CX - 3.6, y)
    lay('VBUS', right, (right[0], 10.75), a, w=0.5)
    via('VBUS', a, small=False)
    via('VBUS', b, small=False)
    esd = (CX, 16.7)
    lay('VBUS', a, (a[0], 15.9), (a[0] - 0.8, 16.7), esd, (b[0] + 0.8, 16.7), (b[0], 15.9), b, w=0.5, layer='B.Cu')
    lay('VBUS', pad('U4', 5), esd, w=0.3)
    via('VBUS', esd, small=False)

    # ---- CC pins to their pull-downs
    lay('CC1', pad('J1', 'A5'), (CX - 1.25, 11.0), pad('R1', 1))
    lay('CC2', pad('J1', 'B5'), (CX + 1.75, 11.5), pad('R2', 1))

    # ---- 3.3 V from the regulator to the plane
    a, b = pad('U3', 5), pad('C2', 1)
    lay('+3V3', a, (a[0], 15.9), (a[0] + 0.75, 16.6), b, w=0.6)
    lay('+3V3', b, (15.6, b[1]), w=0.8)
    lay('+3V3', (15.25, b[1]), (15.25, b[1] + 0.65), w=0.6)
    for v in ((14.9, b[1]), (15.6, b[1]), (15.25, b[1] + 0.65)):
        via('+3V3', v, small=False)

    # ---- 1.1 V: from pin 45 under the chip, between its pins and its pad, to pins 50 and 23
    ring = 1.95
    p45, p50, p23 = pad('U1', 45), pad('U1', 50), pad('U1', 23)
    lay('+1V1', p45, (p45[0], CY - ring), (p50[0], CY - ring), p50, w=0.2)
    lay('+1V1', (p45[0], CY - ring), at(-ring, -1.8), at(-ring, ring), (p23[0], CY + ring), p23, w=0.2)
    lay('+1V1', p45, (p45[0], CY - 4.5), pad('C4', 1), w=0.2)
    lay('+1V1', p50, (p50[0], CY - 5.9), pad('C7', 1), w=0.2)
    lay('+1V1', p23, (p23[0], CY + 4.3), pad('C8', 1), w=0.2)

    # ---- flash: all on the top layer, over the ground plane, each line around the one before
    def u(n):
        return pad('U1', n)

    def f(n):
        return pad('U2', n)

    for net, pin, down, to in (('QSPI_SD0', 53, 5.35, 5), ('QSPI_SCLK', 52, 5.7, 6), ('QSPI_SD3', 51, 6.05, 7)):
        lay(net, *bend([u(pin), (u(pin)[0], CY - down), (f(to)[0], CY - down), f(to)]))
    for net, pin, down, side, below, to in (('QSPI_SD2', 54, 5.0, 7.4, 16.6, 3), ('QSPI_SD1', 55, 4.65, 7.75, 16.25, 2),
                                            ('QSPI_SS', 56, 4.3, 8.1, 15.9, 1)):
        lay(net, *bend([u(pin), (u(pin)[0], CY - down), (CX + side, CY - down), (CX + side, below), (f(to)[0], below), f(to)]))
    for ref in ('R6', 'R7'):
        lay('QSPI_SS', (CX + 8.1, pad(ref, 1)[1]), pad(ref, 1))

    # ---- crystal
    lay('XOUT', u(21), at(0.2, 6.0), pad('R5', 1))
    lay('XIN', *bend([u(20), at(0.6, 5.6), (pad('Y1', 1)[0], CY + 5.6), pad('Y1', 1)]))
    lay('XIN', pad('Y1', 1), pad('C15', 1), w=0.2)
    lay('XTAL_OUT', pad('R5', 2), pad('C16', 1), pad('Y1', 3), w=0.2)
    lay('GND', pad('Y1', 2), at(2.6, 8.6), pad('Y1', 4), w=0.2)
    via('GND', at(2.6, 8.6))

    # ---- supply pins of the MCU: a via to the plane under the chip, and the capacitor outside
    for pins, v in (((1,), (2.45, -2.45)), ((10,), (2.55, 1.0)), ((33,), (-2.55, 1.0)), ((42, 43, 44), (-2.45, -2.45)),
                    ((48, 49), (-0.4, -2.5)), ((22,), (0.0, 2.45))):
        via('+3V3', at(*v))
        for n in pins:
            px, py = u(n)[0] - CX, u(n)[1] - CY
            inner = (px, 2.85 * (1 if py > 0 else -1)) if abs(py) > abs(px) else (2.85 * (1 if px > 0 else -1), py)
            lay('+3V3', u(n), at(*inner), at(*v), w=0.2)
    lay('+3V3', u(1), at(4.3, -2.6), pad('C10', 1), w=0.2)
    lay('+3V3', u(10), pad('C11', 1), w=0.2)
    lay('+3V3', u(33), pad('C12', 1), w=0.2)
    lay('+3V3', u(42), at(-4.3, -2.6), pad('C13', 1), w=0.2)
    lay('+3V3', u(44), at(-2.2, -4.15), at(-2.6, -4.15), pad('C3', 1), w=0.2)
    lay('+3V3', u(43), at(-2.6, -4.15), w=0.2)
    lay('+3V3', pad('C3', 1), pad('C5', 1), w=0.2)
    lay('+3V3', u(48), at(-0.6, -4.2), pad('C6', 1), w=0.2)
    lay('+3V3', u(49), at(-0.2, -4.2), pad('C6', 1), w=0.2)
    lay('+3V3', pad('C14', 1), f(8), w=0.3)

    # ---- ground: the MCU's pad (vias between the paste openings), TESTEN, the receptacle's shell, the protection
    for p in ((0, 0), (1.2, 0), (-1.2, 0), (0, 1.2), (0, -1.2)):
        via('GND', at(*p), small=False)
    lay('GND', u(19), at(1.0, 1.4), w=0.2)
    for a, s in (('A1', -1), ('A12', 1)):
        lay('GND', (pad('J1', a)[0], 9.3), (CX + s * 4.32, 9.3), w=0.4)
    via('GND', (CX + 0.15, 12.15))
    lay('GND', (CX + 0.15, 12.15), pad('U4', 2), w=0.2)
    via('GND', (pad('U3', 2)[0], 11.95))
    lay('GND', (pad('U3', 2)[0], 11.95), pad('U3', 2), w=0.3)

    # ---- every other supply and ground pad: a via beside it, clear of everything laid above
    done = {('U1', None), ('J1', None), ('Y1', None), ('U4', None), ('U3', None), ('C2', '1'), ('C6', '1')}
    planes = {ref_pad: net for ref_pad, net in _plane_pads(board) if (ref_pad[0], None) not in done and ref_pad not in done}
    for (ref, n), net in planes.items():
        _to_plane(board, ref, n, net)
    _labels(board)
    board.hand_laid = [dp, dm, 'MCU_DP', 'MCU_DM', 'VBUS', 'CC1', 'CC2', '+1V1', 'XIN', 'XOUT', 'XTAL_OUT',
                       'QSPI_SD0', 'QSPI_SD1', 'QSPI_SD2', 'QSPI_SD3', 'QSPI_SCLK', 'QSPI_SS']


def _labels(board):
    """What each header pin and button is, on the silkscreen (JLCPCB prints 1.0 mm text with 0.15 mm lines)."""
    import pcbnew

    def text(words, x, y, align='CENTER', angle=0):
        t = pcbnew.PCB_TEXT(board.b)
        t.SetText(words)
        t.SetLayer(pcbnew.F_SilkS)
        t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(1.0), pcbnew.FromMM(1.0)))
        t.SetTextThickness(pcbnew.FromMM(0.15))
        t.SetHorizJustify(getattr(pcbnew, f'GR_TEXT_H_ALIGN_{align}'))
        t.SetTextAngleDegrees(angle)
        t.SetPosition(board.frame.P(x, y))
        board.b.Add(t)

    names = {'VBUS': '5V', '+3V3': '3V3', 'SWDIO': 'DIO', 'SWCLK': 'CLK'}
    for ref, nets, dx, align in (('J2', LEFT, 2.05, 'LEFT'), ('J3', RIGHT, -2.05, 'RIGHT')):
        for n, net in enumerate(nets, start=1):
            x, y = board.pad_xy(ref, n)
            text(names.get(net, net.replace('GPIO', 'GP')), x + dx, y, align)
    for n, net in enumerate(('+3V3', 'SWDIO', 'SWCLK', 'GND'), start=1):
        x, y = board.pad_xy('J4', n)
        text(names.get(net, net), x, y - 2.1, 'RIGHT', 90)
    for ref, words in (('SW1', 'BOOTSEL'), ('SW2', 'RESET')):
        x0, y0, x1, _ = board.occ[ref]
        text(words, (x0 + x1) / 2, y0 - 0.8)
    text('rp2040_board r1', CX, 45.0)


def _plane_pads(board):
    """((ref, pad), net) of every SMD pad on a net that has a plane."""
    import pcbnew
    for ref, fp in sorted(board.fp.items()):
        for p in fp.Pads():
            if p.GetAttribute() == pcbnew.PAD_ATTRIB_SMD and p.GetNumber() and p.GetNetname() in ('GND', '+3V3'):
                yield (ref, p.GetNumber()), str(p.GetNetname())


def _to_plane(board, ref, n, net):
    """A locked via beside each pad `n` of `ref`, at the nearest free place. recipes.gnd_fanout does not look at tracks
    that are already there, so with hand-laid copper on the board this checks every candidate against all copper."""
    import math

    import pcbnew
    from pcb_automation import geometry
    from pcb_automation.board import add_track, add_via, copper_items, xy_mm
    code = board.find_net(net).GetNetCode()
    layers = [i for i in board.b.GetEnabledLayers().CuStack()]
    holes = [xy_mm(t.GetPosition()) for t in board.b.GetTracks() if t.Type() == pcbnew.PCB_VIA_T]
    items = {i: copper_items(board.b, i) for i in layers}
    smd = [o for o in items[pcbnew.F_Cu] if o[1] == 'box']
    x0, y0, x1, y1 = min(p[0] for p in board.poly), min(p[1] for p in board.poly), max(p[0] for p in board.poly), max(p[1] for p in board.poly)
    for p in [q for q in board.fp[ref].Pads() if q.GetNumber() == n]:
        px, py = board.frame.xy(p.GetPosition())
        cx, cy = board.frame.xy(board.fp[ref].GetPosition())
        out = math.atan2(py - cy, px - cx)
        size = max(pcbnew.ToMM(p.GetSize().x), pcbnew.ToMM(p.GetSize().y)) / 2
        found = None
        for d, h in ((0.6, 0.3), (0.45, 0.2)):
            for step in range(0, 9):
                for turn in (0, 45, -45, 90, -90, 135, -135, 180):
                    a = out + math.radians(turn)
                    r = size + d / 2 + 0.1 + 0.15 * step
                    v = (px + math.cos(a) * r, py + math.sin(a) * r)
                    if not (x0 + 0.7 < v[0] < x1 - 0.7 and y0 + 0.7 < v[1] < y1 - 0.7):
                        continue
                    q, s = board.frame.page(*v), board.frame.page(px, py)
                    if any(geometry.dist(q, o) < 0.75 for o in holes):
                        continue
                    if any(geometry.dist_to_box(*q, o[2]) < d / 2 + 0.05 for o in smd):          # no via in a pad, own net included
                        continue
                    if all(geometry.clear_of(items[i], code, q, q, d / 2, 0.16) for i in layers) \
                            and geometry.clear_of(items[pcbnew.F_Cu], code, s, q, 0.15, 0.16):
                        found = (q, s, d, h)
                        break
                if found:
                    break
            if found:
                break
        if not found:
            board.problems.append(f'{ref}.{n}: no room for a via to the {net} plane')
            continue
        q, s, d, h = found
        add_via(board.b, board.find_net(net), q, d, h, locked=True)
        add_track(board.b, board.find_net(net), s, q, pcbnew.F_Cu, 0.3, locked=True)
        holes.append(q)
        for i in layers:
            items[i].append((code, 'pt', q, d / 2))
        items[pcbnew.F_Cu].append((code, 'seg', (s, q), 0.15))


# ---------------------------------------------------------------------------------- what the pipeline reads
CONSTRAINTS = 'constraints.json'      # written by enclosure.py
CURRENTS = {'rise': 10, 'paths': [('VBUS', 1.0, 'J1', 'U3'), ('VBUS', 1.0, 'J1', 'J2'), ('GND', 1.0, 'J1', 'J2'),
                                  ('+3V3', 0.6, 'U3', 'J2')]}
ROUTE = {'engine': 'copper', 'ground': GROUND, 'gap_track': (0.15, 0.15)}
MODEL = 'enclosure.py:model'
OUTPUT = 'boards'                     # <scratch>/boards/rp2040_board

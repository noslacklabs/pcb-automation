"""Battery-powered temperature and humidity node: SHT40, STM32L011, one LED and an SWD header; a CR2032 on the back.

    python -m pcb_automation build boards/sensor_node/board.py

Two layers, 44 x 30 mm, two diagonal corners cut for the box's screw posts (enclosure.py). Fab and assembly: PCBWay.

    BT1 (CR2032, back) -> D2 (Schottky) -> VDD -> U1 (STM32L011F4), U2 (SHT40), D1 through R1, J1 pin 1

- No regulator: the MCU runs from 1.8 V, the sensor from 1.08 V, and a cell is empty at 2.0 V. A regulator would only
  add its own quiescent current.
- D2 blocks a cell put in the wrong way round and, more important, keeps a programmer that feeds VDD at J1 from
  charging the cell: a CR2032 must not be charged.
- C1 (22 uF) carries the LED's and the sensor's current steps, which a cold or old cell has trouble with.
- No crystal: the MCU wakes from its internal 37 kHz oscillator. Do not use the SHT40's heater: the cell cannot supply it.
- J1 has ST-LINK's order: VDD (sense), SWCLK, GND, SWDIO, NRST.

Pins of the MCU (names and alternate functions as in KiCad's symbol): PA10 / PA9 are I2C1 SDA / SCL, PA13 / PA14 are
SWDIO / SWCLK, PA3 drives the LED (TIM2_CH4). The other pins are open: firmware sets them to analog mode.
"""

from pathlib import Path

from pcb_automation.intent import Design

HERE = Path(__file__).resolve().parent
R0603, C0603, C0805 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric', 'Capacitor_SMD:C_0805_2012Metric'

# PCBWay orders by manufacturer part number. The LCSC numbers are those of the bundled table: they let the build check
# value and size against it. The MCU, the sensor, the holder and the header are not in that table.
RES = {'10k': ('0603WAF1002T5E', 'C25804'), '1k': ('0603WAF1001T5E', 'C21190')}


def design():
    d = Design('sensor_node', title='CR2032 temperature and humidity node')
    d.rail('GND', 'VDD')

    def R(ref, value, a, b):
        mpn, lcsc = RES[value]
        d.part(ref, 'Device:R', value, R0603, {1: a, 2: b}, MPN=mpn, Manufacturer='UNI-ROYAL', LCSC=lcsc)

    def C100n(ref, a, b='GND'):
        d.part(ref, 'Device:C', '100nF', C0603, {1: a, 2: b}, MPN='CC0603KRX7R9BB104', Manufacturer='YAGEO', LCSC='C14663')

    # ------------------------------------------------------------------ supply
    d.part('BT1', 'Device:Battery_Cell', 'CR2032 holder', 'Battery:BatteryHolder_Keystone_1060_1x2032',
           {1: 'VBAT', 2: 'GND'}, MPN='1060', Manufacturer='Keystone Electronics')
    d.part('D2', 'Device:D_Schottky', 'B5819W', 'Diode_SMD:D_SOD-123', {1: 'VDD', 2: 'VBAT'},
           MPN='B5819W SL', Manufacturer='Jiangsu Changjing (JSCJ)', LCSC='C8598')
    d.part('C1', 'Device:C', '22uF', C0805, {1: 'VDD', 2: 'GND'},
           MPN='CL21A226MAQNNNE', Manufacturer='Samsung Electro-Mechanics', LCSC='C45783')

    # --------------------------------------------------------------------- MCU
    d.part('U1', 'MCU_ST_STM32L0:STM32L011F4Px', 'STM32L011F4P6', 'Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm',
           {1: 'BOOT0', 4: 'NRST', 5: 'VDD', 15: 'GND', 16: 'VDD',
            9: 'LED', 17: 'SCL', 18: 'SDA', 19: 'SWDIO', 20: 'SWCLK',
            2: None, 3: None, 6: None, 7: None, 8: None, 10: None, 11: None, 12: None, 13: None, 14: None},
           MPN='STM32L011F4P6', Manufacturer='STMicroelectronics')
    C100n('C2', 'VDD')                   # VDD, pin 16
    C100n('C3', 'VDD')                   # VDDA, pin 5
    C100n('C4', 'NRST')
    R('R2', '10k', 'BOOT0', 'GND')       # start from flash

    # ------------------------------------------------------------------ sensor
    d.part('U2', 'Sensor_Humidity:SHT4x', 'SHT40', 'Sensor_Humidity:Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x_NoCentralPad',
           {1: 'SDA', 2: 'SCL', 3: 'VDD', 4: 'GND'}, MPN='SHT40-AD1B-R2', Manufacturer='Sensirion')
    C100n('C5', 'VDD')
    R('R3', '10k', 'VDD', 'SDA')
    R('R4', '10k', 'VDD', 'SCL')

    # --------------------------------------------------------------------- LED: about 1 mA from a fresh cell
    R('R1', '1k', 'LED', 'LED_A')
    d.part('D1', 'Device:LED', 'red', 'LED_SMD:LED_0603_1608Metric', {1: 'GND', 2: 'LED_A'},
           MPN='KT-0603R', Manufacturer='Hubei KENTO', LCSC='C2286')

    # ------------------------------------------------------------- programming
    d.part('J1', 'Connector_Generic:Conn_01x05', 'SWD', 'Connector_PinHeader_2.54mm:PinHeader_1x05_P2.54mm_Vertical',
           {1: 'VDD', 2: 'SWCLK', 3: 'GND', 4: 'SWDIO', 5: 'NRST'}, MPN='61300511121', Manufacturer='Wurth Elektronik')

    d.volts(VDD=3.6, VBAT=3.6)
    d.power_flag('VDD', 'GND')           # fed from the cell, through a diode: no power output pin on either net
    return d.validate()


FAB = 'pcbway'
SETUP = {
    'layers': 2,
    'netclasses': {'Default': (0.2, 0.15, 0.6, 0.3), 'Power': (0.3, 0.15, 0.8, 0.4)},
    'class_nets': {'GND': 'Power', 'VDD': 'Power', 'VBAT': 'Power'},
    'title': {'title': 'CR2032 temperature and humidity node', 'rev': '1',
              'comments': ['Generated from board.py', 'Positions in the enclosure frame (enclosure.py)']},
}
GROUND = {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 5.0, 'pads': 'solid_smd'}
FAB_REFS = ['Resistor_SMD:*', 'Capacitor_SMD:*']    # small parts: reference on the silkscreen only where it fits


def layout(board):
    """Place what the enclosure does not fix (BT1, U2 and D1 are). Runs in KiCad's Python."""
    from pcb_automation import mech, recipes
    e = mech.constants_of(HERE / 'enclosure.py')
    x0, y0 = e['PCB_X0'], e['PCB_Y0']

    # header along the left edge, pin 1 at the front, clear of the holder's end on the back; its labels beside it
    board.put('J1', x0 + 2.9, y0 + 9.5, rot=180, at='pad:1')
    board.blocked.append((x0 + 4.0, y0 + 8.0, x0 + 8.0, y0 + 21.5))
    # the MCU turned so that SWD (19, 20) looks to the header, I2C (17, 18) runs over the top to the sensor and the
    # LED's pin 9 is at the front right
    board.put('U1', x0 + 19.0, y0 + 15.0, rot=90)

    def near(ref, anchor, pad):
        board.place_near(ref, *board.pad_xy(anchor, pad))

    board.place_near('D2', x0 + 9.5, y0 + 15.0, rots=(90,))      # on the front, beside the holder's + pad
    near('C1', 'D2', 1)
    near('C2', 'U1', 16)
    near('C3', 'U1', 5)
    near('C4', 'U1', 4)
    near('R2', 'U1', 1)
    near('R1', 'D1', 2)
    board.place_near('R3', x0 + 30.0, y0 + 19.0)        # I2C pull-ups between the MCU and the sensor
    board.place_near('R4', x0 + 30.0, y0 + 19.0)

    # The sensor's ground, by hand: no ground copper around it (constraints.json), so its ground pin goes through its
    # capacitor and out to the pours in one track. C5 has VDD under the sensor's VDD pin and ground on the outside.
    vss, vdd = board.pad_xy('U2', 4), board.pad_xy('U2', 3)
    board.put('C5', vdd[0], vdd[1] - 1.8, at='pad:1')
    gnd = board.pad_xy('C5', 2)
    out = (gnd[0], e['SENSOR_Y'] - e['NO_POUR'] - 0.9)
    recipes.lay(board, 'GND', [vss, (gnd[0] - 0.4, vss[1]), (gnd[0], vss[1] - 0.4), gnd, out], width=0.3)
    recipes.via(board, 'GND', out)

    # silkscreen: the header's pins and the board's name
    for pin, text in enumerate(('VDD', 'CLK', 'GND', 'DIO', 'RST'), start=1):
        x, y = board.pad_xy('J1', pin)
        silk(board, text, x + 3.2, y)
    silk(board, 'sensor_node r1', x0 + 22.0, y0 + 27.0)


def silk(board, text, x, y, size=0.8, line=0.15):
    """A line of text on the front silkscreen, centred at (x, y)."""
    import pcbnew
    t = pcbnew.PCB_TEXT(board.b)
    t.SetText(text)
    t.SetLayer(pcbnew.F_SilkS)
    t.SetPosition(board.frame.P(x, y))
    t.SetTextSize(pcbnew.VECTOR2I(pcbnew.FromMM(size), pcbnew.FromMM(size)))
    t.SetTextThickness(pcbnew.FromMM(line))
    board.b.Add(t)


CONSTRAINTS = 'constraints.json'     # written by enclosure.py
ROUTE = {'engine': 'copper', 'ground': GROUND, 'gap_track': (0.2, 0.15)}
MODEL = 'enclosure.py:model'
OUTPUT = 'boards'                    # <scratch>/boards/sensor_node

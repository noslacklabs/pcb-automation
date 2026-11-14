"""Example board: a USB-C powered STM32F042 with three status LEDs.

    sheet "Power":  USB-C (5 V, USB 2.0) -> AP2112K-3.3 LDO
    sheet "MCU":    STM32F042F6P6, three LEDs on PA0..PA2 (one block, three instances), SWD header

Small on purpose, but it has what the later phases need: a connector with a fixed position (mech),
a USB pair that crosses sheets (recipes), a supply net fed from a connector, a repeated block, and
deliberate no-connects.

Every pin of every part is named here: a net, or None for a pin left open on purpose.

    python examples/usb_led/board.py            build into the scratch folder; ERC, parity, parts
    python examples/usb_led/board.py --expected rewrite examples/usb_led/expected_nets.json
"""

import json
import sys
from pathlib import Path

from pcb_automation.intent import Design

HERE = Path(__file__).resolve().parent
R0603, C0603 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric'

# LCSC numbers. The passives, the LED and the connector are in the JLCPCB table the build checks
# them against; the two ICs are not in that table and were looked up on lcsc.com on 2026-11-14.
PASSIVE = {'5.1k': 'C23186', '10k': 'C25804', '1k': 'C21190', '100nF': 'C14663', '1uF': 'C15849'}


def R(scope, ref, value, a, b):
    return scope.part(ref, 'Device:R', value, R0603, {1: a, 2: b}, LCSC=PASSIVE[value])


def C(scope, ref, value, a, b='GND'):
    return scope.part(ref, 'Device:C', value, C0603, {1: a, 2: b}, LCSC=PASSIVE[value])


def led(b, drive):
    """One status LED, active high: about 1.3 mA through a red LED from a 3.3 V pin."""
    R(b, b.ref('R'), '1k', drive, b.net('A'))
    b.part(b.ref('D'), 'Device:LED', 'red', 'LED_SMD:LED_0603_1608Metric', {1: 'GND', 2: b.net('A')},
           MPN='KT-0603R', LCSC='C2286')


def design():
    d = Design('usb_led', title='USB-C powered STM32F042 with three status LEDs')
    d.rail('GND', 'VBUS', '+3V3')

    # ------------------------------------------------------------------ power
    pw = d.sheet('Power', 'power.kicad_sch', 'USB-C input and 3.3 V regulator')

    # USB-C receptacle, USB 2.0 only: both CC pins pulled down with 5.1 k so a source supplies 5 V
    pw.part('J1', 'Connector:USB_C_Receptacle_USB2.0_16P', 'USB-C', 'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12',
            {'A4': 'VBUS', 'A9': 'VBUS', 'B4': 'VBUS', 'B9': 'VBUS',
             'A1': 'GND', 'A12': 'GND', 'B1': 'GND', 'B12': 'GND', 'SH': 'GND',
             'A5': 'CC1', 'B5': 'CC2',
             'A6': 'USB_DP', 'B6': 'USB_DP', 'A7': 'USB_DM', 'B7': 'USB_DM',
             'A8': None, 'B8': None}, MPN='TYPE-C-31-M-12', LCSC='C165948')
    R(pw, 'R1', '5.1k', 'CC1', 'GND')
    R(pw, 'R2', '5.1k', 'CC2', 'GND')

    # 3.3 V LDO, enabled whenever VBUS is present
    pw.part('U1', 'Regulator_Linear:AP2112K-3.3', 'AP2112K-3.3', 'Package_TO_SOT_SMD:SOT-23-5',
            {1: 'VBUS', 2: 'GND', 3: 'VBUS', 4: None, 5: '+3V3'}, MPN='AP2112K-3.3TRG1', LCSC='C51118')
    C(pw, 'C1', '1uF', 'VBUS')
    C(pw, 'C2', '1uF', '+3V3')

    # -------------------------------------------------------------------- MCU
    mc = d.sheet('MCU', 'mcu.kicad_sch', 'STM32F042, status LEDs and SWD')

    # crystal-less USB on PA11 / PA12 (pins 17 / 18 of the TSSOP-20), SWD on PA13 / PA14
    mc.part('U2', 'MCU_ST_STM32F0:STM32F042F6Px', 'STM32F042F6P6', 'Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm',
            {1: 'BOOT0', 4: 'NRST', 5: '+3V3', 15: 'GND', 16: '+3V3',
             6: 'LED1', 7: 'LED2', 8: 'LED3', 17: 'USB_DM', 18: 'USB_DP', 19: 'SWDIO', 20: 'SWCLK',
             2: None, 3: None, 9: None, 10: None, 11: None, 12: None, 13: None, 14: None},
            MPN='STM32F042F6P6', LCSC='C81000')
    C(mc, 'C3', '100nF', '+3V3')         # VDD
    C(mc, 'C4', '100nF', '+3V3')         # VDDA
    C(mc, 'C5', '100nF', 'NRST')
    R(mc, 'R3', '10k', 'BOOT0', 'GND')   # boot from flash

    # three LEDs on PA0..PA2: one description, three instances (R4 D1, R5 D2, R6 D3)
    for n in (1, 2, 3):
        mc.block(f'LED{n}', led, drive=f'LED{n}')

    # SWD header: 3V3, SWDIO, SWCLK, GND. Soldered by hand when needed, so it has no LCSC number.
    mc.part('J2', 'Connector_Generic:Conn_01x04', 'SWD', 'Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical',
            {1: '+3V3', 2: 'SWDIO', 3: 'SWCLK', 4: 'GND'})
    d.not_assembled('J2')

    d.power_flag('VBUS', 'GND')          # fed from the connector, not from a power-output pin
    return d.validate()


if __name__ == '__main__':
    if '--expected' in sys.argv[1:]:
        design().write_expected(HERE / 'expected_nets.json')
        sys.exit(0)
    from pcb_automation import config, schematic
    report = schematic.build(design(), config.scratch_dir() / 'examples')
    print(json.dumps(report, indent=1))
    sys.exit(0 if report['ok'] else 1)

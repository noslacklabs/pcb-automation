"""Example board: a USB-C powered STM32F042 with one LED.

    USB-C (5 V, USB 2.0) -> AP2112K-3.3 LDO -> STM32F042F6P6 -> LED on PA0, SWD header

Small on purpose, but it has what the later phases need: a connector with a fixed position (mech),
a USB pair (recipes), a supply net fed from a connector, and deliberate no-connects.

Every pin of every part is named here: a net, or None for a pin left open on purpose.
The parts carry no LCSC numbers yet; they come with the parts work in phase 2.

    python examples/usb_led/board.py            build into the scratch folder, run ERC and parity
    python examples/usb_led/board.py --expected rewrite examples/usb_led/expected_nets.json
"""

import json
import sys
from pathlib import Path

from pcb_automation.intent import Design

HERE = Path(__file__).resolve().parent
R0603, C0603 = 'Resistor_SMD:R_0603_1608Metric', 'Capacitor_SMD:C_0603_1608Metric'


def design():
    d = Design('usb_led', title='USB-C powered STM32F042 with one LED')

    # USB-C receptacle, USB 2.0 only: both CC pins pulled down with 5.1 k so a source supplies 5 V
    d.part('J1', 'Connector:USB_C_Receptacle_USB2.0_16P', 'USB-C', 'Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12',
           {'A4': 'VBUS', 'A9': 'VBUS', 'B4': 'VBUS', 'B9': 'VBUS',
            'A1': 'GND', 'A12': 'GND', 'B1': 'GND', 'B12': 'GND', 'SH': 'GND',
            'A5': 'CC1', 'B5': 'CC2',
            'A6': 'USB_DP', 'B6': 'USB_DP', 'A7': 'USB_DM', 'B7': 'USB_DM',
            'A8': None, 'B8': None})
    d.part('R1', 'Device:R', '5.1k', R0603, {1: 'CC1', 2: 'GND'})
    d.part('R2', 'Device:R', '5.1k', R0603, {1: 'CC2', 2: 'GND'})

    # 3.3 V LDO, enabled whenever VBUS is present
    d.part('U1', 'Regulator_Linear:AP2112K-3.3', 'AP2112K-3.3', 'Package_TO_SOT_SMD:SOT-23-5',
           {1: 'VBUS', 2: 'GND', 3: 'VBUS', 4: None, 5: '+3V3'}, MPN='AP2112K-3.3TRG1')
    d.part('C1', 'Device:C', '1uF', C0603, {1: 'VBUS', 2: 'GND'})
    d.part('C2', 'Device:C', '1uF', C0603, {1: '+3V3', 2: 'GND'})

    # MCU: crystal-less USB on PA11 / PA12 (pins 17 / 18 of the TSSOP-20), SWD on PA13 / PA14
    d.part('U2', 'MCU_ST_STM32F0:STM32F042F6Px', 'STM32F042F6P6', 'Package_SO:TSSOP-20_4.4x6.5mm_P0.65mm',
           {1: 'BOOT0', 4: 'NRST', 5: '+3V3', 15: 'GND', 16: '+3V3',
            6: 'LED', 17: 'USB_DM', 18: 'USB_DP', 19: 'SWDIO', 20: 'SWCLK',
            2: None, 3: None, 7: None, 8: None, 9: None, 10: None, 11: None, 12: None, 13: None, 14: None},
           MPN='STM32F042F6P6')
    d.part('C3', 'Device:C', '100nF', C0603, {1: '+3V3', 2: 'GND'})      # VDD
    d.part('C4', 'Device:C', '100nF', C0603, {1: '+3V3', 2: 'GND'})      # VDDA
    d.part('C5', 'Device:C', '100nF', C0603, {1: 'NRST', 2: 'GND'})
    d.part('R3', 'Device:R', '10k', R0603, {1: 'BOOT0', 2: 'GND'})       # boot from flash

    # LED on PA0, active high
    d.part('R4', 'Device:R', '1k', R0603, {1: 'LED', 2: 'LED_A'})
    d.part('D1', 'Device:LED', 'green', 'LED_SMD:LED_0603_1608Metric', {1: 'GND', 2: 'LED_A'})

    # SWD header: 3V3, SWDIO, SWCLK, GND
    d.part('J2', 'Connector_Generic:Conn_01x04', 'SWD', 'Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical',
           {1: '+3V3', 2: 'SWDIO', 3: 'SWCLK', 4: 'GND'})

    d.power_flag('VBUS', 'GND')         # fed from the connector, not from a power-output pin
    return d.validate()


if __name__ == '__main__':
    if '--expected' in sys.argv[1:]:
        design().write_expected(HERE / 'expected_nets.json')
        sys.exit(0)
    from pcb_automation import config, schematic
    report = schematic.build(design(), config.scratch_dir() / 'examples')
    print(json.dumps(report, indent=1))
    sys.exit(0 if report['ok'] else 1)

"""Example board: a USB-C powered STM32F042 with three status LEDs.

    sheet "Power":  USB-C (5 V, USB 2.0) -> AP2112K-3.3 LDO
    sheet "MCU":    STM32F042F6P6, three LEDs on PA0..PA2 (one block, three instances), SWD header

Small on purpose, but it has what the later phases need: a connector with a fixed position (mech),
a USB pair that crosses sheets (recipes), a supply net fed from a connector, a repeated block, and
deliberate no-connects.

Every pin of every part is named here: a net, or None for a pin left open on purpose.

The board: two layers, 33 x 41 mm. `constraints.json` (written by enclosure.py) fixes the outline,
the screw holes, the receptacle, the SWD header and the three LEDs; `layout()` places the rest and
lays the USB pair by hand before the router runs. enclosure.py also has the enclosure's solids,
which the interference stage checks the board STEP against.

    python -m pcb_automation build examples/usb_led/board.py     every stage, stopping at the first failed gate
    python examples/usb_led/board.py              the same
    python examples/usb_led/board.py --schematic  the schematic stage only: ERC, parity, parts
    python examples/usb_led/board.py --engine freerouting    route with Freerouting instead of Copper's router
    python examples/usb_led/board.py --expected   rewrite examples/usb_led/expected_nets.json

This file is also the template for a new board: the names the pipeline reads are listed in
pcb_automation/pipeline.py, and the skill (.claude/skills/pcb-design/SKILL.md) walks through them.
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


# ---------------------------------------------------------------------------------- board
# JLCPCB two-layer rules; 0.2 mm signals, 0.3 mm supplies (wider does not enter the receptacle's pads)
SETUP = {
    'layers': 2,
    'rules': {'min_track': 0.127, 'min_clearance': 0.127, 'min_via': 0.45, 'min_drill': 0.2, 'copper_edge': 0.3,
              'hole_to_hole': 0.25, 'hole_clearance': 0.2},
    'netclasses': {'Default': (0.2, 0.15, 0.6, 0.3), 'Power': (0.3, 0.15, 0.8, 0.4)},
    'class_nets': {'GND': 'Power', 'VBUS': 'Power', '+3V3': 'Power'},
    'title': {'title': 'USB-C powered STM32F042 with three status LEDs', 'rev': '1',
              'comments': ['Generated by examples/usb_led/board.py', 'Positions in the enclosure frame (enclosure.py)']},
}
# ground pours on both layers after routing, tied together every 5 mm; SMD ground pads join them solid
GROUND = {'net': 'GND', 'layers': ['F.Cu', 'B.Cu'], 'stitch': 5.0, 'pads': 'solid_smd'}
FAB_REFS = ['Resistor_SMD:*', 'Capacitor_SMD:*']     # small parts: reference on the silkscreen only where it fits
U2_AT = (18.125, 19.5)               # puts pin 18 (USB D+) straight above the receptacle's B6 pad


def layout(board):
    """Place the parts the enclosure does not fix, then lay the USB pair. Runs in KiCad's Python."""
    from pcb_automation import recipes

    # the MCU turned so that its USB pins (17, 18) face the receptacle
    board.put('U2', *U2_AT, rot=270, at='origin')
    board.put('U1', 9.0, 16.5, rot=90)
    # the pair's corridor from the receptacle to the MCU stays free of parts
    usb = (board.pad_xy('J1', 'B7')[0] - 1.0, board.occ['J1'][3], board.pad_xy('J1', 'B6')[0] + 1.0, board.occ['U2'][1])
    board.blocked.append(usb)

    def near(ref, anchor, pad):
        board.place_near(ref, *board.pad_xy(anchor, pad))

    near('R1', 'J1', 'A5')           # CC pull-downs beside their pins
    near('R2', 'J1', 'B5')
    near('C1', 'U1', 1)              # LDO input and output capacitors
    near('C2', 'U1', 5)
    near('C3', 'U2', 16)             # VDD
    near('C4', 'U2', 5)              # VDDA
    near('C5', 'U2', 4)              # NRST
    near('R3', 'U2', 1)              # BOOT0
    for n in (1, 2, 3):              # each LED's resistor beside its anode
        near(f'R{n + 3}', f'D{n}', 2)

    # USB pair, by hand: the crossover at the receptacle, D+ straight up to pin 18 on the top layer,
    # D- under the receptacle to the bottom layer and up again inside the MCU's pad rows, beside pin 17
    x = recipes.usb_c_crossover(board, 'J1')
    dp, dm = board.pad_xy('U2', 18), board.pad_xy('U2', 17)
    recipes.lay(board, x['dp_net'], [x['dp_ends'][1], dp], width=0.2)
    up = (dm[0], dm[1] + 1.35)
    recipes.lay(board, x['dm_net'], [x['dm_via'], (x['dm_via'][0], up[1] - 0.4), up], layer='B.Cu', width=0.2)
    recipes.via(board, x['dm_net'], up, d=0.45, hole=0.2)
    recipes.lay(board, x['dm_net'], [up, dm], width=0.2)
    board.hand_laid = [x['dp_net'], x['dm_net']]
    from pcb_automation.geometry import dist
    dm_mm = dist(x['dm_via'], (x['dm_via'][0], up[1] - 0.4)) + dist((x['dm_via'][0], up[1] - 0.4), up) + dist(up, dm)
    return {'usb_pair': {'dp_from_crossover_mm': round(dist(x['dp_ends'][1], dp), 2),
                         'dm_from_crossover_mm': round(dm_mm, 2)}}


# ---------------------------------------------------------------------------------- what the pipeline reads
CONSTRAINTS = 'constraints.json'      # written by enclosure.py
ROUTE = {'engine': 'copper', 'ground': GROUND, 'gap_track': (0.2, 0.15)}
MODEL = 'enclosure.py:model'          # the enclosure's solids, for the interference stage
OUTPUT = 'examples'                   # <scratch>/examples/usb_led


def build(parent=None, engine=None, schematic_only=False, redraw=True):
    """Every stage of the pipeline on this board; returns {stage: report, ..., 'ok'}."""
    from pcb_automation import pipeline
    report = pipeline.run(__file__, out=parent, stages=['schematic'] if schematic_only else None, engine=engine,
                          redraw=redraw)
    return {**report['stages'], 'ok': report['ok'], 'pipeline': report}


if __name__ == '__main__':
    from pcb_automation import pipeline
    args = sys.argv[1:]
    if '--expected' in args:
        design().write_expected(HERE / 'expected_nets.json')
        sys.exit(0)
    engine = args[args.index('--engine') + 1] if '--engine' in args else None
    report = build(engine=engine, schematic_only='--schematic' in args)
    print(pipeline.summary(report['pipeline']))
    sys.exit(0 if report['ok'] else 1)

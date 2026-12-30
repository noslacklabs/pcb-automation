# The three boards against the datasheets

The text was read on 2026-12-28, the drawings on 2026-12-29. The circuits of [the acceptance boards](acceptance.md) had come
from memory. Here each one is compared with what the makers publish. **Two boards had a part that was wrong for its job, although
every pin, value, size and part number agreed; the third had no mistake.** The parts are replaced, and two new checks in the
engine stop the same mistakes ([below](#what-the-engine-checks-now)). The drawings then showed **one pin of motor_driver left open
that must not be**, and a calculation showed that **plugging that board into a stiff supply overloads its input FET**. Both are
corrected. Every footprint agrees with its maker's drawing ([Drawings](#drawings)).

| Board | Wrong | Now |
|---|---|---|
| motor_driver | C1, C2: general-purpose 470 uF electrolytics, rated for 0.23 A of ripple each (120 Hz). The PWM of a 3 A motor puts 1.5 A r.m.s. on the two | Panasonic EEHZA1E221P, 220 uF, 2.3 A each (100 kHz); same footprint and places |
| motor_driver | U1's current-sense pin CS was open. The datasheet does not allow that, even with the output switched off | R16, 1k to ground |
| motor_driver | nothing limited the current into C1 and C2: 100 A and more for some 40 us from a battery, through Q1, which is made for 56 A | Q2 and C9 fill them in a few milliseconds, with about 3 A ([Inrush](#inrush-on-motor_driver)) |
| rp2040_board | Y1: a crystal of 80 ohm ESR and 20 pF. Raspberry Pi allows 50 ohm at most, and tuned the oscillator for 10 pF. It could fail to start, most likely in the cold | Abracon ABM8-272-T3, the crystal Raspberry Pi names, with its values: 15 pF, 15 pF, 1k |
| rp2040_board | U3: the part number of the AP2112K led to a copy by another maker (Tech Public) rated to 5.5 V, which USB may reach | the Diodes Incorporated part, 6.0 V recommended, 6.5 V absolute |
| sensor_node | nothing | |

The numbers of the fuse, the bridge, the shunt and the amplifier of motor_driver were missing and are filled in, from LCSC's
pages. All parts of the three boards now have the number their fab orders by.

A page is given where the document had one.

## motor_driver

| What | The board | The document | |
|---|---|---|---|
| U1 pins, slugs | 1, 25, 30, 33 OUTA; 15, 16, 21, 32 OUTB; 3, 13, 23, 31 VCC; 18 to 20, 26 to 28 GND | VNH5019A-E, DocID15701 rev 10, table 2, p. 6 and 7 | agrees |
| U1 VBAT, CP | VBAT on the supply, CP open | table 4: without the reverse-battery MOSFET, VBAT must be tied to VCC | agrees |
| U1 supply | 12 V, clamped by D1 | table 6: 5.5 to 24 V; table 9: overvoltage shutdown from 24 V; table 4: 41 V absolute | agrees |
| U1 logic levels | 3.3 V through 1k | table 7: low 0.9 V, high 2.1 V. AN4892, 2.3: 1k in series recommended | agrees |
| U1 EN/DIAG | 10k to 3.3 V | must be pulled up externally; on a fault 0.4 V at 1 mA. 10k takes 0.33 mA | agrees |
| U1 CS_DIS | high | table 2: high switches CS off | agrees |
| U1 CS | was open | table 1, p. 6: floating "not allowed"; to ground through 1k | **was wrong** |
| Supply capacitor | 440 uF + 20 uF | 500 uF per 10 A, so 150 uF at 3 A | agrees |
| Ripple in C1, C2 | half the motor current at half duty: 1.5 A r.m.s. for both | EEH-ZA series, 13-Dec-19: 25 V, 220 uF: 2.3 A at 100 kHz, 27 mohm; 1.95 A at 20 kHz, 1.03 A from 1 kHz, 0.69 A below, so PWM from 1 kHz up. Before: RST25V470M8X10, 0.23 A at 120 Hz | **was wrong** |
| Voltage on C1, C2 | 12 V; about 20 V while D1 clamps a braking motor | 25 V | agrees |
| U2 pins | 2 IN+, 3 IN-, 5 VS, 6 REF2 to ground, 7 REF1 to VS, 8 OUT | INA240, SBOS662C, table 6-1 | agrees |
| U2 ranges | common mode -1 to 20 V; supply 3.3 V; output 0.45 to 2.85 V at 3 A | 7.3: -4 to 80 V, 2.7 to 5.5 V; 7.5: accurate from 50 mV to VS - 200 mV | agrees |
| U2 output | 1k, then 10 nF | 7.5: 1 nF at most directly on the output; the 1k keeps the 10 nF off it | agrees |
| R1 | 0.18 W at 3 A | WSK2512, 30108, 04-Apr-2022: 1 W at 70 degrees; two terminals for the current, two for the sense lines | agrees |
| Q1, Q2 | gate 6 V below the source, 13 V while D1 clamps | AO4407A (UMW, the copy that is ordered): 25 V; 18.5 mohm at most at 4.5 V, so under 0.17 W each at 3 A | agrees |
| F1 | 5 A for 3 A; charging the capacitors took about 0.5 A2s, and takes far less now | Littelfuse 451: 5 A held for 4 h or more, opens within 5 s at 10 A, melts at 5.6 A2s | agrees |
| D1 | stands off 16 V, clamps at 26 V | below U1's 41 V | agrees |
| J1, J2 | 3 A | 17 A, 250 V (parts table) | agrees |

## sensor_node

| What | The board | The document | |
|---|---|---|---|
| U1 pins | 1 BOOT0, 4 NRST, 5 VDDA, 9 PA3, 15 VSS, 16 VDD, 17 PA9 (SCL), 18 PA10 (SDA), 19 SWDIO, 20 SWCLK | STM32L011, from a transcription of the pin table; the datasheet's own is a drawing | agrees |
| U1 supply | cell less the diode: about 2.8 V fresh, 1.8 V at a cell of 2.0 V | DocID027973 rev 4: from 1.65 V with the brown-out reset off, from 1.8 V at power-on with it on | agrees; leave the brown-out reset at its lowest level |
| U1 decoupling | 100 nF at VDD and at VDDA, 22 uF on the rail | 100 nF at each | agrees |
| U2 pins | 1 SDA, 2 SCL, 3 VDD, 4 VSS | SHT4x V7.3, 5.4, p. 17 | agrees |
| U2 supply, pull-ups | 1.8 to 3.3 V, 10k | table 4, p. 9: 1.08 to 3.6 V, 390 ohm or more | agrees |
| U2 centre pad | not soldered, no copper under the sensor | 5.3, p. 16 and 17: neither is recommended. Measured on the finished board: the nearest track is 0.1 mm outside the body | agrees |
| U2 heater | not to be used | table 4: up to 100 mA. A fresh cell has about 10 ohm (Energizer's manual) | agrees |
| LED | about 1 mA through 1k | 1.8 V or more across the LED (parts table) | agrees |

## rp2040_board

The document is "Hardware design with RP2040", release 2, built 20/08/2026.

| What | The board | The document | |
|---|---|---|---|
| Crystal | was 80 ohm, 20 pF, 33 pF twice, 470 ohm | 2.3, p. 9 to 11: ESR 50 ohm at most; ABM8-272-T3, 10 pF, 15 pF twice, 1k. Any other crystal has to be tested over temperature | **was wrong**, now as in the document |
| Decoupling | 100 nF per supply pin, one for 48 and 49 together; 1 uF at VREG_VIN and VREG_VOUT | the same | agrees |
| USB | 27 ohm in each line, at the chip | the same | agrees |
| Flash | W25Q128JVSIQ, 10k from its select to 3.3 V, 1k to the BOOTSEL button | the same flash family and values. W25Q128JV rev F: quad mode is on from the factory in "IQ" parts, 2.7 to 3.6 V; the select has to follow the supply | agrees |
| U3 | 5 V in, enable on the input, 4.7 uF and 10 uF | AP2112 rev 2-2: 2.5 to 6.0 V; 1 uF or more on both sides; pins 1 VIN, 2 GND, 3 EN, 5 VOUT | **the number was another maker's**, 5.5 V |
| U3 heat | | 184 degrees per watt: about 0.3 A all the time at room temperature, not the 0.6 A of the title | a limit to know |
| J1 | 5.1k from each CC pin to ground; 16 contacts | rated 20 V, 5 A (LCSC's page) | agrees |
| Header pin 5V | the USB supply itself | as VBUS on a Pico: do not feed it while USB is plugged in | by design |

## Drawings

The makers' drawings, looked at as pictures, against the pads, numbers and nets of the finished boards.

| Part | The drawing | The board | |
|---|---|---|---|
| Keystone 1060 (sensor_node BT1) | catalogue M60.2, p. 4: the + is at the end with the cut corner; pads 2.6 x 3.6 mm at 29.3 mm | pad 1, at the cut corner, is the cell's +; the same pads | agrees |
| SHT40 (U2) | V7.3, fig. 17 and 18: pads 0.5 x 0.3 mm, 1.4 and 0.8 mm apart; pin 1 top left, against the clock | the same | agrees |
| STM32L011F4P6 (U1) | fig. 8 and table 14: pin 9 PA3 (TIM2_CH4), 17 PA9 (I2C1_SCL), 18 PA10 (I2C1_SDA) | the same | agrees |
| ABM8-272-T3 (rp2040_board Y1) | drawing 456603 B: 1 and 3 the crystal, 2 and 4 the case; terminals 0.9 x 0.8 mm | the same; pads 1.4 x 1.2 mm around them | agrees |
| TYPE-C-31-M-12 (J1) | order of the 16 contacts, pegs at 5.78 mm, shell slots at 8.65 and 4.18 mm | the same; the pads reach 0.5 mm further out behind the contacts | agrees |
| TS-1187A (SW1, SW2) | the two contacts of a long row are one; pads 1.0 x 0.75 mm at 6.0 and 3.75 mm | the same | agrees |
| USBLC6-2SC6 (U4), AP2112K (U3) | pins 4, 5, 6 of the first; the pin table of the second | the same | agrees |
| VNH5019A-E (motor_driver U1) | fig. 2 and 24: the three slugs, 10.3 x 5.25 and twice 6.23 x 5.25 mm, and which net each is | the same | agrees |
| AO4407A (Q1, Q2) | UMW, p. 1: 1 to 3 source, 4 gate, 5 to 8 drain | the same | agrees |
| EEHZA1E221P (C1, C2) | terminals from 1.6 to 5.0 mm off the middle, 0.9 mm wide; body 8.3 mm | pads from 1.5 to 5.9 mm, 2.5 mm wide | agrees |
| WSK2512, 20 mohm (R1) | 30108, p. 2: current pads 2.29 mm long, 3.68 mm apart; sense pads 0.76 x 1.70 mm, at opposite corners | the same, but the sense pads are 1.40 mm long. They still reach 0.4 mm under the terminals | agrees, with that difference |
| 0451005.MRL (F1) | p. 60: pads 1.96 x 3.15 mm, 2.95 mm apart | the same | agrees |
| KF301-5.0-2P (J1, J2) | pins 1.0 mm, 5.0 mm apart, holes 1.2 mm; 3.6 mm from the wires' side | holes 1.3 mm; the box allows for 3.8 mm | agrees |

## Inrush on motor_driver

C1, C2 and the ceramics are 460 uF. Before, they charged through the fuse, Q1's body diode and the leads. Computed with the
fuse's 12.5 mohm, the capacitors' 13.5 mohm, the leads and their inductance:

| Supply, plugged in live | Peak | Above Q1's 56 A for |
|---|---|---|
| 3S LiPo, 0.3 m of thick wire | 150 A | 37 us |
| stiff 12 V, 0.5 m of 0.75 mm2 | 115 A | 38 us |
| lead-acid battery, 1 m of 1.5 mm2 | 105 A | 46 us |
| 12 V adapter, 1.5 m of thin wire | 50 A | 0 |

The fuse stands that (at most 0.5 of 5.6 A2s) and so do the capacitors (100 A each, EEH-ZA, 1.3). Q1's heat is small too, 10 mJ.
But 56 A is an absolute limit.

Now Q2 stands behind Q1, source to source, on the same gate. C9 (10 uF) holds the gate at the source when 12 V arrives, and the
divider (5k) charges it. At 12 V the rail rises 15 to 40 ms later, in 2 to 3 ms. Computed with the transfer curve of the original
FET (Alpha & Omega's sheet), a threshold from 2 to 3 V and 6 to 10 uF left of C9 at its voltage: 2.5 to 4.2 A at 12 V and up to
7 A at 16 V. Q2 takes 33 mJ and at most 17 W at 12 V, 58 mJ and 35 W at 16 V; the original's single-pulse curve allows about 50 W
for 2 ms. In normal running Q2 adds 0.13 W at
3 A. D1 sits between the two FETs: that is where the leads ring while Q2 is off, and a braking motor reaches it through Q2.

**What stays:** the gate is only released when the 12 V side has fallen under about 5 V, some seconds after switching off. Plugged
in again before that, Q2 is still on.

## What the engine checks now

- **Copper against current** (`ampacity.py`). A script declares `CURRENTS`: which net carries how many amperes from which part
  to which. The route stage measures the finished copper, pours and vias included, by IPC-2221's formula and fails if a path is
  too narrow. For 10 degrees more, motor_driver's narrowest paths carry 4.7 A (fuse to Q1) and 5.0 A (the way to M-); its
  ground return carries 5.5 A.
- **Ratings** (`ratings.py`). `d.volts(...)` declares the working voltage of nets, and every capacitor and resistor between them
  is compared with its rating in the parts table. `d.need('C1', 'ripple', at_least=0.75, ...)` declares what one part has to
  stand. With the earlier capacitor or the earlier crystal back in place, both boards now stop at the schematic gate.

Neither knows a circuit: what a script does not declare is not checked.

## Not checked

- **Nothing has been built or measured.** The oscillator, the heat of the bridge and of Q1, and the noise of the current
  reading are still to be seen on a real board.
  [first-power.md](first-power.md) is the order to try each board in, with the values to expect.
- **The soft start of motor_driver** is a calculation. On the first board, measure the rail and the current when 12 V arrives, with
  a bench supply set to a low current limit before a battery is tried.
- **Footprints of the common packages** (0402 to 1206, SOIC, SOT-23, SOD-123, SMB, TSSOP, QFN-56, pin headers) are KiCad's and were not
  compared with drawings.
- **The current a programmer pushes into the cell** of sensor_node through D2's leakage: the diode's sheet gives it only at 40 V.
- **Copies.** The parts table does not name the maker. Q1 and the USB protection of rp2040_board are copies by UMW under the
  original's name; their ratings are enough here.
- Stock and price.

## Sources

- VNH5019A-E ([rev 10](https://datasheet.chipsmall.com/VNH5019ATR-E/567372.pdf), [rev 11](https://cdn.eicom.ru/media/PDF/2285619.pdf)), [AN4892](https://www.st.com/resource/en/application_note/an4892-vipower-m05-hbridges--hardware-design-guide-stmicroelectronics.pdf) (ST)
- [INA240](https://www.ti.com/lit/gpn/ina240) (TI), [AP2112](https://cdn.sparkfun.com/assets/2/e/d/f/2/AP2112_datasheet.pdf) (Diodes Incorporated)
- [EEH-ZA series](https://www.farnell.com/datasheets/2885153.pdf) (Panasonic), [WSK2512](https://www.mouser.lt/pdfDocs/wsk2512.pdf) (Vishay), [451 series](https://www.mouser.co.uk/ds/2/240/Littelfuse_Fuse_451_453-66973.pdf) (Littelfuse)
- [Hardware design with RP2040](https://pip-assets.raspberrypi.com/categories/814-rp2040/documents/RP-008279-DS-2-hardware-design-with-rp2040.pdf) (Raspberry Pi), [ABM8-272-T3](https://abracon.com/datasheets/ABM8-272-T3.pdf) (Abracon), [W25Q128JV](https://cdn.sparkfun.com/assets/7/2/4/9/e/w25q128jv.pdf) (Winbond)
- STM32L011 ([rev 4](https://datasheet.chipsmall.com/STM32L011F4P6/293209.pdf), [with the pinout](https://cdn.components.ru/media/PDF/1368807.pdf)) (ST), [SHT4x](https://sensirion.com/media/documents/33FD6951/6A7C10A0/HT_DS_Datasheet_SHT4x_V7.3.pdf) (Sensirion), [lithium coin cells](https://data.energizer.com/wp-content/uploads/2026/05/Lithium-Coin-app-manual-0526.pdf) (Energizer)
- [Keystone 1060](https://www.farnell.com/datasheets/1934014.pdf); [AO4407A](https://www.aosmd.com/sites/default/files/res/datasheets/AO4407A.pdf) of Alpha & Omega, for the curves
- the sheets at LCSC: [AO4407A of UMW](https://www.lcsc.com/datasheet/C2841482.pdf), [TYPE-C-31-M-12](https://www.lcsc.com/datasheet/C165948.pdf), [TS-1187A](https://www.lcsc.com/datasheet/C318884.pdf), [KF301](https://www.lcsc.com/datasheet/C474881.pdf), [USBLC6-2SC6 of UMW](https://www.lcsc.com/datasheet/C2687116.pdf)
- LCSC's and JLCPCB's part pages: C341198, C48467, C2653552, C1517429, C93965, C20625731, C51118, C48935394, C23380830, C2841482, C2687116

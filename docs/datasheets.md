# The three boards against the datasheets

Done 2026-12-28. The circuits of [the acceptance boards](acceptance.md) had come from memory. Here each one is compared with
what the makers publish. **Two boards had a part that was wrong for its job, although every pin, value, size and part number
agreed; the third had no mistake.** The parts are replaced, and two new checks in the engine stop the same mistakes
([below](#what-the-engine-checks-now)).

| Board | Wrong | Now |
|---|---|---|
| motor_driver | C1, C2: general-purpose 470 uF electrolytics, rated for 0.23 A of ripple each (120 Hz). The PWM of a 3 A motor puts 1.5 A r.m.s. on the two | Panasonic EEHZA1E221P, 220 uF, 2.3 A each (100 kHz); same footprint and places |
| rp2040_board | Y1: a crystal of 80 ohm ESR and 20 pF. Raspberry Pi allows 50 ohm at most, and tuned the oscillator for 10 pF. It could fail to start, most likely in the cold | Abracon ABM8-272-T3, the crystal Raspberry Pi names, with its values: 15 pF, 15 pF, 1k |
| rp2040_board | U3: the part number of the AP2112K led to a copy by another maker (Tech Public) rated to 5.5 V, which USB may reach | the Diodes Incorporated part, 6.0 V recommended, 6.5 V absolute |
| sensor_node | nothing | |

The numbers of the fuse, the bridge, the shunt and the amplifier of motor_driver were missing and are filled in, from LCSC's
pages. All parts of the three boards now have the number their fab orders by.

How it was read: the documents as text, not as drawings. What only a drawing shows is listed under [Not checked](#not-checked).
A page is given where the text had one.

## motor_driver

| What | The board | The document | |
|---|---|---|---|
| U1 pins, slugs | 1, 25, 30, 33 OUTA; 15, 16, 21, 32 OUTB; 3, 13, 23, 31 VCC; 18 to 20, 26 to 28 GND | VNH5019A-E, DocID15701 rev 10, table 2, p. 6 and 7 | agrees |
| U1 VBAT, CP | VBAT on the supply, CP open | table 4: without the reverse-battery MOSFET, VBAT must be tied to VCC | agrees |
| U1 supply | 12 V, clamped by D1 | table 6: 5.5 to 24 V; table 9: overvoltage shutdown from 24 V; table 4: 41 V absolute | agrees |
| U1 logic levels | 3.3 V through 1k | table 7: low 0.9 V, high 2.1 V. AN4892, 2.3: 1k in series recommended | agrees |
| U1 EN/DIAG | 10k to 3.3 V | must be pulled up externally; on a fault 0.4 V at 1 mA. 10k takes 0.33 mA | agrees |
| U1 CS_DIS, CS | high, CS open | table 2: high switches CS off | agrees |
| Supply capacitor | 440 uF + 20 uF | 500 uF per 10 A, so 150 uF at 3 A | agrees |
| Ripple in C1, C2 | half the motor current at half duty: 1.5 A r.m.s. for both | EEH-ZA series, 13-Dec-19: 25 V, 220 uF: 2.3 A at 100 kHz, 27 mohm. Before: RST25V470M8X10, 0.23 A at 120 Hz | **was wrong** |
| Voltage on C1, C2 | 12 V; about 20 V while D1 clamps a braking motor | 25 V | agrees |
| U2 pins | 2 IN+, 3 IN-, 5 VS, 6 REF2 to ground, 7 REF1 to VS, 8 OUT | INA240, SBOS662C, table 6-1 | agrees |
| U2 ranges | common mode -1 to 20 V; supply 3.3 V; output 0.45 to 2.85 V at 3 A | 7.3: -4 to 80 V, 2.7 to 5.5 V; 7.5: accurate from 50 mV to VS - 200 mV | agrees |
| U2 output | 1k, then 10 nF | 7.5: 1 nF at most directly on the output; the 1k keeps the 10 nF off it | agrees |
| R1 | 0.18 W at 3 A | WSK2512, 30108, 04-Apr-2022: 1 W at 70 degrees; two terminals for the current, two for the sense lines | agrees |
| Q1 | gate 6 V below the source, 13 V while D1 clamps | AO4407A (UMW, the copy that is ordered): 25 V; 18.5 mohm at most at 4.5 V, so under 0.17 W at 3 A | agrees |
| F1 | 5 A for 3 A; charging the capacitors takes about 0.5 A2s | Littelfuse 451: 5 A held for 4 h or more, opens within 5 s at 10 A, melts at 5.6 A2s | agrees |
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

## What the engine checks now

- **Copper against current** (`ampacity.py`). A script declares `CURRENTS`: which net carries how many amperes from which part
  to which. The route stage measures the finished copper, pours and vias included, by IPC-2221's formula and fails if a path is
  too narrow. For 10 degrees more, motor_driver's narrowest paths carry 5.0 A (the way to M-) and 5.2 A (fuse to Q1); its
  ground return carries 5.5 A.
- **Ratings** (`ratings.py`). `d.volts(...)` declares the working voltage of nets, and every capacitor and resistor between them
  is compared with its rating in the parts table. `d.need('C1', 'ripple', at_least=0.75, ...)` declares what one part has to
  stand. With the earlier capacitor or the earlier crystal back in place, both boards now stop at the schematic gate.

Neither knows a circuit: what a script does not declare is not checked.

## Not checked

- **Nothing has been built or measured.** The oscillator, the heat of the bridge and of Q1, and the noise of the current
  reading are still to be seen on a real board.
- **What only drawings show**: which end of the Keystone 1060 holder is positive (KiCad's footprint has the + at pad 1, and the
  board follows it), the land patterns of the holder, the crystal, the capacitors and the shunt, the pin numbers of the AO4407A,
  and the contacts of the USB receptacle. They are KiCad's.
- **Inrush.** Nothing limits the current that charges C1 and C2 when a stiff 12 V supply is plugged in. The fuse stands it; the
  peak through Q1 depends on the supply and its leads.
- **The current a programmer pushes into the cell** of sensor_node through D2's leakage: the diode's sheet gives it only at 40 V.
- **Copies.** The parts table does not name the maker. Q1 and the USB protection of rp2040_board are copies by UMW under the
  original's name; their ratings are enough here.
- Stock and price.

## Sources

- [VNH5019A-E](https://www.boser-tech.com/pdf-cc/VNH5019A-E.pdf), [AN4892](https://www.st.com/resource/en/application_note/an4892-vipower-m05-hbridges--hardware-design-guide-stmicroelectronics.pdf) (ST)
- [INA240](https://www.ti.com/lit/gpn/ina240) (TI), [AP2112](https://cdn.sparkfun.com/assets/2/e/d/f/2/AP2112_datasheet.pdf) (Diodes Incorporated)
- [EEH-ZA series](https://www.farnell.com/datasheets/2885153.pdf) (Panasonic), [WSK2512](https://www.mouser.lt/pdfDocs/wsk2512.pdf) (Vishay), [451 series](https://www.mouser.co.uk/ds/2/240/Littelfuse_Fuse_451_453-66973.pdf) (Littelfuse)
- [Hardware design with RP2040](https://pip-assets.raspberrypi.com/categories/814-rp2040/documents/RP-008279-DS-2-hardware-design-with-rp2040.pdf) (Raspberry Pi), [ABM8-272-T3](https://abracon.com/datasheets/ABM8-272-T3.pdf) (Abracon), [W25Q128JV](https://cdn.sparkfun.com/assets/7/2/4/9/e/w25q128jv.pdf) (Winbond)
- [STM32L011](https://datasheet.chipsmall.com/STM32L011F4P6/293209.pdf) (ST), [SHT4x](https://sensirion.com/media/documents/33FD6951/6A7C10A0/HT_DS_Datasheet_SHT4x_V7.3.pdf) (Sensirion), [lithium coin cells](https://data.energizer.com/wp-content/uploads/2026/05/Lithium-Coin-app-manual-0526.pdf) (Energizer)
- LCSC's and JLCPCB's part pages: C341198, C48467, C2653552, C1517429, C93965, C20625731, C51118, C48935394, C23380830, C2841482, C2687116

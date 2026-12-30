# The first board on the bench

No board has been built yet. This is the order in which to try each one, and what the circuit should show. The numbers follow from
the schematics and [the datasheets](datasheets.md); nothing here has been measured.

Before power, on every board: look at the direction of the diodes, the electrolytics and pin 1 of every chip, and measure that no
supply is shorted to ground.

## motor_driver

1. **3.3 V alone** at J3 pin 1, ground at pin 2. ISEN (pin 3) reads half of the 3.3 V, 1.65 V. ENA and ENB are high.
2. **12 V from a bench supply**, limited to 0.5 A, no motor, INA, INB and PWM open. The rail at C1's + comes up within about 0.1 s,
   with a lower limit later. The gate of Q1 and Q2 (the ends of R2 and R3 that meet) settles at half the supply, 6 V.
3. **The soft start**, limit now at 5 A or more: watch the rail and, if there is a probe for it, the current when 12 V is switched
   on. Expected: 15 to 40 ms nothing, then a rise in 2 to 3 ms with 2.5 to 4 A. Only then try a battery. Between two tries let the
   rail fall under 2 V.
4. **A reversed supply**, limited to 0.1 A: no current, and nothing on the rail.
5. **The motor**, limit 1 A: INA high, INB low, PWM 20 kHz at 10 percent, then the other way round. ISEN moves by 0.4 V per ampere,
   up in the first case and down in the second. If it is the other way, the motor's leads do not matter; look at R1 and U2.
6. **3 A for ten minutes** into a load. Feel or measure U1, Q1, Q2, D1 and the terminals. This is what no calculation here covers.

Keep PWM between 1 and 20 kHz.

## rp2040_board

1. **USB from a port or charger you can spare.** The pin 3V3 reads 3.3 V, and C4 has 1.1 V. The regulator stays cool.
2. **Hold BOOTSEL, press and release RESET.** A drive named RPI-RP2 appears on the computer. That proves the crystal, the USB pair
   and the 1.1 V in one go; it does not need the flash.
3. **Copy a blink program for GPIO25** (the Pico's LED pin). The LED proves the flash.
4. If the drive does not appear: 12 MHz at Y1 (with a x10 probe, at the side of R5), then the two 27 ohm resistors, then both 5.1k
   resistors at the USB socket; a cable from C to C gives no 5 V without them.
5. Do not feed the 5V pin while USB is plugged in.

## sensor_node

1. **Without the cell**, from the programmer: VDD, SWCLK, GND, SWDIO, NRST from the front to the back of J1, 3.0 to 3.3 V. The MCU
   answers as an STM32L011.
2. **The sensor** answers on I2C at address 0x44 (PA9 is the clock, PA10 the data).
3. **The LED** on PA3, about 1 mA.
4. **With the cell**, its + at the holder's end with the cut corner, and the programmer off: VDD reads the cell less 0.1 to 0.4 V.
5. Do not leave the programmer's supply on for long with the cell in: D2 blocks it, but its leakage at these voltages is not in its
   datasheet. Do not use the SHT40's heater.

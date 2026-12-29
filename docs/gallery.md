# Gallery: the test boards, as the programs show them

Every picture comes from a program this project uses, on boards that `pcba build` made at version 0.5.0. Nothing is drawn
or retouched by hand, only cropped, scaled and saved with fewer colours. **They are renders and screenshots, not
photographs: none of these boards has been manufactured.** What the boards were asked to be, their numbers and what nobody
has checked are in [acceptance.md](acceptance.md).

| Picture | Made by |
|---|---|
| Schematics | `kicad-cli sch export svg` |
| Copper | `kicad-cli pcb export svg`: front copper red, back copper blue, silkscreen yellow |
| 3D views | `kicad-cli pcb render` (`pcba render` gives the plain views from above and below) |
| Enclosures | the solids of the interference check, drawn by OpenCASCADE, the kernel inside build123d; the lid is lifted |
| Editor windows | KiCad 10.0.3 and Freerouting 1.9.0 |

Where a part seems to be missing in a 3D view (screw terminals, the USB receptacle, push buttons, the shunt), KiCad has no
3D model for it. The interference check uses a box of typical size there, which the enclosure pictures show.

## The programs

KiCad's schematic editor with the motor driver. Python wrote the circuit, and Copper drew the sheet:

![KiCad's schematic editor with the motor driver's schematic](images/kicad-schematic-editor.png)

KiCad's PCB editor with the RP2040 board. The bar at the bottom says 0 unrouted:

![KiCad's PCB editor with the routed RP2040 board](images/kicad-pcb-editor.png)

Freerouting on the example board, in its optimising passes. The USB pair in the middle was laid by a recipe and is locked:

![Freerouting's window with the example board routed](images/freerouting.png)

## Motor driver

12 V in, one brushed motor of up to 3 A, current measurement. Two layers, for JLCPCB
([board.py](../boards/motor_driver/board.py)).

![3D view of the motor driver](images/motor_driver-3d.png)

![Schematic of the motor driver](images/motor_driver-schematic.png)

![Copper of the motor driver](images/motor_driver-copper.png)

The enclosure model holds what has to come in from outside, in orange: the wires of both terminals and the jumper housings.
An opening that is too small would overlap with them. This picture and the schematic editor's above are of 2026-12-23, before the
board got its soft start.

![The motor driver in its opened enclosure](images/motor_driver-enclosure.png)

## Sensor node

Temperature and humidity, a coin cell on the back, two corners cut for the box's screw posts. Two layers, for PCBWay
([board.py](../boards/sensor_node/board.py)).

| Front | Back |
|---|---|
| ![Front of the sensor node](images/sensor_node-3d.png) | ![Back of the sensor node, with the coin cell holder](images/sensor_node-3d-back.png) |

![Schematic of the sensor node](images/sensor_node-schematic.png)

![Copper of the sensor node](images/sensor_node-copper.png)

![The sensor node in its opened enclosure](images/sensor_node-enclosure.png)

## RP2040 board

USB-C, 16 MB of flash, 30 GPIOs. Four layers with a ground plane and a 3.3 V plane, for JLCPCB
([board.py](../boards/rp2040_board/board.py)).

![3D view of the RP2040 board](images/rp2040_board-3d.png)

![Schematic of the RP2040, its flash and its crystal](images/rp2040_board-schematic-mcu.png)

![Schematic of the USB input and the regulator](images/rp2040_board-schematic-power.png)

![Schematic of the headers](images/rp2040_board-schematic-headers.png)

The two outer layers; the planes are between them:

<img src="images/rp2040_board-copper.png" alt="Copper of the RP2040 board" width="450">

![The RP2040 board in its opened enclosure](images/rp2040_board-enclosure.png)

## The example board

STM32F042 with USB-C and three LEDs ([examples/usb_led](../examples/usb_led/board.py)).

![3D view of the example board](images/usb_led-3d.png)

![Schematic of the example's microcontroller](images/usb_led-schematic-mcu.png)

![Schematic of the example's supply](images/usb_led-schematic-power.png)

<img src="images/usb_led-copper.png" alt="Copper of the example board" width="550">

The plug of a USB cable is in the model, in orange:

![The example board in its opened enclosure](images/usb_led-enclosure.png)

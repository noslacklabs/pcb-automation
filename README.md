# pcb-automation

Describe a circuit board in Python and get a KiCad project, a routed board and the files a board house needs, with every step
checked. You can write the description yourself or let an AI agent do it. **KiCad 10 is the only judge of correctness**: a board is
done when its report says `PASS`, whoever designed it.

## What comes out

Three boards that agents designed from a short request, built with one command each. They pass every gate; none has been
manufactured yet, so these are KiCad's 3D views and not photographs.

| Motor driver | RP2040 board | Sensor node, back |
|---|---|---|
| ![Motor driver](docs/images/motor_driver-3d.png) | ![RP2040 board](docs/images/rp2040_board-3d.png) | ![Sensor node with its coin cell holder](docs/images/sensor_node-3d-back.png) |

Their schematics, copper and enclosures: [docs/gallery.md](docs/gallery.md).

## Quickstart

**1. Get it.** You need [git](https://git-scm.com/downloads) and one of these two:

- **Docker** ([install](https://docs.docker.com/get-started/get-docker/)): nothing else. The first command builds an image with
  KiCad and every tool in it. It downloads about 2 GB, once, and takes some 9 GB of disk.
- **KiCad 10** on your machine ([install](https://www.kicad.org/download/)): then `./pcba setup` adds the rest beside it, in this
  folder only.

```
git clone https://github.com/noslacklabs/pcb-automation
cd pcb-automation
./pcba setup            # only with your own KiCad; leave it out with Docker
./pcba doctor           # says what is missing, if anything, and how to get it
```

On Windows the command is `pcba` in cmd and `.\pcba` in PowerShell.

**2. Build a board that is there.** A USB-C board with a microcontroller and three LEDs, in about a minute:

```
./pcba build examples/usb_led/board.py
```

The report ends with where everything is: the KiCad project in `.scratch/examples/usb_led/`, the gerbers, the parts list and the
placement file in `fab/` below it. Open `usb_led.kicad_pro` in KiCad to look at it, or make pictures of it:

```
./pcba render .scratch/examples/usb_led/usb_led.kicad_pcb
```

**3. Make your own.** This starts one that already passes, a header that powers an LED:

```
./pcba new blinky --plain
./pcba build boards/blinky/board.py
```

Everything about it is in `boards/blinky/board.py`. Change one thing at a time and build again. To add a second LED, for example,
put these lines into `design()`:

```python
    d.part('R2', 'Device:R', '1k', R0603, {1: '+5V', 2: 'LED_B'}, LCSC='C21190')
    d.part('D2', 'Device:LED', 'red', 'LED_SMD:LED_0603_1608Metric', {1: 'GND', 2: 'LED_B'}, LCSC='C2286')
```

and these into `layout(board)`:

```python
    board.put('D2', W - 6.0, H / 2 - 5)
    board.place_near('R2', *board.pad_xy('D2', 2))
```

What you need on the way:

```
./pcba find usb_c receptacle 16p                      a symbol or footprint in KiCad's libraries, by words
./pcba part Device:LED --footprint LED_SMD:LED_0603_1608Metric      its pins, by number, against the footprint's pads
./pcba parts "10k 0603"                               a part number that JLCPCB stocks
./pcba check boards/blinky/board.py                   what is wrong with the script, in a second
./pcba guide                                          the whole way from an idea to a finished board
```

`./pcba new blinky` without `--plain` also starts an enclosure, and the build then checks that the board fits into it.

**4. Before you order,** read the report. `PASS` means that KiCad finds no error, that the board is the one you described and that
the files are complete. It does not mean that the circuit does what you want. The report names what the script left out of the
checks and what a person has to look at.

## With an AI agent

Open this folder in Claude Code, Codex, Cursor, Gemini CLI, Copilot or any other agent that reads `AGENTS.md` or skills, and say what
you want: "Design a USB-C powered board with an ESP32-C3 and a temperature sensor, 40 by 30 mm." The agent finds the guide by itself.
An agent without a shell, like Claude Desktop, gets the same commands from the MCP server: [docs/agents.md](docs/agents.md) has the
settings for each.

An agent cannot pass a gate by loosening it: the rules KiCad judged by are compared with the ones written here, and whatever a board's
script leaves out of the checks stands in the report.

## What is checked

| Stage | What has to hold |
|---|---|
| check | the script has no unknown name, asks for nothing the engine cannot do and nothing the board house cannot make |
| schematic | KiCad's electrical rules; KiCad's netlist is the declared one, pin for pin; part numbers and ratings |
| layout | every part is placed; KiCad's design rules; no difference from the schematic |
| route | no open connection, no rule broken, hand-laid copper untouched, copper wide enough for the declared currents |
| fab | the pack for the board house is complete, consistent and in the right place |
| interference | the board and everything that plugs into it fit into the enclosure's CAD model |

[docs/supported-boards.md](docs/supported-boards.md) says what the engine can and cannot do, and what nobody checks: impedance, radio,
heat, and whether the circuit is the right one. JLCPCB is the default board house; PCBWay and OSH Park are there too.

## Status

Version 0.6.0.dev0. Three boards of different kinds, designed by fresh agents from a short request, pass every gate
([docs/acceptance.md](docs/acceptance.md)); their circuits have been compared with the datasheets, which found five mistakes, all
corrected ([docs/datasheets.md](docs/datasheets.md)); [docs/first-power.md](docs/first-power.md) says how to try the first one. A 436-part board passes too. **None of them has been manufactured.**

Tested with KiCad 10.0.4: in the Docker image on Linux, and with `./pcba setup` on Linux, Windows and macOS, by building boards on every
push ([boards.yml](.github/workflows/boards.yml)). The image is for x86-64, so Docker on an ARM machine emulates it, which is slower: use
`./pcba setup` there.

## More

- [docs/setup.md](docs/setup.md): setup in detail, settings, Freerouting, what to do when something does not work
- [docs/agents.md](docs/agents.md): settings for AI agents, the JSON answers, the MCP server
- [docs/how-it-works.md](docs/how-it-works.md): the pipeline stage by stage, the modules, how a board is declared and laid out
- [docs/development.md](docs/development.md): working on the engine, its tests
- [docs/bench.md](docs/bench.md), [docs/evaluation.md](docs/evaluation.md) and the status notes ([1](docs/status-phase1.md),
  [2](docs/status-phase2.md), [3](docs/status-phase3.md), [4](docs/status-phase4.md), [5](docs/status-phase5.md),
  [6](docs/status-phase6.md)): how it came to be

## License

Apache-2.0 ([LICENSE](LICENSE), [NOTICE](NOTICE)), copyright 2026 NoSlack Labs. It covers the code, the example boards
and the docs. KiCad and its libraries, Copper, Freerouting and build123d are not in this repository and keep their own
licences.

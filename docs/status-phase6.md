# Phase 6 status: easy for anyone to use

2026-12-30, version 0.6.0.dev0: on the branch, not released. The aim: a new user, with any AI agent or none, goes from nothing to a
passing board by following the one page of the [README](../README.md).

## What a new user can do now

| Before | Now |
|---|---|
| Setup by hand in four steps, for Windows first; `doctor` said OK without Copper and the CAD kernel | `./pcba` with Docker, or `./pcba setup` on your own KiCad, on Linux, Windows and macOS. `doctor` fails when a build would, and says how to get what is missing |
| No way to start a board but to copy the example | `pcba new <name>`, with or without an enclosure: it passes as it is |
| 1.9 minutes for a first board, 1.8 for the example | 0.5 and 0.9 on the same machine, with the same tracks, BOM, placement and drill files |
| The guide was inside the Claude Code skill | One guide, `pcba guide`, for every agent and for people. `AGENTS.md` and the skill point to it. Every command answers in JSON. An MCP server serves agents without a shell |
| An agent could loosen a rule in a generated file, and nobody saw it | The rules KiCad judged by are compared with the ones written here after each stage, a board changed after routing does not reach the fab pack, and the report lists what a script leaves out of the checks |
| Straight edges only, no cut-outs, 2 or 4 layers, one ground | Rounded, sloped and round outlines, slots and cut-outs, 6 layers, a second ground with its own part of the board |
| GitHub ran only the tests that need no KiCad | `.github/workflows/boards.yml` follows the quickstart, sets up on three systems and runs every KiCad test on each push |

## Trying it as a new user

From an empty folder, the README's own request ("a USB-C powered board with an ESP32-C3 and a temperature sensor, 40 by 30 mm") became
a script of 22 parts with the look-ups of `pcba` alone. It passed every gate on its first build, in 0.8 minutes. The circuit has not
been compared with the datasheets, so the board is not in this repository.

## What the first runs on other systems found

- **Windows**: a bare `exit /b` inside brackets turned a failed check into exit code 0. The launcher now names the code, and the
  workflow builds a board that has to fail.
- **macOS**: KiCad brings Python 3.9 there, older than the engine needs. Setup gives the engine a newer one, and KiCad's own does only
  the jobs that need KiCad. Copper 1.1.0, told which `kicad-cli` to use, finds neither the libraries nor the Python of a KiCad.app; the
  adapter corrects that (`copper.see_the_whole_app`). It is the third Copper defect found here, and has not been reported either.
- **A KiCad nobody has opened yet** has no library tables. The engine uses KiCad's own; it no longer writes them into the user's settings,
  which KiCad would have taken for its first start.
- A script changed twice within a second could run as it was before: Python's cache goes by size and whole seconds.

## Checks shown to fail on a broken input (new in this phase)

| Broken input | Caught by |
|---|---|
| A severity, an exclusion or a minimum changed in the project file, a custom rule that switches a check off | layout and route |
| A board file changed after the route stage judged it | fab |
| `constraints.json` older than the enclosure script | check |
| A cut-out lost on the way, or one nobody asked for | fab |
| A track across a slot, a part over a cut-out | layout (KiCad's DRC) |
| A cut-out with square corners, too narrow, outside the board, or meeting another | check |
| Two grounds that meet in a second place | layout (KiCad's DRC) |
| A second ground without an area, two areas that overlap | check |

## Decisions taken without you, easy to change

- **Docker builds the image on your machine**; no image is published. A published one would save about two minutes on the first run.
- **The version is 0.6.0.dev0** until you release it.
- **The new test boards stay in `tests/boards/`**, not among the examples.

## Not done

- Nothing has been manufactured. The Freerouting and ic-tester tests did not run in this phase; both need files that are not here.
- The agents' own apps (Cursor, Codex, Claude Desktop and others) were not started. The MCP server was tried with the protocol's official
  Python client.
- Docker on Windows and on a Mac was not tried.
- On ARM machines the image runs in emulation: use `./pcba setup` there.

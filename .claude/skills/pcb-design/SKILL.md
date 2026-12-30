---
name: pcb-design
description: Design a PCB in this repository, from a one-line request to a board KiCad passes, with gerbers, BOM, CPL and a board STEP checked against its enclosure. Use when asked to design, build, change or check a board here ("a USB-C board with an STM32 and LEDs", "add a part", "why does the build fail"), or to run `pcba build` / `pcba bench`.
---

# Designing a board

The guide is the same for every agent and lives in one place. Read it now, whole, and follow it:

- `src/pcb_automation/guide/design.md` (or `./pcba guide`): the flow from a request to a passing board, the gates, and what to do
  when one fails.
- `src/pcb_automation/guide/reference.md` (or `./pcba guide reference`): every call and name a board script can use. Read it when
  you write the script.
- `docs/supported-boards.md` (or `./pcba guide supported`): what the engine can do, cannot do and does not check. Read it before you
  promise anything.

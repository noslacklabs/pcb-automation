# For coding agents

Read by Codex, Cursor, OpenCode, Gemini CLI, Copilot, Claude Code (through `CLAUDE.md`) and other agents that open this
repository. People: see [README.md](README.md).

This repository turns a board described in Python into a KiCad 10 project, a routed board and a fab pack, and lets KiCad judge
every step. One command does everything: `./pcba` (Windows: `pcba`). Every command below answers in JSON with `--json`; exit code 0
is passed, 1 a failed check, 2 "could not run".

## Designing or changing a board

1. `./pcba doctor`: must exit 0. If not, tell the user what it says is missing and stop.
2. `./pcba guide`: read all of it before you start. It is the flow, the gates, and what to do when one fails.
   `./pcba guide reference` has every call a board script can use, `./pcba guide supported` what the engine cannot do.
3. `./pcba new <name>`, then edit `boards/<name>/`, then `./pcba check` and `./pcba build boards/<name>/board.py` until the verdict
   is `PASS`. A small board takes about a minute.
4. Report from the build's answer: the verdict, where the fab pack is, everything under `left_out_of_the_checks` and
   `to_verify_by_a_person`.

A gate that fails is answered by changing the board, never by changing the check: not the engine, not the fab's numbers, not a
generated KiCad file, not a test.

## Changing the engine

- `src/pcb_automation/` is the package. The table in the README says what each module does; each one starts with a description.
- Plain tests need only Python and pytest: `python -m pytest -m "not kicad and not copper and not cad"`. The others need the full
  environment and are skipped without it: see "Tests" in [docs/development.md](docs/development.md).
- Every check has a test in which a deliberately broken input fails it. A new check needs one too.
- KiCad decides. Copper is only called through `copper.py`, KiCad's Python only through `worker.py`.
- The guide is in one place, `src/pcb_automation/guide/`. The Claude Code skill and this file point to it; do not copy from it.
- No machine paths, credentials or personal data in committed files.

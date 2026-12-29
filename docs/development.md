# Working on the engine

```
./pcba setup
uv pip install --python .venv "pytest>=8"          # or: .venv/bin/python -m pip install "pytest>=8"
.venv/bin/python -m pytest                         # Windows: .venv/Scripts/python
```

## Tests

- Plain tests need only Python and pytest: `python -m pytest -m "not kicad and not copper and not cad"` after
  `python -m pip install -e ".[dev]"`. They run on every push, on Linux and Windows.
- `cad` tests need build123d, `kicad` tests KiCad's programs and libraries. They are skipped where these are missing.
- `copper` tests build boards through every stage and let KiCad and the CAD kernel judge them: the example, the templates, the boards
  in `boards/` and the small ones in `tests/boards/`, each with deliberate faults that have to fail. They take most of the time; run
  single files side by side.
- The Freerouting test is skipped when Freerouting is not configured. `test_ic_tester.py` reads a checkout of a board that is not
  public (`[boards.ic_tester] repo`) and is skipped without one; it never writes there.

In the Docker image, which has no pytest:

```
docker run --rm --user root -v "$PWD:/work" -e PYTHONPATH=/work/src --entrypoint sh pcb-automation -c 'uv pip install --python /opt/pcba-env "pytest>=8" && /opt/pcba-env/bin/python -m pytest'
```

`.github/workflows/boards.yml` does that on GitHub: it builds the image, follows the quickstart and runs the tests that need KiCad.

## Rules of the project

- KiCad 10 decides: ERC, DRC and the netlist are read from `kicad-cli`, not from any other tool's report.
- Every check is shown to fail on a broken input at least once (the mutation tests).
- Scripts are the source of truth. Anything decided in a GUI session is written back into code or data.
- No machine paths, credentials or personal data in committed files.

## Layout

```
pcba, pcba.cmd        the command, for Linux and macOS and for Windows
scripts/setup.py      what `pcba setup` runs; requirements/ has the pinned packages, Dockerfile the image
src/pcb_automation/   the package; guide/ is the guide for every agent, templates/ what `pcba new` starts from
examples/usb_led/     the example board (intent, enclosure model, constraints, expected netlist, layout)
boards/               the three acceptance boards, and ic_tester/, built from an ic-tester checkout
.claude/skills/       the Claude Code skill: it points to the guide
tests/                pytest
eval/phase0/          the phase 0 experiment scripts (kept as a record; not part of the package)
docs/                 the documentation, evaluation and status notes
```

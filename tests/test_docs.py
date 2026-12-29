"""The docs: every command they show exists, every file they point to is there, and the guide is in one place."""

import re
import shlex
from pathlib import Path

import pytest

from pcb_automation import __main__ as cli

ROOT = Path(__file__).resolve().parents[1]
CURRENT = [f for f in (ROOT / 'README.md', ROOT / 'AGENTS.md', *sorted((ROOT / 'docs').glob('*.md')), *sorted((ROOT / 'src').rglob('*.md')),
                       *sorted((ROOT / '.claude').rglob('*.md'))) if not re.match(r'(status-phase|plan-|evaluation)', f.name)]
COMMAND = re.compile(r'(?:^\s*|`)(?:\./|\.\\)?pcba ([a-z][^`\n]*)', re.M)


def commands(text):
    for m in COMMAND.finditer(text):
        line = re.split(r'\s{2,}|\s#|\s\(|;| \|', m.group(1))[0]
        if '...' not in line:                       # "`pcba part ... --footprint`" is prose
            yield line.replace('<name>', 'x').strip()


@pytest.mark.parametrize('file', CURRENT, ids=lambda f: str(f.relative_to(ROOT)))
def test_every_command_shown_exists(file):
    parser = cli._parser()
    for line in commands(file.read_text(encoding='utf-8')):
        words = shlex.split(re.sub(r'<[^>]+>', 'X', line))
        if words[0] in ('setup', 'help', 'is'):
            continue
        try:
            parser.parse_args(words)
        except SystemExit:
            # a command named without what it needs ("`pcba part` prints ...") is a name, not a line to type
            assert all(w.startswith('--') for w in words[1:]) and words[0] in parser._subparsers._group_actions[0].choices, f'{file.name}: pcba {line}'


@pytest.mark.parametrize('file', CURRENT, ids=lambda f: str(f.relative_to(ROOT)))
def test_every_link_to_a_file_leads_somewhere(file):
    for target in re.findall(r'\]\((?!https?:|#|mailto:)([^)#\s]+)', file.read_text(encoding='utf-8')):
        assert (file.parent / target).exists(), f'{file.name}: {target}'


@pytest.mark.copper
def test_the_quickstarts_change_to_the_new_board_passes(tmp_path):
    """README, step 3: the lines it tells a new user to add, added to the board it tells them to start."""
    from pcb_automation import pipeline, start
    blocks = re.findall(r'```python\n(.*?)```', (ROOT / 'README.md').read_text(encoding='utf-8'), re.S)
    assert len(blocks) == 2 and 'd.part' in blocks[0] and 'board.put' in blocks[1]
    start.create('blinky', tmp_path, plain=True)
    script = tmp_path / 'blinky' / 'board.py'
    text = script.read_text(encoding='utf-8').replace('    d.volts(', blocks[0] + '    d.volts(').replace("    board.text('5V'", blocks[1] + "    board.text('5V'")
    script.write_text(text, encoding='utf-8')
    report = pipeline.run(script, out=tmp_path / 'out')
    assert report['ok'], pipeline.summary(report)
    assert report['stages']['schematic']['parts'] == 6


def test_the_guide_is_in_one_place():
    """The skill and AGENTS.md point to it: a copy would drift."""
    guide = {line.strip() for line in (ROOT / 'src/pcb_automation/guide/design.md').read_text(encoding='utf-8').splitlines() if len(line) > 60}
    for file in (ROOT / 'AGENTS.md', ROOT / '.claude/skills/pcb-design/SKILL.md'):
        text = file.read_text(encoding='utf-8')
        assert 'pcb_automation/guide/design.md' in text or './pcba guide' in text
        assert not [line for line in text.splitlines() if line.strip() in guide]
    assert (ROOT / 'CLAUDE.md').read_text(encoding='utf-8').strip() == '@AGENTS.md'


def test_the_guides_can_be_printed(capsys):
    for topic, start in (('design', '# Designing a board'), ('reference', '# pcb-automation reference'), ('supported', '# What the engine supports')):
        assert cli.main(['guide', topic]) == 0 and capsys.readouterr().out.startswith(start)

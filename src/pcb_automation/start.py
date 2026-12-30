"""`pcba new <name>`: a new board from a template that passes every gate, ready to be changed.

    pcba new blinky             boards/blinky/ with board.py, enclosure.py and constraints.json
    pcba new blinky --plain     boards/blinky/board.py alone: a board without an enclosure
"""

import re
from pathlib import Path

TEMPLATES = Path(__file__).resolve().parent / 'templates'
NAME = re.compile(r'[a-z][a-z0-9_]{0,39}$')
_TITLE = 'Header-powered LED'


class StartError(ValueError):
    pass


def create(name, folder='boards', plain=False, title=None):
    """Copy a template to `folder`/`name` under its own name. Nothing that is there already is touched. Returns the files."""
    if not NAME.match(name):
        raise StartError(f'{name!r} is no name for a board: lower-case letters, digits and underscores, a letter first '
                         '(it becomes the folder and the KiCad project)')
    title = title or name.replace('_', ' ').capitalize()
    if any(c in title for c in '\\\'"\n'):
        raise StartError('the title must be one line without quotes or backslashes')
    source, target = TEMPLATES / ('plain' if plain else 'boxed'), Path(folder) / name
    if target.exists():
        raise StartError(f'{target} exists already: choose another name, or delete that folder yourself')
    target.mkdir(parents=True)
    written = []
    for file in sorted(source.iterdir()):
        if file.suffix not in ('.py', '.json'):
            continue
        text = file.read_text(encoding='utf-8')
        if file.name == 'board.py':
            text = re.sub(r"Design\('template_\w+'", f"Design('{name}'", text).replace(_TITLE, title)
            text = re.sub(r'^""".*?"""', f'"""{title}. Started from a template that passes every gate: change it part by part.\n\n'
                          f'    pcba build {(target / "board.py").as_posix()}\n\n'
                          '`pcba guide` walks through the names below, `pcba guide reference` lists all of them.\n"""', text, count=1, flags=re.S)
        (target / file.name).write_text(text, encoding='utf-8', newline='\n')
        written.append(str(target / file.name))
    return written

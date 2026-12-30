"""`pcba new`: a board from a template, under its own name, that the check stage has nothing to say about."""

import json

import pytest

from pcb_automation import __main__ as cli
from pcb_automation import mech, pipeline, scope, start


@pytest.mark.parametrize('plain', [False, True])
def test_a_new_board_has_its_own_name_and_a_clean_check(tmp_path, plain, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert cli.main(['new', 'my_board', '--title', 'My first board', *(['--plain'] if plain else [])]) == 0
    folder = tmp_path / 'boards' / 'my_board'
    assert sorted(f.name for f in folder.iterdir()) == (['board.py'] if plain else ['board.py', 'constraints.json', 'enclosure.py'])
    board = pipeline.Board(folder / 'board.py', tmp_path)
    assert board.name == 'my_board' and board.design.title == 'My first board'
    report = scope.check(board, pipeline.STAGES)
    assert report['ok'] and report['problems'] == report['unproven'] == report['notes'] == []
    assert any('No enclosure model' in line for line in report['relaxed']) == plain
    assert 'template' not in (folder / 'board.py').read_text(encoding='utf-8').split('"""')[2]


def test_nothing_that_is_there_is_touched(tmp_path):
    (tmp_path / 'mine').mkdir()
    with pytest.raises(start.StartError, match='exists already'):
        start.create('mine', tmp_path)
    assert list((tmp_path / 'mine').iterdir()) == []


@pytest.mark.parametrize('name', ['', 'Board', '1st', 'a-b', '../x', 'a/b', 'x' * 41])
def test_a_name_has_to_do_for_a_folder_and_a_project(tmp_path, name):
    with pytest.raises(start.StartError, match='no name for a board'):
        start.create(name, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_title_cannot_end_the_string_it_goes_into(tmp_path):
    with pytest.raises(start.StartError, match='one line'):
        start.create('a', tmp_path, title="x') or evil('")


# Mutation: a number of the enclosure changed, and constraints.json did not.
def test_constraints_older_than_the_enclosure_are_refused_and_the_command_mends_them(tmp_path, capsys):
    start.create('box', tmp_path)
    script = tmp_path / 'box' / 'board.py'
    enclosure = tmp_path / 'box' / 'enclosure.py'
    enclosure.write_text(enclosure.read_text(encoding='utf-8').replace('ENC_L, ENC_W = 30.0, 24.0', 'ENC_L, ENC_W = 40.0, 24.0'), encoding='utf-8')
    assert cli.main(['check', str(script)]) == 1
    assert 'constraints.json is not what the enclosure script gives now' in capsys.readouterr().out
    assert cli.main(['constraints', str(script), '--json']) == 0
    assert json.loads(capsys.readouterr().out)['ok'] and cli.main(['check', str(script)]) == 0
    assert max(x for x, _ in mech.load(tmp_path / 'box' / 'constraints.json')['outline']) == 37.5


def test_a_board_with_its_constraints_in_the_script_has_no_file_to_write(tmp_path, capsys):
    start.create('flat', tmp_path, plain=True)
    assert cli.main(['constraints', str(tmp_path / 'flat' / 'board.py')]) == 2
    assert 'in the script itself' in capsys.readouterr().out

import os

import pytest

from pcb_automation import config


@pytest.fixture
def clean(monkeypatch, tmp_path):
    """An empty working directory with none of our environment variables set."""
    for name in (*config.ENV.values(), 'PCBA_LOCAL'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / 'local.toml').write_text('', encoding='utf-8')
    monkeypatch.setenv('PCBA_LOCAL', str(tmp_path / 'local.toml'))     # no local.toml of a parent folder is picked up
    return tmp_path


def write_local(folder, text):
    (folder / 'local.toml').write_text(text, encoding='utf-8')


def test_value_comes_from_local_toml(clean):
    write_local(clean, '[freerouting]\njar = "tools/freerouting.jar"\n')
    assert config.setting('freerouting', 'jar') == 'tools/freerouting.jar'


def test_environment_variable_wins(clean, monkeypatch):
    write_local(clean, '[freerouting]\njar = "from-file.jar"\n')
    monkeypatch.setenv('FREEROUTING_JAR', 'from-env.jar')
    assert config.setting('freerouting', 'jar') == 'from-env.jar'


def test_home_is_expanded(clean):
    write_local(clean, '[freerouting]\njar = "~/freerouting.jar"\n')
    assert config.setting('freerouting', 'jar') == os.path.expanduser('~/freerouting.jar')


def test_local_toml_is_found_in_a_parent_folder(clean, monkeypatch):
    write_local(clean, '[scratch]\ndir = "out"\n')
    deep = clean / 'a' / 'b'
    deep.mkdir(parents=True)
    monkeypatch.delenv('PCBA_LOCAL')
    monkeypatch.chdir(deep)
    assert config.local_file() == clean / 'local.toml'
    assert config.scratch_dir() == (clean / 'out').resolve()        # relative to local.toml, not to the cwd


def test_a_named_local_file_must_exist(clean, monkeypatch):
    monkeypatch.setenv('PCBA_LOCAL', str(clean / 'elsewhere.toml'))
    with pytest.raises(config.ConfigError, match='does not exist'):
        config.setting('scratch', 'dir')


def test_missing_setting_has_a_default_and_require_raises(clean):
    assert config.setting('freerouting', 'jar') is None
    assert config.setting('scratch', 'dir', '.scratch') == '.scratch'
    with pytest.raises(config.ConfigError, match='FREEROUTING_JAR'):
        config.require('freerouting', 'jar')


def test_a_board_script_has_its_own_table(clean, monkeypatch):
    assert config.board('my_board', 'repo', required=False) is None
    with pytest.raises(config.ConfigError, match=r'\[boards.my_board\] repo .* or MY_BOARD_REPO'):
        config.board('my_board', 'repo')
    write_local(clean, '[my_board]\nrepo = "old"\n')                       # where it was before phase 5
    assert config.board('my_board', 'repo') == 'old'
    write_local(clean, '[my_board]\nrepo = "old"\n[boards.my_board]\nrepo = "~/new"\n')
    assert config.board('my_board', 'repo') == os.path.expanduser('~/new')
    monkeypatch.setenv('MY_BOARD_REPO', 'env')
    assert config.board('my_board', 'repo') == 'env'


def test_kicad_folder_without_kicad_cli_is_an_error(clean, monkeypatch):
    monkeypatch.setenv('KICAD_BIN', str(clean))
    with pytest.raises(config.ConfigError, match='no kicad-cli'):
        config.kicad_cli()


def test_a_worker_on_an_old_python_gets_the_settings_from_its_caller(clean, monkeypatch):
    """Mutation: Python 3.9 has no tomllib; the settings of local.toml would be missing there without a word."""
    monkeypatch.setattr(config, 'tomllib', None)
    monkeypatch.setenv('PCBA_SETTINGS', '{"kicad": {"bin": "/k"}}')
    assert config.setting('kicad', 'bin') == '/k'
    monkeypatch.delenv('PCBA_SETTINGS')
    assert config.setting('kicad', 'bin') is None

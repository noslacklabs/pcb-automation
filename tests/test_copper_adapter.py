"""The parts of the Copper adapter that need neither Copper nor KiCad."""

import tempfile
from pathlib import Path

import pytest

from pcb_automation import copper


@pytest.fixture
def seeded(monkeypatch):
    monkeypatch.setattr(tempfile, 'mkdtemp', tempfile.mkdtemp)      # restored after the test
    copper.seed_probe_configs('10.0')


def test_copper_probe_folders_get_empty_library_tables(seeded):
    folder = Path(tempfile.mkdtemp(prefix='copper-kicad-probe-'))
    assert (folder / '10.0' / 'sym-lib-table').read_text(encoding='utf-8').startswith('(sym_lib_table')
    assert (folder / '10.0' / 'fp-lib-table').read_text(encoding='utf-8').startswith('(fp_lib_table')


def test_other_temporary_folders_are_left_alone(seeded):
    assert list(Path(tempfile.mkdtemp(prefix='something-else-')).iterdir()) == []
    assert list(Path(tempfile.mkdtemp()).iterdir()) == []


def test_seeding_twice_wraps_once(seeded):
    wrapped = tempfile.mkdtemp
    copper.seed_probe_configs('10.0')
    assert tempfile.mkdtemp is wrapped


def test_a_missing_copper_is_reported_with_a_code(monkeypatch):
    monkeypatch.setattr(copper, 'installed_version', lambda: None)
    with pytest.raises(copper.CopperError) as error:
        copper.prepare()
    assert error.value.code == 'NOT_INSTALLED'


def test_another_copper_version_is_refused(monkeypatch):
    monkeypatch.setattr(copper, 'installed_version', lambda: '1.2.0')
    with pytest.raises(copper.CopperError, match='1.2.0') as error:
        copper.prepare()
    assert error.value.code == 'WRONG_VERSION'


@pytest.mark.copper
def test_copper_sees_the_whole_app_on_macos(tmp_path, monkeypatch):
    """Mutation: without the correction Copper finds no libraries and no Python in a KiCad.app whose kicad-cli it is given."""
    from copper_kicad.kicad import env
    app = tmp_path / 'KiCad.app'
    cli, python = app / 'Contents' / 'MacOS' / 'kicad-cli', app / 'Contents/Frameworks/Python.framework/Versions/3.9/bin/python3'
    for f in (cli, python, app / 'Contents' / 'SharedSupport' / 'symbols' / 'Device.kicad_sym'):
        f.parent.mkdir(parents=True)
        f.write_text('', encoding='utf-8')
    monkeypatch.setattr(env, 'IS_MAC', True)
    monkeypatch.setattr(env, 'IS_WIN', False)
    monkeypatch.setenv('COPPER_KICAD_CLI', str(cli))
    plain = getattr(env._mk, '_pcba_plain', env._mk)
    monkeypatch.setattr(env, '_mk', plain)
    assert env._candidates()[0].share is None and env._candidates()[0].python is None         # Copper by itself
    copper.see_the_whole_app()
    found = env._candidates()[0]
    assert found.share == app / 'Contents' / 'SharedSupport' and found.python == python

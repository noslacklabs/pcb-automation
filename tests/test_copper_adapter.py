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

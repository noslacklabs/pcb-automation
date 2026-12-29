"""The doctor: what is missing is named with a way to get it, and its exit code is no longer 0 then."""

import json

import pytest

from pcb_automation import __main__ as cli
from pcb_automation import config, copper, doctor


@pytest.fixture
def nothing(monkeypatch, tmp_path):
    """A machine with Python and nothing else."""
    def missing(*_, **__):
        raise config.ConfigError('not here')
    for name in ('kicad_cli', 'kicad_python', 'cad_python'):
        monkeypatch.setattr(config, name, missing)
    monkeypatch.setattr(copper, 'installed_version', lambda: None)
    monkeypatch.setenv('PCBA_SCRATCH', str(tmp_path / 'out'))
    return tmp_path


def test_a_bare_machine_fails_and_every_missing_thing_has_a_way_to_get_it(nothing, capsys):
    assert cli.main(['doctor', '--json']) == 1
    report = json.loads(capsys.readouterr().out)
    missing = {c['name']: c for c in report['checks'] if c['required'] and not c['ok']}
    assert not report['ok'] and set(missing) == {'KiCad', 'KiCad in Python', 'Copper', 'CAD kernel'}
    assert all('setup' in c['fix'] or 'kicad.org' in c['fix'] for c in missing.values())
    assert cli.main(['doctor']) == 1
    out = capsys.readouterr().out
    assert 'A build would stop: missing KiCad, KiCad in Python, Copper, CAD kernel.' in out


# Mutation: the doctor used to answer 0 with Copper missing, and the build then failed.
@pytest.mark.parametrize('version', [None, '1.0.0', '1.2.0'])
def test_another_copper_than_the_pinned_one_is_not_enough(nothing, monkeypatch, version):
    monkeypatch.setattr(copper, 'installed_version', lambda: version)
    found = next(c for c in doctor.checks() if c['name'] == 'Copper')
    assert not found['ok'] and found['required'] and copper.PINNED in found['fix']


def test_a_folder_that_cannot_be_written_is_found(nothing, monkeypatch):
    (nothing / 'file').write_text('', encoding='utf-8')
    monkeypatch.setenv('PCBA_SCRATCH', str(nothing / 'file' / 'below'))
    assert not next(c for c in doctor.checks() if c['name'] == 'Output folder')['ok']


def test_freerouting_is_only_an_offer(nothing):
    offer = next(c for c in doctor.checks() if c['name'] == 'Freerouting')
    assert not offer['required']


@pytest.mark.copper
@pytest.mark.cad
def test_a_complete_machine_passes(capsys):
    assert cli.main(['doctor', '--json']) == 0
    report = json.loads(capsys.readouterr().out)
    assert report['ok'] and all(c['ok'] for c in report['checks'] if c['required'])

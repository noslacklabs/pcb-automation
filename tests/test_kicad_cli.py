"""kicad-cli itself, and the KiCad 10.0.3 defect the Copper adapter works around (docs/evaluation.md, F1)."""

import os

import pytest

from pcb_automation import kicad

pytestmark = pytest.mark.kicad


def test_kicad_10_answers():
    assert kicad.version().startswith('10.')


def test_a_failing_command_raises_with_kicad_s_output(tmp_path):
    with pytest.raises(kicad.KiCadError, match='failed'):
        kicad.netlist(tmp_path / 'no-such.kicad_sch')


def _with_config_home(folder):
    return {**os.environ, 'KICAD_CONFIG_HOME': str(folder)}


def test_kicad_cli_runs_with_seeded_library_tables(tmp_path):
    """What the adapter's shim sets up for Copper's probe: a config folder with two empty library tables."""
    series = '.'.join(kicad.version().split('.')[:2])
    cfg = tmp_path / series
    cfg.mkdir()
    (cfg / 'sym-lib-table').write_text('(sym_lib_table\n\t(version 7)\n)\n', encoding='utf-8')
    (cfg / 'fp-lib-table').write_text('(fp_lib_table\n\t(version 7)\n)\n', encoding='utf-8')
    assert kicad.run('version', env=_with_config_home(tmp_path)).stdout.strip().startswith('10.')


def test_kicad_10_0_3_crashes_on_an_empty_config_folder(tmp_path):
    """F1. When this test starts to fail, KiCad has been fixed and the shim in copper.py can go."""
    if kicad.version() != '10.0.3':
        pytest.skip('only KiCad 10.0.3 is known to have the defect')
    with pytest.raises(kicad.KiCadError):
        kicad.run('version', env=_with_config_home(tmp_path))

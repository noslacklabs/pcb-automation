"""Shared fixtures, and the rule that `kicad` / `copper` tests are skipped where the tools are missing."""

import importlib.util
import sys
from pathlib import Path

import pytest

from pcb_automation import config, copper

ROOT = Path(__file__).resolve().parents[1]


def _kicad_missing():
    try:
        config.kicad_cli()
        return None
    except config.ConfigError as error:
        return str(error)


def pytest_collection_modifyitems(config, items):
    no_kicad = _kicad_missing()
    found = copper.installed_version()
    no_copper = no_kicad or (None if found == copper.PINNED else f'Copper {copper.PINNED} is not installed (found: {found})')
    no_cad = None if importlib.util.find_spec('build123d') else 'build123d is not installed (the cad extra)'
    for item in items:
        if 'cad' in item.keywords and no_cad:
            item.add_marker(pytest.mark.skip(reason=no_cad))
        if 'copper' in item.keywords and no_copper:
            item.add_marker(pytest.mark.skip(reason=no_copper))
        elif 'kicad' in item.keywords and no_kicad:
            item.add_marker(pytest.mark.skip(reason=no_kicad))


def load_example(name):
    """Import examples/<name>/board.py (the examples are scripts, not a package)."""
    spec = importlib.util.spec_from_file_location(f'example_{name}', ROOT / 'examples' / name / 'board.py')
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def usb_led():
    return load_example('usb_led')

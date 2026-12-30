"""The setup script, the launchers and the image: pinned alike, and the script says what stopped it. What only a run can show
(the packages, KiCad's Python) is shown by `pcba doctor` after it."""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pcb_automation import copper, doctor

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def setup():
    spec = importlib.util.spec_from_file_location('pcba_setup', ROOT / 'scripts' / 'setup.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_every_package_is_pinned_with_a_hash_and_the_versions_agree():
    cad, wheel = ((ROOT / 'requirements' / f).read_text(encoding='utf-8') for f in ('cad.txt', 'copper.txt'))
    entries = re.split(r'\n(?=[a-z])', re.sub(r'^#.*\n', '', cad, flags=re.M).strip())
    assert len(entries) > 50 and all('==' in e.split('\n')[0] and '--hash=sha256:' in e for e in entries)
    project = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    assert f'build123d=={doctor.pinned_cad()}' in project
    assert f'copper_kicad-{copper.PINNED}-py3' in wheel and f'copper_kicad-{copper.PINNED}-py3' in project
    assert re.search(r'sha256:([0-9a-f]{64})', wheel).group(1) in project
    for line in (ROOT / 'Dockerfile').read_text(encoding='utf-8').splitlines():
        if line.startswith('FROM') or '--from=' in line:
            assert re.search(r'@sha256:[0-9a-f]{64}', line), line


def test_a_python_without_kicad_is_refused_with_the_ways_out(setup, capsys):
    if subprocess.run([sys.executable, '-c', 'import pcbnew'], capture_output=True).returncode == 0:
        pytest.skip('this Python has pcbnew')
    assert setup.main(['--python', sys.executable, '--venv', 'nowhere']) == 1
    err = capsys.readouterr().err
    assert 'has no pcbnew' in err and 'kicad.org' in err and 'Docker' in err and not Path('nowhere').exists()


# Mutation: KiCad 9, and a KiCad 10 whose Python is too old, are named for what they are.
@pytest.mark.skipif(os.name == 'nt', reason='the stand-in is a shell script')
@pytest.mark.parametrize('answer, says', [('3.11 9.0.4', 'belongs to KiCad 9.0.4'), ('3.8 10.0.4', 'is Python 3.8; 3.9 or newer')])
def test_the_wrong_kicad_is_named(setup, tmp_path, answer, says):
    fake = tmp_path / 'python3'
    fake.write_text(f'#!/bin/sh\necho {answer}\n', encoding='utf-8')
    fake.chmod(0o755)
    with pytest.raises(setup.SetupError, match=says):
        setup.kicad_python(str(fake))
    fake.write_text('#!/bin/sh\necho 3.11 10.0.4\n', encoding='utf-8')
    assert setup.kicad_python(str(fake)) == (str(fake), '10.0.4', '3.11')


# Mutation: the environment of a KiCad whose Python is too old for the engine (macOS) would be made on that Python.
def test_the_engine_gets_another_python_where_kicads_is_too_old(setup, tmp_path, monkeypatch, capsys):
    done = []
    monkeypatch.setattr(setup, 'kicad_python', lambda named: ('/kicad/python3', '10.0.4', '3.9'))
    monkeypatch.setattr(setup, 'run', lambda *command: done.append(list(map(str, command))))
    monkeypatch.setattr(setup, 'link', lambda venv: None)
    monkeypatch.setattr(setup.shutil, 'which', lambda name: '/bin/uv' if name == 'uv' else None)
    args = ['--venv', str(tmp_path / 'v'), '--no-doctor', '--no-cad']
    assert setup.main(args) == 0
    assert done[0][-2:] == ['--python', '3.13'] and '--system-site-packages' not in done[0]
    monkeypatch.setattr(setup.shutil, 'which', lambda name: None)
    assert setup.main(args) == 1 and 'Install uv' in capsys.readouterr().err
    monkeypatch.setattr(setup, 'kicad_python', lambda named: ('/kicad/python3', '10.0.4', '3.11'))
    monkeypatch.setattr(setup.shutil, 'which', lambda name: '/bin/uv' if name == 'uv' else None)
    done.clear()
    assert setup.main(args) == 0 and done[0][-3:] == ['--python', '/kicad/python3', '--system-site-packages']


def test_the_script_and_the_worker_jobs_start_on_any_python_from_3_9(setup):
    """KiCad brings Python 3.9 on macOS. The boards workflow runs a build on it."""
    import ast
    for file in (ROOT / 'scripts' / 'setup.py', *(ROOT / 'src').rglob('*.py')):
        ast.parse(file.read_text(encoding='utf-8'), feature_version=(3, 9))
    newer = {'write_text': 'newline', 'zip': 'strict', 'dataclass': 'slots', 'bisect_left': 'key', 'bisect_right': 'key'}
    for name in ('board', 'layout', 'cleanup', 'recipes', 'stats', 'ampacity', 'mech', 'shapes', 'geometry', 'freerouting'):
        for call in ast.walk(ast.parse((ROOT / 'src' / 'pcb_automation' / f'{name}.py').read_text(encoding='utf-8'))):
            if isinstance(call, ast.Call):
                called = getattr(call.func, 'attr', getattr(call.func, 'id', ''))
                assert newer.get(called) not in [k.arg for k in call.keywords if k.arg], f'{name}.py, line {call.lineno}'


@pytest.mark.skipif(os.name == 'nt' or not shutil.which('sh'), reason='pcba is the sh launcher; Windows has pcba.cmd')
def test_the_launcher_says_what_to_do_when_there_is_neither_an_environment_nor_docker(tmp_path):
    shutil.copy(ROOT / 'pcba', tmp_path / 'pcba')
    tools = tmp_path / 'bin'
    tools.mkdir()
    for name in ('sh', 'dirname', 'readlink', 'cat', 'cksum', 'cut', 'id'):
        (tools / name).symlink_to(shutil.which(name))
    r = subprocess.run(['./pcba', 'doctor'], cwd=tmp_path, env={'PATH': str(tools)}, capture_output=True, text=True)
    assert r.returncode == 2 and './pcba setup' in r.stderr and 'install Docker' in r.stderr
    # an environment beside it is used, from another folder and through a link
    python = tmp_path / '.venv' / 'bin' / 'python'
    python.parent.mkdir(parents=True)
    python.write_text('#!/bin/sh\necho "ran $*"\n', encoding='utf-8')
    python.chmod(0o755)
    (tools / 'pcba').symlink_to(tmp_path / 'pcba')
    r = subprocess.run(['pcba', 'check', 'a b.py'], cwd=tools, env={'PATH': str(tools)}, capture_output=True, text=True)
    assert r.stdout == 'ran -m pcb_automation check a b.py\n'


@pytest.mark.skipif(os.name != 'nt', reason='cmd is on Windows only')
def test_the_windows_launcher(tmp_path):
    shutil.copy(ROOT / 'pcba.cmd', tmp_path / 'pcba.cmd')
    shutil.copytree(ROOT / 'scripts', tmp_path / 'scripts')

    def run(*args, **env):
        return subprocess.run(['cmd', '/c', str(tmp_path / 'pcba.cmd'), *args], capture_output=True, text=True,
                              env={**os.environ, 'PATH': os.environ['SystemRoot'] + r'\System32', **env})
    r = run('doctor')
    assert r.returncode == 2 and 'pcba setup' in r.stdout and 'Docker Desktop' in r.stdout
    r = run('setup', '--venv', str(tmp_path / 'a b'), KICAD_BIN=str(Path(sys.base_prefix)))           # a python.exe, and no KiCad
    assert r.returncode == 1 and 'has no pcbnew' in r.stderr, r.stdout + r.stderr
    subprocess.run([sys.executable, '-m', 'venv', '--without-pip', str(tmp_path / '.venv')], check=True)
    r = run('new', 'lamp', '--in', str(tmp_path / 'my boards'), '--title', 'A lamp', PYTHONPATH=str(ROOT / 'src'))
    assert r.returncode == 0 and (tmp_path / 'my boards' / 'lamp' / 'board.py').is_file(), r.stdout + r.stderr
    assert run('check', 'nowhere.py', PYTHONPATH=str(ROOT / 'src')).returncode == 2

"""One-step setup: an environment beside KiCad with everything a build needs, at pinned versions.

    ./pcba setup            (Windows: pcba setup)

It makes `.venv` in this checkout on KiCad's own Python (on macOS KiCad brings Python 3.9, too old for the engine: there it takes
another one, and KiCad's does only what needs KiCad), installs Copper and the CAD kernel from requirements/ (every file checked against its
hash), links this checkout into it, and ends with `pcba doctor`. Run it again at any time: it repairs what is missing.
KiCad 10 itself is not installed here; get it from https://www.kicad.org/download/ first, or use the Docker image, which has it.

Only the standard library, and no syntax newer than Python 3.9: it may be started by any Python there is.
"""

import argparse
import glob
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQUIREMENTS = ROOT / 'requirements'
SEES_PCBNEW = 'import sys, pcbnew; print("%d.%d" % sys.version_info[:2], pcbnew.Version())'


class SetupError(Exception):
    pass


def candidates(named=None):
    """The Pythons that may have pcbnew, best first."""
    if named:
        return [named]
    out = []
    if os.environ.get('KICAD_BIN'):
        out += [str(Path(os.environ['KICAD_BIN']) / n) for n in ('python.exe', 'python3', 'python')]
    if os.name == 'nt':
        for base in filter(None, (os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA', '') + r'\Programs')):
            out.append(str(Path(base) / 'KiCad' / '10.0' / 'bin' / 'python.exe'))
    elif sys.platform == 'darwin':
        out += sorted(glob.glob('/Applications/KiCad*/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3'))
    else:
        out.append('/usr/bin/python3')
    return out + [p for p in (shutil.which('python3'), sys.executable) if p]


def kicad_python(named=None):
    """(path, KiCad's version, its own version) of the first Python that has KiCad 10's pcbnew."""
    seen, tried = set(), []
    for path in candidates(named):
        if path in seen or not Path(path).is_file():
            continue
        seen.add(path)
        r = subprocess.run([path, '-c', SEES_PCBNEW], capture_output=True, text=True, stdin=subprocess.DEVNULL)
        if r.returncode:
            tried.append('%s has no pcbnew' % path)
            continue
        python, kicad = r.stdout.split()[-2:]
        if not kicad.lstrip('(').startswith('10.'):
            tried.append('%s belongs to KiCad %s' % (path, kicad))
        elif tuple(map(int, python.split('.'))) < (3, 9):
            tried.append('%s is Python %s; 3.9 or newer is needed' % (path, python))
        else:
            return path, kicad, python
    raise SetupError('No Python with KiCad 10 was found' + (' (' + '; '.join(tried) + ')' if tried else '') + '.\n'
                     'Install KiCad 10 from https://www.kicad.org/download/, or name its Python: pcba setup --python <path>.\n'
                     'Without KiCad on this machine, the Docker image has all of it: see README, "Quickstart".')


def other_python(uv):
    """A Python for the engine where KiCad's own is too old for it. uv takes one that is there or gets one."""
    if uv:
        return '3.13'
    for name in ('python3.13', 'python3.12', 'python3.11', 'python3.14'):          # the CAD kernel is slow to follow newer ones
        if shutil.which(name):
            return shutil.which(name)
    raise SetupError("KiCad's own Python is older than 3.11, and there is no Python 3.11 to 3.14 beside it.\n"
                     'Install uv (https://docs.astral.sh/uv/), or Python 3.13 (https://www.python.org/downloads/), and run setup again.')


def run(*command):
    print('  $ ' + ' '.join(map(str, command)), flush=True)
    if subprocess.run(list(map(str, command))).returncode:
        raise SetupError('that command failed; its own message is above')


def python_of(venv):
    return venv / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')


def make_venv(venv, python, uv, own=True):
    """The environment. `own`: it is made on KiCad's Python and has KiCad's packages (pcbnew) in sight."""
    system = ['--system-site-packages'] if own else []
    if python_of(venv).is_file():
        ok = subprocess.run([str(python_of(venv)), '-c', SEES_PCBNEW if own else 'import sys; sys.exit(sys.version_info < (3, 11))'], capture_output=True, stdin=subprocess.DEVNULL).returncode == 0
        if ok:
            print('  %s is there already' % venv)
            return
        raise SetupError('%s was not made on KiCad\'s Python, or belongs to a KiCad that is gone. Delete that folder and run setup again.' % venv)
    if uv:
        return run(uv, 'venv', '--no-config', venv, '--python', python, *system)
    r = subprocess.run([python, '-m', 'venv', *system, str(venv)], capture_output=True, text=True)
    if r.returncode:
        shutil.rmtree(str(venv), ignore_errors=True)       # made by the failed call above
        raise SetupError('%s cannot make an environment by itself. Install uv (https://docs.astral.sh/uv/)' % python
                         + (', or the package python3-venv,' if sys.platform.startswith('linux') else '') + ' and run setup again.\n'
                         + (r.stderr or r.stdout).strip()[-400:])


def install(venv, uv, *args):
    if uv:
        run(uv, 'pip', 'install', '--no-config', '--python', python_of(venv), *args)
    else:
        run(python_of(venv), '-m', 'pip', 'install', '--disable-pip-version-check', *args)


def link(venv):
    """Put this checkout on the environment's path. A .pth file needs no build step, and `git pull` updates the tool."""
    where = subprocess.run([str(python_of(venv)), '-c', 'import sysconfig; print(sysconfig.get_paths()["purelib"])'],
                           capture_output=True, text=True, check=True).stdout.strip()
    (Path(where) / 'pcb_automation.pth').write_text(str(ROOT / 'src') + '\n', encoding='utf-8')


def main(argv=None):
    p = argparse.ArgumentParser(prog='pcba setup', description=__doc__.split('\n')[0])
    p.add_argument('--python', help="KiCad's Python, when it is not found by itself")
    p.add_argument('--venv', type=Path, default=ROOT / '.venv', help='where the environment goes (default: .venv in this checkout)')
    p.add_argument('--no-cad', action='store_true', help='leave out the CAD kernel (300 MB): no enclosure check')
    p.add_argument('--no-doctor', action='store_true', help='do not run `pcba doctor` at the end')
    args = p.parse_args(argv)
    uv = shutil.which('uv')
    try:
        print("1/4 KiCad's Python")
        python, version, number = kicad_python(args.python)
        print('  %s (KiCad %s, Python %s)' % (python, version, number))
        print('2/4 Environment')
        own = tuple(map(int, number.split('.'))) >= (3, 11)
        make_venv(args.venv, python if own else other_python(uv), uv, own)
        print('3/4 Packages, each checked against its hash')
        install(args.venv, uv, '--no-deps', '--require-hashes', '-r', REQUIREMENTS / 'copper.txt')
        if not args.no_cad:
            install(args.venv, uv, '--require-hashes', '-r', REQUIREMENTS / 'cad.txt')
        link(args.venv)
    except SetupError as error:
        print('\nSetup stopped: %s' % error, file=sys.stderr)
        return 1
    if args.no_doctor:
        return 0
    print('4/4 Check', flush=True)
    return subprocess.run([str(python_of(args.venv)), '-m', 'pcb_automation', 'doctor'], cwd=str(ROOT)).returncode


if __name__ == '__main__':
    sys.exit(main())

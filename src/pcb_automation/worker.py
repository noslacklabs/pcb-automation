"""Run a function in KiCad's own Python, the one that has `pcbnew`, as a separate process (or in another
Python: the CAD jobs run in one that has build123d).

    worker.call('pcb_automation.layout:_build', pcb='board.kicad_pcb', ...)
    worker.call('examples/usb_led/board.py:layout', ...)

The target is `module:function` or `file.py:function`; the keyword arguments and the return value
travel as JSON. A separate process keeps pcbnew's crashes and its SWIG state away from the caller,
lets the caller run on any Python, and gives every long job a time limit and a log file.

The worker never writes Python bytecode, so loading a script from another checkout leaves no
`__pycache__` behind there.
"""

import importlib
import importlib.machinery
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

from . import NO_WINDOW, config

SRC = Path(__file__).resolve().parents[1]


class WorkerError(RuntimeError):
    pass


class _Fresh(importlib.machinery.SourceFileLoader):
    """Loads a script from its text, always. Python's own cache goes by size and whole seconds: a script changed twice within a
    second, one letter for another, would run as it was before."""

    def get_code(self, name):
        return self.source_to_code(self.get_data(self.path), self.path)


def load_file(key, path):
    """The module of a script file, loaded as `key`. What goes wrong in the script is raised as it is."""
    spec = importlib.util.spec_from_file_location(key, path, loader=_Fresh(key, str(path)))
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        del sys.modules[key]
        raise
    return module


def resolve(target):
    """The function a target string names."""
    where, _, name = target.rpartition(':')
    if not where or not name:
        raise WorkerError(f'{target!r} is not "module:function" or "file.py:function"')
    if where.endswith('.py'):
        path = Path(where).resolve()
        key = f'_pcba_script_{abs(hash(str(path)))}'
        module = sys.modules.get(key)
        if module is None:
            module = load_file(key, path)
    else:
        module = importlib.import_module(where)
    return getattr(module, name)


def kill_tree(pid):
    """Stop a process and its children (a router started by the worker must not outlive it)."""
    if os.name == 'nt':
        subprocess.run(['taskkill', '/F', '/T', '/PID', str(pid)], capture_output=True,
                       stdin=subprocess.DEVNULL, **NO_WINDOW)    # no inherited stdin: it may be closed (test runners)
    else:
        import signal
        try:
            os.killpg(os.getpgid(pid), signal.SIGKILL)
        except ProcessLookupError:
            pass


def call(target, *, log=None, timeout=None, env=None, python=None, **kwargs):
    """Call `target(**kwargs)` in KiCad's Python (or in `python`) and return its result.

    Everything the function prints goes to `log` (a file, appended) or is kept for the error message.
    After `timeout` seconds the process and its children are stopped and WorkerError is raised.
    """
    python = python or config.kicad_python()
    environ = {**os.environ, **(env or {}), 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUTF8': '1',
               'PCBA_SETTINGS': json.dumps(config._local(), default=str),            # for a Python that cannot read local.toml itself
               'PYTHONPATH': os.pathsep.join(filter(None, [str(SRC), os.environ.get('PYTHONPATH')]))}
    # After a time-out on Windows the stopped interpreter (a child of the venv's launcher) can hold the
    # output file open for a moment longer: a temporary file left behind must not hide the real error.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        job, result = Path(tmp) / 'job.json', Path(tmp) / 'result.json'
        job.write_text(json.dumps({'target': target, 'kwargs': kwargs, 'result': str(result)}, default=str), encoding='utf-8')
        out = open(log, 'a', encoding='utf-8') if log else open(Path(tmp) / 'out.txt', 'w+', encoding='utf-8')
        with out:
            if log:
                out.write(f'--- {time.strftime("%Y-%m-%d %H:%M:%S")} {target}\n')
                out.flush()
            start = out.tell()
            group = dict(NO_WINDOW) if os.name == 'nt' else {'start_new_session': True}
            p = subprocess.Popen([str(python), '-m', 'pcb_automation.worker', str(job)], stdout=out, stderr=subprocess.STDOUT,
                                 stdin=subprocess.DEVNULL, env=environ, **group)
            try:
                p.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                kill_tree(p.pid)
                p.wait()
                raise WorkerError(f'{target} stopped after the time limit of {timeout} s' + (f'; log: {log}' if log else ''))
            out.flush()
        if log:
            with open(log, encoding='utf-8', errors='replace') as f:
                f.seek(start)
                text = f.read()
        else:
            text = (Path(tmp) / 'out.txt').read_text(encoding='utf-8', errors='replace')
        if p.returncode != 0 or not result.is_file():
            raise WorkerError(f'{target} failed in the worker (exit code {p.returncode}):\n{text[-4000:]}')
        answer = json.loads(result.read_text(encoding='utf-8'))
    if 'error' in answer:
        raise WorkerError(f'{target}: {answer["error"]}\n{text[-2000:]}')
    return answer['value']


def main(argv=None):
    sys.dont_write_bytecode = True
    job = json.loads(Path((argv or sys.argv[1:])[0]).read_text(encoding='utf-8'))
    try:
        answer = {'value': resolve(job['target'])(**job['kwargs'])}
    except Exception as error:      # the caller gets the message; the traceback goes to the log
        traceback.print_exc()
        answer = {'error': f'{type(error).__name__}: {error}'}
    sys.stdout.flush()
    Path(job['result']).write_text(json.dumps(answer, default=str), encoding='utf-8')
    return 0


if __name__ == '__main__':
    # The job is done and its result is on disk. Python would now take pcbnew's objects apart, and on Linux (KiCad 10.0.4,
    # Python 3.13) that crashes after a job that removed tracks: leave without it.
    code = main()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)

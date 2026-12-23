"""Freerouting as a routing engine: Specctra DSN out, the router headless, the session back in.

A port of that part of ic-tester's route_pcb.py. Freerouting 1.9 needs Java 17 or newer; both
paths come from local.toml ([freerouting] jar, java) or the environment.

Three things Freerouting 1.9 needs from us:
- it sends usage analytics unless its settings file (<temp>/freerouting.json) says
  "disable_analytics": true; with the network blocked the call fails and stops the router after
  its first pass, so the switch is set before every run. Nothing is sent.
- the DSN format has no parts-only keep-out: such an area would forbid tracks too, so those rule
  areas are left out of the export.
- it has no headless mode: it opens a window while it routes, and a mouse click in that window
  stops the autorouter, which then saves an incomplete session as if it had finished. On Windows
  the router is therefore started on a desktop of its own, where nobody can click it. `run`
  also reads Freerouting's log afterwards and reports a run that looks interrupted.
"""

import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import NO_WINDOW, config


class FreeroutingError(RuntimeError):
    pass


def settings():
    """(java, jar) from the configuration; raises config.ConfigError when one is missing."""
    java, jar = Path(config.require('freerouting', 'java')), Path(config.require('freerouting', 'jar'))
    for what, path in (('java', java), ('jar', jar)):
        if not path.is_file():
            raise config.ConfigError(f'[freerouting] {what} is set to {path}, which does not exist')
    return java, jar


def available():
    try:
        settings()
        return True
    except config.ConfigError:
        return False


def disable_analytics():
    cfg = Path(tempfile.gettempdir()) / 'freerouting.json'
    try:
        data = json.loads(cfg.read_text(encoding='utf-8')) if cfg.exists() else {}
    except json.JSONDecodeError:
        data = {}
    if data.get('disable_analytics') is not True:
        data['disable_analytics'] = True
        cfg.write_text(json.dumps(data, indent=2), encoding='utf-8')


def export_dsn(b, dsn):
    """Write the board as Specctra DSN (KiCad's Python). Parts-only keep-outs are left out of the export."""
    import pcbnew
    parts_only = [z for z in b.Zones() if z.GetIsRuleArea() and not z.GetDoNotAllowTracks()]
    for z in parts_only:
        b.Remove(z)
    ok = pcbnew.ExportSpecctraDSN(b, str(dsn))
    for z in parts_only:
        b.Add(z)
    if not ok:
        raise FreeroutingError('DSN export failed')


DESKTOP = 'pcb-automation-freerouting'


def _run_on_hidden_desktop(cmd, cwd):
    """Windows: run a command to its end on a desktop of its own, so its windows cannot be seen or clicked.

    Returns the exit code, or None when the desktop cannot be created (the caller then runs it the
    plain way). The process gets no console and no standard handles; Freerouting writes its own log.
    """
    import ctypes
    from ctypes import wintypes

    class STARTUPINFO(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('lpReserved', wintypes.LPWSTR), ('lpDesktop', wintypes.LPWSTR),
                    ('lpTitle', wintypes.LPWSTR), ('dwX', wintypes.DWORD), ('dwY', wintypes.DWORD),
                    ('dwXSize', wintypes.DWORD), ('dwYSize', wintypes.DWORD), ('dwXCountChars', wintypes.DWORD),
                    ('dwYCountChars', wintypes.DWORD), ('dwFillAttribute', wintypes.DWORD), ('dwFlags', wintypes.DWORD),
                    ('wShowWindow', wintypes.WORD), ('cbReserved2', wintypes.WORD), ('lpReserved2', ctypes.c_void_p),
                    ('hStdInput', wintypes.HANDLE), ('hStdOutput', wintypes.HANDLE), ('hStdError', wintypes.HANDLE)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [('hProcess', wintypes.HANDLE), ('hThread', wintypes.HANDLE), ('dwProcessId', wintypes.DWORD),
                    ('dwThreadId', wintypes.DWORD)]

    user32 = ctypes.WinDLL('user32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    user32.CreateDesktopW.restype = wintypes.HANDLE
    user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD, wintypes.DWORD,
                                      ctypes.c_void_p]
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    kernel32.CreateProcessW.argtypes = [wintypes.LPCWSTR, wintypes.LPWSTR, ctypes.c_void_p, ctypes.c_void_p, wintypes.BOOL,
                                        wintypes.DWORD, ctypes.c_void_p, wintypes.LPCWSTR, ctypes.POINTER(STARTUPINFO),
                                        ctypes.POINTER(PROCESS_INFORMATION)]
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    desktop = user32.CreateDesktopW(DESKTOP, None, None, 0, 0x10000000, None)        # GENERIC_ALL
    if not desktop:
        return None
    try:
        si, pi = STARTUPINFO(), PROCESS_INFORMATION()
        si.cb, si.lpDesktop = ctypes.sizeof(si), DESKTOP
        line = ctypes.create_unicode_buffer(subprocess.list2cmdline(cmd))
        if not kernel32.CreateProcessW(None, line, None, None, False, 0x08000000, None, str(cwd), ctypes.byref(si),
                                       ctypes.byref(pi)):                             # CREATE_NO_WINDOW
            return None
        try:
            kernel32.WaitForSingleObject(pi.hProcess, 0xFFFFFFFF)
            code = wintypes.DWORD()
            kernel32.GetExitCodeProcess(pi.hProcess, ctypes.byref(code))
            return code.value
        finally:
            kernel32.CloseHandle(pi.hThread)
            kernel32.CloseHandle(pi.hProcess)
    finally:
        user32.CloseDesktop(desktop)


_OPTIMISER = re.compile(r'Route optimization was completed in (?:(\d+) minute\(s\) )?([\d.]+) seconds')
_ROUTER = re.compile(r'Auto-routing was completed in (?:(\d+) minute\(s\) )?([\d.]+) seconds')


def read_log(text):
    """What Freerouting's own log says about a run: seconds of routing and of optimisation, and GUI errors.

    `interrupted` is set when the run looks stopped from outside: the optimiser, which takes minutes
    on any board the router worked on for minutes, ended at once, or the window's event thread
    logged errors (mouse events). An interrupted run saves an incomplete session.
    """
    def seconds(pattern):
        found = pattern.findall(text)
        return round(int(found[-1][0] or 0) * 60 + float(found[-1][1]), 1) if found else None
    routing, optimising = seconds(_ROUTER), seconds(_OPTIMISER)
    gui_errors = text.count('[AWT-EventQueue-0] ERROR')
    stopped = routing is not None and routing > 60 and optimising is not None and optimising < 1.0
    return {'routing_seconds': routing, 'optimiser_seconds': optimising, 'gui_errors': gui_errors,
            'interrupted': bool(stopped or gui_errors)}


def run(dsn, ses, passes=30, log=None, hidden=True):
    """Run Freerouting on a DSN file. Returns {'seconds', 'hidden', and what `read_log` found}.

    The caller's time limit stops it if needed. `log` receives Freerouting's own log of this run.
    """
    java, jar = settings()
    disable_analytics()
    dsn, ses = Path(dsn).resolve(), Path(ses).resolve()
    log = Path(log) if log else dsn.with_suffix('.log')
    own = dsn.parent / 'logs' / 'freerouting.log'            # Freerouting appends to this file in its working folder
    for old in (ses, own):
        if old.exists():
            old.unlink()
    cmd = [str(java), '-jar', str(jar), '-de', str(dsn), '-do', str(ses), '-mp', str(passes), '-l', 'en']
    t0 = time.time()
    code = _run_on_hidden_desktop(cmd, dsn.parent) if hidden and os.name == 'nt' else None
    on_own_desktop = code is not None
    if code is None:
        with open(log, 'w', encoding='utf-8') as out:
            code = subprocess.run(cmd, stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, cwd=str(dsn.parent),
                                  **NO_WINDOW).returncode
    if own.exists():
        log.write_text(own.read_text(encoding='utf-8', errors='replace'), encoding='utf-8')
    if code or not ses.exists():
        raise FreeroutingError(f'Freerouting failed (exit code {code}); see {log}')
    found = read_log(log.read_text(encoding='utf-8', errors='replace')) if log.exists() else {}
    return {'seconds': round(time.time() - t0, 1), 'hidden': on_own_desktop, **found}


def import_ses(b, ses):
    import pcbnew
    if not pcbnew.ImportSpecctraSES(b, str(ses)):
        raise FreeroutingError('SES import failed')

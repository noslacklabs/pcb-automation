"""From a written design intent to a verified, orderable PCB. KiCad 10 judges every result."""

import os
import subprocess

__version__ = '0.6.0.dev0'

# Windows: what a started console program gets instead of a window of its own (for subprocess calls).
NO_WINDOW = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}


def _share_console():
    """On Windows, join the console of the process that started this one, when this one has none.

    A venv built on KiCad's Python starts KiCad's pythonw.exe, which has no console. Without one,
    every console program it starts (kicad-cli, a worker, and the kicad-cli calls Copper makes in
    this process) gets a console of its own, and with Windows Terminal as the default terminal each
    of those is a tab that stays open: hundreds in one build. Attached to the launcher's console,
    they share it and open nothing. Harmless where there is a console already or none to join.
    """
    if os.name != 'nt':
        return
    import ctypes
    kernel32 = ctypes.windll.kernel32
    if kernel32.GetConsoleWindow():
        return
    kernel32.AttachConsole(ctypes.c_uint32(-1).value)        # ATTACH_PARENT_PROCESS


_share_console()

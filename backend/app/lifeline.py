"""Detect that the parent process has gone, by watching for EOF on stdin."""

import os
import sys
import threading
import time
from collections.abc import Callable


def _wait_for_eof_windows() -> None:
    # Poll instead of blocking in read(): on Windows a pending read on the stdin pipe
    # can hang DLL loading and subprocess creation in other threads.
    import ctypes
    import msvcrt

    handle = ctypes.c_void_p(msvcrt.get_osfhandle(0))
    peek = ctypes.windll.kernel32.PeekNamedPipe
    available = ctypes.c_ulong()
    while peek(handle, None, 0, None, ctypes.byref(available), None):
        if available.value:
            os.read(0, available.value)  # nothing is expected; discard it
        time.sleep(0.25)


def _wait_for_eof_posix() -> None:
    while os.read(0, 4096):
        pass


def watch_parent(on_gone: Callable[[], None]) -> None:
    wait = _wait_for_eof_windows if sys.platform == "win32" else _wait_for_eof_posix

    def run() -> None:
        wait()
        on_gone()

    threading.Thread(target=run, name="lifeline", daemon=True).start()

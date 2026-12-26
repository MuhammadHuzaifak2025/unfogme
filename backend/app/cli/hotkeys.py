"""System-wide shortcuts, so they work while the meeting or the editor has focus. Windows only."""

import sys
import threading
from collections.abc import Callable

from .keys import win32_codes

_MOD_NOREPEAT = 0x4000
_WM_QUIT, _WM_HOTKEY = 0x0012, 0x0312


class GlobalHotkeys:
    def __init__(self, on_press: Callable[[str], None]) -> None:
        self.on_press = on_press
        self._thread: threading.Thread | None = None
        self._thread_id = 0

    def set(self, bindings: dict[str, str | None]) -> dict[str, str]:
        """Replaces all shortcuts. Returns why any of them could not be registered, by action name."""
        self.close()
        wanted = {action: keys for action, keys in bindings.items() if keys}
        if not wanted:
            return {}
        if sys.platform != "win32":
            return dict.fromkeys(wanted, "Shortcuts are only supported on Windows")
        failures: dict[str, str] = {}
        ready = threading.Event()
        self._thread = threading.Thread(target=self._run, args=(wanted, failures, ready), name="hotkeys", daemon=True)
        self._thread.start()
        ready.wait(timeout=5)
        return failures

    def close(self) -> None:
        if self._thread:
            import ctypes

            ctypes.windll.user32.PostThreadMessageW(self._thread_id, _WM_QUIT, 0, 0)
            self._thread.join(timeout=5)
            self._thread = None

    def _run(self, wanted: dict[str, str], failures: dict[str, str], ready: threading.Event) -> None:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        message = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(message), None, 0, 0, 0)  # creates this thread's queue
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        actions: dict[int, str] = {}
        # A hotkey belongs to the thread that registered it, so this thread also waits for it.
        for number, (action, keys) in enumerate(wanted.items(), start=1):
            modifiers, key = win32_codes(keys)
            if user32.RegisterHotKey(None, number, modifiers | _MOD_NOREPEAT, key):
                actions[number] = action
            else:
                failures[action] = f"{keys} is in use by another program"
        ready.set()
        try:
            while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
                if message.message == _WM_HOTKEY and message.wParam in actions:
                    self.on_press(actions[message.wParam])
        finally:
            for number in actions:
                user32.UnregisterHotKey(None, number)

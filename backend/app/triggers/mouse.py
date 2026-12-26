"""Mouse side buttons, which Electron's global shortcuts cannot bind. Windows only."""

import logging
import sys
from collections.abc import Callable

log = logging.getLogger(__name__)

BUTTONS = {"x1": 1, "x2": 2}
_WM_XBUTTONDOWN, _WM_XBUTTONUP = 0x020B, 0x020C


class MouseTrigger:
    def __init__(self, on_press: Callable[[], None]) -> None:
        self.on_press = on_press
        self.button: str | None = None
        self._listener = None

    def set_button(self, button: str | None) -> None:
        """No hook is installed unless a button is chosen."""
        self.close()
        self.button = button
        if button is None:
            return
        if sys.platform != "win32":
            raise RuntimeError("Mouse buttons are only supported on Windows")
        from pynput import mouse

        wanted = BUTTONS[button]

        def filter_event(message, data) -> bool:
            if message in (_WM_XBUTTONDOWN, _WM_XBUTTONUP) and data.mouseData >> 16 == wanted:
                if message == _WM_XBUTTONDOWN:
                    self.on_press()
                # Stops the app underneath treating the button as Back or Forward. Raises.
                self._listener.suppress_event()
            return False  # nothing else needs pynput's own handling

        self._listener = mouse.Listener(win32_event_filter=filter_event)
        self._listener.start()

    def close(self) -> None:
        if self._listener:
            self._listener.stop()
            self._listener = None

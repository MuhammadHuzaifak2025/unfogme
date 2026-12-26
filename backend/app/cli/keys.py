"""Shortcut strings such as "Ctrl+Alt+R". Same format and rules as the desktop app (shared/accelerator.ts)."""

MODIFIERS = {"Ctrl": 0x0002, "Alt": 0x0001, "Shift": 0x0004, "Super": 0x0008}
_ALIASES = {"control": "Ctrl", "win": "Super", **{name.lower(): name for name in MODIFIERS}}
_KEYS = {
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    **{chr(c): c for c in range(ord("0"), ord("9") + 1)},
    **{f"F{n}": 0x6F + n for n in range(1, 25)},
    "Space": 0x20, "PageUp": 0x21, "PageDown": 0x22, "End": 0x23, "Home": 0x24, "Insert": 0x2D,
}  # fmt: skip
_KEY_NAMES = {name.lower(): name for name in _KEYS}


def normalise(text: str) -> str:
    """The canonical spelling of a usable shortcut. Raises ValueError saying why it is not one."""
    *held, last = [part.strip().lower() for part in text.split("+")]
    key = _KEY_NAMES.get(last)
    if key is None or any(part not in _ALIASES for part in held):
        raise ValueError(f"Not a shortcut: {text}")
    names = {_ALIASES[part] for part in held}
    if not key.startswith("F") or key == "F":
        if not names - {"Shift"}:
            raise ValueError("Include Ctrl or Alt, or use a function key")
    if key == "Space" and names == {"Alt"}:
        raise ValueError("Windows uses Alt+Space for the window menu")
    return "+".join([name for name in MODIFIERS if name in names] + [key])


def win32_codes(accelerator: str) -> tuple[int, int]:
    """(modifier flags, virtual key) for RegisterHotKey. Takes a normalised shortcut."""
    *held, key = accelerator.split("+")
    return sum(MODIFIERS[name] for name in held), _KEYS[key]

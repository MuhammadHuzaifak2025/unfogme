"""What the terminal app remembers. Kept apart from the desktop app's settings. Holds no transcript or code."""

import json
import os
from dataclasses import asdict, dataclass, field
from pathlib import Path

from ..settings import DEFAULT_SPEECH_MODEL, SPEECH_MODELS
from .keys import normalise

HOTKEYS = {"record": "Ctrl+Alt+R", "stop": "Ctrl+Alt+S", "ask": "Alt+M"}


def default_path() -> Path:
    if configured := os.environ.get("UNFOGME_CLI_SETTINGS"):
        return Path(configured)
    return Path(os.environ.get("APPDATA") or Path.home() / ".config") / "unfogme" / "cli.json"


@dataclass
class CliSettings:
    repo_path: str | None = None
    provider: str | None = None
    model: str | None = None
    effort: str | None = None
    speech_model: str = DEFAULT_SPEECH_MODEL
    mouse_button: str | None = None
    warm_enabled: bool = True
    show_heard: bool = True
    consented: bool = False
    hotkeys: dict[str, str | None] = field(default_factory=lambda: dict(HOTKEYS))


def _hotkeys(raw) -> dict[str, str | None]:
    result: dict[str, str | None] = dict(HOTKEYS)
    for action in HOTKEYS:
        if isinstance(raw, dict) and action in raw:
            try:
                result[action] = None if raw[action] is None else normalise(str(raw[action]))
            except ValueError:
                pass
    return result


def load(path: Path) -> CliSettings:
    """Anything missing or unusable in the file falls back to the default."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = {}
    if not isinstance(raw, dict):
        raw = {}

    def text(name: str) -> str | None:
        return raw[name] if isinstance(raw.get(name), str) else None

    return CliSettings(
        repo_path=text("repo_path"),
        provider=text("provider"),
        model=text("model") if text("provider") else None,
        effort=text("effort"),
        speech_model=text("speech_model") if raw.get("speech_model") in SPEECH_MODELS else DEFAULT_SPEECH_MODEL,
        mouse_button=raw.get("mouse_button") if raw.get("mouse_button") in ("x1", "x2") else None,
        warm_enabled=raw.get("warm_enabled") is not False,
        show_heard=raw.get("show_heard") is not False,
        consented=raw.get("consented") is True,
        hotkeys=_hotkeys(raw.get("hotkeys")),
    )


def save(path: Path, settings: CliSettings) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(asdict(settings), indent=2), encoding="utf-8")

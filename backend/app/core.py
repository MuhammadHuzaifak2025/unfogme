"""Everything behind a user interface: capture, answers, triggers and their settings.

The HTTP API (for the desktop app) and the terminal app both drive this, so a setting behaves the same in each.
"""

import os
from collections.abc import Callable

from .context.code_search import find_rg
from .context.vocabulary import repo_vocabulary
from .harnesses.registry import Connector, create_adapter, default_connectors
from .query import QueryService
from .session import Session
from .settings import DEFAULT_SPEECH_MODEL, SPEECH_MODELS, create_engine, create_session
from .triggers.mouse import MouseTrigger
from .warm import WarmLoop


class Core:
    """Setters raise ValueError for a bad value and RuntimeError when the machine cannot do it."""

    def __init__(
        self,
        emit: Callable[[str, dict], None],
        session: Session | None = None,
        connectors: dict[str, Connector] | None = None,
    ) -> None:
        self.session = session or create_session()
        self.session.emit = emit
        self.connectors = connectors if connectors is not None else default_connectors()
        self.queries = QueryService(self.session, None, emit)  # no connector until the user picks one
        self.session.on_clear = self.queries.clear_topics
        self.warm = WarmLoop(self.session, self.queries, float(os.environ.get("UNFOGME_WARM_SECONDS", 60)))
        self.mouse = MouseTrigger(lambda: emit("query.trigger", {}))
        self.selected: dict[str, str | None] = {"provider": None, "model": None, "effort": None}
        self.speech_model = DEFAULT_SPEECH_MODEL

    def start(self) -> None:
        self.warm.start()

    def close(self) -> None:
        self.mouse.close()
        self.warm.close()
        self.queries.close()
        self.session.close()

    def set_speech_model(self, name: str) -> None:
        if name == self.speech_model:
            return
        if name not in SPEECH_MODELS:
            raise ValueError("Unknown speech model")
        self.session.set_engine(create_engine(name))
        self.speech_model = name

    def set_model(self, provider: str | None, model: str | None, effort: str | None) -> None:
        """Without both a connector and a model, nothing is selected and nothing can be sent."""
        choice = {"provider": provider, "model": model, "effort": effort}
        if choice == self.selected:
            return
        adapter = create_adapter(self.connectors, **choice) if provider and model else None
        label = None
        if adapter:
            label = f"{self.connectors[provider].label}, {model}" + (f", effort {effort}" if effort else "")
        self.queries.set_harness(adapter, label)
        self.selected.update(choice)

    def set_repo(self, path: str) -> None:
        self.queries.set_repo(path)
        if rg := find_rg():
            self.session.set_vocabulary(repo_vocabulary(self.queries.repo, rg))

    def set_warm(self, enabled: bool) -> None:
        self.warm.enabled = enabled
        if not enabled:
            self.queries.cancel_background()

    def set_mouse_button(self, button: str | None) -> None:
        if button != self.mouse.button:
            self.mouse.set_button(button)

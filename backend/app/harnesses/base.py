"""What any coding-agent CLI has to provide."""

import threading
from abc import ABC, abstractmethod
from collections.abc import Callable

from pydantic import BaseModel


class CodeRef(BaseModel):
    summary: str
    ref: str  # "billing/credits.py:42"


class Missing(BaseModel):
    summary: str


class GlanceCard(BaseModel):
    topic: str
    direct_answer: str
    implemented: list[CodeRef]
    not_implemented: list[Missing]
    mermaid_diagram: str
    clarifying_question: str


class HarnessError(RuntimeError):
    pass


class HarnessAdapter(ABC):
    @abstractmethod
    def check(self) -> str | None:
        """Path to the CLI, or None if it cannot be run."""

    def prewarm(self) -> None:
        """Do any slow start-up now, without calling the model."""

    @abstractmethod
    def ask(
        self, prompt: str, cancel: threading.Event, on_answer: Callable[[str], None] | None = None
    ) -> GlanceCard:
        """Answer from the prompt alone. The model must get no tools.

        `on_answer` receives direct_answer as soon as it is complete, before the rest of the card.
        """

    def close(self) -> None:
        pass

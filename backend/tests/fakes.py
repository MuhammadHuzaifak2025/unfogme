import queue
import time

import numpy as np

from app.audio.capture import Chunk
from app.harnesses.base import CodeRef, GlanceCard, HarnessAdapter, Missing
from app.harnesses.registry import Connector
from app.session import Session


class LoudnessVad:
    """Stands in for Silero: any non-zero window is speech."""

    def __call__(self, window: np.ndarray) -> float:
        return 1.0 if np.abs(window).max() > 0 else 0.0


class FakeCapture:
    def __init__(self) -> None:
        self.chunks: queue.Queue = queue.Queue()
        self.devices = {"YOU": "mic", "PEER": "speakers"}
        self.opened = self.closed = 0
        self.reopen = False
        self.failure: str | None = None

    def open(self):
        if self.failure:
            raise RuntimeError(self.failure)
        self.opened += 1
        return dict(self.devices)

    def read(self, timeout):
        try:
            return [self.chunks.get(timeout=0.01)]
        except queue.Empty:
            return []

    def needs_reopen(self):
        wanted, self.reopen = self.reopen, False
        return wanted

    def close(self):
        self.closed += 1

    def speak(self, speaker: str, seconds: float = 1.0) -> None:
        self.chunks.put(Chunk(speaker, np.ones(int(seconds * 16_000), np.float32), time.time()))


class FakeEngine:
    def load(self) -> None:
        pass

    def transcribe(self, utterance) -> str:
        return f"hello from {utterance.speaker}"


def fake_session() -> Session:
    return Session(FakeCapture(), FakeEngine(), LoudnessVad)


class FakeHarness(HarnessAdapter):
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def check(self):
        return "claude"

    def ask(self, prompt, cancel, on_answer=None):
        self.prompts.append(prompt)
        if on_answer:
            on_answer("Rounded up.")
        return GlanceCard(
            topic="Credits",
            direct_answer="Rounded up.",
            implemented=[CodeRef(summary="charge", ref="billing/credits.py:5"), CodeRef(summary="made up", ref="nope.py:1")],
            not_implemented=[Missing(summary="refunds")],
            mermaid_diagram="flowchart LR",
            clarifying_question="Refunds?",
        )


class FakeConnector(Connector):
    id, label = "fake", "Fake"

    def __init__(self) -> None:
        self.harness = FakeHarness()

    def path(self):
        return "fake"

    def models(self):
        return ["small", "large"]

    def efforts(self):
        return {"small": ["low", "high"]}

    def adapter(self, model, effort=None):
        self.effort = effort
        return self.harness

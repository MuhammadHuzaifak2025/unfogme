"""Turn utterances into text on one background thread."""

import logging
import os
import threading
from collections import deque
from collections.abc import Callable

from .vad import Utterance

log = logging.getLogger(__name__)


class WhisperEngine:
    def __init__(self, model: str, language: str | None) -> None:
        self.model_name = model
        self.language = language
        self.hotwords: str | None = None  # technical words from the user's repository
        self._model = None

    def load(self) -> None:
        os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
        from faster_whisper import WhisperModel

        options = {"device": "cpu", "compute_type": "int8", "cpu_threads": 4}
        try:
            # Avoids any network request once the model has been downloaded.
            self._model = WhisperModel(self.model_name, local_files_only=True, **options)
        except Exception:
            self._model = WhisperModel(self.model_name, **options)

    def transcribe(self, utterance: Utterance) -> str:
        segments, _ = self._model.transcribe(
            utterance.audio,
            language=self.language,
            beam_size=1,
            condition_on_previous_text=False,
            without_timestamps=True,
            hotwords=self.hotwords or None,
        )
        # Drop the phrases Whisper tends to invent for noise.
        return " ".join(
            s.text.strip() for s in segments if not (s.no_speech_prob > 0.6 and s.avg_logprob < -1.0)
        ).strip()


class Transcriber:
    MAX_QUEUE = 8

    def __init__(
        self,
        engine,
        on_text: Callable[[Utterance, str], None],
        on_model: Callable[[str, str | None], None],
        on_drop: Callable[[], None],
    ) -> None:
        self.engine = engine
        self.on_text = on_text
        self.on_model = on_model
        self.on_drop = on_drop
        self.status = "not_loaded"
        self.error: str | None = None
        self._items: deque[tuple[int, Utterance]] = deque()
        self._ready = threading.Condition()
        self._generation = 0
        self._busy = False
        self._closed = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, name="transcriber", daemon=True)
        self._thread.start()

    def submit(self, utterance: Utterance) -> None:
        dropped = False
        with self._ready:
            if len(self._items) >= self.MAX_QUEUE:
                self._items.popleft()
                dropped = True
            self._items.append((self._generation, utterance))
            self._ready.notify()
        if dropped:
            self.on_drop()

    def discard(self) -> None:
        """Forget queued audio, and the result of the utterance in progress."""
        with self._ready:
            self._generation += 1
            self._items.clear()

    def wait_idle(self, timeout: float) -> bool:
        with self._ready:
            return self._ready.wait_for(lambda: not self._items and not self._busy, timeout)

    def close(self) -> None:
        with self._ready:
            self._closed = True
            self._items.clear()
            self._ready.notify_all()

    def _set(self, status: str, error: str | None = None) -> None:
        self.status, self.error = status, error
        self.on_model(status, error)

    def _run(self) -> None:
        self._set("loading")
        try:
            self.engine.load()
        except Exception as error:
            log.error("Could not load the speech model: %s", error)
            self._set("error", f"Could not load the speech model: {error}")
            return
        self._set("ready")

        while True:
            with self._ready:
                self._ready.wait_for(lambda: self._items or self._closed)
                if self._closed:
                    return
                generation, utterance = self._items.popleft()
                self._busy = True
            try:
                text = self.engine.transcribe(utterance)
                if text:
                    with self._ready:
                        # Held across the callback so a concurrent discard() cannot interleave.
                        if generation == self._generation:
                            self.on_text(utterance, text)
            except Exception:
                log.exception("Transcription failed")
            finally:
                with self._ready:
                    self._busy = False
                    self._ready.notify_all()

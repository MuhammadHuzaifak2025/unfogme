"""Owns the capture thread, the transcriber and the transcript buffer."""

import logging
import threading
import time
from collections.abc import Callable

from .audio.capture import PEER, YOU, AudioCaptureProvider
from .audio.transcriber import Transcriber
from .audio.vad import Segmenter, Utterance
from .context.ring_buffer import RingBuffer
from .schemas import AppState, Component

log = logging.getLogger(__name__)

DROP_WARNING_SECONDS = 30
LEVEL_EVERY = 0.2


class Session:
    def __init__(
        self,
        capture: AudioCaptureProvider,
        engine,
        vad_factory: Callable,
        emit: Callable[[str, dict], None] = lambda *_: None,
    ) -> None:
        self.capture = capture
        self.vad_factory = vad_factory
        self.emit = emit
        self.buffer = RingBuffer()
        self.hotwords = ""
        self.on_clear: Callable[[], None] = lambda: None
        self.transcriber = Transcriber(engine, self._on_text, self._on_model, self._on_drop)
        self.audio = Component(status="idle")
        self._mode = "idle"  # idle | listening | paused
        self._devices: dict[str, str] = {}
        self._failed: str | None = None
        self._dropped_at = 0.0
        self._lock = threading.RLock()  # serialises start/pause/stop
        self._stop = threading.Event()
        self._flush = threading.Event()
        self._cut = threading.Event()
        self._cut_done = threading.Event()
        self._thread: threading.Thread | None = None
        self._reported: AppState = "idle"

    @property
    def state(self) -> AppState:
        if self._failed or self.transcriber.status == "error":
            return "error"
        if self._mode != "listening":
            return self._mode
        degraded = len(self._devices) < 2 or time.time() - self._dropped_at < DROP_WARNING_SECONDS
        return "degraded" if degraded else "listening"

    def stt(self) -> Component:
        return Component(status=self.transcriber.status, detail=self.transcriber.error)

    def set_vocabulary(self, words: str) -> None:
        self.hotwords = words
        self.transcriber.engine.hotwords = words

    def set_engine(self, engine) -> None:
        """Switch speech model. It loads at once if a session is under way."""
        with self._lock:
            engine.hotwords = self.hotwords
            old, self.transcriber = self.transcriber, Transcriber(engine, self._on_text, self._on_model, self._on_drop)
            old.discard()
            old.close()
            self._on_model("not_loaded", None)
            if self._mode != "idle":
                self.transcriber.start()

    def start(self) -> None:
        """Start or resume. Raises RuntimeError if no device can be opened."""
        with self._lock:
            if self._mode == "listening" and self._thread and self._thread.is_alive():
                return
            self.transcriber.start()
            self._failed = None
            self._stop = threading.Event()
            opened = threading.Event()
            errors: list[Exception] = []
            self._thread = threading.Thread(
                target=self._run, args=(self._stop, opened, errors), name="capture", daemon=True
            )
            self._thread.start()
            opened.wait(timeout=15)
            if errors or not opened.is_set():
                self._stop.set()
                message = str(errors[0]) if errors else "Opening the audio devices timed out"
                self._set_audio(Component(status="error", detail=message))
                raise RuntimeError(message)
            self._mode = "listening"
            self._report()

    def pause(self) -> None:
        with self._lock:
            if self._mode != "listening":
                return
            self._halt()
            self._mode = "paused"
            self._report()

    def stop(self) -> None:
        with self._lock:
            self._halt()
            self._mode = "idle"
            self._failed = None
            self.clear()
            self._report()

    def clear(self) -> None:
        self.transcriber.discard()
        self._flush.set()  # makes the capture thread drop half-heard utterances too
        self.buffer.clear()
        self.on_clear()
        self.emit("transcript.cleared", {})

    def flush(self, timeout: float = 2.0) -> None:
        """Transcribe what is being said right now, and wait briefly for the text."""
        if self._mode != "listening":
            return
        self._cut_done.clear()
        self._cut.set()
        self._cut_done.wait(timeout=0.5)
        if self.transcriber.status == "ready":
            self.transcriber.wait_idle(timeout)

    def close(self) -> None:
        self.stop()
        self.transcriber.close()

    def _halt(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=5)
            self._thread = None
        self._set_audio(Component(status="idle"))

    def _run(self, stop: threading.Event, opened: threading.Event, errors: list) -> None:
        try:
            self._open()
        except Exception as error:
            errors.append(error)
            opened.set()
            return
        opened.set()
        segmenters = {speaker: Segmenter(speaker, self.vad_factory()) for speaker in (YOU, PEER)}
        self._flush.clear()
        levels = dict.fromkeys((YOU, PEER), 0.0)
        reported = time.monotonic()
        try:
            while not stop.is_set():
                if self._flush.is_set():
                    self._flush.clear()
                    for segmenter in segmenters.values():
                        segmenter.reset()
                for chunk in self.capture.read(timeout=0.1):
                    self._submit(segmenters[chunk.speaker].feed(chunk.audio, chunk.time))
                    if len(chunk.audio):
                        levels[chunk.speaker] = max(levels[chunk.speaker], float(abs(chunk.audio).max()))
                if time.monotonic() - reported >= LEVEL_EVERY:
                    # Lets the user see that each side is being heard.
                    self.emit("audio.level", {"you": levels[YOU], "peer": levels[PEER]})
                    levels = dict.fromkeys(levels, 0.0)
                    reported = time.monotonic()
                for segmenter in segmenters.values():
                    self._submit(segmenter.tick(time.time()))
                if self._cut.is_set():
                    self._cut.clear()
                    for segmenter in segmenters.values():
                        self._submit(segmenter.flush())
                    self._cut_done.set()
                if self.capture.needs_reopen():
                    for segmenter in segmenters.values():
                        self._submit(segmenter.flush())
                        segmenter.reset()
                    self.capture.close()
                    self._open()
                    self._report()
                self._report()
            if not self._flush.is_set():
                # Words spoken before pause are kept.
                for segmenter in segmenters.values():
                    self._submit(segmenter.flush())
        except Exception as error:
            log.exception("Audio capture failed")
            self._failed = str(error)
            self._set_audio(Component(status="error", detail=str(error)))
            self._report()
        finally:
            self.capture.close()

    def _open(self) -> None:
        self._devices = self.capture.open()
        mic = self._devices.get(YOU, "no microphone")
        loopback = self._devices.get(PEER, "no loopback device")
        self._set_audio(Component(status="ready", detail=f"Mic: {mic}\nColleague: {loopback}"))

    def _submit(self, utterances: list[Utterance]) -> None:
        for utterance in utterances:
            self.transcriber.submit(utterance)

    def _on_text(self, utterance: Utterance, text: str) -> None:
        log.info("heard %s: %.1f s of speech, %d words", utterance.speaker,
                 utterance.t_end - utterance.t_start, len(text.split()))
        segment, removed = self.buffer.add(utterance.speaker, text, utterance.t_start, utterance.t_end)
        if removed:
            self.emit("transcript.removed", {"ids": removed})
        if segment:
            self.emit("transcript.segment", segment.to_dict())

    def _on_model(self, status: str, error: str | None) -> None:
        self.emit("component", {"name": "stt", "status": status, "detail": error})
        self._report()

    def _on_drop(self) -> None:
        self._dropped_at = time.time()

    def _set_audio(self, component: Component) -> None:
        self.audio = component
        self.emit("component", {"name": "audio", **component.model_dump()})

    def _report(self) -> None:
        state = self.state
        if state != self._reported:
            self._reported = state
            self.emit("state", {"state": state})

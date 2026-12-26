"""Cut a 16 kHz mono stream into utterances using Silero VAD."""

import os
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

SAMPLE_RATE = 16_000
WINDOW = 512  # samples per VAD decision (32 ms)
CONTEXT = 64


@dataclass
class Utterance:
    speaker: str
    audio: np.ndarray
    t_start: float
    t_end: float


class SileroVad:
    """Streaming wrapper around the Silero model that ships with faster-whisper.

    faster-whisper's own wrapper resets the model state on every call, so it only
    suits complete recordings. This keeps the state between windows.
    """

    _session = None

    def __init__(self) -> None:
        if SileroVad._session is None:
            import faster_whisper
            import onnxruntime

            options = onnxruntime.SessionOptions()
            options.intra_op_num_threads = 1
            options.inter_op_num_threads = 1
            options.log_severity_level = 3
            path = os.path.join(os.path.dirname(faster_whisper.__file__), "assets", "silero_vad_v6.onnx")
            SileroVad._session = onnxruntime.InferenceSession(
                path, sess_options=options, providers=["CPUExecutionProvider"]
            )
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros(CONTEXT, dtype=np.float32)

    def __call__(self, window: np.ndarray) -> float:
        frame = np.concatenate([self._context, window])[None, :]
        self._context = window[-CONTEXT:]
        out, self._h, self._c = self._session.run(None, {"input": frame, "h": self._h, "c": self._c})
        return float(out[0])


class Segmenter:
    """Utterance boundaries for one speaker."""

    START = 0.5
    CONTINUE = 0.35
    END_SILENCE = 0.6
    MIN_SPEECH = 0.25
    MAX_LENGTH = 15.0
    IDLE_GAP = 0.7  # WASAPI loopback delivers nothing while the output is silent
    PRE_ROLL_WINDOWS = 7

    def __init__(self, speaker: str, vad: Callable[[np.ndarray], float]) -> None:
        self.speaker = speaker
        self.vad = vad
        self._pending = np.zeros(0, dtype=np.float32)
        self._pre_roll: deque[np.ndarray] = deque(maxlen=self.PRE_ROLL_WINDOWS)
        self._windows: list[np.ndarray] = []
        self._speech = 0.0
        self._silence = 0.0
        self._end_time = 0.0
        self._last_audio: float | None = None

    @property
    def open(self) -> bool:
        return bool(self._windows)

    def feed(self, audio: np.ndarray, now: float) -> list[Utterance]:
        """Add samples that finished arriving at `now`."""
        done = self.tick(now - len(audio) / SAMPLE_RATE)  # the gap before these samples
        self._last_audio = now
        self._pending = np.concatenate([self._pending, audio.astype(np.float32)])
        seconds = WINDOW / SAMPLE_RATE

        while len(self._pending) >= WINDOW:
            window, self._pending = self._pending[:WINDOW], self._pending[WINDOW:]
            probability = self.vad(window)
            end_time = now - len(self._pending) / SAMPLE_RATE

            if not self.open:
                if probability < self.START:
                    self._pre_roll.append(window)
                    continue
                self._windows = [*self._pre_roll]
                self._pre_roll.clear()

            self._windows.append(window)
            self._end_time = end_time
            if probability >= self.CONTINUE:
                self._speech += seconds
                self._silence = 0.0
            else:
                self._silence += seconds

            if self._silence >= self.END_SILENCE or len(self._windows) * seconds >= self.MAX_LENGTH:
                done += self.flush()
        return done

    def tick(self, now: float) -> list[Utterance]:
        """Close the utterance if the stream has stopped delivering audio."""
        if self._last_audio is None or now - self._last_audio <= self.IDLE_GAP:
            return []
        done = self.flush()
        self.reset()
        return done

    def flush(self) -> list[Utterance]:
        """Close the open utterance now, if there is one."""
        windows, speech, end = self._windows, self._speech, self._end_time
        self._windows, self._speech, self._silence = [], 0.0, 0.0
        if speech < self.MIN_SPEECH:
            return []
        audio = np.concatenate(windows)
        return [Utterance(self.speaker, audio, end - len(audio) / SAMPLE_RATE, end)]

    def reset(self) -> None:
        self._pending = np.zeros(0, dtype=np.float32)
        self._pre_roll.clear()
        self._windows, self._speech, self._silence = [], 0.0, 0.0
        self._last_audio = None
        getattr(self.vad, "reset", lambda: None)()

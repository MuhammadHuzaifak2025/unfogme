"""Capture the microphone and the system output (WASAPI loopback)."""

import queue
import sys
import time
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from .vad import SAMPLE_RATE

YOU, PEER = "YOU", "PEER"


@dataclass
class Chunk:
    speaker: str
    audio: np.ndarray  # 16 kHz mono float32
    time: float  # when the last sample arrived (unix seconds)


class AudioCaptureProvider(Protocol):
    def open(self) -> dict[str, str]:
        """Start capturing and return the device name for each speaker that is available."""

    def read(self, timeout: float) -> list[Chunk]: ...

    def needs_reopen(self) -> bool:
        """True when a default device changed or a stream died."""

    def close(self) -> None: ...


class WasapiCapture:
    """All methods must be called from the same thread."""

    CHECK_EVERY = 3.0

    def __init__(self, mic: bool = True) -> None:
        self.use_mic = mic
        self._audio = None
        self._streams: list = []
        self._resamplers: dict = {}
        # Bounded so a stalled consumer cannot grow memory without limit (about 20 s).
        self._queue: queue.Queue = queue.Queue(maxsize=2000)
        self._defaults: tuple = ()
        self._checked = 0.0

    def open(self) -> dict[str, str]:
        if sys.platform != "win32":
            raise RuntimeError("Audio capture is only implemented for Windows")
        import comtypes
        import pyaudiowpatch as pyaudio
        import soxr

        comtypes.CoInitialize()
        self._queue = queue.Queue(maxsize=2000)
        self._audio = pyaudio.PyAudio()
        names: dict[str, str] = {}
        errors: list[str] = []

        def mic():
            wasapi = self._audio.get_host_api_info_by_type(pyaudio.paWASAPI)
            return self._audio.get_device_info_by_index(wasapi["defaultInputDevice"])

        sources = [(PEER, self._audio.get_default_wasapi_loopback)]
        if self.use_mic:
            sources.insert(0, (YOU, mic))
        for speaker, find in sources:
            try:
                device = find()
                rate = int(device["defaultSampleRate"])
                channels = device["maxInputChannels"]
                self._resamplers[speaker] = soxr.ResampleStream(rate, SAMPLE_RATE, 1, dtype="float32")
                self._streams.append(
                    self._audio.open(
                        format=pyaudio.paFloat32,
                        channels=channels,
                        rate=rate,
                        input=True,
                        input_device_index=device["index"],
                        frames_per_buffer=rate // 50,
                        stream_callback=self._callback(speaker, channels, pyaudio.paContinue),
                    )
                )
                names[speaker] = device["name"]
            except (OSError, LookupError, ValueError) as error:
                errors.append(f"{speaker}: {error}")

        if not names:
            self.close()
            raise RuntimeError("No audio device could be opened. " + "; ".join(errors))
        self._defaults = self._default_ids()
        self._checked = time.monotonic()
        return names

    def _callback(self, speaker: str, channels: int, keep_going: int):
        def callback(data, _frames, _time_info, _status):
            try:
                self._queue.put_nowait((speaker, channels, data, time.time()))
            except queue.Full:
                pass
            return (None, keep_going)

        return callback

    def read(self, timeout: float) -> list[Chunk]:
        try:
            items = [self._queue.get(timeout=timeout)]
        except queue.Empty:
            return []
        while not self._queue.empty():
            items.append(self._queue.get_nowait())

        chunks = []
        for speaker, channels, data, arrived in items:
            mono = np.frombuffer(data, dtype=np.float32).reshape(-1, channels).mean(axis=1)
            chunks.append(Chunk(speaker, self._resamplers[speaker].resample_chunk(mono), arrived))
        return chunks

    def needs_reopen(self) -> bool:
        if time.monotonic() - self._checked < self.CHECK_EVERY:
            return False
        self._checked = time.monotonic()
        return any(not s.is_active() for s in self._streams) or self._default_ids() != self._defaults

    @staticmethod
    def _default_ids() -> tuple:
        # PortAudio does not notice default-device changes while open, so ask Windows.
        from pycaw.pycaw import AudioUtilities

        enumerator = AudioUtilities.GetDeviceEnumerator()

        def device_id(flow: int):
            try:
                return enumerator.GetDefaultAudioEndpoint(flow, 0).GetId()  # role 0: console
            except Exception:  # COM raises when there is no such device
                return None

        return device_id(0), device_id(1)  # 0: output, 1: input

    def close(self) -> None:
        for stream in self._streams:
            try:
                stream.stop_stream()
                stream.close()
            except OSError:
                pass  # the device is already gone
        self._streams = []
        self._resamplers = {}
        if self._audio is not None:
            self._audio.terminate()
            self._audio = None

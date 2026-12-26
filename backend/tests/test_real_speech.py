"""Synthesised speech through the real VAD and Whisper model. Windows only.

Skipped unless the model is already downloaded, so tests never use the network.
"""

import os
import subprocess
import sys
import wave

import numpy as np
import pytest
import soxr

from app.audio.transcriber import WhisperEngine
from app.audio.vad import Segmenter, SileroVad

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="uses Windows speech synthesis")


def synthesise(text: str, path) -> np.ndarray:
    script = (
        "Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.SetOutputToWaveFile($env:WAV); $s.Speak($env:TEXT); $s.Dispose()"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", script],
        env={**os.environ, "WAV": str(path), "TEXT": text},
        stdin=subprocess.DEVNULL,
        check=True,
    )
    with wave.open(str(path)) as wav:
        audio = np.frombuffer(wav.readframes(wav.getnframes()), np.int16).astype(np.float32) / 32768
        return soxr.resample(audio, wav.getframerate(), 16_000)


@pytest.fixture(scope="module")
def engine():
    from faster_whisper.utils import download_model

    try:
        download_model("base", local_files_only=True)
    except Exception:
        pytest.skip("Whisper base model is not downloaded")
    engine = WhisperEngine("base", "en")
    engine.load()
    return engine


def test_two_sentences_become_two_transcripts(tmp_path, engine):
    speech = [synthesise(t, tmp_path / f"{i}.wav") for i, t in enumerate(
        ["How do we calculate the credits?", "The refund is not implemented yet."])]
    pause = np.zeros(16_000, np.float32)
    audio = np.concatenate([speech[0], pause, speech[1], pause])

    segmenter = Segmenter("PEER", SileroVad())
    utterances = []
    for start in range(0, len(audio), 320):  # 20 ms chunks, as from a sound card
        chunk = audio[start : start + 320]
        utterances += segmenter.feed(chunk, (start + len(chunk)) / 16_000)

    texts = [engine.transcribe(u).lower() for u in utterances]
    assert len(texts) == 2, texts
    assert "credits" in texts[0]
    assert "refund" in texts[1]

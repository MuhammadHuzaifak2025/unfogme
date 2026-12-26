"""Speech settings and the objects built from them."""

import os

from .audio.capture import WasapiCapture
from .audio.transcriber import WhisperEngine
from .audio.vad import SileroVad
from .session import Session

# Measured on an i5-8265U. The larger Whisper models are too slow for live use without a GPU.
SPEECH_MODELS = ["tiny.en", "base.en", "base", "small.en"]
DEFAULT_SPEECH_MODEL = os.environ.get("UNFOGME_WHISPER_MODEL", "base.en")


def create_engine(model: str) -> WhisperEngine:
    # "auto" detects the language per utterance, which is unreliable on short ones.
    language = os.environ.get("UNFOGME_LANGUAGE", "en")
    return WhisperEngine(model, None if language == "auto" else language)


def create_session() -> Session:
    return Session(
        capture=WasapiCapture(mic=os.environ.get("UNFOGME_MIC", "on") != "off"),
        engine=create_engine(DEFAULT_SPEECH_MODEL),
        vad_factory=SileroVad,
    )

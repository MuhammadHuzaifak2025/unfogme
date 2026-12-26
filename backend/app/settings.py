"""Settings from the environment. A config file replaces this when there is a settings screen."""

import os

from .audio.capture import WasapiCapture
from .audio.transcriber import WhisperEngine
from .audio.vad import SileroVad
from .session import Session


def create_session() -> Session:
    model = os.environ.get("UNFOGME_WHISPER_MODEL", "base")
    # "auto" detects the language per utterance, which is unreliable on short ones.
    language = os.environ.get("UNFOGME_LANGUAGE", "en")
    return Session(
        capture=WasapiCapture(mic=os.environ.get("UNFOGME_MIC", "on") != "off"),
        engine=WhisperEngine(model, None if language == "auto" else language),
        vad_factory=SileroVad,
    )

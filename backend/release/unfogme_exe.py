"""Entry point of unfogme.exe."""

import multiprocessing
import sys
import types

# The app hands Whisper raw samples and never decodes a media file, so PyAV is left out of the
# build: its FFmpeg libraries include GPL codecs. faster-whisper only needs the import to work.
sys.modules["av"] = types.ModuleType("av")


def selftest(model: str | None) -> int:
    """Load everything that a build can leave out. With a model name, transcribe with it too."""
    import subprocess

    import numpy as np
    import prompt_toolkit  # noqa: F401
    import pyaudiowpatch  # noqa: F401
    import pycaw.pycaw  # noqa: F401
    import pynput.keyboard  # noqa: F401
    import pynput.mouse  # noqa: F401
    from faster_whisper import WhisperModel

    from app.audio.vad import SileroVad
    from app.context.blocks import _LANGUAGES, _parser
    from app.context.code_search import find_rg

    SileroVad()(np.zeros(512, dtype=np.float32))
    for suffix in _LANGUAGES:
        _parser(suffix)
    rg = find_rg()
    if not rg or not rg.startswith(sys._MEIPASS):
        raise SystemExit(f"the bundled ripgrep was not used: {rg}")
    subprocess.run([rg, "--version"], check=True, capture_output=True)
    if model:
        whisper = WhisperModel(model, device="cpu", compute_type="int8")
        segments, _ = whisper.transcribe(np.zeros(16_000, dtype=np.float32), language="en")
        list(segments)
    print("selftest passed")
    return 0


if __name__ == "__main__":
    multiprocessing.freeze_support()
    if sys.argv[1:2] == ["--selftest"]:
        sys.exit(selftest(sys.argv[2] if len(sys.argv) > 2 else None))
    from app.cli.__main__ import main

    sys.exit(main())

"""`python -m app.miccheck`: shows whether your mic is heard. Nothing is transcribed or saved."""

import sys
import time

import numpy as np

from .audio.capture import YOU, WasapiCapture
from .audio.vad import WINDOW, Segmenter, SileroVad


def main(seconds: int = 15) -> None:
    capture = WasapiCapture()
    device = capture.open().get(YOU)
    if device is None:
        capture.close()
        sys.exit("No microphone could be opened.")
    print(f"Mic: {device}\nSpeak normally for {seconds} seconds.\n", flush=True)

    vad = SileroVad()
    pending = np.zeros(0, np.float32)
    loudest, surest = 0.0, 0.0
    peak, voice = 0.0, 0.0
    started = shown = time.time()
    try:
        while time.time() - started < seconds:
            for chunk in capture.read(timeout=0.1):
                if chunk.speaker != YOU:
                    continue
                pending = np.concatenate([pending, chunk.audio])
                while len(pending) >= WINDOW:
                    window, pending = pending[:WINDOW], pending[WINDOW:]
                    peak = max(peak, float(np.abs(window).max()))
                    voice = max(voice, vad(window))
            if time.time() - shown >= 1:
                bar = "#" * min(30, int(peak**0.5 * 40))
                print(f"level {peak:6.3f} {bar:30} {'VOICE' if voice >= Segmenter.START else ''}", flush=True)
                loudest, surest = max(loudest, peak), max(surest, voice)
                peak, voice, shown = 0.0, 0.0, time.time()
    finally:
        capture.close()

    if loudest < 0.001:
        print("\nSilence. Check the mic's own mute switch and that it is the one you are speaking into.")
    elif surest < Segmenter.START:
        print("\nSound arrives but no speech was detected. If you were speaking, the mic is too quiet or too noisy.")
    else:
        print("\nYour voice is detected.")


if __name__ == "__main__":
    main()

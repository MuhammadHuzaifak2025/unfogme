import numpy as np

from app.audio.vad import Segmenter
from app.context.ring_buffer import RingBuffer
from tests.fakes import LoudnessVad

SPEECH = np.ones(16_000, np.float32)
SILENCE = np.zeros(16_000, np.float32)


def segmenter() -> Segmenter:
    return Segmenter("YOU", LoudnessVad())


def test_silence_closes_an_utterance():
    s = segmenter()
    assert s.feed(SPEECH, 100.0) == []
    [utterance] = s.feed(SILENCE, 101.0)
    assert 1.5 < len(utterance.audio) / 16_000 < 1.8
    assert abs(utterance.t_start - 99.0) < 0.1


def test_a_stream_that_goes_quiet_closes_the_utterance():
    s = segmenter()
    s.feed(SPEECH, 100.0)
    assert s.tick(100.5) == []
    assert len(s.tick(101.0)) == 1
    assert not s.open


def test_long_speech_is_split():
    s = segmenter()
    done = [u for i in range(20) for u in s.feed(SPEECH, 100.0 + i * 0.5)]
    assert len(done) == 1 and len(done[0].audio) / 16_000 <= 15.1


def test_clicks_are_ignored():
    s = segmenter()
    s.feed(SPEECH[:1600], 100.0)
    assert s.tick(102.0) == []


def buffer(now: list[float]) -> RingBuffer:
    return RingBuffer(seconds=90, clock=lambda: now[0])


def test_old_segments_are_forgotten():
    now = [100.0]
    b = buffer(now)
    b.add("PEER", "first", 99, 100)
    now[0] = 191.0
    assert b.slice() == []


def test_echo_is_dropped_whichever_arrives_first():
    b = buffer([100.0])
    line = "how do we calculate the AI credits"
    b.add("PEER", line, 90, 93)
    assert b.add("YOU", "do we calculate the AI credit", 90.2, 93.1) == (None, [])

    b.clear()
    mine, _ = b.add("YOU", line, 90.2, 93.1)
    theirs, removed = b.add("PEER", line, 90, 93)
    assert removed == [mine.id]
    assert b.slice() == [theirs]


def test_short_or_unrelated_replies_are_kept():
    b = buffer([100.0])
    b.add("PEER", "shall we ship it yes or no", 90, 93)
    assert b.add("YOU", "yes", 92, 93)[0] is not None
    assert b.add("YOU", "I think it needs another review", 92, 94)[0] is not None

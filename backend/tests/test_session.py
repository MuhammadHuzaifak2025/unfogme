import time

import pytest

from tests.fakes import fake_session


def wait_for(condition, timeout=3.0):
    end = time.time() + timeout
    while not condition():
        assert time.time() < end, "timed out"
        time.sleep(0.01)


@pytest.fixture
def session():
    session = fake_session()
    session.events = []
    session.emit = lambda kind, data: session.events.append((kind, data))
    yield session
    session.close()


def test_speech_reaches_the_buffer(session):
    session.start()
    assert session.state == "listening"
    session.capture.speak("PEER")
    wait_for(lambda: session.buffer.slice())
    assert session.buffer.slice()[0].text == "hello from PEER"


def test_pause_releases_the_devices_and_keeps_the_transcript(session):
    session.start()
    session.capture.speak("PEER")
    wait_for(lambda: session.buffer.slice())
    session.pause()
    assert session.state == "paused" and session.capture.closed == 1
    assert session.buffer.slice()


def test_stop_clears(session):
    session.start()
    session.capture.speak("PEER")
    wait_for(lambda: session.buffer.slice())
    session.stop()
    assert session.state == "idle" and session.buffer.slice() == []


def test_missing_loopback_is_degraded(session):
    session.capture.devices = {"YOU": "mic"}
    session.start()
    assert session.state == "degraded"


def test_device_change_reopens(session):
    session.start()
    session.capture.reopen = True
    wait_for(lambda: session.capture.opened == 2)


def test_start_failure(session):
    session.capture.failure = "no device"
    with pytest.raises(RuntimeError, match="no device"):
        session.start()
    assert session.state == "idle" and session.audio.status == "error"

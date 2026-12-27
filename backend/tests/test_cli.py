import sys

import pytest

from app.cli.keys import normalise, win32_codes
from app.cli.settings import HOTKEYS, load
from app.cli.shell import COMMANDS, Shell

from fakes import FakeConnector, fake_session


class FakeHotkeys:
    def __init__(self) -> None:
        self.bound: dict = {}
        self.taken: set[str] = set()

    def set(self, bindings):
        self.bound = dict(bindings)
        return {a: f"{k} is in use by another program" for a, k in bindings.items() if k in self.taken}

    def close(self):
        pass


@pytest.fixture
def cli(tmp_path):
    lines: list[str] = []
    connector = FakeConnector()
    shell = Shell(tmp_path / "cli.json", lines.append, fake_session(), {"fake": connector}, FakeHotkeys())
    shell.lines, shell.connector = lines, connector
    yield shell
    shell.close()


def output(shell) -> str:
    text = "\n".join(shell.lines)
    shell.lines.clear()
    return text


def test_shortcuts_are_spelled_one_way():
    assert normalise("ctrl + alt + r") == "Ctrl+Alt+R"
    assert normalise("Alt+Control+f9") == "Ctrl+Alt+F9"
    assert normalise("f8") == "F8"
    assert win32_codes("Ctrl+Alt+R") == (0x3, ord("R"))
    for bad in ("m", "f", "shift+m", "alt+space", "ctrl+", "hyper+m"):
        with pytest.raises(ValueError):
            normalise(bad)


def test_every_listed_command_exists(cli):
    assert all(hasattr(cli, f"do_{name}") for name in COMMANDS)


def test_recording_needs_consent_once(cli):
    cli.execute("start")
    assert cli.core.session.state == "idle" and "consent" in output(cli)
    cli.execute("consent")
    cli.execute("/start")
    assert cli.core.session.state == "listening"
    assert load(cli.settings_file).consented


def test_shortcuts_start_pause_and_stop(cli):
    cli.execute("consent")
    for press, state in [("record", "listening"), ("record", "paused"), ("record", "listening"), ("stop", "idle")]:
        cli.on_hotkey(press)
        cli.wait_for_keys()
        assert cli.core.session.state == state


def test_shortcut_and_command_ask_the_model(cli, repo):
    cli.execute(f"repo {repo}")
    cli.execute("use fake small high")
    cli.execute("ask how are credits charged")
    assert cli.answered.wait(10)
    text = output(cli)
    assert "Rounded up." in text and "billing/credits.py:5" in text
    assert "nope.py:1  (line not checked)" in text
    assert cli.connector.effort == "high"

    cli.on_hotkey("ask")  # nothing has been said
    cli.wait_for_keys()
    assert cli.answered.wait(10)
    assert "Nothing has been heard" in output(cli)


def test_model_settings_are_checked_and_remembered(cli):
    cli.execute("use fake small")
    cli.execute("effort extreme")
    assert "Effort levels of small: low, high" in output(cli)
    cli.execute("effort low")
    cli.execute("model large")
    saved = load(cli.settings_file)
    assert (saved.provider, saved.model, saved.effort) == ("fake", "large", None)
    cli.execute("use nobody x")
    cli.execute("speech huge")
    text = output(cli)
    assert "Unknown connector" in text and "Unknown speech model" in text
    assert load(cli.settings_file).model == "large"


def test_hotkey_changes(cli):
    cli.execute("hotkey record ctrl+shift+f9")
    assert cli.hotkeys.bound["record"] == "Ctrl+Shift+F9"
    cli.execute("hotkey stop alt+m")
    assert "already used" in output(cli)
    cli.hotkeys.taken.add("Ctrl+Q")
    cli.execute("hotkey stop ctrl+q")
    assert "in use" in output(cli)
    assert cli.hotkeys.bound["stop"] == HOTKEYS["stop"]  # the old one is back
    cli.execute("hotkey stop off")
    assert load(cli.settings_file).hotkeys == {"record": "Ctrl+Shift+F9", "stop": None, "ask": "Alt+M"}


def test_damaged_settings_fall_back(tmp_path):
    path = tmp_path / "cli.json"
    path.write_text('{"model": "x", "speech_model": "huge", "hotkeys": {"ask": "m"}}', encoding="utf-8")
    saved = load(path)
    assert saved.model is None and saved.speech_model != "huge" and saved.hotkeys == HOTKEYS


def test_speech_and_model_output_cannot_drive_the_terminal(cli):
    cli.on_event("transcript.segment", {"speaker": "PEER", "text": "hi\x1b]0;x\x07"})
    assert "\x1b" not in output(cli)


@pytest.mark.skipif(sys.platform != "win32", reason="RegisterHotKey is a Windows call")
def test_windows_accepts_and_releases_a_shortcut():
    from app.cli.hotkeys import GlobalHotkeys

    first, second = GlobalHotkeys(lambda _: None), GlobalHotkeys(lambda _: None)
    keys = "Ctrl+Alt+Shift+F24"
    try:
        assert first.set({"ask": keys}) == {}
        assert "in use" in second.set({"ask": keys})["ask"]
        first.close()
        assert second.set({"ask": keys}) == {}
    finally:
        first.close()
        second.close()


def test_share_needs_a_card(cli):
    cli.execute("share")
    assert "No card to share yet" in output(cli)


def test_share_saves_the_last_card(cli, repo, tmp_path, monkeypatch):
    monkeypatch.setenv("UNFOGME_SHARE_DIR", str(tmp_path / "shares"))
    cli.execute(f"repo {repo}")
    cli.execute("use fake small high")
    cli.execute("ask how are credits charged")
    assert cli.answered.wait(10)
    cli.execute("share")
    cli.execute(f'/share "{tmp_path / "for sam.md"}"')
    assert "Saved " in output(cli)
    (saved,) = (tmp_path / "shares").iterdir()
    text = saved.read_text(encoding="utf-8")
    assert "how are credits charged" in text and "math.ceil" in text and "Fake, small, effort high" in text
    assert (tmp_path / "for sam.md").is_file()

"""Commands and shortcuts of the terminal app. Input and output are passed in, so it can be tested."""

import queue
import threading
from collections.abc import Callable
from pathlib import Path

from ..context.code_search import find_rg
from ..core import Core
from ..settings import SPEECH_MODELS
from . import render
from .hotkeys import GlobalHotkeys
from .keys import normalise
from .settings import HOTKEYS, CliSettings, load, save

HELP = """\
Listening
  start                        start or resume listening
  pause                        stop capturing, keep the transcript
  stop                         stop listening and clear the transcript
  clear                        clear the transcript
  transcript                   show the last 90 seconds
  heard on|off                 print speech as it is transcribed
Asking
  ask [question]               no question means "what was just said"
  cancel                       stop the question in progress
  diagram                      the diagram of the last card, as Mermaid text
  share [file or folder]       save the last card and its code as Markdown, to send to someone
Model
  connectors                   coding tools that can answer
  models [connector]           models and effort levels
  use <connector> <model> [effort]
  model <name>                 another model of the same connector
  effort <level>|default       reasoning effort
  speech [name]                speech-to-text model
Settings
  settings                     everything as it is now
  repo <folder>                the code to answer from
  hotkey [record|stop|ask] [keys|off]
  mouse x1|x2|off              mouse side button that asks
  warm on|off                  prepare cards while listening
  consent                      agree to tell participants (needed once)
  quit"""

COMMANDS = [line.split()[0] for line in HELP.splitlines() if line.startswith("  ")]

# These act on a running session, so they mean nothing as a one-off `unfogme <command>`.
SHELL_ONLY = {"start", "pause", "stop", "clear", "cancel", "transcript", "diagram", "share"}

CONSENT = """unfogme transcribes your microphone and your computer's sound on this machine. Audio and transcript
stay in memory and are not saved. When you ask a question, the text heard in the last 90 seconds and
matching code from your repository are sent to the AI provider of the model you chose. If you turn on
"prepare cards" (off by default), this also happens on its own while you listen. Where the law or your
company policy requires it, tell the other participants before you start."""

ACTIONS = {"record": "start or pause listening", "stop": "stop listening", "ask": "ask about what was just said"}

SPEECH_NOTES = {
    "tiny.en": "75 MB, fastest, most errors",
    "base.en": "145 MB, about 1.4 s, English",
    "base": "145 MB, about 1.4 s, other languages too",
    "small.en": "480 MB, about 3.6 s, fewest errors",
}


class UsageError(ValueError):
    pass


class Shell:
    def __init__(
        self,
        settings_file: Path,
        out: Callable[[str], None] = print,
        session=None,
        connectors=None,
        hotkeys=None,
    ) -> None:
        self.settings_file = settings_file
        self.settings: CliSettings = load(settings_file)
        self.core = Core(self.on_event, session, connectors)
        self.hotkeys = hotkeys or GlobalHotkeys(self.on_hotkey)
        self.levels = {"you": 0.0, "peer": 0.0}
        self.redraw: Callable[[], None] = lambda: None
        self.running = True
        self._closing = False
        self.answered = threading.Event()
        self._print = out
        self._print_lock = threading.Lock()
        self._query: str | None = None
        self._partial: str | None = None
        self._diagram = ""
        self._card: str | None = None  # the question whose card was shown last
        self._audio = ""
        # Shortcut presses are handled here, so a slow start never blocks the thread reading keys.
        self._presses: queue.Queue = queue.Queue()
        self._worker = threading.Thread(target=self._work, name="actions", daemon=True)
        self._worker.start()

    def say(self, text: str) -> None:
        with self._print_lock:
            self._print(text)

    # Start and end

    def apply_saved(self) -> None:
        """Puts the remembered choices into effect. A choice that no longer works is reported and skipped."""
        saved = self.settings
        steps = [
            ("speech model", lambda: self.core.set_speech_model(saved.speech_model)),
            ("repository", lambda: saved.repo_path and self.core.set_repo(saved.repo_path)),
            ("model", lambda: self.core.set_model(saved.provider, saved.model, saved.effort)),
        ]
        for name, step in steps:
            try:
                step()
            except (ValueError, RuntimeError) as error:
                self.say(f"Saved {name} not applied: {error}")

    def listen_for_keys(self) -> None:
        """Turns on the background work of an interactive session: shortcuts, mouse button and preparation."""
        for action, why in self.hotkeys.set(self.settings.hotkeys).items():
            self.say(f"Shortcut for '{ACTIONS[action]}' is off: {why}. Change it with: hotkey {action} <keys>")
        try:
            self.core.set_mouse_button(self.settings.mouse_button)
        except (ValueError, RuntimeError) as error:
            self.say(f"Mouse button is off: {error}")
        self.core.set_warm(self.settings.warm_enabled)
        self.core.start()

    def close(self) -> None:
        self.hotkeys.close()
        self._presses.put(None)
        self._worker.join(timeout=20)
        self._closing = True  # shutting down clears the transcript; that is not news
        self.core.close()

    # Shortcuts

    def on_hotkey(self, action: str) -> None:
        self._presses.put(action)

    def _work(self) -> None:
        while (action := self._presses.get()) is not None:
            try:
                if action == "ask":
                    self.ask("")
                elif action == "stop":
                    self.stop()
                elif self.core.session.state in ("listening", "degraded"):
                    self.pause()
                else:
                    self.start()
            except Exception as error:  # a failed shortcut must not end the worker
                self.say(f"Could not {ACTIONS[action]}: {error}")
            finally:
                self._presses.task_done()

    def wait_for_keys(self) -> None:
        self._presses.join()

    # Listening and asking

    def start(self) -> None:
        if not self.settings.consented:
            self.say(f"{CONSENT}\nType 'consent' to agree, then start again.")
            return
        if self.core.session.state in ("listening", "degraded"):
            self.say("Already listening.")
            return
        self.say("Starting...")
        try:
            self.core.session.start()
        except RuntimeError as error:
            self.say(f"Could not start listening: {error}")

    def pause(self) -> None:
        self.core.session.pause()

    def stop(self) -> None:
        self.core.session.stop()

    def ask(self, question: str) -> None:
        self.answered.clear()
        self._partial = None
        self._query = self.core.queries.start(question[:500])

    # Events from the capture, transcription and query threads

    def on_event(self, kind: str, data: dict) -> None:
        if self._closing:
            return
        if kind == "audio.level":
            self.levels = data
            self.redraw()
        elif kind == "transcript.segment":
            if self.settings.show_heard:
                self.say(f"  [{render.SPEAKERS[data['speaker']]}] {render.clean(data['text'])}")
        elif kind == "transcript.removed":
            if self.settings.show_heard:
                self.say("  (the last Mic line was an echo of the call)")
        elif kind == "transcript.cleared":
            self.say("Transcript cleared.")
        elif kind == "state":
            states = {"idle": "Not listening.", "listening": "Listening.", "paused": "Paused.",
                      "degraded": "Listening, but not to everything (a device is missing or speech is being dropped).",
                      "error": "Listening failed."}  # fmt: skip
            self.say(states[data["state"]])
        elif kind == "component":
            self._component(data)
        elif kind == "query.trigger":
            self.on_hotkey("ask")
        elif kind == "topic.warmed":
            self.say(f"(prepared a card about: {render.clean(data['topic'])})")
        elif kind.startswith("query."):
            self._answer(kind, data)
        self.redraw()

    def _component(self, data: dict) -> None:
        status, detail = data["status"], data.get("detail")
        if data["name"] == "stt":
            if status == "loading":
                self.say("Loading the speech model (the first use of a model downloads it)...")
            elif status == "error":
                self.say(f"Speech model failed: {detail}")
        elif status == "error":
            self.say(f"Audio failed: {detail}")
        elif status == "ready" and detail != self._audio:
            self._audio = detail
            self.say(detail.replace("Colleague:", "Call:"))

    def _answer(self, kind: str, data: dict) -> None:
        if kind == "query.context":
            if data["hits"]:
                self.say(f"Found {len(data['hits'])} code matches. Waiting for the model...")
        elif kind == "query.partial":
            self._partial = data["direct_answer"]
            self.say(f">> {render.clean(self._partial)}")
        elif kind == "query.card":
            self._diagram = data["card"]["mermaid_diagram"]
            self._card = data["query_id"]
            self.say(render.card(data, self._partial))
            if not data["cached"]:
                self._query = None
                self.answered.set()
        elif kind == "query.error":
            self.say(data["message"])
            self._query = None
            self.answered.set()

    # Commands

    def execute(self, line: str) -> None:
        command, _, rest = line.strip().lstrip("/").partition(" ")
        command, rest = command.lower(), rest.strip()
        if not command:
            return
        handler = getattr(self, f"do_{command}", None)
        if handler is None:
            self.say(f"Unknown command: {command}. Type 'help'.")
            return
        try:
            handler(rest)
        except UsageError as error:
            self.say(f"Usage: {error}")
        except (ValueError, RuntimeError, OSError) as error:
            self.say(str(error))

    def _save(self) -> None:
        save(self.settings_file, self.settings)

    def do_help(self, _: str) -> None:
        keys = "\n".join(f"  {k or 'off':<14}{ACTIONS[a]}" for a, k in self.settings.hotkeys.items())
        self.say(f"{HELP}\nShortcuts (work in any window)\n{keys}")

    def do_quit(self, _: str) -> None:
        self.running = False

    do_exit = do_quit

    def do_consent(self, _: str) -> None:
        self.settings.consented = True
        self._save()
        self.say(f"{CONSENT}\nAgreement recorded.")

    def do_start(self, _: str) -> None:
        self.start()

    do_resume = do_start

    def do_pause(self, _: str) -> None:
        self.pause()

    def do_stop(self, _: str) -> None:
        self.stop()

    def do_clear(self, _: str) -> None:
        self.core.session.clear()

    def do_transcript(self, _: str) -> None:
        segments = self.core.session.buffer.slice()
        if not segments:
            self.say("Nothing heard in the last 90 seconds.")
        for segment in segments:
            self.say(f"  [{render.SPEAKERS[segment.speaker]}] {render.clean(segment.text)}")

    def do_ask(self, question: str) -> None:
        self.ask(question)

    def do_cancel(self, _: str) -> None:
        if self._query:
            self.core.queries.cancel(self._query)
        else:
            self.say("Nothing to cancel.")

    def do_diagram(self, _: str) -> None:
        self.say(render.clean(self._diagram) if self._diagram else "No card yet.")

    def do_share(self, destination: str) -> None:
        if not self._card:
            self.say("No card to share yet. Ask a question first.")
            return
        path = self.core.queries.share(self._card, destination.strip("\"'") or None)
        self.say(f"Saved {path}")
        self.say("It holds the answer and code excerpts, not the transcript. Read it before you send it.")

    def do_heard(self, value: str) -> None:
        self.settings.show_heard = _on_off(value, "heard on|off")
        self._save()
        self.say(f"Printing speech is {value.lower()}.")

    def do_connectors(self, _: str) -> None:
        for connector in self.core.connectors.values():
            info = connector.describe()
            if not info["supported"]:
                state = "not available yet"
            elif not info["installed"]:
                state = "not installed"
            elif info["signed_in"] is False:
                state = f"not signed in: sign in with {info['id']} itself, in a terminal"
            else:
                state = info["detail"] or "installed"
            selected = "*" if info["id"] == self.core.selected["provider"] else " "
            self.say(f"{selected} {info['id']:<12}{info['label']}: {state}")
            if info["note"]:
                self.say(f"              {info['note']}")

    def do_models(self, name: str) -> None:
        connector = self._connector(name or self.settings.provider, "models <connector>")
        efforts = connector.efforts()
        models = connector.models()
        if not models:
            self.say(f"No models found for {connector.label}.")
        for model in models:
            levels = efforts.get(model)
            self.say(f"  {model}" + (f"  (effort: {', '.join(levels)})" if levels else ""))

    def do_use(self, rest: str) -> None:
        parts = rest.split()
        if len(parts) not in (2, 3):
            raise UsageError("use <connector> <model> [effort]")
        self._select(parts[0], parts[1], parts[2] if len(parts) == 3 else None)

    def do_model(self, name: str) -> None:
        if not name or not self.settings.provider:
            raise UsageError("model <name>, after 'use <connector> <model>'")
        self._select(self.settings.provider, name, None)

    def do_effort(self, level: str) -> None:
        if not level or not self.settings.model:
            raise UsageError("effort <level>|default, after 'use <connector> <model>'")
        self._select(self.settings.provider, self.settings.model, None if level == "default" else level)

    def _select(self, provider: str, model: str, effort: str | None) -> None:
        connector = self._connector(provider, "use <connector> <model> [effort]")
        if effort and connector.supported:
            levels = connector.efforts().get(model, [])
            if effort not in levels:
                raise ValueError(f"Effort levels of {model}: {', '.join(levels) or 'none'}")
        self.core.set_model(provider, model, effort)
        self.settings.provider, self.settings.model, self.settings.effort = provider, model, effort
        self._save()
        known = connector.models()
        warning = "" if not known or model in known else f"\n'{model}' is not a listed model. Check: models {provider}"
        self.say(f"Using {connector.label}, {model}, effort {effort or 'default'}. {connector.note or ''}{warning}")

    def _connector(self, name: str | None, usage: str):
        if not name:
            raise UsageError(usage)
        if name not in self.core.connectors:
            raise ValueError(f"Unknown connector. One of: {', '.join(self.core.connectors)}")
        return self.core.connectors[name]

    def do_speech(self, name: str) -> None:
        if not name:
            for model in SPEECH_MODELS:
                selected = "*" if model == self.settings.speech_model else " "
                self.say(f"{selected} {model:<10}{SPEECH_NOTES.get(model, '')}")
            return
        self.core.set_speech_model(name)
        self.settings.speech_model = name
        self._save()
        self.say(f"Speech model: {name}")

    def do_repo(self, path: str) -> None:
        path = path.strip("\"'")
        if not path:
            raise UsageError("repo <folder>")
        resolved = str(Path(path).expanduser().resolve())
        self.core.set_repo(resolved)
        self.settings.repo_path = resolved
        self._save()
        self.say(f"Answering from {resolved}")
        if not find_rg():
            self.say("ripgrep (rg) was not found, so code cannot be searched. Install it, or set UNFOGME_RG.")

    def do_hotkey(self, rest: str) -> None:
        parts = rest.split(maxsplit=1)
        if not parts:
            for action, keys in self.settings.hotkeys.items():
                self.say(f"  {action:<8}{keys or 'off':<14}{ACTIONS[action]}")
            return
        if len(parts) != 2 or parts[0] not in HOTKEYS:
            raise UsageError("hotkey record|stop|ask <keys>|off, for example: hotkey record Ctrl+Shift+F9")
        action, value = parts
        keys = None if value.lower() == "off" else normalise(value)
        current = self.settings.hotkeys
        if keys and any(other == keys for name, other in current.items() if name != action):
            raise ValueError(f"{keys} is already used by another shortcut")
        wanted = {**current, action: keys}
        if why := self.hotkeys.set(wanted).get(action):
            self.hotkeys.set(current)
            raise ValueError(why)
        self.settings.hotkeys = wanted
        self._save()
        self.say(f"'{ACTIONS[action]}' is now {keys or 'off'}.")

    def do_mouse(self, value: str) -> None:
        if value not in ("x1", "x2", "off"):
            raise UsageError("mouse x1|x2|off (x1 is the back side button, x2 forward)")
        button = None if value == "off" else value
        self.core.set_mouse_button(button)
        self.settings.mouse_button = button
        self._save()
        self.say(f"Mouse button: {value}")

    def do_warm(self, value: str) -> None:
        enabled = _on_off(value, "warm on|off")
        self.core.set_warm(enabled)
        self.settings.warm_enabled = enabled
        self._save()
        self.say(f"Preparing cards while listening is {value.lower()}."
                 + (" Matching code is sent to your model without being asked." if enabled else ""))  # fmt: skip

    def do_settings(self, _: str) -> None:
        s = self.settings
        model = f"{s.provider} {s.model}, effort {s.effort or 'default'}" if s.model else "not chosen"
        rows = [
            ("state", self.core.session.state),
            ("repo", s.repo_path or "not chosen"),
            ("model", model),
            ("speech", s.speech_model),
            ("warm", "on" if s.warm_enabled else "off"),
            ("heard", "on" if s.show_heard else "off"),
            ("mouse", s.mouse_button or "off"),
            *((f"hotkey {a}", k or "off") for a, k in s.hotkeys.items()),
            ("consent", "given" if s.consented else "not given"),
            ("ripgrep", find_rg() or "missing"),
            ("saved in", str(self.settings_file)),
        ]
        for name, value in rows:
            self.say(f"  {name:<14}{value}")

    do_status = do_settings

    def toolbar(self) -> str:
        state = self.core.session.state
        heard = ""
        if state in ("listening", "degraded"):
            heard = f"  Mic {render.meter(self.levels['you'])}  Call {render.meter(self.levels['peer'])}"
        model = self.settings.model or "no model"
        keys = "  ".join(f"{k} {a}" for a, k in self.settings.hotkeys.items() if k)
        return f" {state}{heard} | {model} | {keys}"


def _on_off(value: str, usage: str) -> bool:
    if value.lower() not in ("on", "off"):
        raise UsageError(usage)
    return value.lower() == "on"

"""OpenCode CLI, with every tool denied and no session written to disk.

By default `opencode run` lets the model read files and run commands, and saves the
prompt in a database. The settings below were checked against OpenCode 1.3.13.
"""

import json
import re
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable

from pydantic import ValidationError

from .base import GlanceCard, HarnessAdapter, HarnessError
from .process import NO_WINDOW, clean_env, resolve_npm, run

AGENT = "unfogme-card"


def resolve_opencode() -> str | None:
    return resolve_npm("opencode", "opencode-ai", "node_modules", "opencode-windows-x64", "bin", "opencode.exe")


# The log line quotes the request too, but there every quote is escaped, so these only match real fields.
_STATUS = re.compile(r'"statusCode":(\d{3})')
_MESSAGE = re.compile(r'''"responseBody":"(?:\\.|[^"\\])*?\\"message\\":\s*\\"(.*?)\\"''')
# Waiting will not fix these within a meeting, though OpenCode keeps retrying.
_FATAL = {401: "not signed in", 402: "out of credit", 403: "access refused", 404: "model not found", 429: "usage limit reached"}


def fatal_error(log_line: str) -> str | None:
    """What to tell the user about a log line, or None. The line itself is never kept."""
    status = _STATUS.search(log_line)
    if not status or int(status[1]) not in _FATAL:
        return None
    message = _MESSAGE.search(log_line)
    detail = message[1].split(". ")[0] if message else _FATAL[int(status[1])]
    return f"OpenCode: {detail[:200]}. Choose another model on the Models page."


def parse_card(output: str) -> GlanceCard:
    """OpenCode has no schema option, so the card is JSON somewhere in the reply."""
    texts, error = [], None
    for line in output.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "text":
            texts.append(event["part"]["text"])
        elif event.get("type") == "error":
            error = event.get("error", {}).get("data", {}).get("message") or event.get("error", {}).get("name")
    if error:
        raise HarnessError(f"OpenCode: {str(error)[:300]}")
    found = re.search(r"\{.*\}", "".join(texts), re.DOTALL)
    return GlanceCard.model_validate_json(found[0] if found else "{}")


class OpenCodeAdapter(HarnessAdapter):
    TIMEOUT = 30.0

    def __init__(
        self, model: str, system_prompt: str, extra_config: dict | None = None, effort: str | None = None
    ) -> None:
        self.model = model
        self.effort = effort  # an OpenCode "variant"; None leaves it to the tool
        if effort not in (None, "minimal", "low"):
            self.TIMEOUT = 90.0
        self.system_prompt = system_prompt
        self.extra_config = extra_config or {}
        self._dir: tempfile.TemporaryDirectory | None = None

    def check(self) -> str | None:
        return resolve_opencode()

    def environment(self) -> dict[str, str]:
        if self._dir is None:
            self._dir = tempfile.TemporaryDirectory(prefix="unfogme-oc-", ignore_cleanup_errors=True)
        schema = json.dumps(GlanceCard.model_json_schema())
        config = {
            "share": "disabled",
            "autoupdate": False,
            "permission": {"*": "deny"},
            "agent": {
                AGENT: {
                    "mode": "primary",
                    "prompt": f"{self.system_prompt}\n\nReply with one JSON object only, matching this schema:\n{schema}",
                    "permission": {"*": "deny"},
                    "tools": {"*": False},
                },
                "title": {"disable": True},  # would be a second, billed call
            },
            **self.extra_config,
        }
        return {
            **clean_env(),
            "OPENCODE_CONFIG_CONTENT": json.dumps(config),
            "OPENCODE_DB": ":memory:",  # keeps the transcript off disk
            "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
            "OPENCODE_DISABLE_AUTOUPDATE": "1",
            "XDG_CONFIG_HOME": self._dir.name,  # no global plugins or MCP servers
        }

    def command(self, executable: str) -> list[str]:
        args = [executable, "run", "--pure", "--agent", AGENT, "--model", self.model, "--format", "json"]
        # Without --print-logs, a failed request is written to a log file with the whole prompt in it.
        args += ["--print-logs", "--log-level", "ERROR"]
        return [*args, "--variant", self.effort] if self.effort else args

    def ask(
        self, prompt: str, cancel: threading.Event, on_answer: Callable[[str], None] | None = None
    ) -> GlanceCard:
        deadline = time.monotonic() + self.TIMEOUT
        try:
            try:
                return parse_card(self._call(prompt, deadline, cancel))
            except ValidationError:
                repair = f"{prompt}\n\nReturn only the JSON object, with every field of the schema."
                return parse_card(self._call(repair, deadline, cancel))
        except ValidationError as error:
            raise HarnessError("OpenCode did not return a card. Try another model.") from error

    def _call(self, prompt: str, deadline: float, cancel: threading.Event) -> str:
        executable = self.check()
        if not executable:
            raise HarnessError("The opencode command was not found")
        env = self.environment()
        try:
            process = subprocess.Popen(
                self.command(executable), cwd=self._dir.name, env=env, stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                creationflags=NO_WINDOW,
            )  # fmt: skip
        except OSError as error:
            raise HarnessError(f"Could not start OpenCode: {error}") from error
        output: list[str] = []
        failure: list[str] = []

        def send() -> None:
            try:
                process.stdin.write(prompt)  # never on the command line
                process.stdin.close()
            except OSError:
                pass  # it has already exited; the output says why

        def watch() -> None:
            for line in process.stderr:
                if not failure and (message := fatal_error(line)):
                    failure.append(message)

        threads = [
            threading.Thread(target=send, daemon=True),
            threading.Thread(target=watch, daemon=True),
            threading.Thread(target=lambda: output.extend(process.stdout), daemon=True),
        ]
        for thread in threads:
            thread.start()
        try:
            while process.poll() is None:
                if failure:
                    raise HarnessError(failure[0])
                if cancel.is_set():
                    raise HarnessError("Cancelled")
                if time.monotonic() > deadline:
                    raise HarnessError("OpenCode did not answer in time. Try another model or a lower effort.")
                time.sleep(0.05)
            for thread in threads:
                thread.join(timeout=2)
            if failure:
                raise HarnessError(failure[0])
            return "".join(output)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    def close(self) -> None:
        if self._dir:
            self._dir.cleanup()
            self._dir = None

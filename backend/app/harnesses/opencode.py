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
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                creationflags=NO_WINDOW,
            )  # fmt: skip
        except OSError as error:
            raise HarnessError(f"Could not start OpenCode: {error}") from error
        try:
            data: str | None = prompt  # over stdin, never on the command line
            while True:
                try:
                    return process.communicate(data, timeout=0.1)[0]
                except subprocess.TimeoutExpired:
                    data = None
                if cancel.is_set():
                    raise HarnessError("Cancelled")
                if time.monotonic() > deadline:
                    # It retries rate limits silently for a long time, so say what may be wrong.
                    raise HarnessError("OpenCode did not answer in time. The model may be rate limited or out of credit.")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)

    def close(self) -> None:
        if self._dir:
            self._dir.cleanup()
            self._dir = None

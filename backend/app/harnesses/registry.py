"""The coding tools a user can connect. Nothing is chosen for them."""

import json
import re
import shutil

from .base import HarnessAdapter
from .claude_code import SYSTEM_PROMPT, ClaudeCodeAdapter, resolve_claude
from .opencode import OpenCodeAdapter, resolve_opencode
from .process import open_console, run

# A leading dash would be read by the CLI as another option.
MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/\[\]\-]{0,99}")
CLAUDE_MODELS = ["haiku", "sonnet", "opus", "fable"]  # aliases the CLI resolves to the latest version


class Connector:
    id: str
    label: str
    supported = True
    note: str | None = None  # why it cannot be selected, or what to know before choosing it

    def path(self) -> str | None: ...

    def signed_in(self) -> tuple[bool | None, str | None]:
        """Whether it is signed in (None if unknown) and a short description."""
        return None, None

    def models(self) -> list[str]:
        return []

    def login_args(self) -> list[str] | None:
        return None

    def adapter(self, model: str) -> HarnessAdapter:
        raise ValueError(f"{self.label} cannot be selected yet")

    def describe(self) -> dict:
        path = self.path()
        signed_in, detail = self.signed_in() if path and self.supported else (None, None)
        return {
            "id": self.id, "label": self.label, "installed": path is not None, "supported": self.supported,
            "signed_in": signed_in, "detail": detail, "note": self.note,
        }  # fmt: skip

    def sign_in(self) -> None:
        args = self.login_args()
        if not self.path() or not args:
            raise ValueError(f"{self.label} is not installed")
        open_console(args)


class Claude(Connector):
    id, label = "claude", "Claude Code"
    note = "Questions and code excerpts go to Anthropic."

    def path(self):
        return resolve_claude()

    def signed_in(self):
        try:
            status = json.loads(run([self.path(), "auth", "status"]))
        except ValueError:
            return None, None
        # Only the plan: the output also holds the account's email, which we do not need.
        plan = status.get("subscriptionType")
        return bool(status.get("loggedIn")), f"{plan} plan" if plan else status.get("authMethod")

    def models(self):
        return CLAUDE_MODELS

    def login_args(self):
        return [self.path(), "auth", "login"]

    def adapter(self, model):
        return ClaudeCodeAdapter(model)


class OpenCode(Connector):
    id, label = "opencode", "OpenCode"
    note = "Data goes to the provider in the model name. API keys are billed per use. Slower than Claude Code."

    def path(self):
        return resolve_opencode()

    def signed_in(self):
        count = len(self.models())
        return count > 0, f"{count} models available"

    def models(self):
        path = self.path()
        if not path:
            return []
        lines = (line.strip() for line in run([path, "models"], timeout=30).splitlines())
        return [line for line in lines if "/" in line and MODEL_NAME.fullmatch(line)]

    def login_args(self):
        return [self.path(), "providers", "login"]

    def adapter(self, model):
        return OpenCodeAdapter(model, SYSTEM_PROMPT)


class Codex(Connector):
    id, label, supported = "codex", "Codex CLI", False
    note = (
        "Not available yet. Its read-only mode still lets the model read files, including secrets, "
        "and it has not been tested here."
    )

    def path(self):
        return shutil.which("codex")


class Antigravity(Connector):
    id, label, supported = "antigravity", "Antigravity CLI (agy)", False
    note = "Not available yet. No documented way to run it without tools, and it has not been tested here."

    def path(self):
        return shutil.which("agy")


def default_connectors() -> dict[str, Connector]:
    return {c.id: c for c in (Claude(), OpenCode(), Codex(), Antigravity())}


def create_adapter(connectors: dict[str, Connector], provider: str, model: str) -> HarnessAdapter:
    connector = connectors.get(provider)
    if connector is None:
        raise ValueError("Unknown connector")
    if not connector.supported or not connector.path():
        raise ValueError(f"{connector.label} is not available")
    if not MODEL_NAME.fullmatch(model):
        raise ValueError("Not a model name")
    return connector.adapter(model)

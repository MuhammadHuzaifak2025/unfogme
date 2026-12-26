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
CLAUDE_EFFORTS = ["low", "medium", "high", "xhigh", "max"]
CLAUDE_MODELS = ["haiku", "sonnet", "opus", "fable"]  # aliases the CLI resolves to the latest version


def parse_catalog(output: str) -> dict[str, list[str]]:
    """`opencode models --verbose` prints each model name followed by a JSON description."""
    catalog: dict[str, list[str]] = {}
    for match in re.finditer(r"^(\S+/\S+)\n(\{.*?^\})", output.replace("\r\n", "\n"), re.DOTALL | re.MULTILINE):
        if not MODEL_NAME.fullmatch(match[1]):
            continue
        try:
            variants = json.loads(match[2]).get("variants") or {}
        except ValueError:
            variants = {}
        catalog[match[1]] = [v for v in variants if MODEL_NAME.fullmatch(v)]
    return catalog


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

    def efforts(self) -> dict[str, list[str]]:
        """Reasoning effort levels offered by each model."""
        return {}

    def login_args(self) -> list[str] | None:
        return None

    def adapter(self, model: str, effort: str | None = None) -> HarnessAdapter:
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

    def efforts(self):
        return {model: CLAUDE_EFFORTS for model in CLAUDE_MODELS}

    def login_args(self):
        return [self.path(), "auth", "login"]

    def adapter(self, model, effort=None):
        if effort and effort not in CLAUDE_EFFORTS:
            raise ValueError("Not an effort level of Claude Code")
        return ClaudeCodeAdapter(model, effort)


class OpenCode(Connector):
    id, label = "opencode", "OpenCode"
    note = "Data goes to the provider in the model name. API keys are billed per use. Slower than Claude Code."

    def path(self):
        return resolve_opencode()

    _catalog: dict[str, list[str]] | None = None

    def catalog(self) -> dict[str, list[str]]:
        """Every model and its variants. Listing takes seconds, so it is kept until refreshed."""
        if self._catalog is None and (path := self.path()):
            self._catalog = parse_catalog(run([path, "models", "--verbose"], timeout=40)) or None
        return self._catalog or {}

    def signed_in(self):
        self._catalog = None  # a refresh: the user may have signed in since
        count = len(self.catalog())
        return count > 0, f"{count} models available"

    def models(self):
        return list(self.catalog())

    def efforts(self):
        return {model: variants for model, variants in self.catalog().items() if variants}

    def login_args(self):
        return [self.path(), "providers", "login"]

    def adapter(self, model, effort=None):
        return OpenCodeAdapter(model, SYSTEM_PROMPT, effort=effort)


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


def create_adapter(
    connectors: dict[str, Connector], provider: str, model: str, effort: str | None = None
) -> HarnessAdapter:
    connector = connectors.get(provider)
    if connector is None:
        raise ValueError("Unknown connector")
    if not connector.supported or not connector.path():
        raise ValueError(f"{connector.label} is not available")
    if not MODEL_NAME.fullmatch(model):
        raise ValueError("Not a model name")
    if effort and not MODEL_NAME.fullmatch(effort):
        raise ValueError("Not an effort level")
    return connector.adapter(model, effort)

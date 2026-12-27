import sys
import threading
import time

import pytest

from app.context.code_search import find_rg
from app.harnesses.claude_code import claude_env
from app.harnesses.base import HarnessError
from app.harnesses.claude_code import ClaudeCodeAdapter
from app.harnesses.opencode import OpenCodeAdapter
from app.harnesses.registry import parse_catalog
from app.query import QueryService
from tests.fakes import FakeHarness, fake_session

needs_rg = pytest.mark.skipif(find_rg() is None, reason="ripgrep not available")


def run(repo, question):
    events, done = [], threading.Event()

    def emit(kind, data):
        events.append((kind, data))
        if kind in ("query.card", "query.error"):
            done.set()

    service = QueryService(fake_session(), FakeHarness(), emit)
    if repo:
        service.set_repo(str(repo))
    service.start(question)
    assert done.wait(10)
    return service, dict(events)


@needs_rg
def test_context_then_card_with_checked_refs(repo):
    service, events = run(repo, "how do we calculate credits?")
    assert events["query.context"]["hits"][0]["path"] == "billing/credits.py"
    refs = events["query.card"]["card"]["implemented"]
    assert [r["verified"] for r in refs] == [True, False]
    assert "math.ceil" in service.harness.prompts[0]


@needs_rg
def test_no_match_does_not_call_the_model(repo):
    service, events = run(repo, "kubernetes ingress")
    assert events["query.error"]["code"] == "no_match"
    assert service.harness.prompts == []


def test_no_repo():
    assert run(None, "credits")[1]["query.error"]["code"] == "no_repo"


def test_nothing_heard():
    assert run(None, None)[1]["query.error"]["code"] == "no_input"


def test_the_model_gets_no_tools_and_saves_nothing():
    command = ClaudeCodeAdapter("haiku").command("claude")
    assert command[command.index("--tools") + 1] == ""
    assert command[command.index("--effort") + 1] == "low"
    assert {"--safe-mode", "--strict-mcp-config", "--no-session-persistence"} <= set(command)


class Scripted(ClaudeCodeAdapter):
    """Runs a stand-in program in place of the CLI."""

    def __init__(self, script: str) -> None:
        super().__init__("haiku")
        self.script = script

    def check(self):
        return sys.executable

    def command(self, executable):
        return [executable, "-c", self.script]


CARD = (
    "{'topic':'t','direct_answer':'a','implemented':[],'not_implemented':[],"
    "'mermaid_diagram':'m','clarifying_question':'q'}"
)


def test_adapter_retries_a_malformed_card_once():
    script = f"""
import json, sys
for output in ({{}}, {CARD}):
    sys.stdin.readline()
    print(json.dumps({{'type':'result','subtype':'success','structured_output':output}}), flush=True)
"""
    adapter = Scripted(script)
    assert adapter.ask("q", threading.Event()).topic == "t"
    adapter.close()


def test_adapter_reports_why_the_cli_failed():
    adapter = Scripted("import sys; sys.exit('Please sign in')")
    with pytest.raises(HarnessError, match="Please sign in"):
        adapter.ask("q", threading.Event())
    adapter.close()


@needs_rg
def test_an_empty_question_uses_what_was_heard(repo):
    events, done = {}, threading.Event()

    def emit(kind, data):
        events[kind] = data
        if kind in ("query.card", "query.error"):
            done.set()

    session = fake_session()
    now = time.time()
    session.buffer.add("PEER", "how are credits charged", now - 3, now - 1)
    service = QueryService(session, FakeHarness(), emit)
    service.set_repo(str(repo))
    service.start()
    assert done.wait(10)
    assert "query.card" in events
    prompt = service.harness.prompts[0]
    assert "how are credits charged" in prompt and "PEER" not in prompt


@needs_rg
def test_without_a_model_the_code_is_shown_but_nothing_is_sent(repo):
    events, done = {}, threading.Event()

    def emit(kind, data):
        events[kind] = data
        if kind == "query.error":
            done.set()

    service = QueryService(fake_session(), None, emit)
    service.set_repo(str(repo))
    service.start("how do we calculate credits?")
    assert done.wait(10)
    assert events["query.error"]["code"] == "no_model" and events["query.context"]["hits"]


def test_effort_is_passed_to_each_tool():
    command = ClaudeCodeAdapter("sonnet", "high").command("claude")
    assert command[command.index("--effort") + 1] == "high"
    assert ClaudeCodeAdapter("sonnet", "high").TIMEOUT > ClaudeCodeAdapter("sonnet").TIMEOUT

    assert "--variant" not in OpenCodeAdapter("a/b", "p").command("opencode")
    command = OpenCodeAdapter("a/b", "p", effort="max").command("opencode")
    assert command[command.index("--variant") + 1] == "max"


def test_opencode_model_list_with_variants():
    output = 'a/one\n{\n  "variants": {\n    "low": {},\n    "high": {}\n  }\n}\nb/two\n{\n  "variants": {}\n}\n'
    assert parse_catalog(output) == {"a/one": ["low", "high"], "b/two": []}


@needs_rg
def test_a_cancelled_question_says_so(repo):
    class Slow(FakeHarness):
        def ask(self, prompt, cancel, on_answer=None):
            cancel.wait(10)
            raise HarnessError("Cancelled")

    events, asking = [], threading.Event()

    def emit(kind, data):
        events.append((kind, data.get("code")))
        if kind == "query.context":
            asking.set()

    service = QueryService(fake_session(), Slow(), emit)
    service.set_repo(str(repo))
    query_id = service.start("how are credits charged?")
    assert asking.wait(10)
    service.cancel(query_id)
    service.cancel(query_id)
    assert events.count(("query.error", "cancelled")) == 1


def test_claude_does_not_get_an_api_key_unless_asked(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "key")
    monkeypatch.delenv("UNFOGME_USE_API_KEY", raising=False)
    assert "ANTHROPIC_API_KEY" not in claude_env()
    monkeypatch.setenv("UNFOGME_USE_API_KEY", "1")
    assert claude_env()["ANTHROPIC_API_KEY"] == "key"

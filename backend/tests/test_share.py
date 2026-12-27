import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.context.code_search import Context, Hit, find_rg
from app.harnesses.base import HarnessError
from app.main import create_app
from app.query import QueryService
from app.share import Answered, markdown, save

from fakes import FakeConnector, FakeHarness, fake_session

needs_rg = pytest.mark.skipif(find_rg() is None, reason="ripgrep not available")


@pytest.fixture(autouse=True)
def shares(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "shares"
    monkeypatch.setenv("UNFOGME_SHARE_DIR", str(folder))
    return folder


def answered(repo: Path, **changes) -> Answered:
    snippet = "def charge():\n    return 1  # see ```docs```"
    hits = [Hit("billing/credits.py", 2, 1, 2, "charge", snippet, 1.0), Hit("ui/header.ts", 1, 1, 3, None, "x", 0.5)]
    card = {
        "topic": "Credits", "direct_answer": "Rounded up.", "mermaid_diagram": "flowchart LR\n  a-->b",
        "implemented": [{"summary": "charge", "ref": "billing/credits.py:2", "verified": True}],
        "not_implemented": [{"summary": "refunds"}], "clarifying_question": "Refunds?",
    }  # fmt: skip
    values = dict(question="How are credits charged?", card=card, context=Context(["credit"], hits), repo=repo,
                  commit="abc123", model="Fake, small", answered_at=time.time())  # fmt: skip
    return Answered(**{**values, **changes})


def test_the_file_holds_the_references_and_their_code(repo):
    text = markdown(answered(repo))
    for wanted in ("# Credits", "How are credits charged?", "Rounded up.", "`billing/credits.py:2`",
                   "### `billing/credits.py:1-2` `charge`", "return 1", "```mermaid\nflowchart LR", "Refunds?",
                   "Fake, small", "`abc123`", "Line numbers refer to the commit above"):  # fmt: skip
        assert wanted in text
    assert "````python" in text  # a longer fence than the backticks inside the code
    assert "Also searched: `ui/header.ts:1-3`" in text and "transcript" not in text


def test_no_secrets_or_local_paths_leave_the_machine(repo):
    base = answered(repo)
    token = "ghp_" + "a1" * 15  # built here so no token-like literal is committed
    home = str(Path.home())
    doubled = home.replace("\\", "\\\\")
    base.context.hits[0].snippet = "\n".join(
        [f"KEY = '{token}'", f"A = r'{repo}\\data.csv'", f"B = '{repo.as_posix()}/x'", f"C = '{doubled}'",
         r"D = 'C:\Users\Jane\notes'", "route = '/users/settings'"]
    )  # fmt: skip
    base.card.update(direct_answer=f"See {repo}\\billing. ![x](http://evil.example/p) <img src=y> {token}")
    text = markdown(base)
    assert token not in text and "[REDACTED]" in text
    assert str(repo) not in text and repo.as_posix() not in text
    assert home not in text and doubled not in text and "Jane" not in text
    assert "r'data.csv'" in text and "'/users/settings'" in text
    assert "<img" not in text and "![x]" not in text


def test_warnings_about_what_may_not_match(repo):
    base = answered(repo, question=None, prepared=True, stale=True)
    base.context.uncommitted = {"billing/credits.py"}
    base.card["implemented"] = [{"summary": "made up", "ref": str(repo / "nope.py") + ":1", "verified": False}]
    text = markdown(base)
    assert "The transcript is not included" in text
    assert "Prepared in the background" in text and "code changed" in text
    assert "`nope.py:1` (not checked" in text
    assert "## Code the model was given" in text and "uncommitted changes" in text


def test_names_do_not_collide_and_nothing_is_overwritten(repo, shares, tmp_path):
    first, second = save(answered(repo)), save(answered(repo))
    assert first.parent == shares.resolve() and first.name.endswith("-credits.md")
    assert second.name.endswith("-credits-2.md")

    mine = tmp_path / "mine.md"
    mine.write_text("keep", encoding="utf-8")
    assert save(answered(repo), str(mine)).name == "mine-2.md" and mine.read_text(encoding="utf-8") == "keep"
    assert save(answered(repo), str(tmp_path / "for-sam")).name == "for-sam.md"
    assert save(answered(repo), str(tmp_path / "out") + "/").parent.name == "out"


def ask(service, events, question):
    done = threading.Event()

    def emit(kind, data):
        events.append((kind, data))
        if kind == "query.error" or (kind == "query.card" and not data["cached"]):
            done.set()

    service.emit = emit
    query_id = service.start(question)
    assert done.wait(10)
    return query_id


@needs_rg
def test_a_heard_question_is_shared_without_the_transcript(repo):
    session = fake_session()
    now = time.time()
    session.buffer.add("PEER", "so about credits, Priya is leaving next month", now - 3, now - 1)
    service = QueryService(session, FakeHarness(), None)
    service.set_repo(str(repo))
    text = service.share(ask(service, [], None)).read_text(encoding="utf-8")
    assert "Priya" not in text and "math.ceil" in text and "sk_live" not in text
    with pytest.raises(ValueError, match="no longer available"):
        service.share("0" * 32)


@needs_rg
def test_a_card_prepared_earlier_can_be_shared(repo):
    service = QueryService(fake_session(), FakeHarness(), None)
    service.set_repo(str(repo))
    question = "how do we calculate credits?"
    ask(service, [], question)

    class Failing(FakeHarness):
        def ask(self, prompt, cancel, on_answer=None):
            raise HarnessError("offline")

    service.harness = Failing()  # only the prepared card is left to share
    events: list = []
    query_id = ask(service, events, question)
    assert dict(events)["query.card"]["cached"]
    assert "Prepared in the background" in service.share(query_id).read_text(encoding="utf-8")


@needs_rg
def test_the_api_shares_only_into_the_shares_folder(repo, shares, tmp_path):
    app = create_app("t", 1, fake_session(), {"fake": FakeConnector()})
    headers = {"Authorization": "Bearer t"}
    elsewhere = tmp_path / "elsewhere.md"
    with TestClient(app, base_url="http://127.0.0.1:1", headers=headers) as client:
        config = {"repo_path": str(repo), "provider": "fake", "model": "small"}
        assert client.put("/config", json=config).status_code == 204
        with client.websocket_connect("/events", headers={**headers, "Host": "127.0.0.1:1"}) as socket:
            query_id = client.post("/query", json={"question": "how are credits charged?"}).json()["query_id"]
            while socket.receive_json()["type"] not in ("query.card", "query.error"):
                pass
        saved = client.post("/share", json={"query_id": query_id, "destination": str(elsewhere)})
        assert saved.status_code == 200 and Path(saved.json()["path"]).parent == shares.resolve()
        assert not elsewhere.exists()
        assert "Fake, small" in Path(saved.json()["path"]).read_text(encoding="utf-8")
        assert client.post("/share", json={"query_id": "nope"}).status_code == 404

import threading
import time

import pytest

from app.context.code_search import find_rg
from app.harnesses.claude_code import AnswerWatcher
from app.query import QueryService
from app.warm import WarmLoop
from tests.fakes import FakeHarness, fake_session

needs_rg = pytest.mark.skipif(find_rg() is None, reason="ripgrep not available")


def setup(repo):
    events = []
    session = fake_session()
    queries = QueryService(session, FakeHarness(), lambda kind, data: events.append((kind, data)))
    session.on_clear = queries.clear_topics
    queries.set_repo(str(repo))
    session.start()
    warm = WarmLoop(session, queries)
    assert not warm.enabled  # opt-in
    warm.enabled = True
    return session, queries, warm, events


def say(session, text):
    now = time.time()
    session.buffer.add("PEER", text, now - 2, now - 1)


def ask(queries, events):
    events.clear()
    queries.start("how are credits charged?")
    end = time.time() + 10
    while not any(k == "query.card" and not d["cached"] for k, d in events):
        assert time.time() < end, events
        time.sleep(0.01)
    return [d for k, d in events if k == "query.card"]


@needs_rg
def test_small_talk_and_repeats_do_not_call_the_model(repo):
    session, queries, warm, events = setup(repo)
    say(session, "did you have a nice weekend in the mountains")
    assert not warm.tick()
    say(session, "how do we charge credits for a completion")
    assert warm.tick()
    assert not warm.tick()  # nothing new was said
    say(session, "yes the credits charge for a completion")
    assert not warm.tick()  # same topic
    assert len(queries.harness.prompts) == 1
    assert [k for k, _ in events].count("topic.warmed") == 1
    session.close()


@needs_rg
def test_a_prepared_card_comes_first_and_is_marked_when_the_code_changes(repo):
    session, queries, warm, events = setup(repo)
    say(session, "how do we charge credits for a completion")
    assert warm.tick()

    cards = ask(queries, events)
    assert [c["cached"] for c in cards] == [True, False]
    assert cards[0]["stale"] is False
    assert any(k == "query.partial" for k, _ in events)

    path = repo / "billing" / "credits.py"
    path.write_text(path.read_text(encoding="utf-8") + "\n# changed\n", encoding="utf-8")
    assert ask(queries, events)[0]["stale"] is True
    session.close()


@needs_rg
def test_clear_forgets_prepared_cards(repo):
    session, queries, warm, events = setup(repo)
    say(session, "how do we charge credits for a completion")
    assert warm.tick()
    session.clear()
    assert [c["cached"] for c in ask(queries, events)] == [False]
    session.close()


@needs_rg
def test_nothing_is_prepared_while_paused_or_switched_off(repo):
    session, queries, warm, _ = setup(repo)
    say(session, "how do we charge credits for a completion")
    warm.enabled = False
    assert not warm.tick()
    warm.enabled = True
    session.pause()
    assert not warm.tick()
    assert queries.harness.prompts == []
    session.close()


def test_the_answer_is_shown_once_its_string_is_complete():
    seen = []
    watcher = AnswerWatcher(seen.append)
    for part in ['{"topic":"t","direct_', 'answer":"Uses \\"ceil\\', '" rounding', '.","implemented":[']:
        watcher.feed({"event": {"delta": {"type": "input_json_delta", "partial_json": part}}})
    assert seen == ['Uses "ceil" rounding.']

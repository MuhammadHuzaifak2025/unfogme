"""One question from start to card. A new question cancels the one in flight."""

import logging
import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

from .context.code_search import CodeSearch, Context, SearchTimeout, find_hit, find_rg
from .context.redact import redact
from .context.topics import TopicCache
from .harnesses.base import GlanceCard, HarnessAdapter, HarnessError
from .session import Session
from .share import Answered, save

log = logging.getLogger(__name__)

TRANSCRIPT_SECONDS = 90
SHAREABLE = 16  # cards kept in memory so they can be shared


def verified_refs(card: GlanceCard, context: Context) -> list[dict]:
    """A ref is trusted only if that line was actually shown to the model."""
    items = []
    for item in card.implemented[:4]:
        ok = find_hit(item.ref, context.hits) is not None
        items.append({"summary": item.summary, "ref": item.ref.strip(), "verified": ok})
    return items


def card_payload(card: GlanceCard, context: Context) -> dict:
    return {
        **card.model_dump(exclude={"implemented", "not_implemented"}),
        "implemented": verified_refs(card, context),
        "not_implemented": [m.model_dump() for m in card.not_implemented[:3]],
    }


def transcript_prompt(segments) -> str:
    # No speaker names: in one room a single mic hears everyone, so they would mislead.
    heard = "\n".join(s.text for s in segments)
    return (
        "A conversation between people in a meeting, one utterance per line, newest last. "
        f"Speakers are not identified:\n{heard}\n\nAnswer the latest technical question in it."
    )


class QueryService:
    def __init__(
        self, session: Session, harness: HarnessAdapter | None, emit: Callable[[str, dict], None]
    ) -> None:
        self.session = session
        self.harness = harness
        self.emit = emit
        self.repo: Path | None = None
        self.model: str | None = None  # how the current harness is named in a shared card
        self._answered: OrderedDict[str, Answered] = OrderedDict()
        self._lock = threading.Lock()
        self._current: tuple[str, threading.Event] | None = None
        self._running: set[str] = set()
        self._background = threading.Event()
        self.topics = TopicCache()

    def set_repo(self, path: str) -> None:
        repo = Path(path)
        if not repo.is_absolute() or not repo.is_dir():
            raise ValueError("Not a folder")
        if repo.resolve() != self.repo:
            self.clear_topics()
        self.repo = repo.resolve()
        if self.harness:
            threading.Thread(target=self.harness.prewarm, daemon=True).start()

    def start(self, question: str | None = None) -> str:
        """Returns at once. Progress arrives as query.* events."""
        query_id = uuid.uuid4().hex
        cancel = threading.Event()
        with self._lock:
            if self._current:
                self._current[1].set()
            self._current = (query_id, cancel)
            self._running.add(query_id)
            self._background.set()  # the person waiting comes first
        threading.Thread(target=self._run, args=(query_id, question, cancel), name="query", daemon=True).start()
        return query_id

    def share(self, query_id: str, destination: str | None = None) -> Path:
        """Writes the card of that question to a Markdown file and returns where."""
        with self._lock:
            answered = self._answered.get(query_id)
        if answered is None:
            raise ValueError("That card is no longer available. Ask again, then share.")
        return save(answered, destination)

    def _remember(self, query_id: str, answered: Answered) -> None:
        with self._lock:
            self._answered[query_id] = answered
            self._answered.move_to_end(query_id)
            while len(self._answered) > SHAREABLE:
                self._answered.popitem(last=False)

    def set_harness(self, harness: HarnessAdapter | None, model: str | None = None) -> None:
        """Switch connector or model. Cards prepared with the old one are dropped."""
        with self._lock:
            old, self.harness = self.harness, harness
            self.model = model
            self._stop_current()
        self.clear_topics()
        if old:
            old.close()
        if harness:
            threading.Thread(target=harness.prewarm, daemon=True).start()

    def cancel(self, query_id: str) -> None:
        with self._lock:
            if self._current and self._current[0] == query_id:
                self._stop_current()

    def _stop_current(self) -> None:
        """Cancel without a successor, and say so, or a window would wait for ever. Holds the lock."""
        if self._current and self._current[0] in self._running and not self._current[1].is_set():
            self._current[1].set()
            self.emit("query.error", {"query_id": self._current[0], "code": "cancelled", "message": "Cancelled."})

    def cancel_background(self) -> None:
        self._background.set()

    def clear_topics(self) -> None:
        self.topics.clear()
        self.cancel_background()

    def prepare(self, context: Context, segments) -> bool:
        """Make a card for this topic ahead of time. Skipped while a question is being answered."""
        repo, rg = self.repo, find_rg()
        with self._lock:
            harness = self.harness
            if harness is None or repo is None or rg is None or self._running:
                return False
            cancel = self._background = threading.Event()
        generation = self.topics.generation
        head = CodeSearch(repo, rg).head()
        found = self.topics.match(repo, context, head)
        if found and not found[1]:
            return False
        ask = redact(transcript_prompt(segments))
        card = harness.ask(f"{ask}\n\n{context.prompt()}", cancel)
        self.topics.put(repo, context, card_payload(card, context), head, generation)
        if generation != self.topics.generation:
            return False
        self.emit("topic.warmed", {"topic": card.topic, "files": sorted({h.path for h in context.hits})})
        harness.prewarm()
        return True

    def close(self) -> None:
        self.cancel_background()
        with self._lock:
            if self._current:
                self._current[1].set()
        if self.harness:
            self.harness.close()

    def _run(self, query_id: str, question: str | None, cancel: threading.Event) -> None:
        started = time.monotonic()

        def send(kind: str, **data) -> None:
            if not cancel.is_set():
                self.emit(kind, {"query_id": query_id, **data})

        def fail(code: str, message: str) -> None:
            log.info("question %s: %s (%s)", query_id[:6], code, message)
            send("query.error", code=code, message=message)

        try:
            question = (question or "").strip()
            segments = []
            if not question:
                self.session.flush()  # the question is often still being said
                segments = self.session.buffer.slice(TRANSCRIPT_SECONDS)
                if not segments:
                    return fail("no_input", "Nothing has been heard in the last 90 seconds.")

            repo, rg = self.repo, find_rg()
            if repo is None:
                return fail("no_repo", "Choose a repository first.")
            if rg is None:
                return fail("no_rg", "ripgrep was not found.")

            search = CodeSearch(repo, rg)
            generation = self.topics.generation
            context = search.search(question or " ".join(s.text for s in segments))
            # Counts only: speech, code and answers stay out of the log.
            log.info("question %s: %s, %d code matches", query_id[:6],
                     "typed" if question else f"from {len(segments)} heard lines", len(context.hits))
            send(
                "query.context",
                terms=context.terms,
                hits=[{"path": h.path, "line": h.line, "symbol": h.symbol} for h in context.hits],
            )
            if not context.hits:
                return fail("no_match", "No code in the repository matched.")

            head = search.head()
            typed = question or None
            # A prepared card answers the topic, not necessarily this question, so a fresh one follows.
            if found := self.topics.match(repo, context, head):
                entry, stale = found
                self._remember(query_id, Answered(typed, entry.card, entry.context, repo, entry.head, self.model,
                                                  entry.warmed_at, prepared=True, stale=stale))
                send("query.card", card=entry.card, cached=True, stale=stale,
                     age_s=round(time.time() - entry.warmed_at), latency_ms=round((time.monotonic() - started) * 1000))

            harness, model = self.harness, self.model
            if harness is None:
                return fail("no_model", "Choose a connector and a model in Settings.")

            ask = f"Question: {question}" if question else transcript_prompt(segments)
            card = harness.ask(
                f"{redact(ask)}\n\n{context.prompt()}",
                cancel,
                on_answer=lambda answer: send("query.partial", direct_answer=answer),
            )
            payload = card_payload(card, context)
            log.info("question %s: card in %.1f s", query_id[:6], time.monotonic() - started)
            if not cancel.is_set():  # before the event, so the card can be shared as soon as it is seen
                self._remember(query_id, Answered(typed, payload, context, repo, head, model, time.time()))
            send("query.card", card=payload, cached=False, stale=False, age_s=0,
                 latency_ms=round((time.monotonic() - started) * 1000))
            if not cancel.is_set():
                self.topics.put(repo, context, payload, head, generation)
        except SearchTimeout as error:
            fail("search_timeout", f"{error}. There may be matches: choose a smaller folder and ask again.")
        except HarnessError as error:
            fail("harness", str(error))
        except Exception:
            log.exception("Query failed")
            fail("internal", "The query failed. See the log.")
        finally:
            with self._lock:
                self._running.discard(query_id)
            if not cancel.is_set() and self.harness:
                self.harness.prewarm()

"""Every minute, prepare a card for the technical topic being discussed, if it is a new one."""

import logging
import threading

from .context.code_search import CodeSearch, SearchTimeout, find_rg
from .context.topics import is_relevant
from .harnesses.base import HarnessError
from .query import QueryService
from .session import Session

log = logging.getLogger(__name__)


class WarmLoop:
    def __init__(self, session: Session, queries: QueryService, interval: float = 60) -> None:
        self.session = session
        self.queries = queries
        self.interval = interval
        self.enabled = False  # it sends speech without being asked, so it is opt-in
        self._last_segment = 0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="warm", daemon=True)
        self._thread.start()

    def close(self) -> None:
        self._stop.set()
        self.queries.cancel_background()

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                self.tick()
            except (HarnessError, SearchTimeout) as error:
                log.info("Warm-up skipped: %s", error)
            except Exception:
                log.exception("Warm-up failed")

    def tick(self) -> bool:
        """True if a card was prepared. Calls the model only for a new, relevant topic."""
        if not self.enabled or self.session.state not in ("listening", "degraded"):
            return False
        repo, rg = self.queries.repo, find_rg()
        if self.queries.harness is None or repo is None or rg is None:
            return False
        segments = self.session.buffer.slice()
        fresh = [s for s in segments if s.id > self._last_segment]
        if not fresh:
            return False
        self._last_segment = max(s.id for s in fresh)

        context = CodeSearch(repo, rg).search(" ".join(s.text for s in fresh))
        if not is_relevant(context):
            return False
        return self.queries.prepare(context, segments)

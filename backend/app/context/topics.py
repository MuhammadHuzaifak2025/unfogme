"""Cards prepared in the background, kept in memory, and the test for what is worth preparing."""

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

from .code_search import Context


def is_relevant(context: Context) -> bool:
    """Small talk matches stray words. A real topic names a symbol or file, or hits two words at once."""
    for hit in context.hits[:3]:
        name = f"{hit.path} {hit.symbol or ''}".lower()
        if len(hit.matched) >= 2 or any(term in name for term in hit.matched):
            return True
    return False


@dataclass
class Entry:
    keys: frozenset
    card: dict
    mtimes: dict[str, int]
    head: str
    warmed_at: float
    context: Context  # the code the card was made from


def _keys(context: Context) -> frozenset:
    return frozenset((h.path, h.start) for h in context.hits)


def _mtime(path: Path) -> int:
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


class TopicCache:
    SIZE = 8
    OVERLAP = 0.4

    def __init__(self) -> None:
        self._entries: OrderedDict[frozenset, Entry] = OrderedDict()
        self._lock = threading.Lock()
        self.generation = 0  # changes on clear, so work started before it is thrown away

    def put(self, repo: Path, context: Context, card: dict, head: str, generation: int) -> None:
        with self._lock:
            if generation != self.generation:
                return
            keys = _keys(context)
            mtimes = {h.path: _mtime(repo / h.path) for h in context.hits}
            self._entries[keys] = Entry(keys, card, mtimes, head, time.time(), context)
            self._entries.move_to_end(keys)
            while len(self._entries) > self.SIZE:
                self._entries.popitem(last=False)

    def match(self, repo: Path, context: Context, head: str) -> tuple[Entry, bool] | None:
        """The closest prepared card, and whether the code has changed since."""
        wanted = _keys(context)
        if not wanted:
            return None
        top = (context.hits[0].path, context.hits[0].start)
        with self._lock:
            best = max(
                (e for e in self._entries.values() if top in e.keys),
                key=lambda e: len(e.keys & wanted) / len(e.keys | wanted),
                default=None,
            )
            if best is None or len(best.keys & wanted) / len(best.keys | wanted) < self.OVERLAP:
                return None
            self._entries.move_to_end(best.keys)
        stale = head != best.head or any(_mtime(repo / p) != m for p, m in best.mtimes.items())
        return best, stale

    def clear(self) -> None:
        with self._lock:
            self.generation += 1
            self._entries.clear()

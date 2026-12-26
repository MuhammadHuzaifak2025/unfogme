"""RAM-only rolling transcript."""

import re
import threading
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from itertools import count


@dataclass(frozen=True)
class Segment:
    id: int
    speaker: str
    text: str
    t_start: float
    t_end: float

    def to_dict(self) -> dict:
        return asdict(self)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def is_echo(mine: Segment, theirs: Segment) -> bool:
    """Is this mic segment the colleague's voice coming out of the speakers?"""
    if mine.t_start > theirs.t_end + 1 or theirs.t_start > mine.t_end + 1:
        return False
    a, b = _words(mine.text), _words(theirs.text)
    if len(a) < 3:
        return False  # "yes", "okay, sure": too short to tell apart
    matched = sum(block.size for block in SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks())
    return matched / len(a) >= 0.6


class RingBuffer:
    def __init__(self, seconds: float = 90, clock: Callable[[], float] = time.time) -> None:
        self.seconds = seconds
        self.clock = clock
        self._segments: list[Segment] = []
        self._ids = count(1)
        self._lock = threading.Lock()

    def add(self, speaker: str, text: str, t_start: float, t_end: float) -> tuple[Segment | None, list[int]]:
        """Return the stored segment (None if it was an echo) and the ids it displaced."""
        with self._lock:
            self._prune()
            segment = Segment(next(self._ids), speaker, text, t_start, t_end)
            removed: list[int] = []
            if speaker == "YOU":
                if any(s.speaker == "PEER" and is_echo(segment, s) for s in self._segments):
                    return None, []
            else:
                removed = [s.id for s in self._segments if s.speaker == "YOU" and is_echo(s, segment)]
                self._segments = [s for s in self._segments if s.id not in removed]
            self._segments.append(segment)
            self._segments.sort(key=lambda s: s.t_start)
            return segment, removed

    def slice(self, seconds: float | None = None) -> list[Segment]:
        with self._lock:
            self._prune()
            since = self.clock() - (seconds if seconds is not None else self.seconds)
            return [s for s in self._segments if s.t_end >= since]

    def clear(self) -> None:
        with self._lock:
            self._segments.clear()

    def _prune(self) -> None:
        oldest = self.clock() - self.seconds
        self._segments = [s for s in self._segments if s.t_end >= oldest]

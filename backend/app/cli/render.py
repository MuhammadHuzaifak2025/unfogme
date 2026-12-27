"""Turning events into lines of text."""

import re

# Speech and model output must not be able to send control sequences to the terminal.
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")

SPEAKERS = {"YOU": "Mic", "PEER": "Call"}


def clean(text: str) -> str:
    return _CONTROL.sub("", str(text))


def card(data: dict, answer_shown: str | None = None) -> str:
    """`answer_shown` is the streamed answer already on screen, which is not repeated."""
    found = data["card"]
    lines = [f"-- {clean(found['topic'])} " + "-" * 20]
    if data.get("cached"):
        note = f"Prepared {round(data.get('age_s', 0))} s ago"
        lines.append(note + (", and the code has changed since:" if data.get("stale") else ":"))
    if found["direct_answer"] != answer_shown:
        lines.append(clean(found["direct_answer"]))
    if found["implemented"]:
        lines.append("Implemented:")
        for item in found["implemented"]:
            unchecked = "" if item["verified"] else "  (line not checked)"
            lines.append(f"  - {clean(item['summary'])}  {clean(item['ref'])}{unchecked}")
    if found["not_implemented"]:
        lines.append("Not implemented: " + "; ".join(clean(m["summary"]) for m in found["not_implemented"]))
    if found["clarifying_question"]:
        lines.append(f"Ask them: {clean(found['clarifying_question'])}")
    if not data.get("cached"):
        lines.append(f"({data['latency_ms'] / 1000:.1f} s)")
    return "\n".join(lines)


def meter(level: float, width: int = 8) -> str:
    # A square root makes quiet speech visible.
    filled = min(width, round(level**0.5 * 1.3 * width))
    return "#" * filled + "." * (width - filled)

"""A card as a self-contained Markdown file, to send to a colleague who asks to see the references.

The file leaves this machine, so it holds no transcript, no absolute paths and nothing that looks like a secret.
It is used by both apps.
"""

import os
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from .context.code_search import Context, Hit, find_hit
from .context.redact import redact

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_WINDOWS_PROFILE = re.compile(r"""(?i)((?:\b[a-z]:|(?<![\w.])/[a-z])[\\/]+users[\\/]+)[^\\/\s"'<>|`]+""")
_LANGUAGES = {
    ".py": "python", ".js": "javascript", ".jsx": "jsx", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "tsx", ".go": "go", ".java": "java", ".rs": "rust", ".rb": "ruby",
    ".cs": "csharp", ".cpp": "cpp", ".c": "c", ".h": "c", ".php": "php", ".sql": "sql", ".sh": "bash",
    ".ps1": "powershell", ".json": "json", ".yaml": "yaml", ".yml": "yaml", ".toml": "toml", ".md": "markdown",
}  # fmt: skip


@dataclass(frozen=True)
class Answered:
    """What is needed to share a card, taken when it was made so the excerpts match the answer."""

    question: str | None  # None: asked about speech, which is not shared
    card: dict  # the payload the apps were sent
    context: Context  # the code the model was given for this card
    repo: Path
    commit: str
    model: str | None
    answered_at: float
    prepared: bool = False  # made in the background, before this question
    stale: bool = False


def default_dir() -> Path:
    if configured := os.environ.get("UNFOGME_SHARE_DIR"):
        return Path(configured)
    return _documents() / "unfogme" / "shares"


def _documents() -> Path:
    """The user's Documents folder, which Windows may have moved (into OneDrive, for one)."""
    if sys.platform == "win32":
        import ctypes
        import uuid

        folder = (ctypes.c_char * 16).from_buffer_copy(uuid.UUID("FDD39AD0-238F-46AF-ADB4-6C85480369C7").bytes_le)
        found = ctypes.c_wchar_p()
        try:
            if ctypes.windll.shell32.SHGetKnownFolderPath(folder, 0, None, ctypes.byref(found)) == 0:
                return Path(found.value)
        finally:
            ctypes.windll.ole32.CoTaskMemFree(found)
    return Path.home() / "Documents"


def markdown(answered: Answered) -> str:
    card, context = answered.card, answered.context
    out = [f"# {_prose(card['topic']) or 'Answer'}", ""]

    facts = [("Date", time.strftime("%Y-%m-%d %H:%M %z", time.localtime(answered.answered_at))),
             ("Model", _prose(answered.model or "not recorded")),
             ("Repository", _prose(answered.repo.name))]  # fmt: skip
    if answered.commit:
        facts.append(("Commit", f"`{answered.commit}`"))
    out += [f"- **{name}:** {value}" for name, value in facts]

    out += ["", "## Question", ""]
    if answered.question:
        out.append(_prose(answered.question))
    else:
        out.append("_Asked about what was just said in a meeting. The transcript is not included._")

    out += ["", "## Answer", ""]
    if answered.prepared:
        out += ["_Prepared in the background for this topic, before the question was asked._", ""]
    if answered.stale:
        out += ["_The code changed after this answer was prepared. The excerpts are as the model saw them._", ""]
    out.append(_prose(card["direct_answer"]))

    cited: list[Hit] = []
    if card["implemented"]:
        out += ["", "## References", ""]
        for item in card["implemented"]:
            hit = find_hit(item["ref"], context.hits) if item["verified"] else None
            if hit and hit not in cited:
                cited.append(hit)
            note = "" if item["verified"] else " (not checked: this line was not in the code given to the model)"
            out.append(f"- {_prose(item['summary'])}: {_code(_relative(item['ref']))}{note}")
    if card["not_implemented"]:
        out += ["", "## Not implemented", ""]
        out += [f"- {_prose(item['summary'])}" for item in card["not_implemented"]]

    # With nothing verifiably cited, the colleague still gets to see what the answer was based on.
    shown = cited or context.hits
    if shown:
        out += ["", "## Code" if cited else "## Code the model was given", ""]
        if answered.commit:
            changed = sorted({h.path for h in shown} & set(context.uncommitted))
            if changed:
                out += ["_Line numbers are from the working copy. These files had uncommitted changes, so they may "
                        f"differ at the commit above: {', '.join(map(_code, changed))}_", ""]  # fmt: skip
            else:
                out += ["_Line numbers refer to the commit above._", ""]
        for hit in shown:
            symbol = f" {_code(hit.symbol)}" if hit.symbol else ""
            out += [f"### {_code(f'{hit.path}:{hit.start}-{hit.end}')}{symbol}", ""]
            out += [_fence(redact(hit.snippet), _LANGUAGES.get(Path(hit.path).suffix.lower(), "")), ""]
    others = [h for h in context.hits if h not in shown]
    if others:
        out += ["", "Also searched: " + ", ".join(_code(f"{h.path}:{h.start}-{h.end}") for h in others)]

    diagram = re.sub(r"^\s*```(?:mermaid)?\s*|\s*```\s*$", "", card["mermaid_diagram"]).strip()
    if diagram:
        out += ["", "## Diagram", "", _fence(redact(diagram), "mermaid")]
    if card["clarifying_question"]:
        out += ["", "## Open question", "", _prose(card["clarifying_question"])]
    out += ["", "---", "", "Shared from unfogme. The answer was written by a model; check it against the code."]

    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
    return _without_local_paths(_CONTROL.sub("", text), answered.repo) + "\n"


def _prose(text: str) -> str:
    """One paragraph of redacted text that cannot add headings, HTML or remote images to the file."""
    line = " ".join(redact(str(text)).split())
    parts = re.split(r"(`[^`]*`)", line)  # inside a code span everything is already literal
    parts[::2] = [p.replace("<", "&lt;").replace("![", "!\\[") for p in parts[::2]]
    line = "".join(parts)
    return "\\" + line if line.startswith(("#", ">", "```", "~~~")) else line


def _code(text: str) -> str:
    return "`" + " ".join(redact(str(text)).split()).replace("`", "'") + "`"


def _fence(body: str, language: str) -> str:
    longest = max((len(run) for run in re.findall(r"`{3,}", body)), default=2)
    ticks = "`" * (longest + 1)
    return f"{ticks}{language}\n{body.rstrip()}\n{ticks}"


def _relative(ref: str) -> str:
    """A ref comes from the model. An absolute one is cut to the file name."""
    ref = ref.strip().replace("\\", "/")
    return ref.rsplit("/", 1)[-1] if ref.startswith(("/", "~")) or re.match(r"[A-Za-z]:", ref) else ref


def _path_pattern(path: Path) -> str | None:
    """Matches the path however it is written: either slash, doubled backslashes, or Git Bash's /d/..."""
    parts = [p for p in re.split(r"[\\/]+", str(path)) if p]
    if len(parts) < 2:
        return None
    first = re.escape(parts[0])
    if re.fullmatch(r"[A-Za-z]:", parts[0]):
        first = f"(?:{first}|/{parts[0][0]})"
    elif str(path).startswith("/"):
        first = "/" + first
    return r"[\\/]+".join([first, *map(re.escape, parts[1:])]) + r"(?![\w-])"


def _without_local_paths(text: str, repo: Path) -> str:
    """Code and model output can spell out where things live, which gives away the user's name."""
    if pattern := _path_pattern(repo):
        text = re.sub(pattern + r"[\\/]+", "", text, flags=re.IGNORECASE)
        text = re.sub(pattern, ".", text, flags=re.IGNORECASE)
    if pattern := _path_pattern(Path.home()):
        text = re.sub(pattern, "~", text, flags=re.IGNORECASE)
    return _WINDOWS_PROFILE.sub(r"\1<user>", text)


def _file_name(answered: Answered) -> str:
    topic = _without_local_paths(redact(answered.card["topic"]), answered.repo).replace("[REDACTED]", "")
    slug = "-".join(re.findall(r"[^\W_]+", topic.lower()))[:50].rstrip("-") or "answer"
    return f"{time.strftime('%Y-%m-%d', time.localtime(answered.answered_at))}-{slug}.md"


def save(answered: Answered, destination: str | None = None) -> Path:
    """Writes to the shares folder, or to a folder or file the user named. An existing file is never replaced."""
    if not destination:
        folder, name = default_dir(), _file_name(answered)
    else:
        given = Path(destination).expanduser()
        if given.is_dir() or destination.endswith(("/", "\\")):
            folder, name = given, _file_name(answered)
        else:
            folder = given.parent
            name = given.name if given.suffix.lower() in (".md", ".markdown") else f"{given.name}.md"
    folder.mkdir(parents=True, exist_ok=True)
    text = markdown(answered)
    stem, suffix = os.path.splitext(name)
    number = 1
    while True:
        path = folder / (name if number == 1 else f"{stem}-{number}{suffix}")
        try:
            with path.open("x", encoding="utf-8") as file:
                file.write(text)
            return path.resolve()
        except FileExistsError:
            number += 1

"""Find the code relevant to a question: ripgrep, definition blocks, git recency."""

import json
import math
import os
import re
import shutil
import subprocess
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .blocks import SourceFile
from .redact import DENIED_NAMES, is_denied, redact

MAX_CONTEXT_CHARS = 24_000  # roughly 6k tokens
MAX_BLOCKS = 8
MAX_BLOCKS_PER_FILE = 3
MAX_TERMS = 10
MAX_DIFF_CHARS = 3_000

_STOPWORDS = set(
    """a about actually again all also am an and any are as at be because been before being but by can code could
    did do does doing done don down each else even ever few for from get gets getting go goes going gonna got had has
    have having he her here hers him his how i if in into is it its just kind know let like look make makes many may
    maybe me mean might more most much must my need no not now of off oh ok okay on once one only or other our out
    over own part please really right same say says see she should so some sort such sure take than that the their
    them then there these they thing things think this those though through to too under until up us use used uses
    using very want wants was way we well were what whats when where whether which while who why will with would yeah
    yes yet you your exactly currently implemented implement happen happens work works working handle handles
    calculate calculated calculating calculates""".split()
)

_SKIP_GLOBS = (
    "*.lock", "package-lock.json", "pnpm-lock.yaml", "*.min.js", "*.min.css", "*.map", "*.svg", "*.snap",
    "node_modules", "dist", "build", "out", "vendor", ".venv", "__pycache__",
)  # fmt: skip

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def find_rg() -> str | None:
    if configured := os.environ.get("UNFOGME_RG"):
        return configured if Path(configured).is_file() else None
    # unfogme.exe carries its own copy.
    if getattr(sys, "frozen", False) and (bundled := Path(sys._MEIPASS) / "rg.exe").is_file():
        return str(bundled)
    if found := shutil.which("rg"):
        return found
    # The desktop app's npm dependency, for running the backend on its own.
    modules = Path(__file__).resolve().parents[3] / "desktop" / "node_modules" / "@vscode"
    return next((str(p) for p in modules.glob("ripgrep*/bin/rg*") if p.is_file()), None)


def extract_terms(text: str) -> list[str]:
    """Search stems from speech: "how are AI credits calculated" -> credit, ai..."""
    terms: list[str] = []
    for word in re.findall(r"[A-Za-z][A-Za-z0-9_]*", text):
        # carriageCost and carriage_cost are searched by their parts.
        for part in re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", word).replace("_", " ").split():
            part = part.lower()
            if len(part) < 3 or part in _STOPWORDS:
                continue
            for suffix in ("ations", "ation", "ings", "ing", "ies", "ed", "es", "s"):
                if part.endswith(suffix) and len(part) - len(suffix) >= 4:
                    part = part[: -len(suffix)]
                    break
            if part not in terms:
                terms.append(part)
    return terms[-MAX_TERMS:]  # the latest words matter most


@dataclass
class Hit:
    path: str
    line: int  # first matching line
    start: int
    end: int
    symbol: str | None
    snippet: str
    score: float
    matched: frozenset = frozenset()


@dataclass
class Context:
    terms: list[str]
    hits: list[Hit] = field(default_factory=list)
    git: str = ""
    uncommitted: set[str] = field(default_factory=set)  # hit files that differ from HEAD

    def prompt(self) -> str:
        parts = []
        for hit in self.hits:
            numbered = "\n".join(f"{hit.start + i}| {line}" for i, line in enumerate(hit.snippet.split("\n")))
            parts.append(f"=== {hit.path} (lines {hit.start}-{hit.end}) ===\n{numbered}")
        if self.git:
            parts.append(f"=== git ===\n{self.git}")
        return "\n\n".join(parts)


def find_hit(ref: str, hits: list[Hit]) -> Hit | None:
    """The block containing the line that a "path:line" or "path:line-line" ref points at."""
    match = re.fullmatch(r"(.+?):(\d+)(?:-\d+)?", ref.strip())
    if not match:
        return None
    path, line = match[1].replace("\\", "/"), int(match[2])
    return next((h for h in hits if h.path == path and h.start <= line <= h.end), None)


class SearchTimeout(Exception):
    """Searching took too long, which is not the same as finding nothing."""


class CodeSearch:
    TIMEOUT = 5.0

    def __init__(self, repo: Path, rg: str) -> None:
        self.repo = repo.resolve()
        self.rg = rg
        self._env: dict[str, str] | None = None

    def search(self, question: str) -> Context:
        terms = extract_terms(question)
        context = Context(terms)
        if not terms:
            return context
        matches = self._matches(terms)
        if not matches:
            return context

        recent, changed = self._git_activity()
        # A word found in few files says more than one found everywhere.
        files_with = {t: sum(any(t in terms_ for terms_ in lines.values()) for lines in matches.values()) for t in terms}
        weight = {t: math.log(1 + len(matches) / n) for t, n in files_with.items() if n}

        hits: list[Hit] = []
        for path, lines in matches.items():
            try:
                text = (self.repo / path).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
            except OSError:
                continue
            source = SourceFile(Path(path), text)
            blocks: dict[tuple[int, int], dict] = {}
            for line, found in sorted(lines.items()):
                if line > len(source.lines):
                    continue
                if any(start <= line <= end for start, end in blocks):
                    key = next(k for k in blocks if k[0] <= line <= k[1])
                    blocks[key]["terms"].update(found)
                    blocks[key]["count"] += 1
                    continue
                start, end, symbol = source.block(line)
                blocks[(start, end)] = {"terms": set(found), "count": 1, "line": line, "symbol": symbol}

            redacted = redact(text).split("\n")
            for (start, end), block in blocks.items():
                score = sum(weight[t] for t in block["terms"]) + 0.1 * math.log(block["count"])
                name = (block["symbol"] or "").lower()
                score += sum(weight[t] for t in terms if t in weight and (t in name or t in path.lower())) * 0.5
                score *= self._kind_factor(path)
                score *= 1.3 if path in changed else 1.15 if path in recent else 1.0
                snippet = "\n".join(redacted[start - 1 : end])
                matched = frozenset(block["terms"])
                hits.append(Hit(path, block["line"], start, end, block["symbol"], snippet, score, matched))

        hits.sort(key=lambda h: (-h.score, h.path, h.start))
        size, per_file = 0, defaultdict(int)
        for hit in hits:
            if len(context.hits) == MAX_BLOCKS:
                break
            if per_file[hit.path] == MAX_BLOCKS_PER_FILE or size + len(hit.snippet) > MAX_CONTEXT_CHARS:
                continue
            if any(h.path == hit.path and hit.start <= h.end and h.start <= hit.end for h in context.hits):
                continue
            context.hits.append(hit)
            per_file[hit.path] += 1
            size += len(hit.snippet)

        context.uncommitted = changed & {h.path for h in context.hits}
        context.git = self._git_summary([h.path for h in context.hits], changed)
        return context

    @staticmethod
    def _kind_factor(path: str) -> float:
        lower = path.lower()
        if lower.endswith((".md", ".rst", ".txt")):
            return 0.3  # documents describe intent, not what the code does
        if re.search(r"(^|/)(tests?|__tests__|spec)(/|$)|[._](test|spec)\.|(^|/)test_", lower):
            return 0.6
        return 1.0

    def _matches(self, terms: list[str]) -> dict[str, dict[int, set[str]]]:
        args = [self.rg, "--json", "--ignore-case", "--fixed-strings", "--no-require-git", "--no-config",
                "--max-filesize", "400K", "--max-count", "40"]  # fmt: skip
        for pattern in (*_SKIP_GLOBS, *DENIED_NAMES):
            args += ["--iglob", f"!{pattern}"]
        for term in terms:
            args += ["-e", term]
        output = self._run([*args, "./"])

        matches: dict[str, dict[int, set[str]]] = defaultdict(dict)
        for row in output.splitlines():
            message = json.loads(row)
            if message["type"] != "match":
                continue
            data = message["data"]
            path = data["path"].get("text", "").replace("\\", "/").removeprefix("./")
            text = data["lines"].get("text", "").lower()
            if path and not is_denied(path):
                matches[path][data["line_number"]] = {t for t in terms if t in text}
        return matches

    def _git(self, *args: str) -> str:
        # Read-only, and the repo's own config must not be able to run programs. Git is optional
        # context, so a slow one is left out instead of failing the search.
        try:
            if self._env is None:
                self._env = self._git_env()
            return self._run(
                ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}",
                 "-c", "core.quotepath=false", "-c", "log.showSignature=false", *args],
                self._env,
            )  # fmt: skip
        except SearchTimeout:
            return ""

    def _git_env(self) -> dict[str, str]:
        """Switch off every filter the config defines: `git diff` would run it on changed files.

        Passed as environment variables, because `-c name=value` breaks on a filter name with "=" in it.
        """
        env = {**os.environ, "GIT_NO_LAZY_FETCH": "1"}  # a partial clone must not start a fetch
        keys = self._run(
            ["git", "config", "-z", "--name-only", "--get-regexp", r"^filter\..*\.(clean|smudge|process|required)$"]
        ).split("\0")
        drivers = {key.rsplit(".", 1)[0] for key in keys if key}
        first = int(env.get("GIT_CONFIG_COUNT") or 0)
        overrides = [
            (f"{driver}.{name}", "false" if name == "required" else "")
            for driver in sorted(drivers)
            for name in ("clean", "smudge", "process", "required")
        ]
        for number, (key, value) in enumerate(overrides, first):
            env[f"GIT_CONFIG_KEY_{number}"] = key
            env[f"GIT_CONFIG_VALUE_{number}"] = value
        env["GIT_CONFIG_COUNT"] = str(first + len(overrides))
        return env

    def _git_activity(self) -> tuple[set[str], set[str]]:
        recent = set(self._git("log", "-n", "10", "--name-only", "--relative", "--pretty=format:").split("\n"))
        changed = set(self._git("diff", "--name-only", "--relative", "--ignore-submodules=all", "HEAD").split("\n"))
        changed |= set(self._git("ls-files", "--others", "--exclude-standard").split("\n"))
        return recent - {""}, changed - {""}

    def head(self) -> str:
        return self._git("rev-parse", "HEAD").strip()

    def _git_summary(self, paths: list[str], changed: set[str]) -> str:
        paths = list(dict.fromkeys(paths))
        if not paths:
            return ""
        log = self._git("log", "-n", "5", "--pretty=format:%h %ad %s", "--date=short", "--", *paths)
        diff = self._git(
            "diff", "--no-ext-diff", "--no-textconv", "--ignore-submodules=all", "--relative", "HEAD", "--", *paths
        )
        parts = []
        if log:
            parts.append(f"Recent commits touching these files:\n{log}")
        if diff:
            parts.append(f"Uncommitted changes:\n{diff[:MAX_DIFF_CHARS]}")
        return redact("\n\n".join(parts))

    def _run(self, args: list[str], env: dict[str, str] | None = None) -> str:
        try:
            done = subprocess.run(
                args, cwd=self.repo, env=env, capture_output=True, stdin=subprocess.DEVNULL, timeout=self.TIMEOUT,
                creationflags=_NO_WINDOW,
            )  # fmt: skip
        except subprocess.TimeoutExpired as error:
            raise SearchTimeout(f"Searching the repository took longer than {self.TIMEOUT:.0f} s") from error
        except OSError:
            return ""
        # A non-zero exit means "no match" for rg and "not a repo" or "no commits" for git.
        return done.stdout.decode("utf-8", errors="replace")

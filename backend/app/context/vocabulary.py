"""Technical words from the repository, given to Whisper as a hint so it spells them right."""

import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from .code_search import _NO_WINDOW, _SKIP_GLOBS, _STOPWORDS
from .redact import DENIED_NAMES, is_denied

MAX_CHARS = 300  # Whisper's prompt is short; a long list also makes it guess

# Words Whisper already spells correctly, or that nobody says about their own code.
_COMMON = set(sys.stdlib_module_names) | set(
    "app init main run close open state type path node response request failure error ask add get set load save "
    "start stop check test tests data value name index utils config".split()
)

_DEFINITION = r"\b(?:class|def|function|interface|type|struct|enum|func|fn|const)\s+([A-Za-z_][A-Za-z0-9_]{2,})"
_IMPORT = r"^\s*(?:from|import)\s+['\"]?@?([A-Za-z_][A-Za-z0-9_\-]{2,})|\bfrom\s+['\"]@?([A-Za-z_][A-Za-z0-9_\-]{2,})"


def repo_vocabulary(repo: Path, rg: str) -> str:
    args = [rg, "--only-matching", "--no-line-number", "--with-filename", "--no-config", "--no-require-git",
            "--max-filesize", "200K", "--replace", "$1$2"]  # fmt: skip
    for pattern in (*_SKIP_GLOBS, *DENIED_NAMES, "*.md", "*.json"):
        args += ["--iglob", f"!{pattern}"]
    counts: Counter[str] = Counter()
    for pattern, weight in ((_IMPORT, 3), (_DEFINITION, 1)):  # libraries are the words most often misheard
        try:
            done = subprocess.run([*args, "-e", pattern, "./"], cwd=repo, capture_output=True,
                                  stdin=subprocess.DEVNULL, timeout=5, creationflags=_NO_WINDOW)  # fmt: skip
        except (OSError, subprocess.TimeoutExpired):
            continue
        for row in done.stdout.decode("utf-8", errors="replace").splitlines():
            path, _, name = row.rpartition(":")
            if not name or is_denied(path):
                continue
            # Spoken form: "RingBuffer" and "ring_buffer" are both said "ring buffer".
            spoken = " ".join(re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name).replace("_", " ").replace("-", " ").split())
            if spoken and not spoken.startswith("test") and spoken.lower() not in _STOPWORDS | _COMMON:
                counts[spoken] += weight
    try:
        package = json.loads((repo / "package.json").read_text(encoding="utf-8"))
        counts.update({name.split("/")[-1]: 3 for name in package.get("dependencies", {})})
    except (OSError, ValueError, AttributeError):
        pass

    words = ""
    for word, _ in counts.most_common():
        if len(words) + len(word) + 2 > MAX_CHARS:
            break
        words = f"{words}, {word}" if words else word
    return words

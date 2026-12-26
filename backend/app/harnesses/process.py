"""Small helpers shared by the CLI adapters."""

import os
import shutil
import subprocess
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def clean_env() -> dict[str, str]:
    """Without the variables that mark a parent Claude Code session."""
    parent = ("CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID",
              "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_MESSAGING_SOCKET", "CLAUDE_CODE_MESSAGING_TOKEN")  # fmt: skip
    return {k: v for k, v in os.environ.items() if k not in parent}


def resolve_npm(command: str, *binary: str) -> str | None:
    """The real executable. A .cmd wrapper would route our arguments through cmd.exe."""
    found = shutil.which(command)
    if not found or Path(found).suffix.lower() not in (".cmd", ".bat", ".ps1"):
        return found
    exe = Path(found).parent.joinpath("node_modules", *binary)
    return str(exe) if exe.is_file() else None


def run(args: list[str], env: dict | None = None, timeout: float = 20) -> str:
    """Output of a short command, or "" if it could not run."""
    try:
        done = subprocess.run(args, env=env or clean_env(), capture_output=True, stdin=subprocess.DEVNULL,
                              timeout=timeout, creationflags=NO_WINDOW)  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return ""
    return done.stdout.decode("utf-8", errors="replace")


def open_console(args: list[str]) -> None:
    """A visible terminal, for a CLI's own interactive sign-in. We never see the credentials."""
    subprocess.Popen(args, env=clean_env(), creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))

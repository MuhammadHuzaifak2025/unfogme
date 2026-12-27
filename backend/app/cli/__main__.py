"""`unfogme` opens the interactive terminal app; `unfogme <command>` runs one command and exits."""

import logging
import sys

from .settings import default_path
from .shell import CONSENT, SHELL_ONLY, Shell


# The logo in plain characters, so any console can show it.
BANNER = r"""
 --.  /   \
 ----<     >   unfogme
 --'  \   /
"""


def run_once(words: list[str]) -> int:
    shell = Shell(default_path())
    try:
        command = words[0].lstrip("/").lower()
        if command in SHELL_ONLY:
            print(f"'{command}' needs a running session. Run 'unfogme' and type it there.", file=sys.stderr)
            return 2
        if command == "ask":
            if len(words) == 1:
                print('Nothing has been heard outside a session. Use: unfogme ask "your question"', file=sys.stderr)
                return 2
            shell.apply_saved()
            shell.execute(" ".join(words))
            shell.answered.wait(timeout=200)
            return 0
        # Settings commands see the saved choice without starting the model's process.
        saved = shell.settings
        shell.core.selected.update(provider=saved.provider, model=saved.model, effort=saved.effort)
        shell.core.speech_model = saved.speech_model
        shell.execute(" ".join(words))
        return 0
    finally:
        shell.close()


def interactive() -> int:
    from prompt_toolkit import PromptSession
    from prompt_toolkit.completion import WordCompleter
    from prompt_toolkit.patch_stdout import patch_stdout

    from .shell import COMMANDS

    with patch_stdout():
        logging.basicConfig(stream=sys.stderr, level=logging.WARNING, format="%(message)s")
        shell = Shell(default_path())
        # History stays in memory: typed questions are not written to disk.
        prompt = PromptSession(
            completer=WordCompleter(COMMANDS, sentence=True), complete_while_typing=False,
            bottom_toolbar=shell.toolbar, refresh_interval=0.5,
        )  # fmt: skip
        shell.redraw = lambda: prompt.app.invalidate()
        try:
            shell.say(BANNER + "Type 'help' for commands.")
            shell.apply_saved()
            shell.listen_for_keys()
            if not shell.settings.consented:
                shell.say(f"\n{CONSENT}\nType 'consent' to agree.")
            if not shell.settings.repo_path:
                shell.say("Choose your code with: repo <folder>")
            if not shell.settings.model:
                shell.say("Choose a model with: connectors, then use <connector> <model>")
            while shell.running:
                try:
                    shell.execute(prompt.prompt("unfogme> "))
                except KeyboardInterrupt:
                    shell.say("Type 'quit' to exit.")
                except EOFError:
                    break
        finally:
            shell.close()
    return 0


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        # A console takes any character; a pipe or file would otherwise get the legacy code page.
        stream.reconfigure(errors="replace") if stream.isatty() else stream.reconfigure(encoding="utf-8", errors="replace")
    words = sys.argv[1:]
    if words and words[0] in ("-h", "--help"):
        words = ["help"]
    return run_once(words) if words else interactive()


if __name__ == "__main__":
    sys.exit(main())

# unfogme

A local meeting sidekick that answers "what does our code actually do?" during a call.
See [the design](Documentation/system_design.md). Phases 1 to 4 are built: app shell, live transcription, answers from your code, and the pop-up card. There is
no MCP server, setup wizard or installer yet.

## Requirements

Windows 11, Python 3.11+, Node 22+, `git`, and at least one of Claude Code or OpenCode installed and signed in.
ripgrep is installed with the desktop dependencies.

## Setup

```powershell
cd backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"

cd ..\desktop
npm install
npx install-electron
```

## Run

```powershell
cd desktop
npm run dev
```

The app starts the backend itself. Closing the window leaves it in the tray; quit from the tray menu.
Set `UNFOGME_PYTHON` to use an interpreter other than `backend\.venv`.

Press **Start listening** to capture. The speech model is chosen on the **Models** page and downloaded the first
time it is used: `tiny.en` (75 MB), `base.en` (default, 145 MB), `base` (145 MB) or `small.en` (480 MB).
To see the transcript in a terminal instead: `cd backend; .venv\Scripts\python -m app.listen`.

| Variable | Default | |
|---|---|---|
| `UNFOGME_LANGUAGE` | `en` | a language code, or `auto` |

## Terminal app

The same capture and answers without the desktop app. After the setup above (only the `backend` part is needed,
plus ripgrep on your `PATH` if `desktop` is not installed):

```powershell
backend\.venv\Scripts\unfogme
```

Type `help` for every command. A first session looks like this:

```text
consent
repo D:\path\to\your\code
use claude haiku
start
```

| Shortcut | Does |
|---|---|
| `Ctrl+Alt+R` | start or pause listening |
| `Ctrl+Alt+S` | stop listening, which clears the transcript |
| `Alt+M` | ask about what was just said |

They work while any window has focus. Change one with `hotkey record Ctrl+Shift+F9`, or turn it off with
`hotkey record off`. `mouse x1` adds a mouse side button that asks.

Settings commands also run one at a time, such as `unfogme use claude sonnet high`, `unfogme settings` or
`unfogme ask "how are credits charged?"`. The terminal app keeps its settings in `%APPDATA%\unfogme\cli.json`,
separate from the desktop app's. Run one app at a time: only one of them can hold a shortcut.

## Ask about your code

On the **Models** page, choose a tool, a model and a reasoning effort (low is fastest). There is no default, and nothing is sent until you choose.

| Tool | Status |
|---|---|
| Claude Code | Works. Fastest (about 3.5 s). |
| OpenCode | Works with every tool denied and nothing saved. Checked against 1.3.13. API keys are billed per use. |
| Codex CLI | Listed, not selectable yet. |
| Antigravity (`agy`) | Listed, not selectable yet. |

Choose a repository, type a question and press **Ask**. Leave the box empty to ask about what was just said.

Code is searched on your machine. The question (or recent transcript) and the matching code excerpts are
sent to the provider behind the model you chose. Secret files and token-like strings are filtered out,
but the filter cannot recognise every secret.

## Share an answer

When a colleague says "show me the reference", press **Share** on the card (Ask page or pop-up card), or type
`share` in the terminal app. It saves a Markdown file to `Documents\unfogme\shares` and, in the desktop app,
shows it in its folder ready to attach. In the terminal, `share <file or folder>` saves it elsewhere; an existing
file is never overwritten. `UNFOGME_SHARE_DIR` changes the default folder.

The file holds the question, the answer, each reference with its path, line range and code, what is not
implemented, the diagram, the date, the model and the git commit. It does not hold the transcript: for a question
taken from speech, the file only says so. Secret-like strings are filtered and local paths are removed, but the
filter cannot recognise everything, and the answer itself may rephrase what was said. **Read the file before you
send it.** If your Documents folder syncs to OneDrive, the file is synced too.

The last 16 cards can be shared while the app is running. Cards are not kept after it closes.

## During a call

Press **Start listening** or `Ctrl+Alt+R` (which also pauses), then `Alt+M` when you want the card; press it again to
close it. The card does not take focus. `Ctrl+Alt+S` stops listening and clears the transcript. The shortcuts and an
optional mouse side button are set under **Settings**.

**Prepare cards while listening** is on by default. When a new technical topic comes up, it sends that part of
the transcript and the matching code to the chosen model without being asked, at most once a minute. Turn it off to
send only when you ask. `UNFOGME_MIC=off` captures only the system sound.

## Test

```powershell
cd backend; .venv\Scripts\python -m pytest
cd ..\desktop; npm run typecheck; npm test
```

<p align="center"><img src="Documentation/logo.png" alt="unfogme logo" width="240"></p>

# unfogme

A local meeting sidekick that answers **"what does our code actually do?"** while you are still on the call.

It listens to your microphone and your computer's sound, turns speech into text on your machine, searches your
repository, and shows a short card: the answer, the files and lines it came from, what is not implemented, and a
diagram. When a colleague says "show me the reference", share the card as a Markdown file.

Early release, Windows 11 only. The terminal app can be downloaded; the desktop app is run from source.

## What you get

- A desktop app with a tray icon, global shortcuts and a pop-up card that does not take focus.
- A terminal app with the same capture and answers.
- Live transcription on your machine with Whisper. Audio and transcript are kept in memory only.
- Answers from your own code, through the coding tool you already use (Claude Code or OpenCode).
- References that are checked against the code the model was shown.
- Shareable Markdown files with the answer and the code behind it.

## Requirements

- Windows 11
- Python 3.11 or newer
- Node 22 or newer
- `git`
- [Claude Code](https://claude.com/claude-code) or [OpenCode](https://opencode.ai), installed and signed in

unfogme has no accounts or sign-in of its own. Sign in to Claude Code or OpenCode in that tool, before you start.

## Download

Get `unfogme-<version>-windows-x64.zip` from the
[latest release](https://github.com/MuhammadHuzaifak2025/unfogme/releases/latest), unzip it and run
`unfogme\\unfogme.exe`. This is the terminal app, and it needs no Python. You still need `git` and a signed-in Claude
Code or OpenCode. The speech model is downloaded the first time you use it.

The program is not code-signed, so Windows SmartScreen may warn you: choose **More info**, then **Run anyway**, if you
trust the download.

## Install from source

```powershell
git clone https://github.com/MuhammadHuzaifak2025/unfogme.git
cd unfogme\backend
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"

cd ..\desktop
npm install
npx install-electron
```

For the terminal app alone, the `backend` steps are enough, plus [ripgrep](https://github.com/BurntSushi/ripgrep)
on your `PATH`.

## Desktop app

```powershell
cd desktop
npm run dev
```

1. Accept the consent notice.
2. Choose your code folder.
3. On the **Models** page, choose a tool, a model and a reasoning effort. There is no default, and nothing is sent
   until you choose.
4. Press **Start listening**.
5. Press `Alt+M` when you want an answer about what was just said, or type a question and press **Ask**.

The app starts the backend itself. Closing the window leaves it in the tray; quit from the tray menu.

## Terminal app

```powershell
backend\.venv\Scripts\unfogme
```

A first session:

```text
consent
repo D:\path\to\your\code
use claude haiku
start
```

`help` lists every command. Settings commands also run one at a time, such as `unfogme use claude sonnet high`,
`unfogme settings` or `unfogme ask "how are credits charged?"`. The terminal app keeps its settings in
`%APPDATA%\unfogme\cli.json`, separate from the desktop app's. Run one app at a time: only one of them can hold a
shortcut.

## Shortcuts

| Shortcut | Does |
|---|---|
| `Ctrl+Alt+R` | start or pause listening |
| `Ctrl+Alt+S` | stop listening, which clears the transcript |
| `Alt+M` | ask about what was just said; in the desktop app, press again to close the card |

They work while any window has focus. Change them under **Settings**, or with `hotkey` in the terminal. A mouse side
button can ask too (`mouse x1`).

## Share an answer

Press **Share** on a card, or type `share` in the terminal app. The file is saved to `Documents\unfogme\shares`;
`share <file or folder>` saves it elsewhere, and an existing file is never overwritten.

It holds the question, the answer, each reference with its path, line range and code, what is not implemented, the
diagram, the date, the model and the git commit. It does not hold the transcript. **Read the file before you send
it:** the secret filter cannot recognise everything, and the answer may rephrase what was said. If your Documents
folder syncs to OneDrive, the file is synced too.

The last 16 cards can be shared while the app is running.

## Tools and models

| Tool | Status |
|---|---|
| Claude Code | Works. Fastest (about 3.5 s). |
| OpenCode | Works with every tool denied and nothing saved. Checked against 1.3.13. API keys are billed per use. |
| Codex CLI | Listed, not selectable yet. |
| Antigravity (`agy`) | Listed, not selectable yet. |

`ANTHROPIC_API_KEY` is not passed to Claude Code, so that your plan is used. If you want to be billed through the
API instead, set `UNFOGME_USE_API_KEY=1`.

The speech model is chosen on the **Models** page (or with `speech`) and downloaded the first time it is used:
`tiny.en` (75 MB), `base.en` (default, 145 MB), `base` (145 MB) or `small.en` (480 MB).

<<<<<<< HEAD
## Privacy
=======
## During a call
>>>>>>> origin/feature/share

- Audio and transcript stay in memory and are not saved. Speech is transcribed on your machine.
- When you ask, the question or the last 90 seconds of transcript, plus matching code excerpts, are sent to the
  provider of the model you chose.
- **Prepare cards while listening** is off by default. If you turn it on, new technical topics are sent without you
  asking, at most once a minute.
- Secret files (`.env`, key files, `appsettings.json`, compose and `application.*` files and others) are never read,
  and secret-like values are filtered out. The filter works by pattern and **cannot recognise every secret**.
- Recording people may need their consent. Where the law or your company policy requires it, tell the other
  participants before you start.

## Settings by environment variable

| Variable | Default | |
|---|---|---|
| `UNFOGME_LANGUAGE` | `en` | a language code, or `auto` |
| `UNFOGME_MIC` | on | `off` captures only the system sound |
| `UNFOGME_SHARE_DIR` | `Documents\unfogme\shares` | where shared files are saved |
| `UNFOGME_USE_API_KEY` | off | `1` lets Claude Code use your API key |
| `UNFOGME_RG` | found automatically | path to ripgrep |
| `UNFOGME_PYTHON` | `backend\.venv` | interpreter the desktop app starts |

## Planned

Not built yet:

- Accounts and user profiles.
- Our own optimised speech model, hosted on our server and offered in later releases.
- An installer and a setup wizard.
- More tools, and an MCP server.

## Development

```powershell
cd backend; .venv\Scripts\python -m pytest
cd ..\desktop; npm run typecheck; npm test
```

To see only the transcript in a terminal: `cd backend; .venv\Scripts\python -m app.listen`.

The [system design](Documentation/system_design.md) explains how the parts fit together.

## Contributing

`main` cannot be pushed to directly. Fork or branch, open a pull request, and wait for a review. Please run the tests
first. Report security problems privately, as described in [SECURITY.md](SECURITY.md), not in a public issue.

## License

[MIT](LICENSE). Third-party components keep their own licenses, which are included in the download.

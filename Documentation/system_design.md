# System Design: Meeting Sidekick (Electron + FastAPI)

Status: draft for review. Product requirements and ADR-001 to ADR-010 are in [mvp_architecture_spec.md](mvp_architecture_spec.md). This document turns them into a buildable design and lists where it departs from them (section 12).

## 1. Requirements

**Functional**
- Capture mic (`You`) and system loopback (`Colleague`), transcribe locally.
- Detect technical topics and prepare code context in the background.
- On hotkey or mouse button, show a glance card without taking focus.
- Expose four read-only MCP tools.

**Non-functional**
- Hotkey to first useful content: under 500 ms. Hotkey to full card: under 4 s when warm (target, not yet measured).
- Audio and transcript stay in RAM. Neither is written to disk.
- No repo writes, no shell execution by the model.
- One user, one repo at a time, Windows 11 first.

**Constraint that must be stated to users:** transcription is local, but transcript excerpts and code snippets are sent to the LLM provider behind the chosen CLI. "Local-first" does not mean offline.

## 2. Process model

Electron owns everything the user sees. FastAPI runs as a child process ("sidecar") and owns audio, STT, retrieval and the LLM harness.

```text
┌─────────────────────────── Electron ───────────────────────────┐
│  Overlay window        Control window        Tray icon         │
│  (glance card)         (setup, transcript,   (listening state, │
│                         settings)             pause, clear)    │
│        └──────── contextBridge / IPC ────────┘                 │
│  Main process: sidecar supervisor, global keyboard shortcut,   │
│                API client, window management, open-in-editor   │
└───────────────────────────────┬────────────────────────────────┘
                 HTTP + WebSocket, 127.0.0.1, per-launch token
┌───────────────────────────────┴──── FastAPI sidecar ───────────┐
│ Audio → VAD → faster-whisper → Ring buffer (RAM, 90 s)         │
│                                   │                            │
│            Warm loop ── TopicGate ┤                            │
│                         ContextEngine (rg, tree-sitter, git)   │
│                         TopicCache                             │
│            Query handler ── HarnessAdapter ── claude CLI       │
│ Mouse-button listener (pynput)                                 │
└───────────────────────────────▲────────────────────────────────┘
                                │ same API
                    MCP stdio shim (started by external clients)
```

**Only the Electron main process talks to the backend.** Renderers get data over IPC. The token never reaches page code, the renderer CSP can block all network access, and no CORS setup is needed.

### Startup and shutdown
1. Main generates a random token and spawns the sidecar with it in an environment variable.
2. The sidecar binds port 0 and prints one line to stdout: `{"ready": true, "port": 51234}`.
3. Main waits for that line (15 s timeout), then opens the WebSocket.
4. The sidecar exits when its stdin closes, so a crashed Electron does not leave a process holding the microphone.
5. If the sidecar dies, main restarts it with backoff (3 attempts), then shows an error in the tray. The transcript buffer is lost on restart, by design.

## 3. API contract

Every request carries `Authorization: Bearer <token>`. The backend also rejects any `Host` other than `127.0.0.1:<port>`.

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | Liveness and component state (audio, STT, harness, rg, git) |
| GET | `/setup/checks` | First-run checks: CLI installed and signed in, rg, Whisper model |
| POST | `/setup/model` | Download the Whisper model, progress over WebSocket |
| GET / PUT | `/config` | Read or update settings |
| GET | `/audio/devices` | List input and loopback devices |
| POST | `/session/start`, `/session/pause`, `/session/resume`, `/session/stop` | Capture control |
| DELETE | `/session/buffer` | Clear transcript and topic cache |
| GET | `/transcript?seconds=90` | Current buffer slice |
| POST | `/query` | Start an instant query. Returns `202 {query_id}` |
| DELETE | `/query/{query_id}` | Cancel |
| POST | `/code/search`, `/code/diff`, GET `/topics/{topic}` | Back the MCP tools |
| WS | `/events` | All push events |

**Events** share one envelope, `{ "type", "ts", "data" }`:

| Type | Data |
|---|---|
| `state` | `idle`, `listening`, `paused`, `degraded`, `error` |
| `transcript.segment` | `id`, `speaker`, `text`, `t_start`, `t_end` |
| `transcript.removed` | `ids` (mic lines that turned out to be echo) |
| `transcript.cleared` | none |
| `component` | `name`, `status`, `detail` |
| `topic.warmed` | `topic`, `files` |
| `query.partial` | `query_id`, `direct_answer` (before the full card) |
| `query.trigger` | A mouse button was pressed (main then calls `POST /query`) |
| `query.context` | `query_id`, topic, matched `file:line` hits |
| `query.card` | `query_id`, `card`, `latency_ms`, `cached`, `stale`, `age_s` |
| `query.error` | `query_id`, `code`, `message` |

## 4. Core data model

All in memory. The only files on disk are `config.toml`, the Whisper model and logs that contain no transcript or code.

```python
class Segment:        speaker: Literal["YOU", "PEER"]; text: str; t_start: float; t_end: float
class Hit:            path: str; line: int; symbol: str | None; snippet: str; score: float
class TopicEntry:     topic: str; keywords: set[str]; hits: list[Hit]; git_context: str
                      repo_head: str; warmed_at: float; brief: str | None
class CodeRef:        summary: str; ref: str          # "billing/credits.py:42"
class Missing:        summary: str                    # no ref: nothing exists to point at
class GlanceCard:     topic: str; direct_answer: str; implemented: list[CodeRef]
                      not_implemented: list[Missing]; mermaid_diagram: str; clarifying_question: str
```

`TopicCache` is an LRU of 8 entries. An entry is stale when the repo HEAD or any of its files' modification times change.

## 5. Pipelines

### 5.1 Audio to text
- Two capture streams (WASAPI mic and loopback via `pyaudiowpatch`), resampled to 16 kHz mono.
- Silero VAD per stream, ONNX runtime, to avoid bundling PyTorch. An utterance closes after about 600 ms of silence or at 15 s.
- One transcription worker with a bounded queue, `base` model, int8 on CPU. If it falls behind, drop the oldest audio and report `degraded`.
- On hotkey, flush the open utterance first. The question being asked is often the unfinished one.
- With speakers instead of headphones, the mic also hears the colleague. Drop a `YOU` segment that closely matches an overlapping `PEER` segment.

### 5.2 Warm loop (every 60 s)
1. TopicGate: skip if no new speech, or no identifier or keyword match against a repo symbol index, or same topic as the last run.
2. ContextEngine: `rg` for keywords, tree-sitter to expand each hit to its whole function or class, rank by match quality plus git recency and uncommitted changes. Cap at about 8k tokens.
3. HarnessAdapter: make a whole card and store it in the cache. On hotkey it is shown at once, marked as prepared, while a fresh one is fetched.

Warm-up sends data without being asked, so it has its own switch in settings.

### 5.3 Instant query

```text
Hotkey ─► main shows overlay (no focus) ─► POST /query
   0 ms   "Listening back…"
 <500 ms  query.context: topic + matching file:line hits   (no LLM needed)
   2-4 s  query.card: answer, done/missing, diagram, question
```

Showing retrieval hits first means the user has something to open even if the model is slow or fails. A new query cancels the one in flight.

## 6. Harness adapter

The spec allows the model `Read`, `Grep` and `Glob`. This design gives it **no tools**: the backend retrieves the code and puts it in the prompt. That is safer (a misheard sentence cannot make the model open `.env`) and faster (no tool round trips). The cost is that the model cannot chase a reference the retriever missed.

```bash
claude -p --model haiku --tools "" --strict-mcp-config --safe-mode \
  --no-session-persistence --system-prompt "<glance card rules>" \
  --input-format stream-json --output-format stream-json --verbose \
  --json-schema "<GlanceCard schema>" --effort low
```

- `--safe-mode` keeps the target repo's hooks, plugins and `CLAUDE.md` from running or steering the call. `--bare` would too, but it disables subscription sign-in.
- `--no-session-persistence` matters: without it the CLI saves prompts, including transcript text, to disk, which breaks the RAM-only rule.
- **One process per question, started ahead of time.** A process that has not been sent anything costs no API call. A fresh one per question keeps old code out of new answers and keeps token use flat; cancelling is killing it.
- `--effort low` matters. Without it Haiku sometimes spent 1,000 tokens thinking and answers took 6 to 8 s.
- Spawn with an argument list, never through a shell. Transcript text goes over stdin only.
- Validate with Pydantic. Retry once with a repair prompt. If it still fails, show the retrieval hits.
- Check every returned `ref` against the files and line ranges that were sent. Unverified refs are shown as plain text, not links.

The interface is the spec's `HarnessAdapter`, plus `check()` for setup and `close()`. There is no `session_id`: `prewarm()` starts the next process and `ask()` uses it.

### Connectors (added after Phase 4)

The user picks a connector and a model; there is no default. `GET /connectors`, `GET /connectors/{id}/models`,
`POST /connectors/{id}/login` (opens the tool's own sign-in; the app never handles credentials) and
`PUT /config {provider, model}`.

OpenCode by default lets the model read files and run commands, and saves prompts to a database. The adapter
denies all permissions and tools, uses `OPENCODE_DB=:memory:`, and isolates global and project config.
`tests/test_opencode.py` runs the real CLI against a local fake model to check this.

Codex and Antigravity stay unselectable until they can be shown to run without file access.

### Speech model

Measured on an i5-8265U without a GPU, seconds per sentence: `tiny.en` 0.7, `base.en` 1.4, `small.en` 3.6.
`base.en` is the default. Words from the repository (imports and definitions) are passed to Whisper as hotwords;
on noisy synthesised sentences about this repo this cut word errors from 25% to 16%.

## 7. Desktop app design

### 7.1 Overlay
Frameless, always on top, shown with `showInactive()` and `focusable: false` so typing and call audio are unaffected. About 420 px wide, bottom right of the active display, draggable. Esc cannot reach an unfocused window, so the hotkey toggles it and it has a close button. It hides after 60 s unless pinned.

```text
┌──────────────────────────────────────────────┐
│ AI Credit / Carriage Calculation    📌   ✕   │
│ Weighted token sum × model tier factor,      │
│ rounded up after the stream completes.       │
├──────────────────────────────────────────────┤
│ ✓ Weighted token deduction  billing/…py:42   │
│ ✗ Refund on failed streams                   │
├──────────────────────────────────────────────┤
│ [Tokens] → [Weight] → [Ceil] → [Deduct]      │
├──────────────────────────────────────────────┤
│ Ask: "Should aborted streams refund?"  Copy  │
└──────────────────────────────────────────────┘
```

States: listening back, context found, card, stale card (code changed), nothing relevant found, error.

### 7.2 Control window
- **Setup:** dependency checks, repo picker, device picker with level meters, consent reminder (must be accepted before first capture).
- **Live:** transcript with speaker tags, current topic, pause and clear.
- **Settings:** hotkey and mouse binding, model, harness, overlay position.

### 7.3 Tray
Icon shows listening, paused or error. Menu: pause, clear, show card, settings, quit. Closing the control window leaves the app in the tray.

### 7.4 Triggers
- Keyboard: Electron `globalShortcut`, default `Alt+M`. Report registration failure if another app holds it. Do not offer `Alt+Space`, which Windows uses for the window menu.
- Mouse side buttons: `globalShortcut` cannot bind them, so the sidecar listens with `pynput` and emits `query.trigger`. The click still reaches the app underneath (usually as browser Back) unless it is suppressed with a Win32 event filter.

### 7.5 Renderer hardening
`contextIsolation: true`, `sandbox: true`, `nodeIntegration: false`, strict CSP, no remote content, navigation blocked. Model output is untrusted: render text as text, run Mermaid with `securityLevel: "strict"`, and fall back to a plain list if the diagram does not parse. Open-in-editor resolves the path, confirms it is inside the repo, then uses a `vscode://file/...` link.

## 8. Privacy and security

- Ignore `.gitignore`d files, and also deny `.env*`, `*.pem`, `*.key`, `credentials*` even if tracked. Apply to search, diff output and MCP responses.
- Scan outgoing context for token-like strings and redact them.
- MCP access is off by default. When on, the sidecar writes port and token to a user-only file in `%LOCALAPPDATA%` for the stdio shim, and deletes it on exit. Any process running as the same user can read it.

## 9. Failure handling

| Failure | Behaviour |
|---|---|
| CLI missing or signed out | Setup check blocks queries and shows the fix |
| Rate limit or timeout (8 s) | Show retrieval hits and the error |
| Audio device changes (headset plugged in) | Reopen streams, show `degraded` until done |
| No loopback device | Run mic-only and say so |
| Not a git repo | Skip recency ranking |
| Malformed model output | One repair, then hits only |

## 10. Repo layout and packaging

```text
unfogme/
├── backend/                 # Python 3.11+
│   ├── app/
│   │   ├── main.py          # app factory, auth, ready handshake, lifecycle
│   │   ├── api/             # session, query, config, setup, events (WS)
│   │   ├── audio/           # capture, vad, transcriber
│   │   ├── context/         # ring_buffer, topic_gate, code_search, cache, redact
│   │   ├── harnesses/       # base, claude_code, codex_cli, opencode
│   │   ├── triggers/        # mouse
│   │   └── schemas.py
│   ├── mcp_shim.py
│   └── tests/
├── desktop/                 # Electron, TypeScript, React, Vite
│   ├── src/main/            # sidecar, api-client, shortcuts, windows, tray
│   ├── src/preload/
│   └── src/renderer/        # overlay/, control/
└── Documentation/
```

API types for TypeScript are generated from the FastAPI OpenAPI schema and Pydantic event models, so the two sides cannot drift silently.

Packaging: PyInstaller (one-folder) builds the sidecar, `electron-builder` ships it under `extraResources` in an NSIS installer. The Whisper model is downloaded at first run. Unsigned installers will trigger SmartScreen warnings.

## 11. Testing and phases

| Phase | Deliverable | Done when |
|---|---|---|
| 0. Spikes | Measure warm `claude` latency; confirm `--json-schema` works across several turns in one process; loopback capture on real hardware | Numbers recorded. If over 4 s, stream plain text before structured fields |
| 1. Shell | Electron spawns FastAPI, handshake, health, tray | Quitting or killing Electron leaves no Python process |
| 2. Transcript | Audio pipeline, live view | Sentences appear in 1-2 s, low CPU in silence |
| 3. Answers | Retrieval, harness, `POST /query` | A typed fake question returns a card with correct refs |
| 4. Overlay | Hotkey, mouse, card, warm loop | Full card under 4 s during a real call, focus not stolen |
| 5. Polish | MCP shim, setup wizard, installer | Clean-machine install works; external client reads the transcript |

Tests: unit tests for TopicGate, ranking, redaction and ref checking; a fake `HarnessAdapter` for API tests; recorded WAV files for the audio pipeline; a Playwright smoke test for the overlay.

### Measured in Phase 3 (Windows 11, Haiku, small repo)

| Step | Time |
|---|---|
| Code hits shown | 0.7 s |
| Full card | 3.3 s typical, up to 6 s |

The 4 s target is usually but not always met. The structured answer starts streaming after about 1 s, so Phase 4 can show `direct_answer` as it arrives.

Keyword retrieval misses code that uses different words from the question. "What stops another program calling the backend?" did not find the token check.

Settings (repository path) are kept by Electron and sent to the backend with `PUT /config` on each start. ripgrep comes from the `@vscode/ripgrep` npm package.

### Measured in Phase 4

| Step (after `Alt+M` or mouse button) | Time |
|---|---|
| Prepared card, when the topic was warmed | under 0.5 s |
| Fresh card | about 3.5 s |

Focus stayed with the program in front. Not yet measured in a real call.

## 12. Departures from the spec

| Spec | This design | Why |
|---|---|---|
| Tauri preferred | Electron | Your choice. Costs more RAM and installer size |
| Model gets `Read`, `Grep`, `Glob` | No tools | Safer and faster |
| Persistent session ID per topic | Warm process, no saved session | Saved sessions write transcript to disk |
| All hotkeys in `hotkeys.py` | Keyboard in Electron, mouse in Python | Each side can do only its part well |
| Agent session logs (ADR-007) | Deferred past v0.1 | Optional, and adds privacy surface |

## 13. Trade-offs and what to revisit

- **Sidecar over HTTP rather than stdio pipes:** more setup (port, token), but the MCP shim and tests reuse the same API.
- **Keyword retrieval rather than embeddings:** no index to build or keep fresh, but misses questions phrased unlike the code. Revisit if hit quality is poor.
- **Claude Code first:** Codex and OpenCode stay as stubs until the interface has been proven on one.
- **Later:** macOS/Linux capture providers, multiple repos, GPU transcription, and Tauri if Electron's memory use becomes a complaint.

## 14. Open questions

1. Product name (the folder suggests "unfogme").
2. Is VS Code the only editor link to support in v0.1?
3. Should the overlay be hidden from screen sharing? The default here is visible, in line with the spec's transparency stance.
4. Do the CLI provider's terms allow this use for community distribution? Check before release.

## Terminal app

`app/cli` is a second front end over the same core as the HTTP API (`app/core.py`), so capture, retrieval, model
selection and their rules are one implementation. It runs in one process with no server or token.

- Shortcuts are registered with Windows `RegisterHotKey`, so they work from any window and a conflict is reported
  instead of both programs reacting. Defaults match the desktop app: `Ctrl+Alt+R` record/pause, `Ctrl+Alt+S` stop,
  `Alt+M` ask.
- Consent is required before capture, as in the desktop app, and is recorded separately.
- Settings are in `%APPDATA%/unfogme/cli.json`. Transcript, code and typed questions are not written to disk.
- Control characters are removed from speech and model output before printing.
- Not in the terminal app: the floating card, clickable refs and a rendered diagram (`diagram` prints Mermaid text).

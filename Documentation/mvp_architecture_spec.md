# Architecture & Implementation Spec — Live Codebase Meeting Sidekick (Working Title)

> **Purpose of this document:** Hand this file directly to **Claude Code** (or Codex / OpenCode) as the source-of-truth blueprint for scaffolding and implementing the community MVP.

---

## 1. Problem Statement & Core Product Idea

Modern developers ship a large share of features with AI coding agents. While velocity goes up, teams accumulate **comprehension debt**: during standups, design reviews, PR walkthroughs, or ad-hoc calls, developers often remember the *prompt* they gave the AI—not the exact formula, edge case, or file the AI actually implemented (e.g., *"how are we calculating AI credits / carriage right now?"*).

**The Solution:** A lightweight, **bot-free, local-first desktop app** that:
1. Passively listens to live meeting audio locally (mic + colleague loopback audio) in a RAM-only rolling buffer.
2. Uses a **two-speed loop** to detect what technical topic is being discussed, pull the relevant code + recent `git` context, and warm up a fast LLM cache.
3. Lets the user press a **configurable instant hotkey or mouse button** (default: `Alt+M`)—or react to a confusion trigger—to pop up a **1-minute glance card** containing:
   - A 2-line direct answer (what the code actually does)
   - **Implemented vs. Not yet** (with clickable `file:line` references)
   - A 3–5 node **Mermaid flow diagram**
   - **One clarifying question** to ask the colleague
4. Reuses **already-installed coding-agent CLI harnesses** (Claude Code CLI with Haiku by default, Codex CLI, OpenCode) so community users need **zero extra subscriptions or new API keys**.

---

## 2. MVP Goals & Non-Goals

### Goals (In Scope for v0.1)
- Zero-cost local audio capture & transcription (no cloud audio fees, no raw audio saved to disk).
- Seamless Windows 11 support first (WASAPI loopback + microphone), with clean abstractions for macOS/Linux later.
- Reusable `HarnessAdapter` supporting **Claude Code CLI (`haiku`)** first, plus Codex CLI & OpenCode stubs.
- Strictly **read-only** agent execution (never modifies files or runs destructive shell commands).
- Instant hotkey / mouse-button query returning a glance card in **under ~3–4 seconds** when cache is warm.
- Expose the transcript buffer + code lookup as a local **MCP server** so any MCP-compatible LLM can connect.

### Non-Goals (Out of Scope for v0.1)
- Joining Zoom/Meet/Teams as a visible meeting bot.
- Post-meeting full transcription archives or cloud sync.
- Hosted SaaS billing, accounts, or multi-tenant team dashboards.
- "Stealth / undetectable interview cheating" features (positioned openly as a transparent engineering context tool).

---

## 3. Architecture Decision Records (ADRs)

### ADR-001: Bot-Free Local Audio Capture
- **Decision:** Capture audio directly from the OS (mic channel = `You`, loopback channel = `Colleague`) without joining calls as a bot.
- **Rationale:** Works across Meet, Zoom, Teams, Discord, and Slack huddles with zero integrations and instant speaker separation.
- **MVP Target:** Windows 11 (`WASAPI` loopback via `pyaudiowpatch` or Rust `cpal` if bundled in Tauri). Keep behind an `AudioCaptureProvider` interface.

### ADR-002: Local Speech-to-Text with VAD Gating
- **Decision:** Run `faster-whisper` locally (`tiny` or `base` default; `small` optional for GPU users) gated by **Silero VAD**.
- **Rationale:** Drops ongoing STT cost to **$0/hour**, keeps raw audio completely off the internet, and avoids burning CPU during silence.
- **Storage Rule:** Store only text segments in an **in-memory ring buffer** (default: last 90–120 seconds). Never persist raw audio to disk.

### ADR-003: Two-Speed Loop (Instead of Blind 60s Polling)
- **Decision:** Split processing into two loops:
  - **Background Warm-Up Loop (every 60–80s):** Checks the rolling transcript buffer. Skips small talk/repeats. When a **new technical topic** appears (e.g., *"carriage calculation"*, *"AI credits"*), retrieves matching repo files and warms the LLM session/prompt cache.
  - **Instant Query Loop (on-demand):** Triggered immediately by user hotkey/mouse shortcut (or optional high-confidence confusion cue). Queries the already-warmed topic cache and renders the glance card in seconds.
- **Rationale:** Waiting 60–80s after a question is too slow mid-call, while polling the LLM on every sentence burns rate limits.

### ADR-004: Zero-Extra-Subscription Harness Strategy
- **Decision:** For the community MVP, execute reasoning through the developer's **already-installed and authenticated CLI harness** (`claude`, `codex`, `opencode`). Default to **Claude Code CLI with `--model haiku`**.
- **Rationale:** Eliminates API-key onboarding friction and extra subscription cost during validation/community launch.

### ADR-005: Strict Read-Only Safety Lock
- **Decision:** Every CLI harness invocation must enforce **read-only permissions** (e.g., allowlist only `Read`, `Grep`, `Glob`; explicitly disallow `Edit`, `Write`, and mutating `Bash`).
- **Rationale:** A misheard sentence during a live meeting must **never** modify code or execute shell commands.

### ADR-006: Topic-Shift Gating & Persistent Cached Sessions
- **Decision:** Gate warm-up calls with a lightweight local check (silence + keyword/identifier match + topic-change check) before touching the LLM harness. Reuse a **persistent session ID per active topic** to benefit from prompt caching and avoid cold-start overhead on every turn.
- **Rationale:** Cuts a typical 2-hour call from ~120 blind calls down to ~8–15 focused calls, protecting consumer subscription quotas.

### ADR-007: Hybrid Code + Intent Retrieval
- **Decision:** Combine three local signals when assembling context for a topic:
  1. **Exact & structural code search:** `ripgrep` (`rg`) + tree-sitter AST chunking (classes/functions/routes).
  2. **Recency & diff truth:** `git log` / recent `git diff` so actively modified code outranks dead helpers.
  3. **Optional local AI agent intent logs:** Read local coding-agent session history (when configured by the user) to surface *why* an approach was chosen or what alternatives were discarded.
- **Rationale:** Comprehension debt often lives in *what changed recently* and *what the agent decided*, not just static embeddings.

### ADR-008: Configurable Instant-Query Hotkey & Mouse Binding
- **Decision:** Register a **global hotkey** (default: `Alt+M` or `Alt+Space`) plus support for **custom key bindings and mouse side buttons** (e.g., Mouse Button 4/5).
- **Rationale:** Developers should only see context when *they* ask for it—no distracting auto-popups stealing focus during meetings.

### ADR-009: Structured "1-Minute Glance Card" Output Contract
- **Decision:** Force every instant-query LLM response into a strict JSON schema rendered as four compact visual blocks:
  ```json
  {
    "topic": "AI Credit / Carriage Calculation",
    "direct_answer": "Weighted token sum multiplied by model tier factor, rounded up to whole credits after stream completion.",
    "implemented": [
      { "summary": "Weighted token deduction", "ref": "billing/credits.py:42" }
    ],
    "not_implemented": [
      { "summary": "Refund handling on failed/disconnected streams" }
    ],
    "mermaid_diagram": "flowchart LR\n  A[Usage Tokens] --> B[Model Weight]\n  B --> C[Ceil to Credit]\n  C --> D[Deduct Balance]",
    "clarifying_question": "Should aborted streams deduct partial tokens or refund the full call?"
  }
  ```
- **Rationale:** A developer mid-call can scan a 4-node diagram and two checkmarks in 3 seconds, unlike a paragraph of prose.

### ADR-010: MCP Server Interface for Universal LLM Compatibility
- **Decision:** Expose the local daemon's core capabilities via a **local MCP server** so any MCP-compatible conversational LLM (not just the built-in overlay) can call them:
  - `get_live_transcript_slice(seconds: int)`
  - `search_feature_implementation(query: str, repo_path: str)`
  - `get_recent_diff_context(files: list[str])`
  - `get_cached_topic_brief(topic: str)`
- **Rationale:** Decouples the listening/indexing engine from the LLM vendor and keeps the project future-proof.

---

## 4. High-Level System Architecture

```text
[ Mic + System Audio (WASAPI Loopback) ]
                 │
                 ▼
       [ Silero VAD Filter ] ──(silence dropped)
                 │
                 ▼
     [ Local faster-whisper STT ]
                 │
                 ▼
 [ RAM-Only Rolling Ring Buffer (90s) ]
        │                       │
  (every 60–80s)          (Hotkey / Alt+M)
        ▼                       ▼
[ Topic Shift Gate ]    [ Instant Query Handler ]
        │                       │
        ▼                       │
[ Hybrid Context Engine ]       │
  • ripgrep + tree-sitter AST   │
  • git diff / log recency      │
  • optional agent logs         │
        │                       │
        └───────────┬───────────┘
                    ▼
   [ HarnessAdapter (Read-Only) ]
     • Claude Code CLI (haiku)  ← default
     • Codex CLI                ← planned
     • OpenCode CLI             ← planned
                    │
         ┌──────────┴──────────┐
         ▼                     ▼
[ Glance Card Overlay ]  [ Local MCP Server ]
  • 2-line answer          • Plugs into any
  • Done vs Missing          MCP client
  • Mermaid diagram
  • 1 question to ask
```

---

## 5. Recommended Tech Stack & Repo Layout

**Recommended MVP stack** (lightweight, fast to build, matches Python/TS ecosystems):
- **Core Daemon:** Python 3.11+ (`fastapi`, `uvicorn`, `faster-whisper`, `silero-vad`, `pyaudiowpatch`, `watchdog`, `mcp`)
- **Overlay UI:** Minimal Tauri (preferred for low RAM) **or** Electron/local webview pinned window with Mermaid.js rendering + global shortcut registration (`pynput` or Tauri global-shortcut plugin)
- **Code Search:** Bundled/system `rg` (`ripgrep`) + `tree-sitter` bindings + `git` subprocess

```text
repo-root/
├── daemon/
│   ├── main.py                 # FastAPI + lifecycle + tray/hotkey wiring
│   ├── audio/
│   │   ├── capture.py          # AudioCaptureProvider + WASAPI loopback impl
│   │   ├── vad.py              # Silero VAD gating
│   │   └── transcriber.py      # faster-whisper rolling buffer worker
│   ├── context/
│   │   ├── ring_buffer.py      # Thread-safe RAM-only transcript buffer
│   │   ├── topic_gate.py       # Silence/small-talk/topic-shift filter
│   │   ├── code_search.py      # ripgrep + tree-sitter AST + git diff ranking
│   │   └── agent_logs.py       # Optional local Claude Code/agent log reader
│   ├── harnesses/
│   │   ├── base.py             # HarnessAdapter ABC + strict JSON schema
│   │   ├── claude_code.py      # Claude Code CLI (--model haiku, read-only)
│   │   ├── codex_cli.py        # Stub / adapter for Codex CLI
│   │   └── opencode.py         # Stub / adapter for OpenCode CLI
│   ├── mcp_server.py           # Local MCP server exposing 4 read-only tools
│   └── hotkeys.py              # Configurable keyboard/mouse shortcut listener
├── ui/                         # Lightweight overlay app (Glance Card + Mermaid)
├── config.example.toml         # Hotkey, repo path, whisper model, harness choice
└── MVP_ARCHITECTURE_SPEC.md
```

---

## 6. `HarnessAdapter` Interface Contract

```python
from abc import ABC, abstractmethod
from pydantic import BaseModel

class CodeRef(BaseModel):
    summary: str
    ref: str  # e.g. "billing/credits.py:42"

class GlanceCard(BaseModel):
    topic: str
    direct_answer: str
    implemented: list[CodeRef]
    not_implemented: list[CodeRef]
    mermaid_diagram: str
    clarifying_question: str

class HarnessAdapter(ABC):
    @abstractmethod
    async def warm_topic(self, topic: str, code_context: str, session_id: str | None) -> str:
        """Warm/update the read-only cached session for a topic and return session_id."""

    @abstractmethod
    async def query_instant(
        self,
        transcript_slice: str,
        session_id: str | None,
        fallback_context: str,
    ) -> GlanceCard:
        """Return a structured GlanceCard from the warm session in minimal latency."""
```

**Safety Requirement for `claude_code.py`:**
- Always invoke with `--model haiku` (configurable).
- Restrict allowed tools strictly to read-only operations (`Read`, `Grep`, `Glob`).
- Explicitly request JSON output matching `GlanceCard`; validate with Pydantic and retry once with a compact repair prompt on malformed JSON.

---

## 7. Phased Implementation Plan (For Claude Code)

### Phase 1: Audio → Local Transcript Buffer (No LLM yet)
- Build `capture.py` (mic + loopback on Windows), `vad.py`, `transcriber.py`, and `ring_buffer.py`.
- CLI smoke test: prints speaker-tagged live transcript (`[YOU]`, `[PEER]`) to terminal using RAM only.
- **Done when:** CPU stays low during silence and live sentences appear within ~1–2s.

### Phase 2: Hybrid Code Search + Claude Code Haiku Adapter
- Build `code_search.py` (`rg` + `git log -n 10` + `git diff`) and `harnesses/claude_code.py`.
- Add `config.example.toml` for repo path, harness name, and read-only tool flags.
- **Done when:** Feeding a fake transcript line like *"how do we calculate credits?"* returns a valid `GlanceCard` JSON with accurate `file:line` refs.

### Phase 3: Two-Speed Loop + Global Hotkey / Mouse Trigger + Glance Card UI
- Wire `topic_gate.py` (60–80s background warm-up) and `hotkeys.py` (default `Alt+M`, rebindable keyboard or mouse button).
- Build minimal overlay UI rendering `direct_answer`, `implemented` / `not_implemented`, Mermaid diagram, and `clarifying_question`.
- **Done when:** Pressing the hotkey mid-call pops the glance card in ~2–4s from the warm session without stealing call audio.

### Phase 4: Local MCP Server & Community Polish
- Expose the 4 read-only MCP tools in `mcp_server.py`.
- Add one-click Pause/Mute indicator, RAM-only clear button, and first-run setup check (`claude` CLI installed, `rg` available, Whisper model downloaded).
- **Done when:** An external MCP client can query the live transcript and current repo brief directly.

---

## 8. Privacy, Security & Cost Guardrails

- **No raw audio persistence:** Audio chunks are discarded from RAM immediately after transcription.
- **No accidental repo writes:** Enforce read-only tool allowlists at the CLI layer.
- **Respect `.gitignore` & secrets:** Never pass `.env`, keys, certs, or credentials into the prompt context.
- **Visible user control:** One-click mute/pause and clear transcript indicator in the system tray.
- **Consent reminder:** Prompt users on first launch to inform meeting participants where required by law or company policy.

---

## 9. Open Decisions Before v0.1 Release

- Final project name (TBD).
- Overlay framework choice: **Tauri** (smaller RAM, slightly more setup) vs. **lightweight local webview / Electron**.
- Exact mouse-button binding library behavior on Windows (`pynput` vs. Win32 raw input hooks).
- Optional support paths for local coding-agent session logs (e.g., Claude Code local session directory).

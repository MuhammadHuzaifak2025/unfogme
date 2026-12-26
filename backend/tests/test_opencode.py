"""Runs the real OpenCode CLI against a fake model on this machine. Costs nothing."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from app.harnesses.base import HarnessError
from app.harnesses.claude_code import SYSTEM_PROMPT
from app.harnesses.opencode import OpenCodeAdapter, parse_card, resolve_opencode

CARD = {"topic": "t", "direct_answer": "a", "implemented": [], "not_implemented": [],
        "mermaid_diagram": "m", "clarifying_question": "q"}  # fmt: skip


def test_the_card_is_found_inside_surrounding_text():
    text = "Here you go:\n```json\n" + json.dumps(CARD) + "\n```"
    assert parse_card(json.dumps({"type": "text", "part": {"text": text}})).topic == "t"


@pytest.fixture
def fake_model():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["content-length"]))))
            if "OVER-LIMIT" in json.dumps(requests[-1]):
                body = json.dumps({"error": {"message": "Free usage limit reached. Subscribe to continue."}}).encode()
                self.send_response(429)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for delta, finish in (({"role": "assistant", "content": json.dumps(CARD)}, None), ({}, "stop")):
                chunk = {"id": "x", "object": "chat.completion.chunk", "created": 0, "model": "m",
                         "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}  # fmt: skip
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
            self.wfile.write(b"data: [DONE]\n\n")

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1", requests
    server.shutdown()


def adapter_for(url, tmp_path, monkeypatch) -> OpenCodeAdapter:
    for name in ("XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(name, str(tmp_path / name))  # leaves the user's own data alone
    provider = {"npm": "@ai-sdk/openai-compatible", "name": "Fake",
                "options": {"baseURL": url, "apiKey": "x"}, "models": {"m": {"name": "m"}}}  # fmt: skip
    adapter = OpenCodeAdapter("fake/m", SYSTEM_PROMPT, extra_config={"provider": {"fake": provider}})
    adapter.TIMEOUT = 90
    return adapter


def files_containing(root, text: bytes) -> list:
    return [p for p in root.rglob("*") if p.is_file() and text in p.read_bytes()]


@pytest.mark.skipif(resolve_opencode() is None, reason="OpenCode not installed")
def test_real_cli_offers_no_tools_and_saves_no_prompt(fake_model, tmp_path, monkeypatch):
    url, requests = fake_model
    adapter = adapter_for(url, tmp_path, monkeypatch)

    assert adapter.ask("ZEBRA-MARKER question", threading.Event()).topic == "t"
    adapter.close()

    assert len(requests) == 1  # no extra title call
    assert not requests[0].get("tools")
    assert "ZEBRA-MARKER" in json.dumps(requests[0])
    assert files_containing(tmp_path, b"ZEBRA-MARKER") == []


@pytest.mark.skipif(resolve_opencode() is None, reason="OpenCode not installed")
def test_a_usage_limit_is_reported_at_once_and_the_prompt_is_not_logged(fake_model, tmp_path, monkeypatch):
    url, _ = fake_model
    adapter = adapter_for(url, tmp_path, monkeypatch)

    started = time.monotonic()
    with pytest.raises(HarnessError, match="Free usage limit reached"):
        adapter.ask("OVER-LIMIT ZEBRA-MARKER question", threading.Event())
    adapter.close()

    assert time.monotonic() - started < 30  # not the full timeout
    assert files_containing(tmp_path, b"ZEBRA-MARKER") == []

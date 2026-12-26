"""Run the real process and check the handshake and the exit-on-stdin-close rule."""

import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_handshake_then_exit_when_stdin_closes():
    process = subprocess.Popen(
        [sys.executable, "-m", "app"],
        cwd=BACKEND,
        env={**os.environ, "UNFOGME_TOKEN": "secret"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
    )
    try:
        ready = json.loads(process.stdout.readline())
        assert ready["ready"] is True
        request = urllib.request.Request(
            f"http://127.0.0.1:{ready['port']}/health", headers={"Authorization": "Bearer secret"}
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            assert response.status == 200
        process.stdin.close()
        assert process.wait(timeout=10) == 0
    finally:
        process.kill()
